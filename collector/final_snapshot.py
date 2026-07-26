import json
import re
from copy import deepcopy
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from typing import Any


SNAPSHOT_SCHEMA_VERSION = 1


def meeting_identity(session: dict[str, Any]) -> str | None:
    """Return a stable race-weekend identity without depending on display copy."""
    year = session.get("year")
    circuit_key = session.get("circuit_key")
    if year and circuit_key is not None:
        return f"{year}:circuit:{circuit_key}"

    meeting = str(session.get("meeting") or "").strip().lower()
    if not meeting:
        return None
    normalized = re.sub(r"[^a-z0-9]+", "-", meeting).strip("-")
    return f"{year or 'unknown'}:meeting:{normalized}" if normalized else None


def is_complete_race_state(state: dict[str, Any]) -> bool:
    session = state.get("session") or {}
    race = state.get("race") or {}
    status = str(session.get("status") or "").strip().lower()
    complete = (
        race.get("chequered") is True
        or str(race.get("phase") or "").strip().lower() == "finished"
        or status in {"complete", "completed", "ends", "finalised", "finished"}
    )
    return (
        session.get("is_race") is True
        and complete
        and int(session.get("total_laps") or 0) > 0
        and len(state.get("drivers") or {}) >= 2
        and meeting_identity(session) is not None
    )


def snapshot_signature(state: dict[str, Any]) -> str:
    """Hash meaningful final content while ignoring runtime-only heartbeats."""
    canonical = deepcopy(state)
    canonical.pop("archive", None)
    canonical.pop("connection", None)
    canonical.pop("diagnostics", None)
    canonical.pop("playback", None)
    canonical.pop("recorder", None)
    canonical.pop("topics", None)
    if isinstance(canonical.get("race"), dict):
        canonical["race"].pop("current_utc", None)
    encoded = json.dumps(
        canonical,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    ).encode("utf-8")
    return sha256(encoded).hexdigest()


class FinalSnapshotStore:
    """Atomic local cache for the latest complete Grand Prix state."""

    def __init__(self, path: Path):
        self.path = path

    def load(self) -> dict[str, Any] | None:
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError, OSError):
            return None
        if (
            payload.get("schema_version") != SNAPSHOT_SCHEMA_VERSION
            or not isinstance(payload.get("state"), dict)
            or not is_complete_race_state(payload["state"])
        ):
            return None
        return payload

    def save(
        self,
        state: dict[str, Any],
        saved_at: datetime | None = None,
    ) -> dict[str, Any]:
        if not is_complete_race_state(state):
            raise ValueError("Only a complete Grand Prix state can be persisted")

        snapshot = deepcopy(state)
        snapshot.pop("archive", None)
        snapshot.pop("diagnostics", None)
        snapshot.pop("playback", None)
        snapshot["recorder"] = {"active": False, "file": None}
        snapshot["connection"].pop("source_thread_alive", None)
        snapshot["connection"].pop("last_error", None)

        payload = {
            "schema_version": SNAPSHOT_SCHEMA_VERSION,
            "saved_at": (saved_at or datetime.now(timezone.utc)).isoformat(),
            "meeting_identity": meeting_identity(snapshot["session"]),
            "state": snapshot,
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(f"{self.path.suffix}.tmp")
        temporary.write_text(
            json.dumps(payload, indent=2, default=str) + "\n",
            encoding="utf-8",
        )
        temporary.replace(self.path)
        return payload

    def clear(self) -> None:
        self.path.unlink(missing_ok=True)
