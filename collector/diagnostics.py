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
        race = state.get("race") or {}
        archive = state.get("archive") or {}
        context = state.get("context") or {}
        drivers = state.get("drivers") or {}
        notice_counts: dict[str, int] = {}
        for driver in drivers.values():
            for notice in (driver.get("notices") or {}).values():
                label = notice.get("label")
                if label:
                    notice_counts[label] = notice_counts.get(label, 0) + 1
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
                "monitoring_paused": (
                    race.get("chequered") is True
                    or str(race.get("phase") or "").lower() == "finished"
                ),
                "monitoring_paused_reason": (
                    "session_complete"
                    if (
                        race.get("chequered") is True
                        or str(race.get("phase") or "").lower() == "finished"
                    )
                    else None
                ),
                "connection_status": connection.get("status"),
                "last_update": connection.get("last_update"),
                "message_count": connection.get("message_count", 0),
                "stale_for_seconds": stale_for_seconds,
                "last_error": connection.get("last_error"),
                "source_thread_alive": connection.get("source_thread_alive"),
                "recorder_active": recorder.get("active", False),
                "recorder_file": recorder.get("file"),
            },
            "session": {
                "meeting": session.get("meeting"),
                "name": session.get("name"),
                "location": session.get("location"),
                "country": session.get("country"),
                "circuit_key": session.get("circuit_key"),
                "circuit_name": session.get("circuit_name"),
                "year": session.get("year"),
                "type": session.get("type"),
                "status": session.get("status"),
                "is_race": session.get("is_race"),
                "lap": session.get("lap"),
                "total_laps": session.get("total_laps"),
                "track_status": session.get("track_status"),
                "track_status_code": session.get("track_status_code"),
            },
            "race": {
                "phase": race.get("phase"),
                "label": race.get("label"),
                "tone": race.get("tone"),
                "drs": race.get("drs"),
                "pit_lane": race.get("pit_lane"),
                "yellow_sectors": race.get("yellow_sectors") or [],
                "chequered": race.get("chequered", False),
                "display_policy": (
                    "LAST_COMPLETED_RACE"
                    if archive.get("status") == "last_completed_race"
                    else (
                        "RACE_ENABLED"
                        if session.get("is_race") is True
                        else "LOCKED_UNTIL_RACE"
                    )
                ),
            },
            "data": {
                "archive_status": archive.get("status"),
                "archive_saved_at": archive.get("saved_at"),
                "driver_count": len(drivers),
                "topics": state.get("topics") or {},
                "race_control_messages": len(state.get("race_control") or []),
                "team_radio_captures": len(state.get("team_radio") or []),
                "circuit_context_status": context.get("status"),
                "circuit_history_status": (
                    context.get("history") or {}
                ).get("status"),
                "championship_status": (
                    context.get("championship") or {}
                ).get("status"),
                "active_driver_notices": notice_counts,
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
