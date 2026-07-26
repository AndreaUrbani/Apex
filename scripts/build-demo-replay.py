#!/usr/bin/env python3
"""Build the isolated ten-lap Apex demo from the latest captured F1 roster."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parents[1]
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))

from collector.context import RaceContextLoader
from collector.demo import (
    DemoBuildError,
    build_demo_envelopes,
    bundled_demo_context,
    extract_source_context,
    select_latest_source,
    write_demo,
)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--recording-dir", type=Path, default=Path("recordings"))
    parser.add_argument("--source-recording", type=Path)
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("demo/demo-10-lap.ndjson.gz"),
    )
    arguments = parser.parse_args()

    source: Path | None = arguments.source_recording
    if source is not None:
        session_info, drivers = extract_source_context(source)
    else:
        try:
            source = select_latest_source(arguments.recording_dir)
            session_info, drivers = extract_source_context(source)
        except DemoBuildError:
            session_info, drivers = bundled_demo_context()
    context = RaceContextLoader(
        Path("data/circuits.geojson"),
        Path(".cache/race-context"),
    ).base_context(
        {
            "circuit_key": (session_info.get("Meeting") or {})
            .get("Circuit", {})
            .get("Key"),
            "circuit_name": (session_info.get("Meeting") or {})
            .get("Circuit", {})
            .get("ShortName"),
            "location": (session_info.get("Meeting") or {}).get("Location"),
        }
    )
    circuit_length = (context.get("circuit") or {}).get("length_m")
    envelopes = build_demo_envelopes(
        session_info,
        drivers,
        circuit_length_m=circuit_length,
    )
    write_demo(arguments.output, envelopes)
    print(
        f"Demo source: {source}"
        if source is not None
        else "Demo source: bundled synthetic roster"
    )
    print(
        f"Wrote {len(envelopes)} deterministic events to {arguments.output} "
        "(10 laps, Leclerc P1)"
    )


if __name__ == "__main__":
    main()
