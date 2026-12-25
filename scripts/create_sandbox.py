"""Create a Dellivery sandbox tenant and keep its key in the local backend .env."""
from pathlib import Path
import httpx
from dotenv import dotenv_values, set_key

env = Path(__file__).resolve().parents[1] / "backend/.env"
if env.exists() and dotenv_values(env).get("TMS_API_KEY"):
    print("A local TMS key already exists. No tenant created.")
else:
    response = httpx.post("https://d2fx6o52qv8n2b.cloudfront.net/v1/sandbox/tenants",
                          json={"name": "Dellivery NDR Rescue AI"}, timeout=30)
    response.raise_for_status()
    data = response.json()
    key = data.get("api_key") or data.get("key") or data.get("token")
    if not key and isinstance(data.get("tenant"), dict):
        key = data["tenant"].get("api_key") or data["tenant"].get("key")
    if not key:
        raise RuntimeError("Unexpected tenant response fields: " + ", ".join(data.keys()))
    env.touch(exist_ok=True)
    set_key(str(env), "TMS_API_KEY", key)
    print("Sandbox tenant created. Key saved locally in backend/.env.")
