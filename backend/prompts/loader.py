import json
from pathlib import Path

_BASE = Path(__file__).parent


def load(path: str) -> str:
    return (_BASE / path).read_text(encoding="utf-8")


def load_json(path: str) -> dict:
    return json.loads((_BASE / path).read_text(encoding="utf-8"))
