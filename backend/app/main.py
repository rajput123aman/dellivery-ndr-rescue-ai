import os
import threading
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from statistics import median
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from sqlalchemy import select, func
from .database import BaseModelDB, engine, Session
from .models import Case, Message, Action, now
from .service import import_event, turn, case_lock, message, event, execute, action_key
from .tms import tms, TmsError

stop_poll = threading.Event()
sync_lock = threading.Lock()
sync_info = {"running": False, "last_error": None, "last_completed": None}


def sync_feed():
    if not sync_lock.acquire(blocking=False):
        return
    sync_info["running"] = True
    sync_info["last_error"] = None
    try:
        page = 1
        seen = set()
        while page and page not in seen and not stop_poll.is_set():
            seen.add(page)
            result = tms.page(page)
            with Session() as db:
                for row in result.get("data", []):
                    import_event(db, row)
                db.commit()
            page = result.get("next_page")
        sync_info["last_completed"] = now().isoformat()
    except (TmsError, ValueError, TypeError) as exc:
        sync_info["last_error"] = str(exc)
    finally:
        sync_info["running"] = False
        sync_lock.release()


def poll_loop():
    while not stop_poll.is_set():
        sync_feed()
        stop_poll.wait(120)


def send_reminder(db, c):
    from .agent import GREETINGS
    message(db, c, "agent", GREETINGS.get(c.language, GREETINGS["en"]))
    c.state = {"reminded": True}
    event(c, "One reminder sent", "app")
    c.mode = "human"
    event(c, "Queued for desk", "desk")


def maintenance():
    while not stop_poll.wait(60):
        with Session() as db:
            pending = db.scalars(select(Action).where(Action.kind == "opt-out", Action.status != "done",
                                                       ~Action.case_id.like("eval-%"))).all()
            for action in pending:
                with case_lock(action.case_id):
                    c = db.get(Case, action.case_id)
                    if c:
                        execute(db, c, "opt-out", {})
            cutoff = now() - timedelta(minutes=45)
            old = db.scalars(select(Case).where(Case.status == "open", Case.mode == "agent",
                                                Case.created_at < cutoff, Case.demo == False,
                                                ~Case.id.like("eval-%"))).all()
            for c in old:
                with case_lock(c.id):
                    db.refresh(c)
                    has_customer = db.scalar(select(func.count()).select_from(Message).where(
                        Message.case_id == c.id, Message.role == "customer"))
                    if c.status == "open" and c.mode == "agent" and not has_customer and not c.opted_out:
                        send_reminder(db, c)
            db.commit()
        refresh_due_shipments()


def apply_shipment(c, shipment):
    status = str(shipment.get("status") or "").lower().replace("_", " ")
    if not c.opted_out and status == "delivered" and c.status != "rescued":
        c.status = "rescued"
        c.state = {**(c.state or {}), "resolved_at": (c.state or {}).get("resolved_at", now().isoformat())}
        event(c, "Delivery confirmed", "TMS")
    elif not c.opted_out and status in {"rto", "returned", "return to origin"} and c.status != "rto":
        c.status = "rto"
        c.state = {**(c.state or {}), "resolved_at": (c.state or {}).get("resolved_at", now().isoformat())}
        event(c, "Return confirmed", "TMS")
    for item in shipment.get("timeline", []):
        if isinstance(item, dict):
            entry = {"label": str(item.get("status") or item.get("event") or "Shipment update"),
                     "at": str(item.get("at") or item.get("timestamp") or ""),
                     "source": "TMS"}
            if entry not in c.timeline:
                c.timeline = [*c.timeline, entry]


def refresh_due_shipments():
    # Leave most of the per-key budget available for feed polling and writes.
    with Session() as db:
        rows = db.scalars(select(Case).where(Case.demo == False, ~Case.id.like("eval-%"),
                          Case.status.in_(["scheduled", "updated", "prepaid"]))).all()
        due = sorted(rows, key=lambda c: (c.state or {}).get("last_checked", ""))[:3]
        ids = [c.id for c in due]
    for ident in ids:
        with case_lock(ident), Session() as db:
            c = db.get(Case, ident)
            try:
                apply_shipment(c, tms.shipment(c.awb))
            except TmsError:
                pass
            c.state = {**(c.state or {}), "last_checked": now().isoformat()}
            db.commit()


def seed_demo():
    reasons = ["CUSTOMER_NOT_REACHABLE", "ADDRESS_ISSUE", "FUTURE_DELIVERY_REQUESTED", "CUSTOMER_REFUSED", "COD_NOT_READY"]
    brands = ["Northstar Goods", "Urban Basket", "Terra Home", "Blueleaf Retail"]
    with Session() as db:
        for i in range(1, 25):
            ident = f"DEMO-NDR-{i:03}"
            added = import_event(db, {"ndr_id": ident, "awb": f"DEMO-{10000+i}",
                              "brand": brands[i % 4], "reason_code": reasons[i % 5],
                              "customer": {"preferred_language": ["en", "hi", "hinglish", "ta"][i % 4]}}, demo=True)
            if not added:
                continue
            c = db.get(Case, ident)
            if i <= 5:
                c.status = "rescued"
                message(db, c, "customer", "Thank you, I received the parcel.")
                message(db, c, "agent", "Your update has been recorded.")
                event(c, "Delivery confirmed", "demo")
            elif i == 6:
                c.status = "rto"
                message(db, c, "customer", "I did not order this.")
                event(c, "RTO recorded", "demo")
            elif i == 7:
                c.status = "prepaid"
                message(db, c, "customer", "Please switch to prepaid.")
                event(c, "Payment mode recorded", "demo")
            elif i == 8:
                c.status = "opted_out"
                c.opted_out = True
                message(db, c, "customer", "STOP")
                event(c, "Customer opted out", "demo")
            elif i == 10:
                c.mode = "human"
                message(db, c, "customer", "I need help from the operations team.")
                event(c, "Desk takeover", "desk")
        db.commit()


@asynccontextmanager
async def lifespan(app):
    BaseModelDB.metadata.create_all(engine)
    stop_poll.clear()
    if not tms.configured:
        seed_demo()
    worker = None
    if tms.configured and os.getenv("TMS_POLL", "true").lower() == "true":
        worker = threading.Thread(target=poll_loop, daemon=True)
        worker.start()
        threading.Thread(target=maintenance, daemon=True).start()
    yield
    stop_poll.set()


app = FastAPI(title="Dellivery NDR Rescue AI", lifespan=lifespan)
if os.getenv("ENABLE_EVAL_HOOKS", "false").lower() == "true":
    from .eval_hooks import router as eval_router
    app.include_router(eval_router)
app.add_middleware(CORSMiddleware, allow_origins=os.getenv("UI_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(","),
                   allow_methods=["GET", "POST"], allow_headers=["Content-Type"])


class Address(BaseModel):
    line1: str = Field(min_length=1, max_length=300)
    landmark: str = Field(min_length=1, max_length=200)
    city: str = Field(min_length=1, max_length=100)
    pincode: str = Field(pattern=r"^\d{6}$")


class Turn(BaseModel):
    text: str = Field(default="", max_length=2000)
    address: Address | None = None
    date: str | None = None
    slot: str | None = None


class TextBody(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


def get_case(db, ident):
    case = db.get(Case, ident)
    if not case:
        raise HTTPException(404, "Case not found")
    return case


def summary(c):
    return {"id": c.id, "awb": c.awb, "brand": c.brand, "reason": c.reason, "language": c.language,
            "status": c.status, "mode": c.mode, "opted_out": c.opted_out, "demo": c.demo,
            "updated_at": c.updated_at.isoformat()}


@app.get("/api/health")
def health():
    return {"ok": True, "demo": not tms.configured, "gemini": bool(os.getenv("GEMINI_API_KEY")), "sync": sync_info}


@app.get("/api/cases")
def cases(status: str = "", q: str = "", page: int = Query(1, ge=1)):
    with Session() as db:
        query = select(Case).where(Case.demo == (not tms.configured), ~Case.id.like("eval-%"))
        if status:
            query = query.where(Case.status == status)
        if q:
            term = "%" + q[:100] + "%"
            from sqlalchemy import or_
            query = query.where(or_(Case.awb.ilike(term), Case.brand.ilike(term), Case.reason.ilike(term)))
        total = db.scalar(select(func.count()).select_from(query.subquery()))
        rows = db.scalars(query.order_by(Case.updated_at.desc()).offset((page-1)*30).limit(30)).all()
        return {"data": [summary(c) for c in rows], "total": total, "page": page}


@app.get("/api/stats")
def stats():
    with Session() as db:
        rows = db.scalars(select(Case).where(Case.demo == (not tms.configured), ~Case.id.like("eval-%"))).all()
        counts = {}
        reasons = {}
        for c in rows:
            counts[c.status] = counts.get(c.status, 0) + 1
            reasons[c.reason] = reasons.get(c.reason, 0) + 1
        turns = db.scalar(select(func.count()).select_from(Message).join(Case).where(
            Case.demo == (not tms.configured), ~Case.id.like("eval-%"), Message.role == "agent")) or 0
        contacted_ids = set(db.scalars(select(Message.case_id).join(Case).where(
            Case.demo == (not tms.configured), ~Case.id.like("eval-%"), Message.role.in_(["agent", "desk"])).distinct()))
        replied_ids = set(db.scalars(select(Message.case_id).join(Case).where(
            Case.demo == (not tms.configured), ~Case.id.like("eval-%"), Message.role == "customer").distinct()))
        durations = []
        for c in rows:
            if c.status == "open":
                continue
            try:
                end = datetime.fromisoformat((c.state or {}).get("resolved_at", c.updated_at.isoformat()))
                start = c.created_at
                if end.tzinfo is None:
                    end = end.replace(tzinfo=timezone.utc)
                if start.tzinfo is None:
                    start = start.replace(tzinfo=timezone.utc)
                durations.append(max(0, (end - start).total_seconds() / 60))
            except (ValueError, TypeError):
                continue
        rescued = counts.get("rescued", 0)
        cost = float(os.getenv("COST_PER_AGENT_MESSAGE_INR", "0.50"))
        return {"total": len(rows), "open": counts.get("open", 0), "rescued": rescued,
                "contacted": len(contacted_ids), "replied": len(replied_ids),
                "resolved": len(rows) - counts.get("open", 0),
                "rescued_percent": round(100 * rescued / len(rows), 1) if rows else 0,
                "median_resolution_minutes": round(median(durations), 1) if durations else None,
                "rto": counts.get("rto", 0), "opted_out": counts.get("opted_out", 0),
                "estimated_cost_per_rescue": round(turns * cost / rescued, 2) if rescued else None,
                "reasons": reasons, "counts": counts}


@app.get("/api/cases/{ident}")
def detail(ident: str):
    with Session() as db:
        c = get_case(db, ident)
        msgs = db.scalars(select(Message).where(Message.case_id == ident).order_by(Message.id)).all()
        actions = db.scalars(select(Action).where(Action.case_id == ident)).all()
        return {**summary(c), "timeline": c.timeline, "pending": (c.state or {}).get("pending"),
                "collect": (c.state or {}).get("collect"),
                "messages": [{"role": m.role, "text": m.text, "at": m.created_at.isoformat()} for m in msgs],
                "actions": [{"kind": a.kind, "status": a.status, "result": a.result} for a in actions]}


@app.post("/api/cases/{ident}/turn")
def customer_turn(ident: str, body: Turn):
    with case_lock(ident), Session() as db:
        c = get_case(db, ident)
        try:
            turn(db, c, body.text, body.address.model_dump() if body.address else None, body.date, body.slot)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from None
    return {"ok": True}


@app.post("/api/cases/{ident}/takeover")
def takeover(ident: str):
    with case_lock(ident), Session() as db:
        c = get_case(db, ident)
        if c.opted_out or c.status != "open":
            raise HTTPException(409, "Case is closed")
        if c.mode == "human" and db.scalar(select(Action.id).where(
                Action.case_id == ident, Action.status == "failed", Action.kind != "opt-out")):
            raise HTTPException(409, "Resolve the pending TMS action first")
        c.mode = "human" if c.mode == "agent" else "agent"
        c.state = {}
        event(c, "Desk takeover" if c.mode == "human" else "Agent resumed", "desk")
        db.commit()
        return {"mode": c.mode}


@app.post("/api/cases/{ident}/desk-message")
def desk_message(ident: str, body: TextBody):
    with case_lock(ident), Session() as db:
        c = get_case(db, ident)
        if c.opted_out or c.status != "open" or c.mode != "human":
            raise HTTPException(409, "Take over an open chat first")
        message(db, c, "desk", body.text)
        db.commit()
    return {"ok": True}


@app.post("/api/cases/{ident}/reminder")
def reminder(ident: str):
    with case_lock(ident), Session() as db:
        c = get_case(db, ident)
        has_customer = db.scalar(select(func.count()).select_from(Message).where(Message.case_id == ident, Message.role == "customer"))
        if c.opted_out or c.status != "open" or c.mode != "agent" or has_customer or (c.state or {}).get("reminded"):
            raise HTTPException(409, "Reminder is unavailable")
        send_reminder(db, c)
        db.commit()
    return {"ok": True}


@app.post("/api/sync")
def sync():
    if not tms.configured:
        raise HTTPException(409, "TMS is not configured")
    threading.Thread(target=sync_feed, daemon=True).start()
    return {"accepted": True}


@app.post("/api/cases/{ident}/timeline")
def refresh_timeline(ident: str):
    with case_lock(ident), Session() as db:
        c = get_case(db, ident)
        if c.demo:
            return {"ok": True}
        try:
            shipment = tms.shipment(c.awb)
        except TmsError as exc:
            raise HTTPException(502, str(exc)) from None
        apply_shipment(c, shipment)
        db.commit()
        return {"ok": True}


@app.post("/api/cases/{ident}/retry-opt-out")
def retry_opt_out(ident: str):
    with case_lock(ident), Session() as db:
        c = get_case(db, ident)
        if not c.opted_out:
            raise HTTPException(409, "Case has not opted out")
        if not execute(db, c, "opt-out", {}):
            raise HTTPException(502, "TMS opt-out is pending")
    return {"ok": True}


@app.post("/api/cases/{ident}/retry-action")
def retry_action(ident: str):
    with case_lock(ident), Session() as db:
        c = get_case(db, ident)
        pending = (c.state or {}).get("pending")
        if c.opted_out or c.status != "open" or not pending:
            raise HTTPException(409, "No action is available to retry")
        kind, payload = pending["kind"], pending["payload"]
        action = db.get(Action, action_key(c, kind, payload))
        if not action or action.status != "failed":
            raise HTTPException(409, "This action has not been confirmed and attempted")
        if kind == "reattempt":
            from .agent import valid_slot
            if not valid_slot(payload["date"], payload["slot"]):
                raise HTTPException(409, "The requested slot has expired; review with the desk")
        if not execute(db, c, kind, payload):
            raise HTTPException(502, "TMS action is still pending")
        c.status = {"rto": "rto", "reattempt": "scheduled", "address": "updated", "payment-mode": "prepaid"}[kind]
        c.state = {"resolved_at": now().isoformat()}
        message(db, c, "desk", "The requested update has been recorded.")
        db.commit()
    return {"ok": True}
