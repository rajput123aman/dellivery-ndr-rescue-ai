"""Create a fresh sandbox NDR and verify a lost-response reattempt retry."""
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
from datetime import datetime, timedelta
from unittest.mock import patch
from zoneinfo import ZoneInfo

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "backend"))

with tempfile.TemporaryDirectory() as tmp:
    os.environ["DATABASE_URL"] = "sqlite:///" + (Path(tmp) / "live-test.db").as_posix()
    os.environ["TMS_POLL"] = "false"
    os.environ["ENABLE_EVAL_HOOKS"] = "true"
    os.environ["GEMINI_API_KEY"] = ""
    from app.main import app
    from app.database import engine
    from app.tms import tms, BASE_URL
    from fastapi.testclient import TestClient
    import httpx
    import uuid

    key = os.getenv("TMS_API_KEY")
    if not key:
        raise SystemExit("Set TMS_API_KEY in backend/.env first.")
    created = tms.request("POST", "/v1/sandbox/ndr",
                          {"reason_code": "CUSTOMER_NOT_REACHABLE", "language": "en",
                           "customer_name": "Pilot Test"}, uuid.uuid4().hex)

    def find_awb(value):
        if isinstance(value, dict):
            if value.get("awb"):
                return str(value["awb"])
            for child in value.values():
                found = find_awb(child)
                if found:
                    return found
        elif isinstance(value, list):
            for child in value:
                found = find_awb(child)
                if found:
                    return found
        return None

    awb = find_awb(created)
    if not awb:
        raise SystemExit("Sandbox create response did not contain an AWB.")
    original = httpx.request
    attempts = []
    timelines = []

    def lose_first_response(method, url, **kwargs):
        response = original(method, url, **kwargs)
        if method == "POST" and url.endswith("/reattempt") and response.is_success:
            attempts.append(kwargs["headers"]["Idempotency-Key"])
            snapshot = tms.shipment(awb)
            timelines.append(snapshot.get("timeline"))
            if len(attempts) == 1:
                raise httpx.ReadError("Simulated lost response")
        return response

    try:
        with TestClient(app) as client:
            start = client.post("/api/eval/conversations", json={"awb": awb, "tms_api_key": key})
            start.raise_for_status()
            ident = start.json()["conversation_id"]
            day = datetime.now(ZoneInfo("Asia/Kolkata")).date() + timedelta(days=1)
            if day.weekday() == 6:
                day += timedelta(days=1)
            client.post(f"/api/eval/conversations/{ident}/messages",
                        json={"text": f"{day.isoformat()} morning"}).raise_for_status()
            with patch("app.tms.httpx.request", side_effect=lose_first_response):
                result = client.post(f"/api/eval/conversations/{ident}/messages", json={"text": "YES"})
                result.raise_for_status()
            assert len(attempts) == 2 and attempts[0] == attempts[1], "Retry key mismatch"
            assert timelines[0] is not None and timelines[0] == timelines[1], "Timeline changed on retry"
            print("Live sandbox passed: hook start, confirmation, lost response, same-key retry, unchanged timeline.")
    finally:
        engine.dispose()
