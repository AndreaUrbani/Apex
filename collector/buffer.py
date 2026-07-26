from collections import deque
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any


@dataclass(slots=True)
class BufferedSnapshot:
    received_at: datetime
    state: dict[str, Any]


class DelayBuffer:
    def __init__(self, retention_seconds: int = 300):
        self.retention = timedelta(seconds=retention_seconds)
        self._snapshots: deque[BufferedSnapshot] = deque()

    def append(self, state: dict[str, Any], received_at: datetime | None = None) -> None:
        now = received_at or datetime.now(timezone.utc)
        self._snapshots.append(BufferedSnapshot(now, state))
        cutoff = now - self.retention
        while self._snapshots and self._snapshots[0].received_at < cutoff:
            self._snapshots.popleft()

    def at_delay(self, delay_seconds: float, now: datetime | None = None) -> dict[str, Any] | None:
        if not self._snapshots:
            return None
        target = (now or datetime.now(timezone.utc)) - timedelta(seconds=max(0, delay_seconds))
        for snapshot in reversed(self._snapshots):
            if snapshot.received_at <= target:
                return snapshot.state
        return None

    @property
    def available_seconds(self) -> float:
        if len(self._snapshots) < 2:
            return 0.0
        return (self._snapshots[-1].received_at - self._snapshots[0].received_at).total_seconds()

    def __len__(self) -> int:
        return len(self._snapshots)

