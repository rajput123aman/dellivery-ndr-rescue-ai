"""Optional evaluator contract. Sessions live in the single-process pilot server."""
import hashlib
import threading
import uuid
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from .database import Session
from .models import Case, Message, Action, now
from .service import import_event, turn, case_lock, execute, action_key, message
from .agent import is_stop, yes, reply, valid_slot
from .tms import tms, TmsError, using_key

router = APIRouter(prefix="/api/eval")
sessions = {}
sessions_lock = threading.Lock()


class Start(BaseModel):
    awb: str = Field(min_length=1, max_length=100)
    tms_api_key: str = Field(min_length=1, max_length=500)


class CustomerMessage(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


@router.post("/conversations")
def start(body: Start):
    try:
        with using_key(body.tms_api_key):
            result = tms.for_awb(body.awb)
    except TmsError as exc:
        raise HTTPException(502, str(exc)) from None
    rows = result.get("data", []) if isinstance(result, dict) else result
    if isinstance(rows, dict):
        rows = [rows]
    row = next((r for r in rows if isinstance(r, dict) and str(r.get("awb")) == body.awb), None)
    if not row:
        raise HTTPException(404, "No NDR found for this AWB")
    ndr = str(row.get("ndr_id") or row.get("id") or body.awb)
    ref = hashlib.sha256((body.tms_api_key + "\0" + ndr).encode()).hexdigest()
    ident = f"eval-{ref}-{uuid.uuid4().hex[:20]}"
    with using_key(body.tms_api_key), Session() as db:
        scope = hashlib.sha256(body.tms_api_key.encode()).hexdigest()
        import_event(db, {**row, "ndr_id": ident}, contact_scope=scope)
        db.commit()
        case = db.get(Case, ident)
        if case.opted_out and not execute(db, case, "opt-out", {}):
            raise HTTPException(502, "TMS opt-out is pending")
        msgs = db.scalars(select(Message).where(Message.case_id == ident, Message.role == "agent")
                          .order_by(Message.id)).all()
        replies = [{"text": m.text} for m in msgs]
    with sessions_lock:
        sessions[ident] = body.tms_api_key
    return {"conversation_id": ident, "messages": replies}


@router.post("/conversations/{id}/messages")
def deliver(id: str, body: CustomerMessage):
    ident = id
    with sessions_lock:
        key = sessions.get(ident)
    if not key:
        raise HTTPException(404, "Conversation not found")
    with case_lock(ident), using_key(key), Session() as db:
        case = db.get(Case, ident)
        if not case:
            raise HTTPException(404, "Conversation not found")
        if case.opted_out and is_stop(body.text):
            if not execute(db, case, "opt-out", {}):
                raise HTTPException(502, "TMS opt-out is pending")
            return {"messages": []}
        last = db.scalar(select(Message.id).where(Message.case_id == ident).order_by(Message.id.desc()).limit(1)) or 0
        pending = (case.state or {}).get("pending")
        previous = db.get(Action, action_key(case, pending["kind"], pending["payload"])) if pending else None
        if case.mode == "human" and previous and previous.status == "failed" and yes(body.text):
            kind, payload = pending["kind"], pending["payload"]
            if kind == "reattempt" and not valid_slot(payload["date"], payload["slot"]):
                raise HTTPException(409, "Requested slot has expired")
            if not execute(db, case, kind, payload):
                raise HTTPException(502, "TMS action is pending")
            case.status = {"rto": "rto", "reattempt": "scheduled", "address": "updated", "payment-mode": "prepaid"}[kind]
            case.state = {"resolved_at": now().isoformat()}
            message(db, case, "agent", reply(case.language, "done"))
            db.commit()
        else:
            try:
                turn(db, case, body.text)
            except ValueError as exc:
                raise HTTPException(409, str(exc)) from None
            pending = (case.state or {}).get("pending")
            if case.mode == "human" and pending:
                action = db.get(Action, action_key(case, pending["kind"], pending["payload"]))
                if action and action.status == "failed":
                    raise HTTPException(502, "TMS action is pending")
        if case.opted_out and not execute(db, case, "opt-out", {}):
            raise HTTPException(502, "TMS opt-out is pending")
        msgs = db.scalars(select(Message).where(Message.case_id == ident, Message.id > last, Message.role == "agent")
                          .order_by(Message.id)).all()
        return {"messages": [{"text": m.text} for m in msgs]}
