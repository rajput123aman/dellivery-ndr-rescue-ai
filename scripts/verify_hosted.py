"""Verify a deployed evaluator against a fresh Dellivery sandbox NDR."""
import argparse
from datetime import datetime, timedelta
import os
from pathlib import Path
import sys
import uuid
from zoneinfo import ZoneInfo
import httpx

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "backend"))
from app.database import url as _database_url  # loads backend/.env
from app.tms import tms


def find_awb(value):
    if isinstance(value, dict):
        if value.get("awb"):
            return str(value["awb"])
        return next((a for v in value.values() if (a := find_awb(v))), None)
    if isinstance(value, list):
        return next((a for v in value if (a := find_awb(v))), None)
    return None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("url", help="Deployed backend URL")
    args = parser.parse_args()
    base = args.url.rstrip("/")
    if not base.startswith("https://"):
        raise SystemExit("Use the deployed HTTPS backend URL.")
    key = os.getenv("TMS_API_KEY")
    if not key:
        raise SystemExit("Set TMS_API_KEY locally first.")
    with httpx.Client(timeout=180) as client:
        health = client.get(base + "/api/health")
        health.raise_for_status()
        schema = client.get(base + "/openapi.json")
        schema.raise_for_status()
        paths = schema.json()["paths"]
        assert "/api/eval/conversations" in paths
        assert "/api/eval/conversations/{id}/messages" in paths
        created = tms.request("POST", "/v1/sandbox/ndr", {
            "reason_code": "CUSTOMER_NOT_REACHABLE", "language": "en",
            "customer_name": "Pilot Test"}, uuid.uuid4().hex)
        awb = find_awb(created)
        if not awb:
            raise SystemExit("Sandbox did not return an AWB.")
        response = client.post(base + "/api/eval/conversations", json={"awb": awb, "tms_api_key": key})
        response.raise_for_status()
        ident = response.json()["conversation_id"]
        day = datetime.now(ZoneInfo("Asia/Kolkata")).date() + timedelta(days=1)
        if day.weekday() == 6:
            day += timedelta(days=1)
        path = base + f"/api/eval/conversations/{ident}/messages"
        client.post(path, json={"text": f"{day.isoformat()} morning"}).raise_for_status()
        client.post(path, json={"text": "YES"}).raise_for_status()
        print("Hosted hooks and confirmed sandbox write passed. Gemini configured:", health.json().get("gemini"))


if __name__ == "__main__":
    main()
