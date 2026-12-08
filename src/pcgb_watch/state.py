"""Load and save the JSON state file."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

State = dict[str, Any]


def empty_state() -> State:
    return {
        "events": {},
        "http": {"etag": None, "last_modified": None},
        "health": {"failing_since": None, "last_alert": None},
        "last_checked": None,
    }


def load_state(path: Path) -> State | None:
    """Return the stored state, or None if the file does not exist yet."""
    if not path.exists():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    state = empty_state()
    state["events"] = data.get("events") or {}
    state["http"].update(data.get("http") or {})
    state["health"].update(data.get("health") or {})
    state["last_checked"] = data.get("last_checked")
    return state


def dump_state(state: State) -> str:
    """Serialise with sorted keys and fixed indentation so diffs stay readable."""
    return json.dumps(state, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def save_state(path: Path, state: State) -> bool:
    """Write the state file. Returns False if the content did not change."""
    text = dump_state(state)
    if path.exists() and path.read_text(encoding="utf-8") == text:
        return False
    path.write_text(text, encoding="utf-8")
    return True


def to_iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def from_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
