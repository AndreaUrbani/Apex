#!/usr/bin/env python3
"""End-to-end preflight for Formula 1's anonymous SignalR Core timing feed."""

import asyncio
import json
import sys
from urllib.parse import urlencode

import requests
import websockets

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
TOPICS = sorted(
    REQUIRED_TOPICS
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
        }


if __name__ == "__main__":
    try:
        print(json.dumps(asyncio.run(preflight()), indent=2))
    except Exception as error:
        print(json.dumps({"ok": False, "error": f"{type(error).__name__}: {error}"}, indent=2))
        sys.exit(1)
