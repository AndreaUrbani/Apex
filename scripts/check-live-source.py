#!/usr/bin/env python3
"""End-to-end preflight for Formula 1's anonymous SignalR Core timing feed."""

import asyncio
import json
import os
import sys
import time
from pathlib import Path
from urllib.parse import urlencode

try:
    import requests
    import websockets
except ModuleNotFoundError:
    project_python = Path(__file__).resolve().parents[1] / ".venv/bin/python"
    if project_python.exists() and Path(sys.executable).resolve() != project_python.resolve():
        os.execv(
            str(project_python),
            [str(project_python), str(Path(__file__).resolve()), *sys.argv[1:]],
        )
    raise

NEGOTIATE_URL = "https://livetiming.formula1.com/signalrcore/negotiate?negotiateVersion=1"
CONNECT_URL = "wss://livetiming.formula1.com/signalrcore"
RECORD_SEPARATOR = "\x1e"
REQUIRED_TOPICS = {
    "SessionInfo",
    "DriverList",
    "TimingData",
    "TimingAppData",
    "WeatherData",
    "RaceControlMessages",
}
POSITION_TOPICS = {"Position.z", "CarData.z"}
TOPICS = sorted(
    REQUIRED_TOPICS
    | POSITION_TOPICS
    | {
        "SessionStatus",
        "ExtrapolatedClock",
        "LapCount",
        "TrackStatus",
        "TopThree",
        "Heartbeat",
    }
)


async def preflight() -> dict:
    session = requests.Session()
    session.headers.update({"User-Agent": "BestHTTP", "Accept-Encoding": "gzip, identity"})
    await asyncio.to_thread(session.options, NEGOTIATE_URL, timeout=15)
    response = await asyncio.to_thread(session.post, NEGOTIATE_URL, timeout=15)
    response.raise_for_status()
    negotiation = response.json()
    token = negotiation.get("connectionToken") or negotiation["ConnectionToken"]
    cookie = "; ".join(f"{name}={value}" for name, value in session.cookies.items())
    headers = {"User-Agent": "BestHTTP"}
    if cookie:
        headers["Cookie"] = cookie

    async with websockets.connect(
        f"{CONNECT_URL}?{urlencode({'id': token})}",
        extra_headers=headers,
        open_timeout=15,
    ) as socket:
        await socket.send(json.dumps({"protocol": "json", "version": 1}) + RECORD_SEPARATOR)
        handshake = json.loads((await asyncio.wait_for(socket.recv(), 15)).rstrip(RECORD_SEPARATOR))
        if handshake.get("error"):
            raise ConnectionError(handshake["error"])

        await socket.send(
            json.dumps(
                {
                    "type": 1,
                    "target": "Subscribe",
                    "arguments": [TOPICS],
                    "invocationId": "preflight",
                }
            )
            + RECORD_SEPARATOR
        )
        result = {}
        async with asyncio.timeout(20):
            while not result:
                raw = await socket.recv()
                for frame in raw.split(RECORD_SEPARATOR):
                    if not frame:
                        continue
                    payload = json.loads(frame)
                    if (
                        payload.get("type") == 3
                        and payload.get("invocationId") == "preflight"
                    ):
                        result = payload.get("result") or {}
                        break
        missing = sorted(REQUIRED_TOPICS - set(result))
        if missing:
            raise RuntimeError(f"Subscribed, but initial snapshot misses: {', '.join(missing)}")
        position_updates = {topic: 0 for topic in POSITION_TOPICS}
        observe_until = time.monotonic() + 8
        while time.monotonic() < observe_until:
            try:
                raw = await asyncio.wait_for(
                    socket.recv(),
                    timeout=max(0.1, observe_until - time.monotonic()),
                )
            except asyncio.TimeoutError:
                break
            for frame in raw.split(RECORD_SEPARATOR):
                if not frame:
                    continue
                payload = json.loads(frame)
                if payload.get("type") == 6:
                    await socket.send(json.dumps({"type": 6}) + RECORD_SEPARATOR)
                    continue
                arguments = payload.get("arguments") or []
                if (
                    payload.get("type") == 1
                    and arguments
                    and arguments[0] in POSITION_TOPICS
                ):
                    position_updates[arguments[0]] += 1
        session_info = result.get("SessionInfo") or {}
        timing_lines = (result.get("TimingData") or {}).get("Lines") or {}
        return {
            "ok": True,
            "transport": "signalrcore",
            "session": session_info.get("Name"),
            "meeting": (session_info.get("Meeting") or {}).get("Name"),
            "drivers": len(timing_lines),
            "driver_directory": len(result.get("DriverList") or {}),
            "required_topics": sorted(REQUIRED_TOPICS),
            "position_topics": {
                topic: {
                    "present": topic in result,
                    "live_updates_in_8s": position_updates[topic],
                    "encoded_bytes": (
                        len(result[topic])
                        if isinstance(result.get(topic), str)
                        else None
                    ),
                    "payload_type": (
                        type(result[topic]).__name__
                        if topic in result
                        else None
                    ),
                }
                for topic in sorted(POSITION_TOPICS)
            },
        }


if __name__ == "__main__":
    try:
        print(json.dumps(asyncio.run(preflight()), indent=2))
    except Exception as error:
        print(json.dumps({"ok": False, "error": f"{type(error).__name__}: {error}"}, indent=2))
        sys.exit(1)
