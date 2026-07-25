import base64
import json
import statistics
import zlib
from copy import deepcopy
from datetime import datetime, timezone
from typing import Any, Iterator


def iter_messages(batch: dict[str, Any]) -> Iterator[tuple[str, Any, str | None]]:
    initial = batch.get("R")
    if isinstance(initial, dict):
        for topic, payload in initial.items():
            yield topic, payload, None

    for message in batch.get("M") or []:
        arguments = message.get("A") or []
        if len(arguments) >= 2:
            yield arguments[0], arguments[1], arguments[2] if len(arguments) > 2 else None


class StateNormalizer:
    def __init__(self):
        self._position_timestamps: list[datetime] = []
        self.state: dict[str, Any] = {
            "connection": {"status": "connecting", "message_count": 0, "last_update": None},
            "recorder": {"active": False, "file": None},
            "session": {
                "name": "Waiting for live session",
                "meeting": None,
                "location": None,
                "lap": 0,
                "total_laps": 0,
                "track_status": "UNKNOWN",
                "remaining": None,
                "circuit_key": None,
                "year": None,
            },
            "map": {
                "status": "unavailable",
                "reason": "Position.z has not been received",
                "source": None,
                "sample_rate_hz": 0,
                "last_transport_update": None,
                "last_sample_at": None,
                "positions": {},
            },
            "weather": {},
            "drivers": {},
            "race_control": [],
            "topics": {},
        }

    def apply(self, batch: dict[str, Any]) -> dict[str, Any]:
        now = datetime.now(timezone.utc).isoformat()
        self.state["connection"].update(
            status="live",
            message_count=self.state["connection"]["message_count"] + 1,
            last_update=now,
        )
        for topic, payload, timestamp in iter_messages(batch):
            self.state["topics"][topic] = self.state["topics"].get(topic, 0) + 1
            self._apply_topic(topic, payload, timestamp)
        return deepcopy(self.state)

    def _apply_topic(self, topic: str, payload: Any, timestamp: str | None) -> None:
        if topic == "SessionInfo" and isinstance(payload, dict):
            meeting = payload.get("Meeting") or {}
            self.state["session"]["name"] = (
                payload.get("Name")
                or meeting.get("Name")
                or meeting.get("OfficialName")
                or self.state["session"]["name"]
            )
            self.state["session"]["meeting"] = (
                meeting.get("Name")
                or meeting.get("OfficialName")
                or self.state["session"]["meeting"]
            )
            self.state["session"]["location"] = (
                meeting.get("Location") or self.state["session"]["location"]
            )
            circuit = meeting.get("Circuit") or {}
            self.state["session"]["circuit_key"] = circuit.get(
                "Key",
                self.state["session"]["circuit_key"],
            )
            start_date = payload.get("StartDate")
            if isinstance(start_date, str) and len(start_date) >= 4:
                self.state["session"]["year"] = int(start_date[:4])
        elif topic == "LapCount" and isinstance(payload, dict):
            self.state["session"]["lap"] = payload.get("CurrentLap", self.state["session"]["lap"])
            self.state["session"]["total_laps"] = payload.get("TotalLaps", self.state["session"]["total_laps"])
        elif topic == "TrackStatus" and isinstance(payload, dict):
            self.state["session"]["track_status"] = payload.get("Message") or payload.get("Status") or "UNKNOWN"
        elif topic == "ExtrapolatedClock" and isinstance(payload, dict):
            self.state["session"]["remaining"] = payload.get("Remaining")
        elif topic == "WeatherData" and isinstance(payload, dict):
            weather_fields = {
                "AirTemp": "air_temp",
                "TrackTemp": "track_temp",
                "Rainfall": "rainfall",
                "Humidity": "humidity",
                "Pressure": "pressure",
                "WindSpeed": "wind_speed",
                "WindDirection": "wind_direction",
            }
            for source_key, state_key in weather_fields.items():
                if source_key in payload:
                    self.state["weather"][state_key] = payload[source_key]
        elif topic == "DriverList" and isinstance(payload, dict):
            for number, driver in payload.items():
                if isinstance(driver, dict):
                    current = self.state["drivers"].setdefault(str(number), {})
                    current["number"] = str(number)
                    code = driver.get("Tla") or driver.get("BroadcastName")
                    if code:
                        current["code"] = code
                    if "TeamName" in driver:
                        current["team"] = driver["TeamName"] or ""
                    if "TeamColour" in driver:
                        current["team_color"] = f"#{driver['TeamColour'] or '777777'}"
        elif topic == "TimingData" and isinstance(payload, dict):
            for number, timing in (payload.get("Lines") or {}).items():
                if not isinstance(timing, dict):
                    continue
                current = self.state["drivers"].setdefault(str(number), {"number": str(number)})
                timing_fields = {
                    "GapToLeader": "gap",
                    "IntervalToPositionAhead": "interval",
                    "Position": "position",
                    "LastLapTime": "last_lap",
                    "BestLapTime": "best_lap",
                    "Retired": "retired",
                    "InPit": "in_pit",
                    "PitOut": "pit_out",
                    "Stopped": "stopped",
                    "NumberOfLaps": "laps",
                    "NumberOfPitStops": "pit_stops",
                    "Line": "line",
                }
                for source_key, state_key in timing_fields.items():
                    if source_key in timing:
                        current[state_key] = self._value(timing[source_key])
                progress = self._microsector_progress(timing)
                if progress is not None:
                    current["progress"] = progress
                if "Sectors" in timing:
                    self._merge_sectors(current, timing["Sectors"])
        elif topic == "TimingAppData" and isinstance(payload, dict):
            for number, timing in (payload.get("Lines") or {}).items():
                if not isinstance(timing, dict):
                    continue
                stints = timing.get("Stints") or {}
                if not isinstance(stints, (dict, list)) or not stints:
                    continue
                if isinstance(stints, list):
                    stint = stints[-1]
                else:
                    latest_key = max(
                        stints,
                        key=lambda key: int(key) if str(key).isdigit() else -1,
                    )
                    stint = stints.get(latest_key)
                if not isinstance(stint, dict):
                    continue
                compound = str(stint.get("Compound") or "").upper()
                current = self.state["drivers"].setdefault(str(number), {"number": str(number)})
                if compound:
                    current["tyre"] = compound[:1]
                age = stint.get("TotalLaps") or stint.get("LapNumber")
                if age is not None:
                    current["tyre_age"] = age
                if "New" in stint:
                    current["tyre_new"] = str(stint["New"]).lower() == "true"
        elif topic == "RaceControlMessages" and isinstance(payload, dict):
            messages = payload.get("Messages") or {}
            values = messages.values() if isinstance(messages, dict) else messages
            for message in list(values)[-5:]:
                if isinstance(message, dict):
                    self.state["race_control"].append(
                        {
                            "timestamp": (
                                message.get("Utc")
                                or message.get("Time")
                                or timestamp
                            ),
                            "category": message.get("Category"),
                            "message": message.get("Message"),
                        }
                    )
            deduplicated: list[dict[str, Any]] = []
            seen: set[tuple[Any, Any]] = set()
            for item in reversed(self.state["race_control"]):
                key = (item.get("timestamp"), item.get("message"))
                if key in seen:
                    continue
                seen.add(key)
                deduplicated.append(item)
            self.state["race_control"] = list(reversed(deduplicated[:20]))
        elif topic == "Position.z":
            self._apply_positions(payload)

    def _apply_positions(self, encoded: Any) -> None:
        map_state = self.state["map"]
        if not isinstance(encoded, str):
            map_state.update(
                status="invalid",
                reason=f"Position.z payload is {type(encoded).__name__}, not a string",
            )
            return
        try:
            compressed = base64.b64decode(encoded)
            payload = json.loads(
                zlib.decompress(compressed, -zlib.MAX_WBITS)
            )
        except (ValueError, TypeError, zlib.error, json.JSONDecodeError) as error:
            map_state.update(
                status="invalid",
                reason=f"Position.z decode failed: {type(error).__name__}",
            )
            return

        valid_coordinates = 0
        latest_sample: str | None = None
        for frame in payload.get("Position") or []:
            if not isinstance(frame, dict):
                continue
            timestamp = frame.get("Timestamp")
            parsed_timestamp = self._parse_timestamp(timestamp)
            if parsed_timestamp:
                self._position_timestamps.append(parsed_timestamp)
                self._position_timestamps = self._position_timestamps[-32:]
                latest_sample = timestamp
            for number, entry in (frame.get("Entries") or {}).items():
                if not isinstance(entry, dict):
                    continue
                x = entry.get("X")
                y = entry.get("Y")
                if not isinstance(x, (int, float)) or not isinstance(y, (int, float)):
                    continue
                if x == 0 and y == 0:
                    continue
                valid_coordinates += 1
                map_state["positions"][str(number)] = {
                    "x": x,
                    "y": y,
                    "z": entry.get("Z"),
                    "status": entry.get("Status"),
                    "timestamp": timestamp,
                }

        if not valid_coordinates:
            return
        map_state.update(
            status="verified",
            reason=None,
            source="f1-position-z",
            sample_rate_hz=self._position_sample_rate(),
            last_transport_update=datetime.now(timezone.utc).isoformat(),
            last_sample_at=latest_sample or map_state["last_sample_at"],
        )

    @staticmethod
    def _parse_timestamp(value: Any) -> datetime | None:
        if not isinstance(value, str):
            return None
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None

    def _position_sample_rate(self) -> float:
        unique = sorted(set(self._position_timestamps))
        deltas = [
            (right - left).total_seconds()
            for left, right in zip(unique, unique[1:])
            if 0 < (right - left).total_seconds() < 2
        ]
        if not deltas:
            return 0
        return round(1 / statistics.median(deltas), 2)

    @staticmethod
    def _value(value: Any) -> Any:
        if isinstance(value, dict):
            return value.get("Value") or value.get("_kf")
        return value

    @staticmethod
    def _microsector_progress(timing: dict[str, Any]) -> float | None:
        """Estimate lap progress from public mini-sector updates (not GPS)."""
        sector_sizes = (7, 9, 6)
        candidates: list[int] = []
        sectors = timing.get("Sectors") or {}
        sector_items = enumerate(sectors) if isinstance(sectors, list) else sectors.items()
        for sector_key, sector in sector_items:
            if not isinstance(sector, dict):
                continue
            try:
                sector_index = int(sector_key)
            except (TypeError, ValueError):
                continue
            if sector_index >= len(sector_sizes):
                continue
            offset = sum(sector_sizes[:sector_index])
            segments = sector.get("Segments") or {}
            segment_items = (
                enumerate(segments) if isinstance(segments, list) else segments.items()
            )
            for segment_key, segment in segment_items:
                if not isinstance(segment, dict) or not segment.get("Status"):
                    continue
                try:
                    candidates.append(offset + int(segment_key))
                except (TypeError, ValueError):
                    continue
        if not candidates:
            return None
        return round((max(candidates) + 1) / sum(sector_sizes), 4)

    @staticmethod
    def _merge_sectors(driver: dict[str, Any], update: Any) -> None:
        """Merge full and partial public sector/mini-sector updates."""
        sector_sizes = (7, 9, 6)
        sectors = driver.setdefault(
            "sectors",
            [
                {
                    "value": None,
                    "status": 0,
                    "overall_fastest": False,
                    "personal_fastest": False,
                    "segments": [0] * size,
                }
                for size in sector_sizes
            ],
        )
        if not isinstance(update, (dict, list)):
            return
        items = enumerate(update) if isinstance(update, list) else update.items()
        for sector_key, sector_update in items:
            if not isinstance(sector_update, dict):
                continue
            try:
                sector_index = int(sector_key)
            except (TypeError, ValueError):
                continue
            if sector_index < 0 or sector_index >= len(sector_sizes):
                continue
            sector = sectors[sector_index]
            field_map = {
                "Value": "value",
                "Status": "status",
                "OverallFastest": "overall_fastest",
                "PersonalFastest": "personal_fastest",
            }
            for source_key, state_key in field_map.items():
                if source_key in sector_update:
                    sector[state_key] = sector_update[source_key]
            segments_update = sector_update.get("Segments")
            if not isinstance(segments_update, (dict, list)):
                continue
            segment_items = (
                enumerate(segments_update)
                if isinstance(segments_update, list)
                else segments_update.items()
            )
            for segment_key, segment_update in segment_items:
                if not isinstance(segment_update, dict) or "Status" not in segment_update:
                    continue
                try:
                    segment_index = int(segment_key)
                except (TypeError, ValueError):
                    continue
                if 0 <= segment_index < sector_sizes[sector_index]:
                    sector["segments"][segment_index] = segment_update["Status"]

    def snapshot(self) -> dict[str, Any]:
        return deepcopy(self.state)
