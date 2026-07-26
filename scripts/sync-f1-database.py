#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

project_python = PROJECT_ROOT / ".venv/bin/python"
if (
    project_python.exists()
    and Path(sys.executable).resolve() != project_python.resolve()
):
    os.execv(
        str(project_python),
        [str(project_python), str(Path(__file__).resolve()), *sys.argv[1:]],
    )

from collector.config import settings
from collector.history_db import Formula1HistoryDatabase


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Synchronize the portable Apex Live Formula 1 SQLite database.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Rebuild even when the published Jolpica dump hash is unchanged.",
    )
    arguments = parser.parse_args()
    database = Formula1HistoryDatabase(
        settings.history_database_path,
        start_year=settings.history_database_start_year,
    )
    result = database.sync(force=arguments.force)
    print(json.dumps(result, indent=2))
    return 0 if result.get("status") == "ready" else 1


if __name__ == "__main__":
    raise SystemExit(main())
