"""
Structured audit logging for Provenance Guard.

Stores entries as a JSON list on disk. Simple by design for Milestone 3 —
every submission and (later) every appeal writes one entry here.
"""

import json
import os
from datetime import datetime, timezone

LOG_PATH = os.path.join(os.path.dirname(__file__), "audit_log.json")


def _read_log():
    if not os.path.exists(LOG_PATH):
        return []
    with open(LOG_PATH, "r") as f:
        try:
            return json.load(f)
        except json.JSONDecodeError:
            return []


def _write_log(entries):
    with open(LOG_PATH, "w") as f:
        json.dump(entries, f, indent=2)


def log_entry(entry: dict):
    """Append a structured entry to the audit log. Adds a timestamp automatically."""
    entries = _read_log()
    entry = {"timestamp": datetime.now(timezone.utc).isoformat(), **entry}
    entries.append(entry)
    _write_log(entries)
    return entry


def get_log(limit: int = 50):
    """Return the most recent `limit` log entries, newest first."""
    entries = _read_log()
    return list(reversed(entries))[:limit]


def find_entries_by_content_id(content_id: str):
    """Return all log entries associated with a given content_id (original + appeals)."""
    entries = _read_log()
    return [e for e in entries if e.get("content_id") == content_id]