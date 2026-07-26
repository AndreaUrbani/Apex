#!/usr/bin/env python3
"""Select the largest valid race-only recording without event-name assumptions."""

from __future__ import annotations

import gzip
import json
import sys
from pathlib import Path
from typing import Any


def iter_session_info(value: Any):
    if isinstance(value, dict):
        if "SessionInfo" in value and isinstance(value["SessionInfo"], dict):
            yield value["SessionInfo"]
        for child in value.values():
            yield from iter_session_info(child)
    elif isinstance(value, list):
        for index, child in enumerate(value):
            if (
                child == "SessionInfo"
                and index + 1 < len(value)
                and isinstance(value[index + 1], dict)
            ):
                yield value[index + 1]
            yield from iter_session_info(child)


def is_race_recording(path: Path) -> bool:
    try:
        with gzip.open(path, "rt", encoding="utf-8") as handle:
            for index, line in enumerate(handle):
                payload = json.loads(line)
                for session in iter_session_info(payload):
                    return (
                        str(session.get("Type") or "").strip().lower() == "race"
                        and str(session.get("Name") or "").strip().lower() == "race"
                    )
                if index >= 500:
                    break
    except (OSError, UnicodeError, json.JSONDecodeError):
        return False
    return False


def main() -> None:
    directory = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("recordings")
    candidates = [
        path
        for path in directory.glob("*.ndjson.gz")
        if path.stat().st_size > 1024 and is_race_recording(path)
    ]
    if candidates:
        print(max(candidates, key=lambda path: path.stat().st_size))


if __name__ == "__main__":
    main()
