import gzip
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


class RawRecorder:
    def __init__(self, directory: Path):
        self.directory = directory
        self.directory.mkdir(parents=True, exist_ok=True)
        self.path: Path | None = None
        self._file = None
        self.sequence = 0

    def start(self) -> Path:
        if self._file:
            return self.path  # type: ignore[return-value]
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        self.path = self.directory / f"live-{stamp}.ndjson.gz"
        self._file = gzip.open(self.path, "at", encoding="utf-8")
        return self.path

    def write(self, batch: dict[str, Any], received_at: datetime | None = None) -> None:
        if not self._file:
            self.start()
        self.sequence += 1
        envelope = {
            "sequence": self.sequence,
            "received_at": (received_at or datetime.now(timezone.utc)).isoformat(),
            "batch": batch,
        }
        self._file.write(json.dumps(envelope, separators=(",", ":"), default=str) + "\n")
        self._file.flush()

    def close(self) -> None:
        if self._file:
            self._file.close()
            self._file = None

    @property
    def active(self) -> bool:
        return self._file is not None

