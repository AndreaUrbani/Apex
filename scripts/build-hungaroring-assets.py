#!/usr/bin/env python3
"""Build the verified Hungaroring map asset and an optional real-position replay."""

from __future__ import annotations

import argparse
import base64
import gzip
import json
import math
import re
import statistics
import zlib
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable


STREAM_LINE = re.compile(r'([^"]+)(".*")$')


def parse_timestamp(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def decode_position_blob(blob: str) -> dict[str, Any]:
    compressed = base64.b64decode(blob)
    return json.loads(zlib.decompress(compressed, -zlib.MAX_WBITS))


def iter_position_rows(path: Path) -> Iterable[tuple[str, str, dict[str, Any]]]:
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        match = STREAM_LINE.match(line)
        if not match:
            continue
        blob = json.loads(match.group(2))
        yield match.group(1), blob, decode_position_blob(blob)


def rotate(x: float, y: float, degrees: float) -> tuple[float, float]:
    radians = math.radians(degrees)
    cosine = math.cos(radians)
    sine = math.sin(radians)
    return (
        round((x * cosine) - (y * sine), 3),
        round((x * sine) + (y * cosine), 3),
    )


def nearest_distance(
    point: tuple[float, float],
    track: list[tuple[float, float]],
) -> float:
    return min(math.dist(point, candidate) for candidate in track)


def build_track_asset(
    circuit_path: Path,
    position_path: Path,
    output_path: Path,
) -> dict[str, Any]:
    circuit = json.loads(circuit_path.read_text(encoding="utf-8"))
    raw_points = list(zip(circuit["x"], circuit["y"], strict=True))
    rotation = -float(circuit.get("rotation") or 0)
    points = [rotate(x, y, rotation) for x, y in raw_points]

    moving_distances: list[float] = []
    previous: dict[str, tuple[float, float]] = {}
    frames = 0
    coordinates = 0
    for row_index, (_, _, payload) in enumerate(iter_position_rows(position_path)):
        for frame in payload.get("Position") or []:
            frames += 1
            for number, entry in (frame.get("Entries") or {}).items():
                point = (entry.get("X", 0), entry.get("Y", 0))
                if point == (0, 0):
                    continue
                coordinates += 1
                prior = previous.get(number)
                previous[number] = point
                if (
                    prior
                    and math.dist(prior, point) >= 50
                    and row_index % 20 == 0
                ):
                    moving_distances.append(nearest_distance(point, raw_points))

    if not moving_distances:
        raise ValueError("No moving 2026 position samples were found")

    p90 = statistics.quantiles(moving_distances, n=10)[8]
    if p90 > 100:
        raise ValueError(
            f"Track validation failed: moving-position p90 is {p90 / 10:.1f} m"
        )

    corners = []
    for corner in circuit.get("corners") or []:
        # Hungaroring has 14 official turns. MultiViewer also exposes two
        # auxiliary A markers, which are intentionally omitted from the UI.
        if corner.get("letter"):
            continue
        track_position = corner["trackPosition"]
        x, y = rotate(track_position["x"], track_position["y"], rotation)
        corners.append({"number": corner["number"], "x": x, "y": y})

    xs = [point[0] for point in points]
    ys = [point[1] for point in points]
    asset = {
        "id": "hungaroring-2026",
        "name": "Hungaroring",
        "circuit_key": 4,
        "year": 2026,
        "rotation_degrees": rotation,
        "units_per_meter": 10,
        "bounds": {
            "min_x": min(xs),
            "max_x": max(xs),
            "min_y": min(ys),
            "max_y": max(ys),
        },
        "start_finish": {"x": points[0][0], "y": points[0][1]},
        "points": [{"x": x, "y": y} for x, y in points],
        "corners": corners,
        "validation": {
            "source_session": "2026 Hungarian Grand Prix Qualifying",
            "position_frames": frames,
            "position_coordinates": coordinates,
            "moving_sample_count": len(moving_distances),
            "moving_to_centerline_p90_m": round(p90 / 10, 2),
        },
        "provenance": {
            "geometry": "MultiViewer circuit API candidate lap",
            "validation": "Formula 1 Position.z 2026 qualifying archive",
            "note": "Ordered centerline cross-checked against current-season real car coordinates.",
        },
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(asset, separators=(",", ":")),
        encoding="utf-8",
    )
    return asset


def build_position_replay(
    recording_path: Path,
    position_path: Path,
    output_path: Path,
) -> int:
    with gzip.open(recording_path, "rt", encoding="utf-8") as handle:
        envelopes = [json.loads(line) for line in handle if line.strip()]
    if not envelopes:
        raise ValueError(f"Timing recording is empty: {recording_path}")

    start = parse_timestamp(envelopes[0]["received_at"])
    end = parse_timestamp(envelopes[-1]["received_at"])
    combined = list(envelopes)
    for _, blob, payload in iter_position_rows(position_path):
        frames = payload.get("Position") or []
        if not frames:
            continue
        timestamp = parse_timestamp(frames[-1]["Timestamp"])
        if timestamp < start or timestamp > end:
            continue
        combined.append(
            {
                "sequence": 0,
                "received_at": timestamp.isoformat(),
                "batch": {
                    "M": [
                        {
                            "H": "Streaming",
                            "M": "feed",
                            "A": ["Position.z", blob, frames[-1]["Timestamp"]],
                        }
                    ]
                },
            }
        )

    combined.sort(key=lambda envelope: parse_timestamp(envelope["received_at"]))
    for sequence, envelope in enumerate(combined, start=1):
        envelope["sequence"] = sequence

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(output_path, "wt", encoding="utf-8") as handle:
        for envelope in combined:
            handle.write(json.dumps(envelope, separators=(",", ":")) + "\n")
    return len(combined)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--circuit-json", type=Path, required=True)
    parser.add_argument("--position-stream", type=Path, required=True)
    parser.add_argument(
        "--track-output",
        type=Path,
        default=Path("public/tracks/hungaroring-2026.json"),
    )
    parser.add_argument("--recording", type=Path)
    parser.add_argument("--replay-output", type=Path)
    arguments = parser.parse_args()

    asset = build_track_asset(
        arguments.circuit_json,
        arguments.position_stream,
        arguments.track_output,
    )
    print(
        "Track:",
        arguments.track_output,
        f"({len(asset['points'])} points, "
        f"p90={asset['validation']['moving_to_centerline_p90_m']} m)",
    )
    if arguments.recording and arguments.replay_output:
        count = build_position_replay(
            arguments.recording,
            arguments.position_stream,
            arguments.replay_output,
        )
        print("Replay:", arguments.replay_output, f"({count} envelopes)")


if __name__ == "__main__":
    main()
