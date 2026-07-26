import re
from copy import deepcopy
from datetime import datetime, timedelta, timezone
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
        self._race_control_seen: set[tuple[Any, Any]] = set()
        self._team_radio_seen: set[tuple[Any, Any, Any]] = set()
        self.state: dict[str, Any] = {
            "connection": {"status": "connecting", "message_count": 0, "last_update": None},
            "recorder": {"active": False, "file": None},
            "session": {
                "name": "Waiting for live session",
                "meeting": None,
                "location": None,
                "country": None,
                "circuit_key": None,
                "circuit_name": None,
                "year": None,
                "lap": 0,
                "total_laps": 0,
                "type": None,
                "path": None,
                "status": "Inactive",
                "is_race": None,
                "track_status": "UNKNOWN",
                "track_status_code": None,
                "remaining": None,
            },
            "race": {
                "phase": "waiting",
                "label": "WAITING FOR RACE",
                "tone": "muted",
                "drs": "unknown",
                "pit_lane": "unknown",
                "yellow_sectors": [],
                "chequered": False,
                "start_procedure": None,
                "current_utc": None,
            },
            "weather": {},
            "drivers": {},
            "race_control": [],
            "team_radio": [],
            "context": {
                "status": "waiting",
                "reason": "Waiting for session circuit metadata",
                "circuit": {},
                "history": {"status": "waiting"},
                "championship": {"status": "waiting"},
            },
            "topics": {},
        }

    def apply(self, batch: dict[str, Any]) -> dict[str, Any]:
        now = datetime.now(timezone.utc).isoformat()
        self.state["connection"].update(
            status="live",
            message_count=self.state["connection"]["message_count"] + 1,
            last_update=now,
        )
        messages = list(iter_messages(batch))
        # Session identity is the boundary for this race-only build. Resolve it
        # first even if the upstream snapshot lists timing topics before it.
        for topic, payload, timestamp in messages:
            if topic == "SessionInfo":
                self._apply_topic(topic, payload, timestamp)
        for topic, payload, timestamp in messages:
            self.state["topics"][topic] = self.state["topics"].get(topic, 0) + 1
            if topic == "SessionInfo":
                continue
            self._apply_topic(topic, payload, timestamp)
        return deepcopy(self.state)

    def _apply_topic(self, topic: str, payload: Any, timestamp: str | None) -> None:
        if topic == "SessionInfo" and isinstance(payload, dict):
            meeting = payload.get("Meeting") or {}
            circuit = meeting.get("Circuit") or {}
            country = meeting.get("Country") or {}
            session_type = payload.get("Type")
            session_name = payload.get("Name")
            self.state["session"]["name"] = (
                session_name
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
            self.state["session"]["country"] = (
                country.get("Name")
                or country.get("Code")
                or self.state["session"]["country"]
            )
            if circuit.get("Key") is not None:
                self.state["session"]["circuit_key"] = circuit["Key"]
            self.state["session"]["circuit_name"] = (
                circuit.get("ShortName")
                or circuit.get("Name")
                or self.state["session"]["circuit_name"]
            )
            if payload.get("Path"):
                self.state["session"]["path"] = payload["Path"]
                year_match = re.match(r"^(\d{4})(?:/|$)", str(payload["Path"]))
                if year_match:
                    self.state["session"]["year"] = int(year_match.group(1))
            if payload.get("Year") is not None:
                self.state["session"]["year"] = self._positive_int(payload["Year"])
            if self.state["session"]["year"] is None and payload.get("StartDate"):
                year_match = re.match(r"^(\d{4})", str(payload["StartDate"]))
                if year_match:
                    self.state["session"]["year"] = int(year_match.group(1))
            if session_type is not None:
                was_race = self.state["session"].get("is_race")
                self.state["session"]["type"] = session_type
                self.state["session"]["is_race"] = (
                    str(session_type).strip().lower() == "race"
                    and str(session_name or "").strip().lower() == "race"
                )
                if self.state["session"]["is_race"] is False and was_race is not False:
                    self._lock_non_race_data()
            self._refresh_race_phase()
        elif (
            topic
            in {
                "LapCount",
                "TrackStatus",
                "ExtrapolatedClock",
                "WeatherData",
                "DriverList",
                "TimingData",
                "TimingAppData",
                "RaceControlMessages",
                "TeamRadio",
            }
            and self.state["session"]["is_race"] is not True
        ):
            return
        elif topic == "SessionStatus" and isinstance(payload, dict):
            self.state["session"]["status"] = (
                payload.get("Status")
                or payload.get("Started")
                or self.state["session"]["status"]
            )
            self._refresh_race_phase()
        elif topic == "LapCount" and isinstance(payload, dict):
            self.state["session"]["lap"] = payload.get("CurrentLap", self.state["session"]["lap"])
            self.state["session"]["total_laps"] = payload.get("TotalLaps", self.state["session"]["total_laps"])
            self._refresh_race_phase()
        elif topic == "TrackStatus" and isinstance(payload, dict):
            self.state["session"]["track_status"] = payload.get("Message") or payload.get("Status") or "UNKNOWN"
            self.state["session"]["track_status_code"] = payload.get(
                "Status",
                self.state["session"]["track_status_code"],
            )
            self._refresh_race_phase()
        elif topic == "ExtrapolatedClock" and isinstance(payload, dict):
            self.state["session"]["remaining"] = payload.get("Remaining")
        elif topic == "Heartbeat" and isinstance(payload, dict):
            if payload.get("Utc"):
                self.state["race"]["current_utc"] = payload["Utc"]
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
                    team_name = driver.get("TeamName") or current.get("team") or ""
                    if "audi" in str(team_name).strip().lower():
                        current["team_color"] = "#C4C8CE"
                    elif "TeamColour" in driver:
                        current["team_color"] = f"#{driver['TeamColour'] or '777777'}"
        elif topic == "TimingData" and isinstance(payload, dict):
            if self.state["session"]["is_race"] is False:
                return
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
                if "Position" in timing:
                    position = self._positive_int(self._value(timing["Position"]))
                    if position is not None:
                        if (
                            current.get("start_position") is None
                            and int(self.state["session"].get("lap") or 0) <= 1
                        ):
                            current["start_position"] = position
                        current["position_change"] = (
                            int(current.get("start_position") or position) - position
                        )
                if "IntervalToPositionAhead" in timing and isinstance(
                    timing["IntervalToPositionAhead"],
                    dict,
                ):
                    if "Catching" in timing["IntervalToPositionAhead"]:
                        current["catching"] = bool(
                            timing["IntervalToPositionAhead"]["Catching"]
                        )
                if "LastLapTime" in timing and isinstance(
                    timing["LastLapTime"],
                    dict,
                ):
                    last_lap = timing["LastLapTime"]
                    if "OverallFastest" in last_lap:
                        current["last_lap_overall_fastest"] = bool(
                            last_lap["OverallFastest"]
                        )
                    if "PersonalFastest" in last_lap:
                        current["last_lap_personal_fastest"] = bool(
                            last_lap["PersonalFastest"]
                        )
                current["lapped_laps"] = self._lapped_laps(current.get("gap"))
                if "Sectors" in timing:
                    self._merge_sectors(current, timing["Sectors"])
                progress = self._microsector_progress(current.get("sectors"))
                if progress is not None:
                    current["progress"] = progress
        elif topic == "TimingAppData" and isinstance(payload, dict):
            if self.state["session"]["is_race"] is False:
                return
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
            for message in values:
                if not isinstance(message, dict):
                    continue
                event_time = message.get("Utc") or message.get("Time") or timestamp
                key = (event_time, message.get("Message"))
                if key in self._race_control_seen:
                    continue
                self._race_control_seen.add(key)
                self._apply_race_control_event(message, event_time)
                self.state["race_control"].append(
                    {
                        "timestamp": event_time,
                        "lap": message.get("Lap"),
                        "category": message.get("Category"),
                        "flag": message.get("Flag"),
                        "scope": message.get("Scope"),
                        "driver_number": message.get("RacingNumber"),
                        "message": message.get("Message"),
                    }
                )
            self.state["race_control"] = self.state["race_control"][-40:]
            self._refresh_race_phase()
        elif topic == "TeamRadio" and isinstance(payload, dict):
            captures = payload.get("Captures") or {}
            values = captures.values() if isinstance(captures, dict) else captures
            for capture in values:
                if not isinstance(capture, dict):
                    continue
                event_time = capture.get("Utc") or timestamp
                driver_number = capture.get("RacingNumber")
                path = capture.get("Path")
                key = (event_time, driver_number, path)
                if key in self._team_radio_seen:
                    continue
                self._team_radio_seen.add(key)
                audio_url = self._team_radio_url(path)
                if not audio_url:
                    continue
                self.state["team_radio"].append(
                    {
                        "timestamp": event_time,
                        "driver_number": str(driver_number or ""),
                        "path": path,
                        "audio_url": audio_url,
                    }
                )
            # Keep the complete race timeline: captures are small metadata
            # records and the user must be able to revisit every published clip.

    @staticmethod
    def _value(value: Any) -> Any:
        if isinstance(value, dict):
            if "Value" in value:
                return value["Value"]
            return value.get("_kf")
        return value

    @staticmethod
    def _positive_int(value: Any) -> int | None:
        try:
            parsed = int(value)
        except (TypeError, ValueError):
            return None
        return parsed if parsed > 0 else None

    @staticmethod
    def _lapped_laps(value: Any) -> int:
        if value is None:
            return 0
        match = re.search(r"(\d+)\s*(?:L|LAP)", str(value).upper())
        return int(match.group(1)) if match else 0

    def _team_radio_url(self, path: Any) -> str | None:
        session_path = str(self.state["session"].get("path") or "").strip("/")
        capture_path = str(path or "").strip("/")
        if (
            not session_path
            or not capture_path
            or "://" in session_path
            or "://" in capture_path
            or ".." in session_path
            or ".." in capture_path
        ):
            return None
        return (
            "https://livetiming.formula1.com/static/"
            f"{session_path}/{capture_path}"
        )

    def _refresh_race_phase(self) -> None:
        race = self.state["race"]
        session = self.state["session"]
        if session.get("is_race") is False:
            race.update(
                phase="locked",
                label="RACE MODE ONLY",
                tone="locked",
            )
            return
        if session.get("is_race") is None:
            race.update(
                phase="waiting",
                label="WAITING FOR RACE",
                tone="muted",
            )
            return

        session_status = str(session.get("status") or "").lower()
        track_code = str(session.get("track_status_code") or "")
        lap = int(session.get("lap") or 0)
        total_laps = int(session.get("total_laps") or 0)
        if session_status in {"finished", "finalised", "ends"}:
            phase = ("finished", "RACE FINISHED", "finished")
        elif race.get("chequered"):
            phase = ("chequered", "CHEQUERED FLAG", "chequered")
        elif track_code == "5":
            phase = ("red_flag", "RED FLAG", "red")
        elif track_code == "4":
            phase = ("safety_car", "SAFETY CAR", "safety")
        elif track_code == "6":
            phase = ("vsc", "VIRTUAL SAFETY CAR", "vsc")
        elif track_code == "7":
            phase = ("vsc_ending", "VSC ENDING", "vsc")
        elif track_code == "2":
            phase = ("yellow", "YELLOW FLAG", "yellow")
        elif (
            total_laps > 0
            and lap >= total_laps
            and session_status == "started"
        ):
            phase = ("final_lap", "FINAL LAP", "final")
        elif session_status == "started" and lap <= 1:
            phase = ("race_start", "RACE START", "green")
        elif session_status == "started":
            phase = ("green", "GREEN FLAG", "green")
        elif race.get("start_procedure"):
            procedure = race["start_procedure"]
            phase = (
                procedure["phase"],
                procedure["label"],
                procedure["tone"],
            )
        else:
            phase = ("pre_race", "PRE-RACE", "muted")
        race.update(phase=phase[0], label=phase[1], tone=phase[2])

    def _lock_non_race_data(self) -> None:
        """Remove every race-display datum when the selected session is not Race."""
        self.state["session"].update(
            lap=0,
            total_laps=0,
            track_status="FILTERED",
            track_status_code=None,
            remaining=None,
        )
        self.state["race"].update(
            phase="locked",
            label="RACE MODE ONLY",
            tone="locked",
            drs="unknown",
            pit_lane="unknown",
            yellow_sectors=[],
            chequered=False,
            start_procedure=None,
        )
        self.state["weather"] = {}
        self.state["drivers"] = {}
        self.state["race_control"] = []
        self.state["team_radio"] = []
        self._race_control_seen.clear()
        self._team_radio_seen.clear()

    def _apply_race_control_event(
        self,
        event: dict[str, Any],
        event_time: Any,
    ) -> None:
        race = self.state["race"]
        message = str(event.get("Message") or "")
        upper = message.upper()
        category = str(event.get("Category") or "")
        flag = str(event.get("Flag") or "").upper()
        scope = str(event.get("Scope") or "")

        if category.lower() == "drs" and event.get("Status"):
            race["drs"] = str(event["Status"]).lower()
        elif upper == "DRS ENABLED":
            race["drs"] = "enabled"
        elif upper == "DRS DISABLED":
            race["drs"] = "disabled"

        if "PIT EXIT CLOSED" in upper or "PIT LANE CLOSED" in upper:
            race["pit_lane"] = "closed"
        elif (
            "PIT EXIT OPEN" in upper
            or "PIT LANE OPEN" in upper
            or "PIT LANE WILL OPEN" in upper
        ):
            race["pit_lane"] = "open"

        if flag == "CHEQUERED" or "CHEQUERED FLAG" in upper:
            race["chequered"] = True
        if "ABORTED START" in upper:
            race["start_procedure"] = {
                "phase": "aborted_start",
                "label": "ABORTED START",
                "tone": "red",
            }
        elif "DELAYED START" in upper or "START DELAYED" in upper:
            race["start_procedure"] = {
                "phase": "delayed_start",
                "label": "START DELAYED",
                "tone": "yellow",
            }
        elif "EXTRA FORMATION LAP" in upper:
            race["start_procedure"] = {
                "phase": "formation",
                "label": "EXTRA FORMATION LAP",
                "tone": "yellow",
            }
        elif "FORMATION LAP" in upper:
            race["start_procedure"] = {
                "phase": "formation",
                "label": "FORMATION LAP",
                "tone": "green",
            }
        elif "RACE WILL RESUME" in upper or "RESTART" in upper:
            race["start_procedure"] = {
                "phase": "restart",
                "label": "RACE RESTART",
                "tone": "green",
            }

        if scope.lower() == "sector" and event.get("Sector") is not None:
            sectors = set(race.get("yellow_sectors") or [])
            sector = int(event["Sector"])
            if flag in {"YELLOW", "DOUBLE YELLOW"}:
                sectors.add(sector)
            elif flag in {"CLEAR", "GREEN"}:
                sectors.discard(sector)
            race["yellow_sectors"] = sorted(sectors)

        numbers = self._driver_numbers(event, upper)
        if not numbers:
            return
        if flag == "BLUE":
            for number in numbers:
                self._set_notice(
                    number,
                    "blue",
                    "BLUE FLAG",
                    "blue",
                    event_time,
                    event.get("Lap"),
                    20,
                )
        if "BLACK AND WHITE FLAG" in upper or flag == "BLACK AND WHITE":
            for number in numbers:
                self._set_notice(
                    number,
                    "warning",
                    "WARNING",
                    "warning",
                    event_time,
                    event.get("Lap"),
                )
        if "BLACK FLAG" in upper or flag == "BLACK":
            for number in numbers:
                self._set_notice(
                    number,
                    "disqualified",
                    "BLACK FLAG",
                    "critical",
                    event_time,
                    event.get("Lap"),
                )
        if "BLACK AND ORANGE" in upper or "MECHANICAL FLAG" in upper:
            for number in numbers:
                self._set_notice(
                    number,
                    "mechanical",
                    "MECHANICAL",
                    "critical",
                    event_time,
                    event.get("Lap"),
                )

        penalty = re.search(r"(\d+)\s+SECOND TIME PENALTY", upper)
        if penalty and "PENALTY SERVED" not in upper:
            for number in numbers:
                self._clear_notice(number, "investigation")
                self._set_notice(
                    number,
                    "penalty",
                    f"{penalty.group(1)}S PENALTY",
                    "penalty",
                    event_time,
                    event.get("Lap"),
                )
        elif "DRIVE THROUGH PENALTY" in upper:
            for number in numbers:
                self._clear_notice(number, "investigation")
                self._set_notice(
                    number,
                    "penalty",
                    "DRIVE THROUGH",
                    "penalty",
                    event_time,
                    event.get("Lap"),
                )
        elif "STOP AND GO PENALTY" in upper:
            for number in numbers:
                self._clear_notice(number, "investigation")
                self._set_notice(
                    number,
                    "penalty",
                    "STOP & GO",
                    "penalty",
                    event_time,
                    event.get("Lap"),
                )

        if "PENALTY SERVED" in upper:
            for number in numbers:
                self._clear_notice(number, "penalty")
                self._set_notice(
                    number,
                    "penalty_served",
                    "PENALTY SERVED",
                    "muted",
                    event_time,
                    event.get("Lap"),
                    60,
                )
        if "UNDER INVESTIGATION" in upper or "WILL BE INVESTIGATED" in upper:
            for number in numbers:
                self._set_notice(
                    number,
                    "investigation",
                    "INVESTIGATION",
                    "warning",
                    event_time,
                    event.get("Lap"),
                )
        elif "NO FURTHER ACTION" in upper or "NO FURTHER INVESTIGATION" in upper:
            for number in numbers:
                self._clear_notice(number, "investigation")
        elif "NOTED" in upper:
            for number in numbers:
                self._set_notice(
                    number,
                    "noted",
                    "NOTED",
                    "muted",
                    event_time,
                    event.get("Lap"),
                    60,
                )
        if "TIME" in upper and "DELETED" in upper:
            for number in numbers:
                self._set_notice(
                    number,
                    "lap_deleted",
                    "LAP DELETED",
                    "critical",
                    event_time,
                    event.get("Lap"),
                    45,
                )

    @staticmethod
    def _driver_numbers(event: dict[str, Any], message: str) -> list[str]:
        numbers: list[str] = []
        if event.get("RacingNumber") is not None:
            numbers.append(str(event["RacingNumber"]))
        numbers.extend(re.findall(r"\b(\d{1,2})\s+\([A-Z]{3}\)", message))
        return list(dict.fromkeys(numbers))

    def _set_notice(
        self,
        number: str,
        key: str,
        label: str,
        tone: str,
        timestamp: Any,
        lap: Any,
        expires_after_seconds: int | None = None,
    ) -> None:
        driver = self.state["drivers"].setdefault(str(number), {"number": str(number)})
        notices = driver.setdefault("notices", {})
        notice = {
            "label": label,
            "tone": tone,
            "timestamp": timestamp,
            "lap": lap,
        }
        if expires_after_seconds and isinstance(timestamp, str):
            try:
                parsed = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
                notice["expires_at"] = (
                    parsed + timedelta(seconds=expires_after_seconds)
                ).isoformat()
            except ValueError:
                pass
        notices[key] = notice

    def _clear_notice(self, number: str, key: str) -> None:
        driver = self.state["drivers"].setdefault(str(number), {"number": str(number)})
        notices = driver.setdefault("notices", {})
        notices.pop(key, None)

    @staticmethod
    def _microsector_progress(sectors: Any) -> float | None:
        """Estimate lap progress from public mini-sector updates (not GPS)."""
        candidates: list[int] = []
        if not isinstance(sectors, list):
            return None
        offset = 0
        for sector in sectors:
            if not isinstance(sector, dict):
                continue
            segments = sector.get("segments") or []
            for segment_index, status in enumerate(segments):
                if status:
                    candidates.append(offset + segment_index)
            offset += len(segments)
        if not candidates:
            return None
        return round((max(candidates) + 1) / offset, 4) if offset else None

    @staticmethod
    def _merge_sectors(driver: dict[str, Any], update: Any) -> None:
        """Merge full and partial public sector/mini-sector updates."""
        sectors = driver.setdefault("sectors", [])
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
            if sector_index < 0:
                continue
            while len(sectors) <= sector_index:
                sectors.append(
                    {
                        "value": None,
                        "status": 0,
                        "overall_fastest": False,
                        "personal_fastest": False,
                        "segments": [],
                    }
                )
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
                if segment_index >= 0:
                    while len(sector["segments"]) <= segment_index:
                        sector["segments"].append(0)
                    sector["segments"][segment_index] = segment_update["Status"]

    def snapshot(self) -> dict[str, Any]:
        return deepcopy(self.state)
