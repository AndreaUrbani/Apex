#!/usr/bin/env python3
"""Refresh the free multi-circuit GeoJSON catalog used by Apex Live."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

try:
    import requests
except ModuleNotFoundError:
    project_python = Path(__file__).resolve().parents[1] / ".venv/bin/python"
    if project_python.exists() and Path(sys.executable).resolve() != project_python.resolve():
        os.execv(
            str(project_python),
            [str(project_python), str(Path(__file__).resolve()), *sys.argv[1:]],
        )
    raise


SOURCE_URL = (
    "https://raw.githubusercontent.com/bacinger/f1-circuits/"
    "master/f1-circuits.geojson"
)
DEFAULT_OUTPUT = Path("data/circuits.geojson")


def main() -> None:
    output = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_OUTPUT
    response = requests.get(
        SOURCE_URL,
        timeout=30,
        headers={"User-Agent": "ApexLive-CircuitCatalog/1.0"},
    )
    response.raise_for_status()
    payload = response.json()
    features = payload.get("features") or []
    if payload.get("type") != "FeatureCollection" or len(features) < 20:
        raise RuntimeError("Circuit catalog failed structural validation")
    for feature in features:
        properties = feature.get("properties") or {}
        geometry = feature.get("geometry") or {}
        if not properties.get("Name") or geometry.get("type") not in {
            "LineString",
            "MultiLineString",
        }:
            raise RuntimeError("Circuit catalog contains an invalid feature")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, separators=(",", ":")) + "\n", encoding="utf-8")
    print(f"Wrote {len(features)} circuits to {output}")


if __name__ == "__main__":
    main()
