import asyncio
import gzip
import json
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Awaitable, Callable


class ReplaySource:
    """Replay a raw recording through the same ingestion path as the live feed."""

    def __init__(
        self,
        path: Path,
        handler: Callable[[dict[str, Any]], Awaitable[None]],
        status_handler: Callable[[str, str | None], Awaitable[None]],
        speed: float = 1.0,
        loop: bool = True,
        status: str = "replay",
    ):
        self.path = path
        self.handler = handler
        self.status_handler = status_handler
        self.speed = max(0.1, speed)
        self.loop = loop
        self.status = status
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._main_loop: asyncio.AbstractEventLoop | None = None
        self.last_error: str | None = None

    def start(self, loop: asyncio.AbstractEventLoop) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._main_loop = loop
        self._thread = threading.Thread(
            target=self._run_forever,
            daemon=True,
            name="replay-source",
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _notify(self, coroutine: Awaitable[None]):
        if self._main_loop and not self._main_loop.is_closed():
            return asyncio.run_coroutine_threadsafe(coroutine, self._main_loop)
        coroutine.close()
        return None

    def _run_forever(self) -> None:
        completed = False
        try:
            envelopes = self._load()
            if not envelopes:
                raise ValueError(f"Replay is empty: {self.path}")
            while not self._stop.is_set():
                self._notify(self.status_handler(self.status, None))
                previous: datetime | None = None
                for envelope in envelopes:
                    if self._stop.is_set():
                        break
                    received_at = datetime.fromisoformat(envelope["received_at"])
                    if previous is not None:
                        delay = max(0.0, (received_at - previous).total_seconds() / self.speed)
                        if self._stop.wait(delay):
                            break
                    previous = received_at
                    submitted = self._notify(self.handler(envelope["batch"]))
                    if submitted:
                        submitted.result(timeout=10)
                if not self.loop:
                    completed = not self._stop.is_set()
                    break
        except Exception as error:
            self.last_error = f"{type(error).__name__}: {error}"
            self._notify(self.status_handler("source_unavailable", self.last_error))
        finally:
            terminal_status = self.status if completed else "offline"
            self._notify(self.status_handler(terminal_status, self.last_error))

    def _load(self) -> list[dict[str, Any]]:
        with gzip.open(self.path, "rt", encoding="utf-8") as handle:
            return [json.loads(line) for line in handle if line.strip()]
