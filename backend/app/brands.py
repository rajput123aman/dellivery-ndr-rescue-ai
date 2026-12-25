"""Local brand policy. Edit backend/brands.json to add brand overrides."""
import json
from pathlib import Path

config = json.loads((Path(__file__).resolve().parents[1] / "brands.json").read_text(encoding="utf-8"))


def policy(brand):
    overrides = {k.casefold(): v for k, v in config.get("brands", {}).items()}
    return {**config["default"], **overrides.get((brand or "").casefold(), {})}
