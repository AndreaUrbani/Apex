import asyncio
from copy import deepcopy
from datetime import datetime, timezone
from typing import Any

from .buffer import DelayBuffer
from .config import Settings
from .normalizer import StateNormalizer
from .recorder import RawRecorder
from .replay import ReplaySource
from .source import LiveTimingSource


class TimingService:
    def __init__(self, config: Settings):
        self.config = config
        self.normalizer = StateNormalizer()
        self.recorder = RawRecorder(config.recording_dir)
        self.buffer = DelayBuffer(config.buffer_seconds)
        self.clients: set[asyncio.Queue] = set()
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
        path = self.recorder.start()
        self.normalizer.state["recorder"].update(active=True, file=str(path))
        self.buffer.append(self.normalizer.snapshot())
        if self.config.enable_live_source:
            self.source.start(asyncio.get_running_loop())

    async def stop(self) -> None:
        self.source.stop()
        self.recorder.close()

    async def ingest(self, batch: dict[str, Any]) -> None:
        now = datetime.now(timezone.utc)
        self.recorder.write(batch, now)
        state = self.normalizer.apply(batch)
        if isinstance(self.source, ReplaySource):
            self.normalizer.state["connection"]["status"] = "replay"
            state["connection"]["status"] = "replay"
        state["recorder"].update(active=self.recorder.active, file=str(self.recorder.path or ""))
        self.buffer.append(state, now)
        await self.broadcast(state)

    async def set_connection_status(self, status: str, error: str | None = None) -> None:
        self.normalizer.state["connection"]["status"] = status
        if error is not None or status == "connected":
            self.normalizer.state["connection"]["last_error"] = error
        await self.broadcast(self.normalizer.snapshot())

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
        return state
