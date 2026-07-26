import asyncio
import json
import random
import threading
from typing import Any, Awaitable, Callable, Iterator
from urllib.parse import urlencode

import requests
import websockets

BASE_URL = "https://livetiming.formula1.com"
CORE_NEGOTIATE_URL = f"{BASE_URL}/signalrcore/negotiate"
CORE_CONNECT_URL = "wss://livetiming.formula1.com/signalrcore"
RECORD_SEPARATOR = "\x1e"


TOPICS = [
    "SessionInfo",
    "SessionStatus",
    "ExtrapolatedClock",
    "LapCount",
    "TrackStatus",
    "DriverList",
    "TimingData",
    "TimingAppData",
    "TimingStats",
    "SessionData",
    "RaceControlMessages",
    "TeamRadio",
    "WeatherData",
    "TopThree",
    "Heartbeat",
]


def iter_core_batches(raw: str) -> Iterator[dict[str, Any]]:
    """Translate ASP.NET SignalR Core frames to the legacy batch shape."""
    for segment in raw.split(RECORD_SEPARATOR):
        if not segment.strip():
            continue
        payload = json.loads(segment)
        message_type = payload.get("type")
        if message_type == 1:
            yield {
                "M": [
                    {
                        "H": "Streaming",
                        "M": payload.get("target", ""),
                        "A": payload.get("arguments") or [],
                    }
                ]
            }
        elif message_type == 3 and isinstance(payload.get("result"), dict):
            yield {"R": payload["result"]}


class LiveTimingSource:
    def __init__(
        self,
        handler: Callable[[dict[str, Any]], Awaitable[None]],
        status_handler: Callable[[str, str | None], Awaitable[None]],
        reconnect_min: float = 1.0,
        reconnect_max: float = 30.0,
    ):
        self.handler = handler
        self.status_handler = status_handler
        self.reconnect_min = reconnect_min
        self.reconnect_max = reconnect_max
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._force_reconnect = threading.Event()
        self._main_loop: asyncio.AbstractEventLoop | None = None
        self.last_error: str | None = None

    def start(self, loop: asyncio.AbstractEventLoop) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._main_loop = loop
        self._thread = threading.Thread(target=self._run_forever, daemon=True, name="livef1-source")
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def request_reconnect(self) -> bool:
        """Ask the source thread to replace a silent live connection."""
        if not self._thread or not self._thread.is_alive() or self._stop.is_set():
            return False
        already_requested = self._force_reconnect.is_set()
        self._force_reconnect.set()
        return not already_requested

    def _notify(self, coroutine: Awaitable[None]):
        if self._main_loop and not self._main_loop.is_closed():
            return asyncio.run_coroutine_threadsafe(coroutine, self._main_loop)
        coroutine.close()
        return None

    def _run_forever(self) -> None:
        delay = self.reconnect_min
        while not self._stop.is_set():
            self._notify(self.status_handler("connecting", None))
            try:
                asyncio.run(self._stream_once())
                delay = self.reconnect_min
            except Exception as error:
                self.last_error = f"{type(error).__name__}: {error}"
                unauthorized = (
                    isinstance(error, requests.HTTPError)
                    and error.response is not None
                    and error.response.status_code in (401, 403)
                ) or any(
                    marker in self.last_error.lower()
                    for marker in ("401", "403", "unauthorized", "forbidden")
                )
                status = "source_unavailable" if unauthorized else "reconnecting"
                self._notify(self.status_handler(status, self.last_error))
                if unauthorized:
                    self._stop.wait(60)
                else:
                    self._stop.wait(delay + random.uniform(0, min(1.0, delay / 4)))
                    delay = min(self.reconnect_max, delay * 2)
        self._notify(self.status_handler("offline", None))

    async def _stream_once(self) -> None:
        # A reconnect request belongs to the connection that was active when
        # it was raised. Do not carry it into a replacement connection.
        self._force_reconnect.clear()
        session = requests.Session()
        session.headers.update(
            {
                "User-agent": "BestHTTP",
                "Accept-Encoding": "gzip, identity",
            }
        )
        negotiate_query = urlencode({"negotiateVersion": "1"})
        negotiate_url = f"{CORE_NEGOTIATE_URL}?{negotiate_query}"

        # The OPTIONS call lets the AWS load balancer seed its affinity cookies.
        await asyncio.to_thread(session.options, negotiate_url, timeout=15)
        response = await asyncio.to_thread(session.post, negotiate_url, timeout=15)
        response.raise_for_status()
        negotiation = response.json()
        token = negotiation.get("connectionToken") or negotiation["ConnectionToken"]
        socket_url = f"{CORE_CONNECT_URL}?{urlencode({'id': token})}"
        headers = {"User-Agent": "BestHTTP"}
        cookie = "; ".join(f"{name}={value}" for name, value in session.cookies.items())
        if cookie:
            headers["Cookie"] = cookie

        async with websockets.connect(socket_url, extra_headers=headers, open_timeout=15) as socket:
            await socket.send(
                json.dumps({"protocol": "json", "version": 1}, separators=(",", ":"))
                + RECORD_SEPARATOR
            )
            handshake = await asyncio.wait_for(socket.recv(), timeout=15)
            handshake_payload = json.loads(handshake.rstrip(RECORD_SEPARATOR) or "{}")
            if handshake_payload.get("error"):
                raise ConnectionError(handshake_payload["error"])

            await socket.send(
                json.dumps(
                    {
                        "type": 1,
                        "target": "Subscribe",
                        "arguments": [TOPICS],
                        "invocationId": "0",
                    },
                    separators=(",", ":"),
                )
                + RECORD_SEPARATOR
            )
            status = self._notify(self.status_handler("connected", None))
            self.last_error = None
            if status:
                await asyncio.wrap_future(status)

            while not self._stop.is_set():
                if self._force_reconnect.is_set():
                    self._force_reconnect.clear()
                    raise ConnectionError(
                        "Local watchdog requested reconnect after live-data timeout"
                    )
                try:
                    raw = await asyncio.wait_for(socket.recv(), timeout=1)
                except asyncio.TimeoutError:
                    continue
                for segment in raw.split(RECORD_SEPARATOR):
                    if not segment.strip():
                        continue
                    payload = json.loads(segment)
                    if payload.get("type") == 6:
                        await socket.send(
                            json.dumps({"type": 6}, separators=(",", ":")) + RECORD_SEPARATOR
                        )
                        continue
                    if payload.get("type") == 7:
                        raise ConnectionError(payload.get("error") or "SignalR Core closed")
                    for batch in iter_core_batches(segment):
                        submitted = self._notify(self.handler(batch))
                        if submitted:
                            await asyncio.wrap_future(submitted)
