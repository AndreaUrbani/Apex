import asyncio
import gzip
import json
from datetime import datetime, timedelta, timezone

import pytest

from collector.buffer import DelayBuffer
from collector.config import Settings
from collector.diagnostics import DiagnosticsLog
from collector.normalizer import StateNormalizer
from collector.recorder import RawRecorder
from collector.service import TimingService
from collector.source import RECORD_SEPARATOR, iter_core_batches


def test_delay_buffer_returns_consistent_past_snapshot():
    buffer = DelayBuffer(retention_seconds=60)
    now = datetime.now(timezone.utc)
    buffer.append({"lap": 10}, now - timedelta(seconds=30))
    buffer.append({"lap": 11}, now - timedelta(seconds=20))
    buffer.append({"lap": 12}, now - timedelta(seconds=10))

    assert buffer.at_delay(15, now) == {"lap": 11}
    assert buffer.at_delay(35, now) is None


def test_normalizer_merges_partial_timing_updates():
    normalizer = StateNormalizer()
    normalizer.apply(
        {
            "R": {
                "SessionInfo": {"Type": "Race", "Name": "Race"},
                "LapCount": {"CurrentLap": 24, "TotalLaps": 70},
            }
        }
    )
    normalizer.apply(
        {
            "M": [
                {
                    "A": [
                        "TimingData",
                        {"Lines": {"4": {"Position": "1", "GapToLeader": {"Value": "LEADER"}}}},
                        "00:38:02.000",
                    ]
                }
            ]
        }
    )
    normalizer.apply(
        {
            "M": [
                {
                    "A": [
                        "TimingData",
                        {"Lines": {"4": {"Sectors": {"0": {"Value": "31.100"}}}}},
                    ]
                }
            ]
        }
    )

    state = normalizer.snapshot()
    assert state["session"]["lap"] == 24
    assert state["drivers"]["4"]["position"] == "1"
    assert state["drivers"]["4"]["gap"] == "LEADER"
    assert state["drivers"]["4"]["sectors"][0]["value"] == "31.100"


def test_normalizer_preserves_full_microsectors_across_partial_updates():
    normalizer = StateNormalizer()
    normalizer.apply(
        {
            "R": {
                "SessionInfo": {"Type": "Race", "Name": "Race"},
                "TimingData": {
                    "Lines": {
                        "4": {
                            "Sectors": [
                                {
                                    "Value": "28.221",
                                    "PersonalFastest": True,
                                    "Segments": [
                                        {"Status": 2048},
                                        {"Status": 2049},
                                        {"Status": 0},
                                    ],
                                },
                                {"Segments": [{"Status": 2064}]},
                                {},
                            ]
                        }
                    }
                }
            }
        }
    )
    normalizer.apply(
        {
            "M": [
                {
                    "A": [
                        "TimingData",
                        {
                            "Lines": {
                                "4": {
                                    "Sectors": {
                                        "0": {
                                            "Segments": {"2": {"Status": 2048}}
                                        },
                                        "1": {
                                            "Value": "28.834",
                                            "OverallFastest": True,
                                        },
                                    }
                                }
                            }
                        },
                    ]
                }
            ]
        }
    )

    sectors = normalizer.snapshot()["drivers"]["4"]["sectors"]
    assert sectors[0]["value"] == "28.221"
    assert sectors[0]["personal_fastest"] is True
    assert sectors[0]["segments"][:3] == [2048, 2049, 2048]
    assert sectors[1]["value"] == "28.834"
    assert sectors[1]["overall_fastest"] is True
    assert sectors[1]["segments"][0] == 2064
    assert len(sectors[0]["segments"]) == 7
    assert len(sectors[1]["segments"]) == 9
    assert len(sectors[2]["segments"]) == 6


def test_weather_updates_are_merged_instead_of_erased():
    normalizer = StateNormalizer()
    normalizer.apply(
        {
            "R": {
                "SessionInfo": {"Type": "Race", "Name": "Race"},
                "WeatherData": {
                    "AirTemp": "24.0",
                    "TrackTemp": "53.0",
                    "Pressure": "986.0",
                }
            }
        }
    )
    normalizer.apply({"M": [{"A": ["WeatherData", {"Humidity": "29.2"}]}]})

    assert normalizer.snapshot()["weather"] == {
        "air_temp": "24.0",
        "track_temp": "53.0",
        "pressure": "986.0",
        "humidity": "29.2",
    }


def test_partial_driver_directory_updates_preserve_identity():
    normalizer = StateNormalizer()
    normalizer.apply(
        {
            "R": {
                "SessionInfo": {"Type": "Race", "Name": "Race"},
                "DriverList": {
                    "44": {
                        "Tla": "HAM",
                        "TeamName": "Ferrari",
                        "TeamColour": "E80020",
                    }
                }
            }
        }
    )
    normalizer.apply({"M": [{"A": ["DriverList", {"44": {"RacingNumber": "44"}}]}]})

    assert normalizer.snapshot()["drivers"]["44"] == {
        "number": "44",
        "code": "HAM",
        "team": "Ferrari",
        "team_color": "#E80020",
    }


def test_raw_recorder_writes_gzipped_ndjson(tmp_path):
    recorder = RawRecorder(tmp_path)
    path = recorder.start()
    recorder.write({"R": {"LapCount": {"CurrentLap": 1}}})
    recorder.close()

    with gzip.open(path, "rt", encoding="utf-8") as handle:
        envelope = json.loads(handle.readline())
    assert envelope["sequence"] == 1
    assert envelope["batch"]["R"]["LapCount"]["CurrentLap"] == 1


def test_diagnostics_log_persists_events_and_shareable_report(tmp_path):
    diagnostics = DiagnosticsLog(tmp_path / "diagnostics")
    event_path = diagnostics.start("replay")
    diagnostics.record(
        "warning",
        "FEED_STALE_WARNING",
        "No timing update received",
        {"stale_for_seconds": 12},
    )
    report = diagnostics.build_report(
        {
            "connection": {"status": "stale", "message_count": 42},
            "recorder": {"active": True, "file": "recording.ndjson.gz"},
            "session": {"meeting": "Hungarian Grand Prix", "lap": 20},
            "drivers": {"44": {"code": "HAM"}},
            "topics": {"TimingData": 10},
            "race_control": [],
        },
        mode="replay",
        feed_health="warning",
        stale_for_seconds=12,
    )
    report_path = diagnostics.write_report(report)
    diagnostics.close()

    events = [
        json.loads(line)
        for line in event_path.read_text(encoding="utf-8").splitlines()
    ]
    saved_report = json.loads(report_path.read_text(encoding="utf-8"))
    assert [event["code"] for event in events] == [
        "SYSTEM_STARTED",
        "FEED_STALE_WARNING",
    ]
    assert saved_report["health"]["feed"] == "warning"
    assert saved_report["data"]["driver_count"] == 1
    assert saved_report["race"]["display_policy"] == "LOCKED_UNTIL_RACE"
    assert saved_report["recent_events"][-1]["details"]["stale_for_seconds"] == 12


def test_diagnostic_report_includes_race_state_and_driver_notices(tmp_path):
    diagnostics = DiagnosticsLog(tmp_path / "diagnostics")
    diagnostics.start("replay")
    report = diagnostics.build_report(
        {
            "connection": {"status": "replay", "message_count": 42},
            "recorder": {"active": True, "file": "recording.ndjson.gz"},
            "session": {
                "meeting": "Hungarian Grand Prix",
                "name": "Race",
                "type": "Race",
                "status": "Started",
                "is_race": True,
                "lap": 20,
                "total_laps": 70,
                "track_status": "AllClear",
                "track_status_code": "1",
            },
            "race": {
                "phase": "green",
                "label": "GREEN FLAG",
                "tone": "green",
                "drs": "enabled",
                "pit_lane": "open",
                "yellow_sectors": [],
                "chequered": False,
            },
            "drivers": {
                "27": {
                    "code": "HUL",
                    "notices": {
                        "penalty": {"label": "5S PENALTY"},
                        "blue": {"label": "BLUE FLAG"},
                    },
                }
            },
            "topics": {"TimingData": 10},
            "race_control": [],
        },
        mode="replay",
        feed_health="healthy",
        stale_for_seconds=0,
    )
    diagnostics.close()

    assert report["session"]["is_race"] is True
    assert report["race"]["phase"] == "green"
    assert report["race"]["display_policy"] == "RACE_ENABLED"
    assert report["data"]["active_driver_notices"] == {
        "5S PENALTY": 1,
        "BLUE FLAG": 1,
    }


def test_watchdog_records_stale_feed_and_recovery(tmp_path):
    async def scenario():
        service = TimingService(
            Settings(
                recording_dir=tmp_path / "recordings",
                diagnostics_dir=tmp_path / "diagnostics",
                enable_live_source=False,
                stale_warning_seconds=2,
                stale_critical_seconds=5,
            )
        )
        await service.start()
        now = datetime.now(timezone.utc)
        service._source_connected_at = now - timedelta(seconds=6)

        await service.evaluate_feed_health(now)
        assert service.diagnostics_summary()["health"] == "critical"
        assert service.normalizer.state["connection"]["status"] == "stale"

        await service.ingest({"R": {"Heartbeat": {"Utc": now.isoformat()}}})
        assert service.diagnostics_summary()["health"] == "healthy"
        assert service.normalizer.state["connection"]["status"] == "live"
        codes = [event["code"] for event in service.diagnostics.events]
        assert "FEED_STALE_CRITICAL" in codes
        assert "FEED_RECOVERED" in codes
        await service.stop()

    asyncio.run(scenario())


def test_signalr_core_frames_are_translated_for_the_normalizer():
    completion = {
        "type": 3,
        "invocationId": "0",
        "result": {"LapCount": {"CurrentLap": 5, "TotalLaps": 70}},
    }
    update = {
        "type": 1,
        "target": "feed",
        "arguments": [
            "TimingData",
            {"Lines": {"4": {"Position": "1"}}},
            "2026-07-25T14:57:05Z",
        ],
    }
    raw = (
        json.dumps(completion)
        + RECORD_SEPARATOR
        + json.dumps(update)
        + RECORD_SEPARATOR
    )

    batches = list(iter_core_batches(raw))

    assert batches[0]["R"]["LapCount"]["CurrentLap"] == 5
    assert batches[1]["M"][0]["A"][0] == "TimingData"
    assert batches[1]["M"][0]["A"][1]["Lines"]["4"]["Position"] == "1"


def test_public_microsectors_produce_an_estimated_track_progress():
    normalizer = StateNormalizer()
    normalizer.apply(
        {
            "R": {"SessionInfo": {"Type": "Race", "Name": "Race"}},
            "M": [
                {
                    "A": [
                        "TimingData",
                        {
                            "Lines": {
                                "4": {
                                    "Sectors": {
                                        "1": {"Segments": {"2": {"Status": 2064}}}
                                    }
                                }
                            }
                        },
                    ]
                }
            ]
        }
    )

    assert normalizer.snapshot()["drivers"]["4"]["progress"] == pytest.approx(10 / 22, abs=0.0001)


def test_non_race_sessions_are_locked_and_timing_is_not_ingested():
    normalizer = StateNormalizer()
    normalizer.apply(
        {
            "R": {
                "SessionInfo": {
                    "Type": "Qualifying",
                    "Name": "Qualifying",
                    "Meeting": {"Name": "Hungarian Grand Prix"},
                },
                "DriverList": {
                    "44": {
                        "Tla": "HAM",
                        "TeamName": "Ferrari",
                        "TeamColour": "E80020",
                    }
                },
                "TimingData": {
                    "Lines": {"44": {"Position": "1", "GapToLeader": ""}}
                },
                "WeatherData": {"AirTemp": "22.0"},
                "RaceControlMessages": {
                    "Messages": {
                        "0": {
                            "Utc": "2026-07-25T14:00:00Z",
                            "Category": "Other",
                            "Message": "PIT EXIT OPEN",
                        }
                    }
                },
            }
        }
    )

    state = normalizer.snapshot()
    assert state["session"]["is_race"] is False
    assert state["race"]["phase"] == "locked"
    assert state["race"]["label"] == "RACE MODE ONLY"
    assert "44" not in state["drivers"]
    assert state["weather"] == {}
    assert state["race_control"] == []
    assert state["race"]["pit_lane"] == "unknown"


def test_race_identity_is_resolved_before_driver_and_timing_topics():
    normalizer = StateNormalizer()
    normalizer.apply(
        {
            "R": {
                "DriverList": {"4": {"Tla": "NOR", "TeamName": "McLaren"}},
                "TimingData": {"Lines": {"4": {"Position": "1"}}},
                "SessionInfo": {"Type": "Race", "Name": "Race"},
            }
        }
    )

    state = normalizer.snapshot()
    assert state["session"]["is_race"] is True
    assert state["drivers"]["4"]["code"] == "NOR"
    assert state["drivers"]["4"]["position"] == "1"


@pytest.mark.parametrize(
    ("code", "phase", "label"),
    [
        ("1", "green", "GREEN FLAG"),
        ("2", "yellow", "YELLOW FLAG"),
        ("4", "safety_car", "SAFETY CAR"),
        ("5", "red_flag", "RED FLAG"),
        ("6", "vsc", "VIRTUAL SAFETY CAR"),
        ("7", "vsc_ending", "VSC ENDING"),
    ],
)
def test_every_known_track_status_has_a_race_phase(code, phase, label):
    normalizer = StateNormalizer()
    normalizer.apply(
        {
            "R": {
                "SessionInfo": {"Type": "Race", "Name": "Race"},
                "SessionStatus": {"Status": "Started"},
                "LapCount": {"CurrentLap": 12, "TotalLaps": 70},
                "TrackStatus": {"Status": code},
            }
        }
    )

    race = normalizer.snapshot()["race"]
    assert race["phase"] == phase
    assert race["label"] == label


def test_race_control_updates_global_tags_and_driver_notices():
    normalizer = StateNormalizer()
    normalizer.apply(
        {
            "R": {
                "SessionInfo": {"Type": "Race", "Name": "Race"},
                "SessionStatus": {"Status": "Started"},
                "LapCount": {"CurrentLap": 20, "TotalLaps": 70},
                "TimingData": {
                    "Lines": {
                        "27": {
                            "Position": "10",
                            "GapToLeader": "1L",
                            "IntervalToPositionAhead": {
                                "Value": "+1.200",
                                "Catching": True,
                            },
                            "LastLapTime": {
                                "Value": "1:21.000",
                                "OverallFastest": True,
                                "PersonalFastest": True,
                            },
                        }
                    }
                },
            }
        }
    )
    normalizer.apply(
        {
            "M": [
                {
                    "A": [
                        "RaceControlMessages",
                        {
                            "Messages": [
                                {
                                    "Utc": "2026-07-26T13:20:00Z",
                                    "Category": "Drs",
                                    "Status": "DISABLED",
                                    "Message": "DRS DISABLED",
                                },
                                {
                                    "Utc": "2026-07-26T13:20:01Z",
                                    "Category": "Other",
                                    "Message": "PIT EXIT CLOSED",
                                },
                                {
                                    "Utc": "2026-07-26T13:20:02Z",
                                    "Category": "Flag",
                                    "Flag": "DOUBLE YELLOW",
                                    "Scope": "Sector",
                                    "Sector": 8,
                                    "Message": "DOUBLE YELLOW IN TRACK SECTOR 8",
                                },
                                {
                                    "Utc": "2026-07-26T13:20:03Z",
                                    "Lap": 20,
                                    "Category": "Flag",
                                    "Flag": "BLUE",
                                    "Scope": "Driver",
                                    "RacingNumber": "27",
                                    "Message": "WAVED BLUE FLAG FOR CAR 27 (HUL)",
                                },
                                {
                                    "Utc": "2026-07-26T13:20:04Z",
                                    "Lap": 20,
                                    "Category": "Other",
                                    "Message": "FIA STEWARDS: 5 SECOND TIME PENALTY FOR CAR 27 (HUL)",
                                },
                            ]
                        },
                    ]
                }
            ]
        }
    )

    state = normalizer.snapshot()
    assert state["race"]["drs"] == "disabled"
    assert state["race"]["pit_lane"] == "closed"
    assert state["race"]["yellow_sectors"] == [8]
    assert state["drivers"]["27"]["lapped_laps"] == 1
    assert state["drivers"]["27"]["catching"] is True
    assert state["drivers"]["27"]["last_lap_overall_fastest"] is True
    assert state["drivers"]["27"]["notices"]["blue"]["label"] == "BLUE FLAG"
    assert state["drivers"]["27"]["notices"]["penalty"]["label"] == "5S PENALTY"


def test_position_change_and_race_finish_are_derived_from_real_updates():
    normalizer = StateNormalizer()
    normalizer.apply(
        {
            "R": {
                "SessionInfo": {"Type": "Race", "Name": "Race"},
                "SessionStatus": {"Status": "Started"},
                "LapCount": {"CurrentLap": 1, "TotalLaps": 70},
                "TimingData": {"Lines": {"44": {"Position": "6"}}},
            }
        }
    )
    normalizer.apply(
        {
            "M": [
                {
                    "A": [
                        "LapCount",
                        {"CurrentLap": 25, "TotalLaps": 70},
                    ]
                },
                {
                    "A": [
                        "TimingData",
                        {"Lines": {"44": {"Position": "3"}}},
                    ]
                },
                {
                    "A": [
                        "RaceControlMessages",
                        {
                            "Messages": {
                                "99": {
                                    "Utc": "2026-07-26T14:38:27Z",
                                    "Category": "Flag",
                                    "Flag": "CHEQUERED",
                                    "Scope": "Track",
                                    "Message": "CHEQUERED FLAG",
                                }
                            }
                        },
                    ]
                },
            ]
        }
    )

    state = normalizer.snapshot()
    assert state["drivers"]["44"]["start_position"] == 6
    assert state["drivers"]["44"]["position_change"] == 3
    assert state["race"]["phase"] == "chequered"
    assert state["race"]["label"] == "CHEQUERED FLAG"


def test_delay_never_falls_back_to_current_spoiler_state(tmp_path):
    service = TimingService(
        Settings(
            recording_dir=tmp_path,
            enable_live_source=False,
            buffer_seconds=300,
        )
    )
    service.normalizer.state["drivers"]["4"] = {"position": "1"}

    state = service.state(delay_seconds=30)

    assert state["playback"]["ready"] is False
    assert state["drivers"] == {}
    assert state["session"]["name"] == "Buffering"
