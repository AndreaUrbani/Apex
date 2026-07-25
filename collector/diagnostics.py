import json
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


class DiagnosticsLog:
    """Persistent race-day event log and shareable state report."""

    def __init__(self, directory: Path, event_limit: int = 200):
        self.directory = directory
        self.event_limit = max(20, event_limit)
        self.events: deque[dict[str, Any]] = deque(maxlen=self.event_limit)
        self.path: Path | None = None
        self.report_path = self.directory / "latest-report.json"
        self.started_at: str | None = None
        self.sequence = 0
        self._file = None

    def start(self, mode: str) -> Path:
        if self._file:
            return self.path  # type: ignore[return-value]
        self.directory.mkdir(parents=True, exist_ok=True)
        now = datetime.now(timezone.utc)
        self.started_at = now.isoformat()
        stamp = now.strftime("%Y%m%dT%H%M%SZ")
        self.path = self.directory / f"race-day-{stamp}.ndjson"
        self._file = self.path.open("a", encoding="utf-8")
        self.record(
            "info",
            "SYSTEM_STARTED",
            f"Apex Live started in {mode} mode",
            {"mode": mode},
        )
        return self.path

    def record(
        self,
        level: str,
        code: str,
        message: str,
        details: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if not self._file:
            self.start("unknown")
        self.sequence += 1
        event = {
            "sequence": self.sequence,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": level,
            "code": code,
            "message": message,
            "details": details or {},
        }
        self.events.append(event)
        self._file.write(json.dumps(event, separators=(",", ":"), default=str) + "\n")
        self._file.flush()
        return event

    def build_report(
        self,
        state: dict[str, Any],
        *,
        mode: str,
        feed_health: str,
        stale_for_seconds: float | None,
    ) -> dict[str, Any]:
        connection = state.get("connection") or {}
        recorder = state.get("recorder") or {}
        session = state.get("session") or {}
        drivers = state.get("drivers") or {}
        map_state = state.get("map") or {}
        return {
            "schema_version": 1,
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "runtime": {
                "mode": mode,
                "started_at": self.started_at,
                "event_log": str(self.path.resolve()) if self.path else None,
                "report_file": str(self.report_path.resolve()),
            },
            "health": {
                "feed": feed_health,
                "connection_status": connection.get("status"),
                "last_update": connection.get("last_update"),
                "message_count": connection.get("message_count", 0),
                "stale_for_seconds": stale_for_seconds,
                "last_error": connection.get("last_error"),
                "source_thread_alive": connection.get("source_thread_alive"),
                "recorder_active": recorder.get("active", False),
                "recorder_file": recorder.get("file"),
                "map_status": map_state.get("status"),
                "map_reason": map_state.get("reason"),
                "map_sample_rate_hz": map_state.get("sample_rate_hz"),
                "map_last_update": map_state.get("last_transport_update"),
            },
            "session": {
                "meeting": session.get("meeting"),
                "name": session.get("name"),
                "location": session.get("location"),
                "lap": session.get("lap"),
                "total_laps": session.get("total_laps"),
                "track_status": session.get("track_status"),
            },
            "data": {
                "driver_count": len(drivers),
                "topics": state.get("topics") or {},
                "race_control_messages": len(state.get("race_control") or []),
                "map_position_count": len(map_state.get("positions") or {}),
            },
            "recent_events": list(self.events),
        }

    def write_report(self, report: dict[str, Any]) -> Path:
        self.directory.mkdir(parents=True, exist_ok=True)
        temporary = self.report_path.with_suffix(".json.tmp")
        temporary.write_text(
            json.dumps(report, indent=2, default=str) + "\n",
            encoding="utf-8",
        )
        temporary.replace(self.report_path)
        return self.report_path

    def close(self) -> None:
        if self._file:
            self._file.close()
            self._file = None
