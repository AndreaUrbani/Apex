import asyncio
from copy import deepcopy
from datetime import datetime, timezone
from typing import Any

from .buffer import DelayBuffer
from .config import Settings
from .diagnostics import DiagnosticsLog
from .normalizer import StateNormalizer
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
        self.clients: set[asyncio.Queue] = set()
        self._monitor_task: asyncio.Task | None = None
        self._last_ingest_at: datetime | None = None
        self._source_connected_at: datetime | None = None
        self._last_report_at: datetime | None = None
        self._feed_health = "starting"
        self._map_health = "unavailable"
        self._last_status_signature: tuple[str, str | None] | None = None
        if config.replay_file:
            self.source = ReplaySource(
                config.replay_file,
                self.ingest,
                self.set_connection_status,
                config.replay_speed,
                config.replay_loop,
            )
        else:
            self.source = LiveTimingSource(
                self.ingest,
                self.set_connection_status,
                config.reconnect_min_seconds,
                config.reconnect_max_seconds,
            )

    async def start(self) -> None:
        mode = "replay" if isinstance(self.source, ReplaySource) else "live"
        diagnostic_path = self.diagnostics.start(mode)
        path = self.recorder.start()
        self.normalizer.state["recorder"].update(active=True, file=str(path))
        self.diagnostics.record(
            "info",
            "RECORDER_STARTED",
            "Raw timing recorder is active",
            {"file": str(path.resolve()), "diagnostics": str(diagnostic_path.resolve())},
        )
        self.buffer.append(self.normalizer.snapshot())
        self.write_diagnostic_report()
        if self.config.enable_live_source:
            self.source.start(asyncio.get_running_loop())
            self._monitor_task = asyncio.create_task(
                self._watchdog_loop(),
                name="race-day-watchdog",
            )

    async def stop(self) -> None:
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
        map_health = state["map"]["status"]
        if map_health != self._map_health:
            if map_health == "verified":
                self.diagnostics.record(
                    "info",
                    (
                        "MAP_POSITION_RECOVERED"
                        if self._map_health == "stale"
                        else "MAP_POSITION_READY"
                    ),
                    "Verified Position.z coordinates are available",
                    {
                        "sample_rate_hz": state["map"]["sample_rate_hz"],
                        "drivers": len(state["map"]["positions"]),
                    },
                )
            elif map_health == "invalid":
                self.diagnostics.record(
                    "error",
                    "MAP_POSITION_INVALID",
                    state["map"].get("reason") or "Position.z is invalid",
                )
            self._map_health = map_health
        self.normalizer.state["connection"].pop("stale_for_seconds", None)
        state["connection"].pop("stale_for_seconds", None)
        if isinstance(self.source, ReplaySource):
            self.normalizer.state["connection"]["status"] = "replay"
            state["connection"]["status"] = "replay"
        state["recorder"].update(active=self.recorder.active, file=str(self.recorder.path or ""))
        self.buffer.append(state, now)
        if (
            self._last_report_at is None
            or (now - self._last_report_at).total_seconds() >= 5
        ):
            self.write_diagnostic_report(state)
        await self.broadcast(state)

    async def set_connection_status(self, status: str, error: str | None = None) -> None:
        now = datetime.now(timezone.utc)
        self.normalizer.state["connection"]["status"] = status
        if error is not None or status == "connected":
            self.normalizer.state["connection"]["last_error"] = error
        if status in {"connected", "replay"}:
            self._source_connected_at = now
            if self._last_ingest_at is None:
                self._feed_health = "waiting"
        signature = (status, error)
        if signature != self._last_status_signature:
            level = (
                "error"
                if status == "source_unavailable"
                else "warning"
                if status in {"reconnecting", "offline"}
                else "info"
            )
            self.diagnostics.record(
                level,
                f"SOURCE_{status.upper()}",
                f"Timing source status changed to {status}",
                {"error": error} if error else {},
            )
            self._last_status_signature = signature
        self.write_diagnostic_report()
        await self.broadcast(self.normalizer.snapshot())

    async def _watchdog_loop(self) -> None:
        while True:
            await asyncio.sleep(1)
            await self.evaluate_feed_health()
            await self.evaluate_map_health()

    async def evaluate_map_health(self, now: datetime | None = None) -> None:
        map_state = self.normalizer.state["map"]
        last_update = map_state.get("last_transport_update")
        if map_state.get("status") != "verified" or not last_update:
            return
        updated_at = datetime.fromisoformat(last_update)
        stale_for = ((now or datetime.now(timezone.utc)) - updated_at).total_seconds()
        if stale_for < 2.5:
            return
        map_state.update(
            status="stale",
            reason=f"No Position.z update for {stale_for:.1f} seconds",
        )
        if self._map_health != "stale":
            self.diagnostics.record(
                "warning",
                "MAP_POSITION_STALE",
                "Driver dots were hidden because Position.z stopped updating",
                {"stale_for_seconds": round(stale_for, 1)},
            )
        self._map_health = "stale"
        self.write_diagnostic_report()
        await self.broadcast(self.normalizer.snapshot())

    async def evaluate_feed_health(self, now: datetime | None = None) -> None:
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
        self.diagnostics.record(
            "error" if target == "critical" else "warning",
            code,
            f"No timing update received for {stale_for:.1f} seconds",
            {
                "stale_for_seconds": round(stale_for, 1),
                "warning_threshold": self.config.stale_warning_seconds,
                "critical_threshold": self.config.stale_critical_seconds,
            },
        )
        self.write_diagnostic_report()
        await self.broadcast(self.normalizer.snapshot())

    def stale_for_seconds(self, now: datetime | None = None) -> float | None:
        reference = self._last_ingest_at or self._source_connected_at
        if reference is None:
            return None
        return max(0.0, ((now or datetime.now(timezone.utc)) - reference).total_seconds())

    @property
    def mode(self) -> str:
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
        current = deepcopy(state or self.normalizer.snapshot())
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
        delayed = self.buffer.at_delay(delay_seconds)
        if delay_seconds > 0 and delayed is None:
            current = self.normalizer.snapshot()
            state = {
                "connection": deepcopy(current["connection"]),
                "recorder": deepcopy(current["recorder"]),
                "session": {
                    "name": "Buffering",
                    "meeting": None,
                    "location": None,
                    "lap": 0,
                    "total_laps": 0,
                    "track_status": "WAITING",
                    "remaining": None,
                },
                "weather": {},
                "drivers": {},
                "race_control": [],
                "topics": {},
            }
        else:
            state = delayed or self.normalizer.snapshot()
        state["playback"] = {
            "delay_seconds": delay_seconds,
            "buffer_available_seconds": round(self.buffer.available_seconds, 1),
            "ready": delayed is not None,
        }
        state["connection"]["source_thread_alive"] = bool(
            self.source._thread and self.source._thread.is_alive()
        )
        if self.source.last_error:
            state["connection"]["last_error"] = self.source.last_error
        state["diagnostics"] = self.diagnostics_summary()
        return state
