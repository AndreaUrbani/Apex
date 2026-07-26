from __future__ import annotations

import gzip
import json
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .normalizer import iter_messages


class DemoBuildError(RuntimeError):
    pass


def bundled_demo_context() -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    """Return a self-contained synthetic roster for fresh repository clones."""
    roster = (
        ("16", "LEC", "Charles Leclerc", "Ferrari", "ED1131"),
        ("4", "NOR", "Lando Norris", "McLaren", "F47600"),
        ("63", "RUS", "George Russell", "Mercedes", "00D7B6"),
        ("81", "PIA", "Oscar Piastri", "McLaren", "F47600"),
        ("44", "HAM", "Lewis Hamilton", "Ferrari", "ED1131"),
        ("1", "VER", "Max Verstappen", "Red Bull Racing", "4781D7"),
        ("12", "ANT", "Andrea Kimi Antonelli", "Mercedes", "00D7B6"),
        ("14", "ALO", "Fernando Alonso", "Aston Martin", "229971"),
        ("18", "STR", "Lance Stroll", "Aston Martin", "229971"),
        ("55", "SAI", "Carlos Sainz", "Williams", "1868DB"),
        ("23", "ALB", "Alexander Albon", "Williams", "1868DB"),
        ("10", "GAS", "Pierre Gasly", "Alpine", "00A1E8"),
        ("43", "COL", "Franco Colapinto", "Alpine", "00A1E8"),
        ("27", "HUL", "Nico Hulkenberg", "Audi", "C4C8CE"),
        ("5", "BOR", "Gabriel Bortoleto", "Audi", "C4C8CE"),
        ("31", "OCO", "Esteban Ocon", "Haas F1 Team", "9C9FA2"),
        ("87", "BEA", "Oliver Bearman", "Haas F1 Team", "9C9FA2"),
        ("30", "LAW", "Liam Lawson", "Racing Bulls", "6C98FF"),
        ("41", "LIN", "Arvid Lindblad", "Racing Bulls", "6C98FF"),
        ("11", "PER", "Sergio Perez", "Cadillac", "909090"),
        ("77", "BOT", "Valtteri Bottas", "Cadillac", "909090"),
    )
    drivers = {
        number: {
            "RacingNumber": number,
            "Tla": code,
            "BroadcastName": name.upper(),
            "FullName": name,
            "TeamName": team,
            "TeamColour": color,
            "Line": line,
        }
        for line, (number, code, name, team, color) in enumerate(roster, start=1)
    }
    session = {
        "Type": "Race",
        "Name": "Race",
        "Path": "2030/APEX_Demo_Grand_Prix/2030-01-01_Race/",
        "Meeting": {
            "Name": "Hungarian Grand Prix",
            "OfficialName": "APEX SYNTHETIC DEMO",
            "Location": "Budapest",
            "Country": {"Name": "Hungary", "Code": "HUN"},
            "Circuit": {"Key": 4, "ShortName": "Hungaroring"},
        },
    }
    return session, drivers


def extract_source_context(path: Path) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    """Merge session and driver directory updates from a raw recording."""
    session_info: dict[str, Any] = {}
    drivers: dict[str, dict[str, Any]] = {}
    try:
        with gzip.open(path, "rt", encoding="utf-8") as handle:
            for line in handle:
                if not line.strip():
                    continue
                envelope = json.loads(line)
                for topic, payload, _ in iter_messages(envelope.get("batch") or {}):
                    if topic == "SessionInfo" and isinstance(payload, dict):
                        session_info.update(payload)
                    elif topic == "DriverList" and isinstance(payload, dict):
                        for number, driver in payload.items():
                            if isinstance(driver, dict):
                                drivers.setdefault(str(number), {}).update(driver)
    except (OSError, EOFError, json.JSONDecodeError) as error:
        raise DemoBuildError(f"Cannot read {path}: {error}") from error
    return session_info, drivers


def select_latest_source(recording_dir: Path) -> Path:
    """Select the newest recording with a full roster, circuit and Leclerc."""
    for path in sorted(
        recording_dir.glob("*.ndjson.gz"),
        key=lambda candidate: candidate.stat().st_mtime,
        reverse=True,
    ):
        if path.name.startswith("demo-"):
            continue
        try:
            session_info, drivers = extract_source_context(path)
        except DemoBuildError:
            continue
        meeting = session_info.get("Meeting") or {}
        usable = [
            driver
            for number, driver in drivers.items()
            if number.isdigit() and driver.get("Tla")
        ]
        if (
            len(usable) >= 18
            and meeting.get("Circuit")
            and any(driver.get("Tla") == "LEC" for driver in usable)
        ):
            return path
    raise DemoBuildError(
        "No optional recording contains a complete driver directory, circuit "
        "metadata, and Charles Leclerc."
    )


def _seconds(value: str) -> float:
    minutes, seconds = value.split(":")
    return int(minutes) * 60 + float(seconds)


def _lap_time(value: float) -> str:
    minutes = int(value // 60)
    seconds = value - minutes * 60
    return f"{minutes}:{seconds:06.3f}"


def _sector_time(value: float) -> str:
    return f"{value:.3f}"


def _promote(order: list[str], number: str, position: int) -> list[str]:
    updated = [item for item in order if item != number]
    updated.insert(max(0, min(position - 1, len(updated))), number)
    return updated


def _segment_sizes(circuit_length_m: int | float | None) -> tuple[int, int, int]:
    length = float(circuit_length_m or 4400)
    total = max(18, min(30, round(length / 200)))
    first = max(5, round(total * 0.32))
    second = max(6, round(total * 0.38))
    return first, second, max(5, total - first - second)


def _grid(drivers: dict[str, dict[str, Any]]) -> tuple[list[str], str]:
    usable = [
        (number, driver)
        for number, driver in drivers.items()
        if number.isdigit() and driver.get("Tla")
    ]
    usable.sort(
        key=lambda item: (
            int(item[1].get("Line") or 999),
            int(item[0]),
        )
    )
    if len(usable) < 18:
        raise DemoBuildError("The selected driver directory is incomplete.")
    leclerc = next(
        (number for number, driver in usable if driver.get("Tla") == "LEC"),
        None,
    )
    if leclerc is None:
        raise DemoBuildError("Charles Leclerc is missing from the selected roster.")
    order = [number for number, _ in usable]
    return _promote(order, leclerc, 4), leclerc


class _Timeline:
    def __init__(self, base: datetime):
        self.base = base
        self.envelopes: list[dict[str, Any]] = []

    def add(self, offset: float, topics: dict[str, Any], initial: bool = False) -> None:
        timestamp = (
            datetime.min + timedelta(seconds=offset)
        ).time().isoformat(timespec="milliseconds")
        if initial:
            batch = {"R": topics}
        else:
            batch = {
                "M": [
                    {
                        "H": "Streaming",
                        "M": "feed",
                        "A": [topic, payload, timestamp],
                    }
                    for topic, payload in topics.items()
                ]
            }
        self.envelopes.append(
            {
                "sequence": len(self.envelopes) + 1,
                "received_at": (self.base + timedelta(seconds=offset)).isoformat(),
                "batch": batch,
            }
        )


def build_demo_envelopes(
    session_info: dict[str, Any],
    driver_list: dict[str, dict[str, Any]],
    *,
    circuit_length_m: int | float | None = None,
) -> list[dict[str, Any]]:
    """Build a deterministic, synthetic ten-lap race through public feed topics."""
    order, leclerc = _grid(driver_list)
    directory = {
        number: deepcopy(driver_list[number])
        for number in order
    }
    for line, number in enumerate(order, start=1):
        directory[number]["Line"] = line

    source_meeting = deepcopy(session_info.get("Meeting") or {})
    source_name = (
        source_meeting.get("Name")
        or source_meeting.get("OfficialName")
        or "Current Circuit"
    )
    source_meeting["Name"] = f"{source_name} · DEMO"
    source_meeting["OfficialName"] = "APEX SYNTHETIC 10-LAP DEMO"
    start = datetime(2030, 1, 1, 14, 0, tzinfo=timezone.utc)
    synthetic_session = deepcopy(session_info)
    synthetic_session.update(
        {
            "Meeting": source_meeting,
            "Key": "apex-demo",
            "Type": "Race",
            "Name": "Race",
            "Year": 2030,
            "StartDate": "2030-01-01T14:00:00",
            "EndDate": "2030-01-01T15:00:00",
            "Path": "2030/APEX_Demo_Grand_Prix/2030-01-01_Race/",
            "SessionStatus": "Inactive",
        }
    )

    sizes = _segment_sizes(circuit_length_m)
    best_laps: dict[str, str] = {}
    pit_stops = {number: 0 for number in order}
    retiree = order[-1]
    mechanical = order[-2]
    penalty = next(
        (
            number
            for number in order
            if directory[number].get("Tla") in {"HUL", "OCO", "GAS"}
        ),
        order[len(order) // 2],
    )
    warning = order[max(5, len(order) // 3)]
    blue = order[-3]

    def positions(lap: int) -> list[str]:
        current = list(order)
        if lap >= 2:
            current = _promote(current, leclerc, 3)
        if lap >= 4:
            current = _promote(current, leclerc, 2)
        if lap >= 9:
            current = _promote(current, leclerc, 1)
        return current

    def initial_timing() -> dict[str, Any]:
        return {
            "Lines": {
                number: {
                    "Position": str(index),
                    "GapToLeader": "LEADER" if index == 1 else None,
                    "IntervalToPositionAhead": None,
                    "NumberOfLaps": 0,
                    "NumberOfPitStops": 0,
                    "Sectors": [
                        {
                            "Segments": [
                                {"Status": 0}
                                for _ in range(size)
                            ]
                        }
                        for size in sizes
                    ],
                }
                for index, number in enumerate(order, start=1)
            }
        }

    def stint_data(lap: int, current_order: list[str]) -> dict[str, Any]:
        lines: dict[str, Any] = {}
        for index, number in enumerate(current_order):
            stopped = number == retiree and lap >= 3
            if lap == 4 and index % 2 == 0 and not stopped:
                pit_stops[number] = max(1, pit_stops[number])
            if lap == 5 and index % 2 == 1 and not stopped:
                pit_stops[number] = max(1, pit_stops[number])
            if lap >= 8:
                compound = "INTERMEDIATE"
                age = lap - 7
            elif pit_stops[number]:
                compound = "MEDIUM"
                age = max(1, lap - (4 if index % 2 == 0 else 5) + 1)
            else:
                compound = "SOFT"
                age = lap
            lines[number] = {
                "Stints": {
                    "0": {
                        "Compound": compound,
                        "TotalLaps": age,
                        "New": "true" if age == 1 else "false",
                    }
                }
            }
        return {"Lines": lines}

    def timing_data(lap: int) -> dict[str, Any]:
        current_order = positions(lap)
        active_order = [number for number in current_order if number != retiree]
        if retiree in current_order:
            active_order.append(retiree)
        sector_fastest = [
            active_order[(lap + index) % min(6, len(active_order))]
            for index in range(3)
        ]
        overall_fastest = leclerc if lap in {9, 10} else sector_fastest[lap % 3]
        lines: dict[str, Any] = {}
        for index, number in enumerate(active_order, start=1):
            neutralised = lap in {4, 6, 8}
            stopped = number == retiree and lap >= 3
            base_seconds = (
                77.7
                + index * 0.12
                - lap * 0.14
                + ((int(number) * 7 + lap * 3) % 9) * 0.017
            )
            if neutralised:
                base_seconds += {4: 28.0, 6: 17.0, 8: 40.0}[lap]
            if number == overall_fastest and not neutralised:
                base_seconds -= 0.9
            if stopped:
                base_seconds += 52
            last_lap = _lap_time(base_seconds)
            if not stopped and (
                number not in best_laps
                or _seconds(last_lap) < _seconds(best_laps[number])
            ):
                best_laps[number] = last_lap
            sector_values = (
                base_seconds * 0.325,
                base_seconds * 0.385,
                base_seconds * 0.29,
            )
            sectors: list[dict[str, Any]] = []
            for sector_index, size in enumerate(sizes):
                sector_is_fastest = (
                    number == sector_fastest[sector_index] and not neutralised
                )
                personal = not neutralised and (lap + index + sector_index) % 3 != 0
                segments: list[dict[str, int]] = []
                for segment_index in range(size):
                    status = 0
                    if stopped and segment_index > size // 2:
                        status = 0
                    elif lap == 3 and sector_index == 1:
                        status = 2049
                    elif sector_is_fastest:
                        status = 2064
                    elif personal:
                        status = 2048
                    elif segment_index % 4 == 0:
                        status = 2052
                    segments.append({"Status": status})
                sectors.append(
                    {
                        "Value": _sector_time(sector_values[sector_index]),
                        "OverallFastest": sector_is_fastest,
                        "PersonalFastest": personal,
                        "Segments": segments,
                    }
                )
            gap = (
                "LEADER"
                if index == 1
                else f"+{index * (0.72 if lap == 4 else 1.34) + lap * 0.08:.3f}"
            )
            lines[number] = {
                "Position": str(index),
                "GapToLeader": gap,
                "IntervalToPositionAhead": {
                    "Value": "—" if index == 1 else f"+{0.45 + index * 0.11:.3f}",
                    "Catching": (index + lap) % 2 == 0,
                },
                "LastLapTime": {
                    "Value": last_lap,
                    "OverallFastest": number == overall_fastest and not neutralised,
                    "PersonalFastest": not neutralised,
                },
                "BestLapTime": {"Value": best_laps.get(number)},
                "NumberOfLaps": max(0, lap - (1 if stopped else 0)),
                "NumberOfPitStops": pit_stops[number],
                "InPit": (
                    (lap == 4 and index % 2 == 0)
                    or (lap == 5 and index % 2 == 1)
                )
                and not stopped,
                "PitOut": lap == 5 and index % 2 == 0 and not stopped,
                "Stopped": stopped and lap == 3,
                "Retired": stopped and lap >= 4,
                "Sectors": sectors,
            }
        return {"Lines": lines}

    def race_control(offset: float, *messages: dict[str, Any]) -> dict[str, Any]:
        values = {}
        for index, message in enumerate(messages):
            event = deepcopy(message)
            event.setdefault(
                "Utc",
                (start + timedelta(seconds=offset + index * 0.1)).isoformat(),
            )
            values[str(index)] = event
        return {"Messages": values}

    timeline = _Timeline(start)
    timeline.add(
        0,
        {
            "SessionInfo": synthetic_session,
            "SessionStatus": {"Status": "Inactive"},
            "LapCount": {"CurrentLap": 0, "TotalLaps": 10},
            "TrackStatus": {"Status": "1", "Message": "AllClear"},
            "DriverList": directory,
            "TimingData": initial_timing(),
            "TimingAppData": stint_data(0, order),
            "WeatherData": {
                "AirTemp": "24.0",
                "TrackTemp": "39.0",
                "Rainfall": "0",
                "Humidity": "48.0",
                "Pressure": "986.0",
                "WindSpeed": "2.1",
                "WindDirection": "185",
            },
        },
        initial=True,
    )
    timeline.add(
        2,
        {
            "RaceControlMessages": race_control(
                2,
                {
                    "Category": "Other",
                    "Message": "FORMATION LAP",
                },
                {
                    "Category": "Other",
                    "Message": "PIT LANE OPEN",
                },
            )
        },
    )

    lap_offsets = {1: 4, 2: 9, 3: 15, 4: 22, 5: 29, 6: 36, 7: 43, 8: 49, 9: 56, 10: 63}
    for lap, offset in lap_offsets.items():
        if lap == 1:
            timeline.add(
                offset,
                {
                    "SessionStatus": {"Status": "Started"},
                    "LapCount": {"CurrentLap": lap, "TotalLaps": 10},
                    "TrackStatus": {"Status": "1", "Message": "AllClear"},
                    "TimingData": timing_data(lap),
                    "TimingAppData": stint_data(lap, positions(lap)),
                },
            )
        elif lap == 2:
            timeline.add(
                offset,
                {
                    "LapCount": {"CurrentLap": lap, "TotalLaps": 10},
                    "RaceControlMessages": race_control(
                        offset,
                        {
                            "Category": "Drs",
                            "Status": "ENABLED",
                            "Message": "DRS ENABLED",
                        },
                    ),
                    "TimingData": timing_data(lap),
                    "TimingAppData": stint_data(lap, positions(lap)),
                },
            )
        elif lap == 3:
            timeline.add(
                offset - 1,
                {
                    "TrackStatus": {"Status": "2", "Message": "Yellow"},
                    "RaceControlMessages": race_control(
                        offset - 1,
                        {
                            "Lap": lap,
                            "Category": "Flag",
                            "Flag": "DOUBLE YELLOW",
                            "Scope": "Sector",
                            "Sector": 2,
                            "Message": "DOUBLE YELLOW IN TRACK SECTOR 2",
                        },
                        {
                            "Lap": lap,
                            "Category": "Drs",
                            "Status": "DISABLED",
                            "Message": "DRS DISABLED",
                        },
                        {
                            "Lap": lap,
                            "Category": "Other",
                            "RacingNumber": penalty,
                            "Message": (
                                f"CAR {penalty} "
                                f"({directory[penalty]['Tla']}) UNDER INVESTIGATION"
                            ),
                        },
                    ),
                },
            )
            timeline.add(
                offset,
                {
                    "LapCount": {"CurrentLap": lap, "TotalLaps": 10},
                    "TimingData": timing_data(lap),
                    "TimingAppData": stint_data(lap, positions(lap)),
                },
            )
            timeline.add(
                offset + 3,
                {
                    "TrackStatus": {"Status": "1", "Message": "AllClear"},
                    "RaceControlMessages": race_control(
                        offset + 3,
                        {
                            "Lap": lap,
                            "Category": "Flag",
                            "Flag": "CLEAR",
                            "Scope": "Sector",
                            "Sector": 2,
                            "Message": "TRACK CLEAR IN SECTOR 2",
                        },
                    ),
                },
            )
        elif lap == 4:
            timeline.add(
                offset - 2,
                {
                    "TrackStatus": {"Status": "4", "Message": "SCDeployed"},
                    "RaceControlMessages": race_control(
                        offset - 2,
                        {
                            "Lap": lap,
                            "Category": "SafetyCar",
                            "Message": "SAFETY CAR DEPLOYED",
                        },
                        {
                            "Lap": lap,
                            "Category": "Other",
                            "Message": "PIT EXIT CLOSED",
                        },
                    ),
                },
            )
            timeline.add(
                offset,
                {
                    "LapCount": {"CurrentLap": lap, "TotalLaps": 10},
                    "TimingData": timing_data(lap),
                    "TimingAppData": stint_data(lap, positions(lap)),
                },
            )
            timeline.add(
                offset + 3,
                {
                    "RaceControlMessages": race_control(
                        offset + 3,
                        {
                            "Lap": lap,
                            "Category": "Other",
                            "Message": "PIT LANE OPEN",
                        },
                        {
                            "Lap": lap,
                            "Category": "SafetyCar",
                            "Message": "SAFETY CAR IN THIS LAP",
                        },
                    )
                },
            )
        elif lap == 5:
            timeline.add(
                offset - 1,
                {
                    "TrackStatus": {"Status": "1", "Message": "AllClear"},
                    "RaceControlMessages": race_control(
                        offset - 1,
                        {
                            "Lap": lap,
                            "Category": "Other",
                            "Message": "GREEN FLAG - RACE RESTART",
                        },
                    ),
                },
            )
            timeline.add(
                offset,
                {
                    "LapCount": {"CurrentLap": lap, "TotalLaps": 10},
                    "TimingData": timing_data(lap),
                    "TimingAppData": stint_data(lap, positions(lap)),
                },
            )
        elif lap == 6:
            timeline.add(
                offset - 1,
                {
                    "TrackStatus": {"Status": "6", "Message": "VSCDeployed"},
                    "RaceControlMessages": race_control(
                        offset - 1,
                        {
                            "Lap": lap,
                            "Category": "SafetyCar",
                            "Message": "VIRTUAL SAFETY CAR DEPLOYED",
                        },
                        {
                            "Lap": lap,
                            "Category": "Flag",
                            "Flag": "BLUE",
                            "Scope": "Driver",
                            "RacingNumber": blue,
                            "Message": (
                                f"WAVED BLUE FLAG FOR CAR {blue} "
                                f"({directory[blue]['Tla']})"
                            ),
                        },
                        {
                            "Lap": lap,
                            "Category": "Other",
                            "RacingNumber": penalty,
                            "Message": (
                                f"FIA STEWARDS: 5 SECOND TIME PENALTY FOR CAR "
                                f"{penalty} ({directory[penalty]['Tla']})"
                            ),
                        },
                        {
                            "Lap": lap,
                            "Category": "Other",
                            "RacingNumber": warning,
                            "Message": (
                                f"CAR {warning} ({directory[warning]['Tla']}) "
                                "TIME 1:18.000 DELETED - TRACK LIMITS"
                            ),
                        },
                        {
                            "Lap": lap,
                            "Category": "Flag",
                            "Flag": "BLACK AND WHITE",
                            "Scope": "Driver",
                            "RacingNumber": warning,
                            "Message": (
                                f"BLACK AND WHITE FLAG FOR CAR {warning} "
                                f"({directory[warning]['Tla']})"
                            ),
                        },
                    ),
                },
            )
            timeline.add(
                offset,
                {
                    "LapCount": {"CurrentLap": lap, "TotalLaps": 10},
                    "TimingData": timing_data(lap),
                    "TimingAppData": stint_data(lap, positions(lap)),
                },
            )
        elif lap == 7:
            timeline.add(
                offset - 2,
                {
                    "TrackStatus": {"Status": "7", "Message": "VSCEnding"},
                    "RaceControlMessages": race_control(
                        offset - 2,
                        {
                            "Lap": lap,
                            "Category": "SafetyCar",
                            "Message": "VSC ENDING",
                        },
                        {
                            "Lap": lap,
                            "Category": "Other",
                            "RacingNumber": penalty,
                            "Message": (
                                f"CAR {penalty} ({directory[penalty]['Tla']}) "
                                "PENALTY SERVED"
                            ),
                        },
                        {
                            "Lap": lap,
                            "Category": "Flag",
                            "Flag": "BLACK AND ORANGE",
                            "Scope": "Driver",
                            "RacingNumber": mechanical,
                            "Message": (
                                f"BLACK AND ORANGE MECHANICAL FLAG FOR CAR "
                                f"{mechanical} ({directory[mechanical]['Tla']})"
                            ),
                        },
                    ),
                },
            )
            timeline.add(
                offset,
                {
                    "TrackStatus": {"Status": "1", "Message": "AllClear"},
                    "LapCount": {"CurrentLap": lap, "TotalLaps": 10},
                    "TimingData": timing_data(lap),
                    "TimingAppData": stint_data(lap, positions(lap)),
                    "RaceControlMessages": race_control(
                        offset,
                        {
                            "Lap": lap,
                            "Category": "Drs",
                            "Status": "ENABLED",
                            "Message": "DRS ENABLED",
                        },
                    ),
                },
            )
        elif lap == 8:
            timeline.add(
                offset - 2,
                {
                    "TrackStatus": {"Status": "5", "Message": "Red"},
                    "RaceControlMessages": race_control(
                        offset - 2,
                        {
                            "Lap": lap,
                            "Category": "Flag",
                            "Flag": "RED",
                            "Scope": "Track",
                            "Message": "RED FLAG",
                        },
                        {
                            "Lap": lap,
                            "Category": "Other",
                            "Message": "RACE SUSPENDED",
                        },
                    ),
                    "WeatherData": {
                        "Rainfall": "1",
                        "AirTemp": "22.8",
                        "TrackTemp": "31.0",
                        "Humidity": "71.0",
                    },
                },
            )
            timeline.add(
                offset,
                {
                    "LapCount": {"CurrentLap": lap, "TotalLaps": 10},
                    "TimingData": timing_data(lap),
                    "TimingAppData": stint_data(lap, positions(lap)),
                },
            )
            timeline.add(
                offset + 3,
                {
                    "RaceControlMessages": race_control(
                        offset + 3,
                        {
                            "Lap": lap,
                            "Category": "Other",
                            "Message": "RACE WILL RESUME",
                        },
                        {
                            "Lap": lap,
                            "Category": "Other",
                            "Message": "PIT LANE WILL OPEN",
                        },
                    )
                },
            )
        elif lap == 9:
            timeline.add(
                offset,
                {
                    "TrackStatus": {"Status": "1", "Message": "AllClear"},
                    "LapCount": {"CurrentLap": lap, "TotalLaps": 10},
                    "TimingData": timing_data(lap),
                    "TimingAppData": stint_data(lap, positions(lap)),
                    "RaceControlMessages": race_control(
                        offset,
                        {
                            "Lap": lap,
                            "Category": "Other",
                            "Message": "GREEN FLAG - RACE RESTART",
                        },
                    ),
                },
            )
        elif lap == 10:
            timeline.add(
                offset,
                {
                    "LapCount": {"CurrentLap": lap, "TotalLaps": 10},
                    "TimingData": timing_data(lap),
                    "TimingAppData": stint_data(lap, positions(lap)),
                    "RaceControlMessages": race_control(
                        offset,
                        {
                            "Lap": lap,
                            "Category": "Flag",
                            "Flag": "CHEQUERED",
                            "Scope": "Track",
                            "Message": "CHEQUERED FLAG",
                        },
                    ),
                },
            )

    timeline.add(
        67,
        {
            "SessionStatus": {"Status": "Finished"},
            "TrackStatus": {"Status": "1", "Message": "AllClear"},
            "RaceControlMessages": race_control(
                67,
                {
                    "Lap": 10,
                    "Category": "Other",
                    "Message": "RACE FINISHED - CHARLES LECLERC WINS",
                },
            ),
        },
    )
    return timeline.envelopes


def write_demo(path: Path, envelopes: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(path, "wt", encoding="utf-8") as handle:
        for envelope in envelopes:
            handle.write(json.dumps(envelope, separators=(",", ":")) + "\n")
