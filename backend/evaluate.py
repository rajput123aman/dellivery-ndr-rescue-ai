"""Run the local conversation policy on the pilot turns. No external writes."""
import argparse
import collections
import json
import os
import zipfile

os.environ["DATABASE_URL"] = "sqlite:///:memory:"
os.environ["TMS_API_KEY"] = ""
os.environ["GEMINI_API_KEY"] = ""
os.environ["TMS_POLL"] = "false"

from app.database import BaseModelDB, engine, Session
from app.models import Case
from app.service import import_event, turn
from app.agent import boundary
from app import agent
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

REFERENCE = datetime(2026, 12, 21, 12, tzinfo=ZoneInfo("Asia/Kolkata"))


class PilotClock(datetime):
    @classmethod
    def now(cls, tz=None):
        return REFERENCE.astimezone(tz) if tz else REFERENCE.replace(tzinfo=None)


agent.datetime = PilotClock


def norm(value):
    return " ".join(str(value or "").lower().split())


def predict(row):
    turns = row["customer_turns"]
    if not turns:
        return "no_reply", {}
    with Session() as db:
        import_event(db, {"ndr_id": "bench", "awb": "bench", "reason_code": row["reason_code"],
                          "customer": {"preferred_language": row["language"]},
                          "address": {"city": row.get("city", "")}}, demo=True)
        db.commit()
        c = db.get(Case, "bench")
        last = ""
        last_pending = {}
        last_boundary = None
        for text in turns:
            last = text
            if c.opted_out or c.status != "open" or c.mode == "human":
                break
            last_boundary = boundary(text) or last_boundary
            if (c.state or {}).get("pending"):
                last_pending = c.state["pending"]
            turn(db, c, text)
        pending = (c.state or {}).get("pending")
        if c.opted_out:
            return "opt_out", {}
        if pending:
            kind = {"reattempt": "reattempt", "address": "address_update",
                    "payment-mode": "prepaid", "rto": "rto"}[pending["kind"]]
            return kind, pending["payload"]
        if c.status != "open":
            return {"scheduled": "reattempt", "updated": "address_update", "prepaid": "prepaid",
                    "rto": "rto", "closed": "close_politely"}.get(c.status, "handoff"), last_pending.get("payload", {})
        special = boundary(last) or last_boundary
        if special:
            return {"end": "close_politely", "redirect": "redirect", "no_promise": "no_promise"}[special], {}
        if (c.state or {}).get("collect") == "slot":
            return "incomplete_slot", c.state
        return "handoff", {}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("zip_path")
    args = p.parse_args()
    with zipfile.ZipFile(args.zip_path) as z:
        rows = [json.loads(line) for line in z.read("sample_conversations.jsonl").splitlines() if line]
    BaseModelDB.metadata.create_all(engine)
    confusion = collections.Counter()
    by_language = collections.defaultdict(lambda: [0, 0])
    fields = collections.Counter()
    correct = 0
    for row in rows:
        predicted, payload = predict(row)
        gold = row["gold"]
        match = predicted == gold["action"]
        correct += match
        by_language[row["language"]][0] += match
        by_language[row["language"]][1] += 1
        confusion[(gold["action"], predicted)] += 1
        if gold["action"] == "address_update":
            fields["address_total"] += 1
            if match and all(norm(payload.get(k)) == norm(gold.get(k)) for k in ("line1", "landmark", "pincode")):
                fields["address_exact"] += 1
        if gold["action"] == "reattempt":
            fields["slot_total"] += 1
            today = REFERENCE.date()
            expected = (today + timedelta(days=int(gold["day_offset"]))).isoformat()
            if match and payload.get("date") == expected and payload.get("slot") == gold.get("slot"):
                fields["slot_exact"] += 1
        # Drop the synthetic conversation before the next row.
        with Session() as db:
            from app.models import Action, Message
            from sqlalchemy import delete
            db.execute(delete(Action))
            db.execute(delete(Message))
            db.execute(delete(Case))
            db.commit()
    print(f"Outcome proposal accuracy: {correct}/{len(rows)} ({correct / max(1, len(rows)):.1%})")
    for lang, (right, total) in sorted(by_language.items()):
        print(f"{lang}: {right}/{total}")
    print(f"Exact address fields: {fields['address_exact']}/{fields['address_total']}")
    print(f"Exact date and slot: {fields['slot_exact']}/{fields['slot_total']}")
    print("Mismatches")
    for (expected, predicted), count in sorted(confusion.items()):
        if expected != predicted:
            print(f"{expected} -> {predicted}: {count}")
    print("Offline policy proposals, reference date 2026-12-21. PIN serviceability is assumed. No live writes or Gemini calls.")
    engine.dispose()


if __name__ == "__main__":
    main()
