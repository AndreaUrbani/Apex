import asyncio
from copy import deepcopy
from datetime import datetime, timezone
from typing import Any

from .buffer import DelayBuffer
from .config import Settings
from .context import RaceContextLoader
from .diagnostics import DiagnosticsLog
from .final_snapshot import (
    FinalSnapshotStore,
    is_complete_race_state,
    meeting_identity,
    snapshot_signature,
)
from .normalizer import StateNormalizer, iter_messages
from .recorder import RawRecorder
from .replay import ReplaySource
from .source import LiveTimingSource


class TimingService:
    def __init__(self, config: Settings):
        self.config = config
        self.normalizer = StateNormalizer()
        self.recorder = RawRecorder(config.recording_dir)
        self.diagnostics = DiagnosticsLog(
            config.diagnostics_dir,
            config.diagnostics_event_limit,
        )
        self.buffer = DelayBuffer(config.buffer_seconds)
        self.context_loader = RaceContextLoader(
            config.circuit_catalog_path,
            config.context_cache_dir,
            config.context_history_sample_size,
        )
        self.final_snapshot_store = FinalSnapshotStore(config.final_snapshot_path)
        self._final_snapshot: dict[str, Any] | None = (
            self.final_snapshot_store.load()
            if not config.demo_mode and config.replay_file is None
            else None
        )
        self._final_snapshot_signature: str | None = (
            snapshot_signature(self._final_snapshot["state"])
            if self._final_snapshot
            else None
        )
        self.clients: set[asyncio.Queue] = set()
        self._monitor_task: asyncio.Task | None = None
        self._context_task: asyncio.Task | None = None
        self._context_signature: str | None = None
        self._last_ingest_at: datetime | None = None
        self._source_connected_at: datetime | None = None
        self._last_report_at: datetime | None = None
        self._feed_health = "starting"
        self._last_status_signature: tuple[str, str | None] | None = None
        self._last_race_mode: bool | None = None
        if config.replay_file:
            self.source = ReplaySource(
                config.replay_file,
                self.ingest,
                self.set_connection_status,
                config.replay_speed,
                config.replay_loop,
                "demo" if config.demo_mode else "replay",
            )
        else:
            self.source = LiveTimingSource(
                self.ingest,
                self.set_connection_status,
                config.reconnect_min_seconds,
                config.reconnect_max_seconds,
            )

    async def start(self) -> None:
        mode = self.mode
        diagnostic_path = self.diagnostics.start(mode)
        path = self.recorder.start()
        self.normalizer.state["recorder"].update(active=True, file=str(path))
        self.diagnostics.record(
            "info",
            "RECORDER_STARTED",
            "Raw timing recorder is active",
            {"file": str(path.resolve()), "diagnostics": str(diagnostic_path.resolve())},
        )
        if self._final_snapshot:
            archived_session = self._final_snapshot["state"]["session"]
            self.diagnostics.record(
                "info",
                "FINAL_SNAPSHOT_RESTORED",
                "Restored the latest completed Grand Prix",
                {
                    "meeting": archived_session.get("meeting"),
                    "saved_at": self._final_snapshot.get("saved_at"),
                },
            )
        self.buffer.append(self._display_state(self.normalizer.snapshot()))
        self.write_diagnostic_report()
        if self.config.enable_live_source:
            self.source.start(asyncio.get_running_loop())
            if not self.config.demo_mode:
                self._monitor_task = asyncio.create_task(
                    self._watchdog_loop(),
                    name="race-day-watchdog",
                )

    async def stop(self) -> None:
        if self._context_task:
            self._context_task.cancel()
            await asyncio.gather(self._context_task, return_exceptions=True)
            self._context_task = None
        if self._monitor_task:
            self._monitor_task.cancel()
            await asyncio.gather(self._monitor_task, return_exceptions=True)
            self._monitor_task = None
        self.source.stop()
        self.recorder.close()
        self.normalizer.state["recorder"]["active"] = False
        self.diagnostics.record(
            "info",
            "SYSTEM_STOPPED",
            "Apex Live stopped cleanly",
        )
        self.write_diagnostic_report()
        self.diagnostics.close()

    async def ingest(self, batch: dict[str, Any]) -> None:
        now = datetime.now(timezone.utc)
        previous_health = self._feed_health
        stale_for = self.stale_for_seconds(now)
        self._last_ingest_at = now
        self._feed_health = "healthy"
        if previous_health in {"warning", "critical"}:
            self.diagnostics.record(
                "info",
                "FEED_RECOVERED",
                "Timing feed resumed",
                {
                    "previous_health": previous_health,
                    "stale_for_seconds": stale_for,
                },
            )
        self.recorder.write(batch, now)
        state = self.normalizer.apply(batch)
        if self.mode == "live":
            self._update_final_snapshot(state, batch, now)
        self._refresh_context(state)
        race_mode = state.get("session", {}).get("is_race")
        if isinstance(race_mode, bool) and race_mode != self._last_race_mode:
            self.diagnostics.record(
                "info" if race_mode else "warning",
                "RACE_MODE_ENABLED" if race_mode else "RACE_MODE_LOCKED",
                (
                    "Race session detected; timing wall enabled"
                    if race_mode
                    else "Non-race session detected; timing wall locked"
                ),
                {
                    "session_type": state.get("session", {}).get("type"),
                    "session_name": state.get("session", {}).get("name"),
                    "display_policy": (
                        "RACE_ENABLED" if race_mode else "LOCKED_UNTIL_RACE"
                    ),
                },
            )
            self._last_race_mode = race_mode
        self.normalizer.state["connection"].pop("stale_for_seconds", None)
        state["connection"].pop("stale_for_seconds", None)
        if isinstance(self.source, ReplaySource):
            self.normalizer.state["connection"]["status"] = self.mode
            state["connection"]["status"] = self.mode
        state["recorder"].update(active=self.recorder.active, file=str(self.recorder.path or ""))
        display_state = self._display_state(state)
        self.buffer.append(display_state, now)
        if (
            self._last_report_at is None
            or (now - self._last_report_at).total_seconds() >= 5
        ):
            self.write_diagnostic_report(display_state)
        await self.broadcast(display_state)

    def _update_final_snapshot(
        self,
        state: dict[str, Any],
        batch: dict[str, Any],
        now: datetime,
    ) -> None:
        if self._next_weekend_has_started(state, batch):
            archived_session = (self._final_snapshot or {}).get("state", {}).get(
                "session",
                {},
            )
            self.final_snapshot_store.clear()
            self._final_snapshot = None
            self._final_snapshot_signature = None
            self.diagnostics.record(
                "info",
                "FINAL_SNAPSHOT_RELEASED",
                "The next Grand Prix weekend has started",
                {
                    "previous_meeting": archived_session.get("meeting"),
                    "current_meeting": state.get("session", {}).get("meeting"),
                    "current_session": state.get("session", {}).get("name"),
                },
            )

        if is_complete_race_state(state):
            signature = snapshot_signature(state)
            if signature == self._final_snapshot_signature:
                return
            previous_saved_at = (
                self._final_snapshot.get("saved_at")
                if self._final_snapshot
                else None
            )
            self._final_snapshot = self.final_snapshot_store.save(state, now)
            self._final_snapshot_signature = signature
            if previous_saved_at is None:
                self.diagnostics.record(
                    "info",
                    "FINAL_SNAPSHOT_SAVED",
                    "Completed Grand Prix state will remain available locally",
                    {
                        "meeting": state.get("session", {}).get("meeting"),
                        "path": str(self.final_snapshot_store.path.resolve()),
                    },
                )

    def _next_weekend_has_started(
        self,
        state: dict[str, Any],
        batch: dict[str, Any],
    ) -> bool:
        if not self._final_snapshot:
            return False
        current_session = state.get("session") or {}
        archived_session = self._final_snapshot["state"].get("session") or {}
        current_identity = meeting_identity(current_session)
        archived_identity = (
            self._final_snapshot.get("meeting_identity")
            or meeting_identity(archived_session)
        )
        if (
            current_identity is None
            or archived_identity is None
            or current_identity == archived_identity
        ):
            return False

        session_name = str(current_session.get("name") or "").strip().lower()
        session_type = str(current_session.get("type") or "").strip().lower()
        first_practice = (
            session_type == "practice"
            and session_name
            in {"practice", "practice 1", "free practice 1", "fp1"}
        )
        if not first_practice:
            return True

        for topic, payload, _ in iter_messages(batch):
            if topic != "SessionStatus" or not isinstance(payload, dict):
                continue
            status = str(
                payload.get("Status")
                or payload.get("Started")
                or ""
            ).strip().lower()
            if status in {
                "started",
                "finished",
                "finalised",
                "ends",
                "complete",
                "completed",
            }:
                return True
        return False

    def _display_state(self, current: dict[str, Any]) -> dict[str, Any]:
        if not self._final_snapshot:
            return deepcopy(current)

        current_is_complete = is_complete_race_state(current)
        if current.get("session", {}).get("is_race") is True and not current_is_complete:
            return deepcopy(current)

        archived = deepcopy(
            current if current_is_complete else self._final_snapshot["state"]
        )
        archived["archive"] = {
            "status": "last_completed_race",
            "saved_at": self._final_snapshot.get("saved_at"),
            "meeting_identity": self._final_snapshot.get("meeting_identity"),
            "reason": "Held until the next Grand Prix weekend starts",
        }
        archived["connection"]["status"] = "archived_final"
        archived["recorder"] = deepcopy(current.get("recorder") or {})
        return archived

    def _refresh_context(self, state: dict[str, Any]) -> None:
        session = state.get("session") or {}
        signature = self.context_loader.signature(session)
        if signature is None:
            state["context"] = deepcopy(self.normalizer.state["context"])
            return
        if signature == self._context_signature:
            state["context"] = deepcopy(self.normalizer.state["context"])
            return

        if self._context_task:
            self._context_task.cancel()
        self._context_signature = signature
        context = self.context_loader.base_context(session)
        self.normalizer.state["context"] = deepcopy(context)
        state["context"] = deepcopy(context)
        circuit = context.get("circuit") or {}
        self.diagnostics.record(
            "info" if context.get("status") == "ready" else "warning",
            (
                "CIRCUIT_CONTEXT_RESOLVED"
                if context.get("status") == "ready"
                else "CIRCUIT_CONTEXT_UNAVAILABLE"
            ),
            (
                f"Circuit context selected for {circuit.get('name')}"
                if context.get("status") == "ready"
                else str(context.get("reason") or "Circuit context unavailable")
            ),
            {
                "circuit_key": session.get("circuit_key"),
                "circuit_name": circuit.get("name"),
                "location": circuit.get("location"),
            },
        )
        if self.config.enable_context_history and circuit.get("name"):
            self._context_task = asyncio.create_task(
                self._load_context_history(
                    signature,
                    deepcopy(session),
                    deepcopy(circuit),
                ),
                name="race-context-history",
            )

    async def _load_context_history(
        self,
        signature: str,
        session: dict[str, Any],
        circuit: dict[str, Any],
    ) -> None:
        try:
            history_result, championship_result = await asyncio.gather(
                asyncio.to_thread(
                    self.context_loader.load_history,
                    session,
                    circuit,
                ),
                asyncio.to_thread(
                    self.context_loader.load_championship,
                    session,
                    circuit,
                ),
                return_exceptions=True,
            )
        except asyncio.CancelledError:
            raise
        history = (
            {
                "status": "unavailable",
                "reason": (
                    f"{type(history_result).__name__}: {history_result}"
                ),
            }
            if isinstance(history_result, Exception)
            else history_result
        )
        championship = (
            {
                "status": "unavailable",
                "reason": (
                    f"{type(championship_result).__name__}: "
                    f"{championship_result}"
                ),
            }
            if isinstance(championship_result, Exception)
            else championship_result
        )
        if not isinstance(history, dict):
            history = {
                "status": "unavailable",
                "reason": "Historical API returned an invalid payload",
            }
        if not isinstance(championship, dict):
            championship = {
                "status": "unavailable",
                "reason": "Standings API returned an invalid payload",
            }
        if signature != self._context_signature:
            return
        self.normalizer.state["context"]["history"] = history
        self.normalizer.state["context"]["championship"] = championship
        state = self.normalizer.snapshot()
        now = datetime.now(timezone.utc)
        if self.mode == "live" and is_complete_race_state(state):
            final_signature = snapshot_signature(state)
            if final_signature != self._final_snapshot_signature:
                self._final_snapshot = self.final_snapshot_store.save(state, now)
                self._final_snapshot_signature = final_signature
        display_state = self._display_state(state)
        self.buffer.append(display_state, now)
        ready = history.get("status") == "ready"
        self.diagnostics.record(
            "info" if ready else "warning",
            "CIRCUIT_HISTORY_READY" if ready else "CIRCUIT_HISTORY_UNAVAILABLE",
            (
                f"Historical context ready for {circuit.get('name')}"
                if ready
                else str(history.get("reason") or "Historical context unavailable")
            ),
            {
                "circuit_name": circuit.get("name"),
                "sample": (history.get("period") or {}).get("races"),
                "suspected_origin": (
                    None
                    if ready
                    else "jolpica_api_or_network"
                ),
            },
        )
        championship_ready = championship.get("status") == "ready"
        self.diagnostics.record(
            "info" if championship_ready else "warning",
            (
                "CHAMPIONSHIP_BASELINE_READY"
                if championship_ready
                else "CHAMPIONSHIP_BASELINE_UNAVAILABLE"
            ),
            (
                f"Championship baseline ready before round {championship.get('round')}"
                if championship_ready
                else str(
                    championship.get("reason")
                    or "Championship baseline unavailable"
                )
            ),
            {
                "season": championship.get("season"),
                "round": championship.get("round"),
                "baseline_round": championship.get("baseline_round"),
                "suspected_origin": (
                    None
                    if championship_ready
                    else "jolpica_api_or_network"
                ),
            },
        )
        self.write_diagnostic_report(display_state)
        await self.broadcast(display_state)

    async def set_connection_status(self, status: str, error: str | None = None) -> None:
        now = datetime.now(timezone.utc)
        self.normalizer.state["connection"]["status"] = status
        if error is not None or status == "connected":
            self.normalizer.state["connection"]["last_error"] = error
        if status in {"connected", "replay", "demo"}:
            self._source_connected_at = now
            if self._last_ingest_at is None:
                self._feed_health = "waiting"
        signature = (status, error)
        if signature != self._last_status_signature:
            level = (
                "error"
                if status == "source_unavailable"
                else (
                    "info"
                    if self._session_is_complete()
                    else "warning"
                )
                if status in {"reconnecting", "offline"}
                else "info"
            )
            details = {"error": error} if error else {}
            if status in {"reconnecting", "offline", "source_unavailable"}:
                details["suspected_origin"] = (
                    "upstream_auth_or_endpoint"
                    if status == "source_unavailable"
                    else "upstream_transport_or_network"
                )
            self.diagnostics.record(
                level,
                f"SOURCE_{status.upper()}",
                f"Timing source status changed to {status}",
                details,
            )
            self._last_status_signature = signature
        display_state = self._display_state(self.normalizer.snapshot())
        self.write_diagnostic_report(display_state)
        await self.broadcast(display_state)

    async def _watchdog_loop(self) -> None:
        while True:
            await asyncio.sleep(1)
            await self.evaluate_feed_health()

    async def evaluate_feed_health(self, now: datetime | None = None) -> None:
        if self._session_is_complete():
            if self._feed_health in {"warning", "critical"}:
                previous_health = self._feed_health
                self._feed_health = "healthy"
                self.normalizer.state["connection"].pop(
                    "stale_for_seconds",
                    None,
                )
                if self.normalizer.state["connection"].get("status") == "stale":
                    self.normalizer.state["connection"]["status"] = "live"
                self.diagnostics.record(
                    "info",
                    "FEED_MONITOR_PAUSED",
                    "Live-data silence is expected after the race has finished",
                    {
                        "previous_health": previous_health,
                        "reason": "session_complete",
                    },
                )
                self.write_diagnostic_report()
                await self.broadcast(self.normalizer.snapshot())
            return

        current_time = now or datetime.now(timezone.utc)
        stale_for = self.stale_for_seconds(current_time)
        if stale_for is None:
            return
        target: str | None = None
        if stale_for >= self.config.stale_critical_seconds:
            target = "critical"
        elif stale_for >= self.config.stale_warning_seconds:
            target = "warning"
        if target is None or target == self._feed_health:
            return
        if self._feed_health == "critical" and target == "warning":
            return

        self._feed_health = target
        self.normalizer.state["connection"]["status"] = "stale"
        self.normalizer.state["connection"]["stale_for_seconds"] = round(stale_for, 1)
        code = "FEED_STALE_CRITICAL" if target == "critical" else "FEED_STALE_WARNING"
        reconnect_requested = (
            target == "critical"
            and isinstance(self.source, LiveTimingSource)
            and self.source.request_reconnect()
        )
        self.diagnostics.record(
            "error" if target == "critical" else "warning",
            code,
            f"No timing update received for {stale_for:.1f} seconds",
            {
                "stale_for_seconds": round(stale_for, 1),
                "warning_threshold": self.config.stale_warning_seconds,
                "critical_threshold": self.config.stale_critical_seconds,
                "suspected_origin": "upstream_feed_or_network",
                "reconnect_requested": reconnect_requested,
            },
        )
        if reconnect_requested:
            self.diagnostics.record(
                "warning",
                "SOURCE_RECONNECT_REQUESTED",
                "Replacing a silent live connection",
                {
                    "trigger": code,
                    "stale_for_seconds": round(stale_for, 1),
                    "origin": "local_watchdog_action",
                },
            )
        self.write_diagnostic_report()
        await self.broadcast(self.normalizer.snapshot())

    def stale_for_seconds(self, now: datetime | None = None) -> float | None:
        if self._session_is_complete():
            return None
        reference = self._last_ingest_at or self._source_connected_at
        if reference is None:
            return None
        return max(0.0, ((now or datetime.now(timezone.utc)) - reference).total_seconds())

    def _session_is_complete(self) -> bool:
        if (
            self._final_snapshot
            and self.normalizer.state.get("session", {}).get("is_race") is not True
        ):
            return True
        race = self.normalizer.state.get("race") or {}
        session = self.normalizer.state.get("session") or {}
        status = str(session.get("status") or "").strip().lower()
        return (
            race.get("chequered") is True
            or str(race.get("phase") or "").strip().lower() == "finished"
            or status in {"complete", "completed", "ends", "finalised", "finished"}
        )

    @property
    def mode(self) -> str:
        if self.config.demo_mode:
            return "demo"
        return "replay" if isinstance(self.source, ReplaySource) else "live"

    def diagnostics_summary(self) -> dict[str, Any]:
        return {
            "health": self._feed_health,
            "stale_for_seconds": (
                round(value, 1)
                if (value := self.stale_for_seconds()) is not None
                else None
            ),
            "event_count": self.diagnostics.sequence,
            "event_log": (
                str(self.diagnostics.path.resolve())
                if self.diagnostics.path
                else None
            ),
            "report_file": str(self.diagnostics.report_path.resolve()),
            "recent_events": list(self.diagnostics.events)[-12:],
        }

    def write_diagnostic_report(
        self,
        state: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        current = deepcopy(
            state or self._display_state(self.normalizer.snapshot())
        )
        current["connection"]["source_thread_alive"] = bool(
            self.source._thread and self.source._thread.is_alive()
        )
        if self.source.last_error:
            current["connection"]["last_error"] = self.source.last_error
        report = self.diagnostics.build_report(
            current,
            mode=self.mode,
            feed_health=self._feed_health,
            stale_for_seconds=self.stale_for_seconds(),
        )
        self.diagnostics.write_report(report)
        self._last_report_at = datetime.now(timezone.utc)
        return report

    async def broadcast(self, state: dict[str, Any]) -> None:
        stale: list[asyncio.Queue] = []
        for queue in self.clients:
            if queue.full():
                try:
                    queue.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            try:
                queue.put_nowait(deepcopy(state))
            except asyncio.QueueFull:
                stale.append(queue)
        for queue in stale:
            self.clients.discard(queue)

    def subscribe(self) -> asyncio.Queue:
        queue: asyncio.Queue = asyncio.Queue(maxsize=2)
        self.clients.add(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue) -> None:
        self.clients.discard(queue)

    def state(self, delay_seconds: float = 0) -> dict[str, Any]:
        current_snapshot = self.normalizer.snapshot()
        archive_active = (
            self._final_snapshot is not None
            and (
                current_snapshot.get("session", {}).get("is_race") is not True
                or is_complete_race_state(current_snapshot)
            )
        )
        delayed = (
            self._display_state(current_snapshot)
            if archive_active
            else self.buffer.at_delay(delay_seconds)
        )
        if delay_seconds > 0 and delayed is None:
            current = current_snapshot
            state = {
                "connection": deepcopy(current["connection"]),
                "recorder": deepcopy(current["recorder"]),
                "session": {
                    "name": "Buffering",
                    "meeting": None,
                    "location": None,
                    "country": None,
                    "circuit_key": None,
                    "circuit_name": None,
                    "year": None,
                    "lap": 0,
                    "total_laps": 0,
                    "track_status": "WAITING",
                    "remaining": None,
                },
                "weather": {},
                "drivers": {},
                "race_control": [],
                "team_radio": [],
                "context": {
                    "status": "waiting",
                    "reason": "Waiting for delayed circuit context",
                    "circuit": {},
                    "history": {"status": "waiting"},
                },
                "topics": {},
            }
        else:
            state = delayed or self.normalizer.snapshot()
        state["playback"] = {
            "delay_seconds": delay_seconds,
            "buffer_available_seconds": round(self.buffer.available_seconds, 1),
            "ready": delayed is not None,
            "static_final": archive_active,
        }
        state["connection"]["source_thread_alive"] = bool(
            self.source._thread and self.source._thread.is_alive()
        )
        if self.source.last_error:
            state["connection"]["last_error"] = self.source.last_error
        state["diagnostics"] = self.diagnostics_summary()
        return state
