"""Prompt locally for a Gemini API key without echoing it."""
from getpass import getpass
from pathlib import Path
from dotenv import set_key

env = Path(__file__).resolve().parents[1] / "backend/.env"
key = getpass("Gemini API key: ").strip()
if not key:
    raise SystemExit("No key entered.")
env.touch(exist_ok=True)
set_key(str(env), "GEMINI_API_KEY", key)
print("Gemini key saved locally. Run scripts/verify_gemini.py next.")
