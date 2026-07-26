#!/usr/bin/env python3
"""Convert official static jsonStream files into the local raw replay format."""

from __future__ import annotations

import argparse
import gzip
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any


STREAM_LINE = re.compile(r"^(\d{2}:\d{2}:\d{2}\.\d{3})(.*)$")
TOPICS = (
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
    "Heartbeat",
)


def elapsed_seconds(value: str) -> float:
    hours, minutes, seconds = value.split(":")
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


def load_topic(path: Path, topic: str) -> list[tuple[float, str, Any]]:
    rows = []
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        match = STREAM_LINE.match(line)
        if not match or not match.group(2):
            continue
        rows.append(
            (
                elapsed_seconds(match.group(1)),
                match.group(1),
                json.loads(match.group(2)),
            )
        )
    return rows


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--start-seconds",
        type=float,
        default=3420,
        help="Replay clock start; earlier rows are folded into an instant warmup.",
    )
    parser.add_argument(
        "--duration-seconds",
        type=float,
        default=900,
        help="Amount of real session time after the selected start.",
    )
    parser.add_argument(
        "--base-utc",
        help="Optional replay wall-clock start in ISO-8601 format.",
    )
    arguments = parser.parse_args()

    end = arguments.start_seconds + arguments.duration_seconds
    rows: list[tuple[float, str, str, Any]] = []
    for topic in TOPICS:
        path = arguments.source_dir / f"{topic}.jsonStream"
        if not path.exists():
            continue
        for elapsed, timestamp, payload in load_topic(path, topic):
            if elapsed <= end:
                rows.append((elapsed, topic, timestamp, payload))
    rows.sort(key=lambda row: row[0])

    base = (
        datetime.fromisoformat(arguments.base_utc.replace("Z", "+00:00"))
        if arguments.base_utc
        else datetime.now(timezone.utc)
    )
    arguments.output.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(arguments.output, "wt", encoding="utf-8") as handle:
        for sequence, (elapsed, topic, timestamp, payload) in enumerate(
            rows,
            start=1,
        ):
            replay_offset = max(0, elapsed - arguments.start_seconds)
            envelope = {
                "sequence": sequence,
                "received_at": (
                    base + timedelta(seconds=replay_offset)
                ).isoformat(),
                "batch": {
                    "M": [
                        {
                            "H": "Streaming",
                            "M": "feed",
                            "A": [topic, payload, timestamp],
                        }
                    ]
                },
            }
            handle.write(json.dumps(envelope, separators=(",", ":")) + "\n")
    print(
        f"Wrote {len(rows)} race envelopes to {arguments.output} "
        f"(start={arguments.start_seconds}s, duration={arguments.duration_seconds}s)"
    )


if __name__ == "__main__":
    main()
