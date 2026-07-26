#!/usr/bin/env python3
"""End-to-end preflight for Formula 1's anonymous SignalR Core timing feed."""

import asyncio
import json
import os
import re
import sys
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
    "SessionStatus",
    "TrackStatus",
    "DriverList",
    "TimingData",
    "TimingAppData",
    "WeatherData",
    "RaceControlMessages",
}
RACE_ONLY_TOPICS = {"LapCount"}
FEATURE_TOPICS = {"TeamRadio", "TimingStats", "SessionData"}
TOPICS = sorted(
    REQUIRED_TOPICS
    | RACE_ONLY_TOPICS
    | FEATURE_TOPICS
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
        meeting_info = session_info.get("Meeting") or {}
        circuit_info = meeting_info.get("Circuit") or {}
        year_match = re.match(
            r"^(\d{4})",
            str(session_info.get("Path") or session_info.get("StartDate") or ""),
        )
        session_type = session_info.get("Type")
        session_name = session_info.get("Name")
        race_session = (
            str(session_type or "").lower() == "race"
            and str(session_name or "").lower() == "race"
        )
        timing_lines = (result.get("TimingData") or {}).get("Lines") or {}
        radio_captures = (result.get("TeamRadio") or {}).get("Captures") or {}
        race_topics_pending = sorted(RACE_ONLY_TOPICS - set(result))
        feature_topics_pending = sorted(FEATURE_TOPICS - set(result))
        if race_session and race_topics_pending:
            raise RuntimeError(
                "Race session is active, but initial snapshot misses: "
                + ", ".join(race_topics_pending)
            )
        return {
            "ok": True,
            "transport": "signalrcore",
            "session": session_name,
            "session_type": session_type,
            "race_session": race_session,
            "display_policy": (
                "RACE_ENABLED" if race_session else "LOCKED_UNTIL_RACE"
            ),
            "meeting": meeting_info.get("Name"),
            "location": meeting_info.get("Location"),
            "circuit_key": circuit_info.get("Key"),
            "circuit_name": circuit_info.get("ShortName") or circuit_info.get("Name"),
            "season": int(year_match.group(1)) if year_match else None,
            "drivers": len(timing_lines),
            "driver_directory": len(result.get("DriverList") or {}),
            "team_radio_captures": len(radio_captures),
            "feature_topics_ready": sorted(FEATURE_TOPICS & set(result)),
            "feature_topics_pending": feature_topics_pending,
            "required_topics": sorted(REQUIRED_TOPICS),
            "race_topics_ready": not race_topics_pending,
            "race_topics_pending": race_topics_pending,
        }


if __name__ == "__main__":
    try:
        print(json.dumps(asyncio.run(preflight()), indent=2))
    except Exception as error:
        print(json.dumps({"ok": False, "error": f"{type(error).__name__}: {error}"}, indent=2))
        sys.exit(1)
