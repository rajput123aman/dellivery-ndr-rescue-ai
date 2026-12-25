import hashlib
import json
import threading
from sqlalchemy import select
from . import agent
from .brands import policy
from .models import Case, Message, Action, Suppression, now
from .tms import tms, TmsError

# Serialize turns for a case within this single-process pilot.
locks = {}
locks_guard = threading.Lock()


def case_lock(case_id):
    with locks_guard:
        return locks.setdefault(case_id, threading.Lock())


def message(db, case, role, text):
    db.add(Message(case_id=case.id, role=role, text=text))
    case.updated_at = now()
    event(case, role.title() + " message", "chat")


def event(case, label, source):
    case.timeline = [*case.timeline, {"label": label, "source": source, "at": now().isoformat()}]


def greet(db, case):
    rules = policy(case.brand)
    if case.language not in rules["languages"]:
        case.language = rules["languages"][0]
    greeting = agent.greeting(case.reason, case.language)
    if set(rules["allowed_actions"]) != {"reattempt", "address", "payment-mode", "rto"}:
        greeting = agent.reply(case.language, "welcome", rules["tone"])
    message(db, case, "agent", greeting)
    event(case, "Chat started", "app")


def action_key(case, kind, payload):
    # Evaluation sessions for the same tenant/NDR share write keys.
    ref = case.id.split("-")[1] if case.id.startswith("eval-") else case.id
    identity = json.dumps([ref, kind, payload], sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(identity.encode()).hexdigest()


def queue_opt_out(db, case):
    key = action_key(case, "opt-out", {})
    if not db.get(Action, key):
        db.add(Action(id=key, case_id=case.id, kind="opt-out", status="pending", result={}))


def execute(db, case, kind, payload):
    key = action_key(case, kind, payload)
    action = db.get(Action, key)
    if action and action.status == "done":
        return True
    if not action:
        action = Action(id=key, case_id=case.id, kind=kind, status="pending", result={})
        db.add(action)
    db.commit()
    try:
        if case.demo:
            result = {"demo": True}
        else:
            tms.write(case.awb, kind, payload, key)
            result = {"accepted": True}
        action.status = "done"
        action.result = result
        event(case, kind.replace("-", " ").title() + " recorded", "demo" if case.demo else "TMS")
        db.commit()
        return True
    except TmsError as exc:
        action.status = "failed"
        action.result = {"error": str(exc)}
        event(case, kind.title() + " needs retry", "app")
        db.commit()
        return False


def turn(db, case, text, address=None, date=None, slot=None):
    if case.opted_out:
        raise ValueError("This chat is not accepting automated turns.")
    if not agent.is_stop(text) and (case.status != "open" or case.mode != "agent"):
        raise ValueError("This chat is not accepting automated turns.")
    state = dict(case.state or {})
    known_city = state.get("city", "")
    address = address or agent.extract_address(text, known_city)
    display = text or "Details submitted"
    if address:
        display = "Address update: " + ", ".join(address[k] for k in ("line1", "landmark", "city", "pincode"))
    elif date or slot:
        display = "Requested slot: " + " · ".join(x for x in (date, slot) if x)
    message(db, case, "customer", display)
    lang = agent.language(text, case.language)
    case.language = lang
    rules = policy(case.brand)
    if agent.is_stop(text):
        related = [case]
        if case.contact_ref:
            if not db.get(Suppression, case.contact_ref):
                db.add(Suppression(contact_ref=case.contact_ref))
            related = list(db.scalars(select(Case).where(Case.contact_ref == case.contact_ref, Case.status == "open")))
            if case not in related:
                related.append(case)
        for item in related:
            if item.opted_out:
                continue
            item.opted_out = True
            item.status = "opted_out"
            item.state = {"resolved_at": now().isoformat()}
            event(item, "Customer opted out", "app")
            queue_opt_out(db, item)
        db.commit()
        for item in related:
            execute(db, item, "opt-out", {})
        return
    phrase = None
    pending = state.get("pending")
    boundary = agent.boundary(text)
    if lang not in rules["languages"]:
        case.mode = "human"
        state = {}
        phrase = "end"
    elif boundary:
        state = {}
        phrase = boundary
        if boundary == "end":
            case.status = "closed"
            state = {"resolved_at": now().isoformat()}
            phrase = "close"
    elif pending and agent.yes(text):
        kind, payload = pending["kind"], pending["payload"]
        if kind not in rules["allowed_actions"]:
            state = {}
            case.mode = "human"
            phrase = "end"
        elif kind == "reattempt" and not agent.valid_slot(payload["date"], payload["slot"]):
            state = {"collect": "slot"}
            phrase = "invalid"
        elif execute(db, case, kind, payload):
            case.status = {"rto": "rto", "reattempt": "scheduled", "address": "updated", "payment-mode": "prepaid"}[kind]
            state = {"resolved_at": now().isoformat()}
            phrase = "done"
        else:
            case.mode = "human"
            phrase = "end"
    elif pending and agent.no(text):
        state = {}
        phrase = "cancel"
    else:
        parsed_date, parsed_slot = agent.extract_slot(text)
        kind = "address" if address else "slot" if date or slot or parsed_date or parsed_slot else agent.classify(text)
        kind = kind or state.get("collect")
        if kind == "slot":
            extracted_date, extracted_slot = agent.extract_slot(text)
            date = date or extracted_date or state.get("date")
            slot = slot or extracted_slot or state.get("slot")
            if date and slot and agent.valid_slot(date, slot):
                state = {"pending": {"kind": "reattempt", "payload": {"date": date, "slot": slot, "note": "Customer confirmed via chat"}}}
                phrase = "confirm"
            elif date and slot:
                state = {"collect": "slot"}
                phrase = "invalid"
            else:
                state = {"collect": "slot", "date": date, "slot": slot}
                phrase = "slot"
        elif kind == "address":
            if not address:
                state = {"collect": "address"}
                phrase = "address"
            elif len(address.get("pincode", "")) != 6 or not address["pincode"].isdigit() or not all(address.get(k, "").strip() for k in ("line1", "landmark", "city")):
                state = {"collect": "address"}
                phrase = "address"
            else:
                try:
                    service = {"serviceable": True} if case.demo else tms.pincode(address["pincode"])
                    if not service.get("serviceable", False):
                        state = {"collect": "address"}
                        phrase = "address"
                    else:
                        state = {"pending": {"kind": "address", "payload": address}}
                        phrase = "confirm"
                except TmsError:
                    state = {"collect": "address"}
                    phrase = "end"
        elif kind in ("prepaid", "rto"):
            action = "payment-mode" if kind == "prepaid" else "rto"
            payload = {"mode": "prepaid"} if kind == "prepaid" else {"reason": "Customer confirmed refusal"}
            state = {"pending": {"kind": action, "payload": payload}}
            phrase = kind
        else:
            attempts = int(state.get("clarifications", 0)) + 1
            state = {"clarifications": attempts}
            phrase = "clarify" if attempts < 3 else "end"
            if attempts >= 3:
                case.mode = "human"
    if known_city:
        state["city"] = known_city
    pending_kind = (state.get("pending") or {}).get("kind")
    if pending_kind and pending_kind not in rules["allowed_actions"]:
        state.pop("pending", None)
        case.mode = "human"
        phrase = "end"
    case.state = state
    if phrase:
        response = agent.reply(lang, phrase, rules["tone"])
        if phrase == "confirm" and state.get("pending"):
            response = agent.confirmation(state["pending"], lang) + " " + response
        message(db, case, "agent", response)
    db.commit()


def import_event(db, row, demo=False, contact_scope=""):
    ident = str(row.get("ndr_id") or row.get("id") or "")
    awb = str(row.get("awb") or "")
    if not ident or not awb or db.get(Case, ident):
        return False
    customer = row.get("customer") or {}
    lang = customer.get("preferred_language", "en") if isinstance(customer, dict) else "en"
    lang = {"english": "en", "hindi": "hi", "tamil": "ta"}.get(str(lang).lower(), str(lang).lower())
    if lang not in agent.GREETINGS:
        lang = "en"
    phone = str(customer.get("phone") or "") if isinstance(customer, dict) else ""
    digits = "".join(ch for ch in phone if ch.isdigit())
    contact_ref = hashlib.sha256((contact_scope + ":" + digits).encode()).hexdigest() if digits else None
    address = row.get("address") or {}
    city = str(address.get("city") or "") if isinstance(address, dict) else ""
    case = Case(id=ident, awb=awb, brand=str(row.get("brand") or ""), reason=str(row.get("reason_code") or ""),
                language=lang, demo=demo, contact_ref=contact_ref, state={"city": city}, timeline=[])
    db.add(case)
    db.flush()
    if contact_ref and db.get(Suppression, contact_ref):
        case.opted_out = True
        case.status = "opted_out"
        event(case, "Contact previously opted out", "app")
        queue_opt_out(db, case)
    else:
        greet(db, case)
    return True
