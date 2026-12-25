"""Check one Gemini generation using a non-customer test phrase."""
import os
from pathlib import Path
from dotenv import load_dotenv
import httpx

load_dotenv(Path(__file__).resolve().parents[1] / "backend/.env")
key = os.getenv("GEMINI_API_KEY")
if not key:
    raise SystemExit("GEMINI_API_KEY is not configured.")
model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
response = httpx.post(
    f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
    headers={"x-goog-api-key": key},
    json={"contents": [{"parts": [{"text": "Translate 'Please confirm your delivery time' into Hindi."}]}]},
    timeout=30,
)
if response.is_error:
    raise SystemExit(f"Gemini request failed with HTTP {response.status_code}.")
assert response.json()["candidates"][0]["content"]["parts"][0]["text"]
print("Gemini generation passed.")
