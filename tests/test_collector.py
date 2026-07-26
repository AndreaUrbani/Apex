import asyncio
import gzip
import json
import zipfile
from datetime import datetime, timedelta, timezone

import pytest

from collector.buffer import DelayBuffer
from collector.config import Settings
from collector.context import RaceContextLoader
from collector.diagnostics import DiagnosticsLog
from collector.final_snapshot import (
    FinalSnapshotStore,
    is_complete_race_state,
)
from collector.history_db import Formula1HistoryDatabase
from collector.normalizer import StateNormalizer
from collector.recorder import RawRecorder
from collector.service import TimingService
from collector.source import RECORD_SEPARATOR, iter_core_batches


def completed_race_batch(
    meeting: str = "Hungarian Grand Prix",
    circuit_key: int = 10,
) -> dict:
    return {
        "R": {
            "SessionInfo": {
                "Type": "Race",
                "Name": "Race",
                "Year": 2026,
                "Meeting": {
                    "Name": meeting,
                    "Circuit": {
                        "Key": circuit_key,
                        "ShortName": "Hungaroring",
                    },
                },
            },
            "DriverList": {
                "4": {"Tla": "NOR", "TeamName": "McLaren"},
                "81": {"Tla": "PIA", "TeamName": "McLaren"},
            },
            "LapCount": {"CurrentLap": 70, "TotalLaps": 70},
            "TimingData": {
                "Lines": {
                    "4": {"Position": "1"},
                    "81": {"Position": "2"},
                }
            },
            "SessionStatus": {"Status": "Finished"},
        }
    }


def completed_race_state(
    meeting: str = "Hungarian Grand Prix",
    circuit_key: int = 10,
) -> dict:
    normalizer = StateNormalizer()
    return normalizer.apply(
        completed_race_batch(
            meeting,
            circuit_key,
        )
    )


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
    assert len(sectors[0]["segments"]) == 3
    assert len(sectors[1]["segments"]) == 1
    assert len(sectors[2]["segments"]) == 0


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


def test_audi_uses_light_grey_team_colour():
    normalizer = StateNormalizer()
    normalizer.apply(
        {
            "R": {
                "SessionInfo": {"Type": "Race", "Name": "Race"},
                "DriverList": {
                    "27": {
                        "Tla": "HUL",
                        "TeamName": "Audi",
                        "TeamColour": "F50537",
                    }
                },
            }
        }
    )

    driver = normalizer.snapshot()["drivers"]["27"]
    assert driver["team"] == "Audi"
    assert driver["team_color"] == "#C4C8CE"


def test_raw_recorder_writes_gzipped_ndjson(tmp_path):
    recorder = RawRecorder(tmp_path)
    path = recorder.start()
    recorder.write({"R": {"LapCount": {"CurrentLap": 1}}})
    recorder.close()

    with gzip.open(path, "rt", encoding="utf-8") as handle:
        envelope = json.loads(handle.readline())
    assert envelope["sequence"] == 1
    assert envelope["batch"]["R"]["LapCount"]["CurrentLap"] == 1


def test_history_database_imports_dump_and_builds_statistics(tmp_path):
    archive_path = tmp_path / "jolpica.zip"
    csv_files = {
        "formula_one_season.csv": (
            "id,api_id,championship_system_id,wikipedia,year\n"
            "1,s1999,,,1999\n"
            "2,s2000,,,2000\n"
            "3,s2026,,,2026\n"
        ),
        "formula_one_circuit.csv": (
            "id,altitude,api_id,country,country_code,latitude,locality,"
            "longitude,name,reference,wikipedia\n"
            "1,,c1,Hungary,HUN,,Budapest,,Hungaroring,hungaroring,\n"
        ),
        "formula_one_driver.csv": (
            "id,abbreviation,api_id,country_code,date_of_birth,forename,"
            "nationality,permanent_car_number,reference,surname,wikipedia\n"
            "1,AAA,d1,ITA,,Alpha,,,alpha,Driver,\n"
            "2,BBB,d2,GBR,,Beta,,,beta,Driver,\n"
        ),
        "formula_one_team.csv": (
            "id,api_id,base_team_id,country_code,name,nationality,"
            "primary_color,reference,wikipedia\n"
            "1,t1,,ITA,Alpha Team,Italian,,alpha_team,\n"
            "2,t2,,GBR,Beta Team,British,,beta_team,\n"
        ),
        "formula_one_round.csv": (
            "id,api_id,circuit_id,date,is_cancelled,name,number,race_number,"
            "season_id,wikipedia\n"
            "1,r1,1,2000-08-01,f,Hungarian Grand Prix,1,1,2,\n"
            "2,r2,1,2026-08-01,f,Hungarian Grand Prix,1,1,3,\n"
        ),
        "formula_one_session.csv": (
            "id,api_id,has_time_data,is_cancelled,number,point_system_id,"
            "round_id,scheduled_laps,timestamp,timezone,type\n"
            "1,s1,t,f,1,,1,70,,,R\n"
            "2,s2,t,f,1,,2,70,,,R\n"
        ),
        "formula_one_teamdriver.csv": (
            "id,api_id,driver_id,role,season_id,team_id\n"
            "1,td1,1,,2,1\n"
            "2,td2,2,,2,2\n"
        ),
        "formula_one_roundentry.csv": (
            "id,api_id,car_number,round_id,team_driver_id\n"
            "1,re1,1,1,1\n"
            "2,re2,2,1,2\n"
            "3,re3,1,2,1\n"
            "4,re4,2,2,2\n"
        ),
        "formula_one_sessionentry.csv": (
            "id,api_id,detail,fastest_lap_rank,grid,is_classified,"
            "is_eligible_for_points,laps_completed,points,position,"
            "round_entry_id,session_id,status,time\n"
            "1,e1,Finished,1,1,t,t,70,10,1,1,1,0,\n"
            "2,e2,Finished,2,2,t,t,70,6,2,2,1,0,\n"
            "3,e3,Finished,1,3,t,t,70,25,1,4,2,0,\n"
            "4,e4,Finished,2,2,t,t,70,18,2,3,2,0,\n"
        ),
        "formula_one_pitstop.csv": (
            "id,api_id,duration,lap_id,local_timestamp,number,"
            "session_entry_id\n"
            "1,p1,00:00:20.500,,,1,1\n"
        ),
    }
    with zipfile.ZipFile(archive_path, "w") as archive:
        for name, content in csv_files.items():
            archive.writestr(name, content)

    database = Formula1HistoryDatabase(
        tmp_path / "history.sqlite",
        start_year=2000,
    )
    database.import_dump(
        archive_path,
        source_metadata={"source_hash": "test-hash"},
    )

    status = database.status()
    assert status["status"] == "ready"
    assert status["season_from"] == 1999
    assert status["season_to"] == 2026
    assert status["race_results_since_start_year"] == 4
    assert status["metadata"]["source_hash"] == "test-hash"

    circuit = database.circuit_statistics("Hungaroring")
    assert circuit["races"] == 2
    assert circuit["average_winner_grid"] == 2.0
    assert circuit["pole_wins"] == {"wins": 1, "percentage": 50}
    assert circuit["pit_stops"] == {
        "sample": 1,
        "average_seconds": 20.5,
    }

    driver = database.driver_statistics("AAA")
    assert driver["starts"] == 2
    assert driver["wins"] == 1
    assert driver["podiums"] == 2
    assert driver["poles"] == 1
    assert driver["fastest_laps"] == 1
    assert driver["points"] == 28.0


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
            "session": {"meeting": "Example Grand Prix", "lap": 20},
            "drivers": {"44": {"code": "HAM"}},
            "topics": {"TimingData": 10},
            "race_control": [],
            "team_radio": [
                {"driver_number": "63", "audio_url": "https://example.test"}
            ],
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
    assert saved_report["data"]["team_radio_captures"] == 1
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
                "meeting": "Example Grand Prix",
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
                final_snapshot_path=tmp_path / "last-completed-race.json",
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


def test_watchdog_allows_normal_fifteen_second_heartbeat_gap(tmp_path):
    async def scenario():
        service = TimingService(
            Settings(
                recording_dir=tmp_path / "recordings",
                diagnostics_dir=tmp_path / "diagnostics",
                final_snapshot_path=tmp_path / "last-completed-race.json",
                enable_live_source=False,
            )
        )
        await service.start()
        now = datetime.now(timezone.utc)
        service._feed_health = "healthy"
        service._source_connected_at = now - timedelta(seconds=16)

        await service.evaluate_feed_health(now)

        assert service.diagnostics_summary()["health"] == "healthy"
        assert "FEED_STALE_WARNING" not in {
            event["code"] for event in service.diagnostics.events
        }
        await service.stop()

    asyncio.run(scenario())


def test_watchdog_pauses_after_finished_race(tmp_path):
    async def scenario():
        service = TimingService(
            Settings(
                recording_dir=tmp_path / "recordings",
                diagnostics_dir=tmp_path / "diagnostics",
                final_snapshot_path=tmp_path / "last-completed-race.json",
                enable_live_source=False,
                stale_warning_seconds=2,
                stale_critical_seconds=5,
            )
        )
        await service.start()
        service._feed_health = "critical"
        service.normalizer.state["connection"].update(
            status="stale",
            stale_for_seconds=300,
        )
        service.normalizer.state["session"]["status"] = "Ends"
        service.normalizer.state["race"].update(
            phase="finished",
            chequered=True,
        )

        await service.evaluate_feed_health()

        assert service.diagnostics_summary()["health"] == "healthy"
        assert service.diagnostics_summary()["stale_for_seconds"] is None
        assert service.normalizer.state["connection"]["status"] == "live"
        assert "stale_for_seconds" not in service.normalizer.state["connection"]
        assert service.diagnostics.events[-1]["code"] == "FEED_MONITOR_PAUSED"
        report = service.write_diagnostic_report()
        assert report["health"]["monitoring_paused"] is True
        assert report["health"]["monitoring_paused_reason"] == "session_complete"
        await service.stop()

    asyncio.run(scenario())


def test_critical_active_race_requests_source_reconnect(tmp_path):
    async def scenario():
        service = TimingService(
            Settings(
                recording_dir=tmp_path / "recordings",
                diagnostics_dir=tmp_path / "diagnostics",
                final_snapshot_path=tmp_path / "last-completed-race.json",
                enable_live_source=False,
                stale_warning_seconds=2,
                stale_critical_seconds=5,
            )
        )
        await service.start()
        now = datetime.now(timezone.utc)
        service._feed_health = "healthy"
        service._source_connected_at = now - timedelta(seconds=6)
        service.source.request_reconnect = lambda: True

        await service.evaluate_feed_health(now)

        events = list(service.diagnostics.events)
        assert events[-2]["code"] == "FEED_STALE_CRITICAL"
        assert events[-2]["details"]["reconnect_requested"] is True
        assert events[-1]["code"] == "SOURCE_RECONNECT_REQUESTED"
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

    assert normalizer.snapshot()["drivers"]["4"]["progress"] == pytest.approx(1.0)


def test_non_race_sessions_are_locked_and_timing_is_not_ingested():
    normalizer = StateNormalizer()
    normalizer.apply(
        {
            "R": {
                "SessionInfo": {
                    "Type": "Qualifying",
                    "Name": "Qualifying",
                    "Meeting": {"Name": "Example Grand Prix"},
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


def test_team_radio_builds_official_audio_urls_and_deduplicates():
    normalizer = StateNormalizer()
    capture = {
        "Utc": "2026-07-26T13:20:00Z",
        "RacingNumber": "63",
        "Path": "TeamRadio/RUS_63_20260726_152000.mp3",
    }
    normalizer.apply(
        {
            "R": {
                "SessionInfo": {
                    "Type": "Race",
                    "Name": "Race",
                    "Path": "2030/2030-03-10_Example_Grand_Prix/2030-03-10_Race/",
                },
                "TeamRadio": {"Captures": {"0": capture}},
            }
        }
    )
    normalizer.apply(
        {"M": [{"A": ["TeamRadio", {"Captures": {"0": capture}}]}]}
    )

    radios = normalizer.snapshot()["team_radio"]
    assert len(radios) == 1
    assert radios[0]["driver_number"] == "63"
    assert radios[0]["audio_url"] == (
        "https://livetiming.formula1.com/static/"
        "2030/2030-03-10_Example_Grand_Prix/2030-03-10_Race/"
        "TeamRadio/RUS_63_20260726_152000.mp3"
    )


def test_team_radio_is_hidden_outside_the_race():
    normalizer = StateNormalizer()
    normalizer.apply(
        {
            "R": {
                "SessionInfo": {
                    "Type": "Qualifying",
                    "Name": "Qualifying",
                    "Path": "2026/qualifying/",
                },
                "TeamRadio": {
                    "Captures": {
                        "0": {
                            "Utc": "2026-07-25T15:09:42Z",
                            "RacingNumber": "63",
                            "Path": "TeamRadio/example.mp3",
                        }
                    }
                },
            }
        }
    )

    assert normalizer.snapshot()["team_radio"] == []


def test_session_info_drives_circuit_identity_from_the_feed():
    normalizer = StateNormalizer()
    normalizer.apply(
        {
            "R": {
                "SessionInfo": {
                    "Type": "Race",
                    "Name": "Race",
                    "Path": "2027/2027-03-14_Example_Grand_Prix/2027-03-14_Race/",
                    "Meeting": {
                        "Name": "Example Grand Prix",
                        "Location": "Example City",
                        "Country": {"Name": "Example Country"},
                        "Circuit": {"Key": 999, "ShortName": "Example Circuit"},
                    },
                }
            }
        }
    )

    session = normalizer.snapshot()["session"]
    assert session["meeting"] == "Example Grand Prix"
    assert session["location"] == "Example City"
    assert session["country"] == "Example Country"
    assert session["circuit_key"] == 999
    assert session["circuit_name"] == "Example Circuit"
    assert session["year"] == 2027


def test_circuit_catalog_selects_each_session_independently(tmp_path):
    catalog = tmp_path / "circuits.geojson"
    catalog.write_text(
        json.dumps(
            {
                "type": "FeatureCollection",
                "features": [
                    {
                        "type": "Feature",
                        "properties": {
                            "Name": "Alpha Circuit",
                            "Location": "Alpha City",
                            "length": 4100,
                            "firstgp": 2001,
                        },
                        "geometry": {
                            "type": "LineString",
                            "coordinates": [
                                [10.0, 45.0],
                                [10.01, 45.0],
                                [10.01, 45.01],
                                [10.0, 45.0],
                            ],
                        },
                    },
                    {
                        "type": "Feature",
                        "properties": {
                            "Name": "Beta Circuit",
                            "Location": "Beta City",
                            "length": 5200,
                            "firstgp": 2002,
                        },
                        "geometry": {
                            "type": "LineString",
                            "coordinates": [
                                [11.0, 46.0],
                                [11.02, 46.0],
                                [11.01, 46.01],
                                [11.0, 46.0],
                            ],
                        },
                    },
                ],
            }
        ),
        encoding="utf-8",
    )
    loader = RaceContextLoader(catalog, tmp_path / "cache")

    alpha = loader.base_context(
        {"circuit_name": "Alpha Circuit", "location": "Alpha City"}
    )
    beta = loader.base_context(
        {"circuit_name": "Beta Circuit", "location": "Beta City"}
    )

    assert alpha["status"] == "ready"
    assert alpha["circuit"]["name"] == "Alpha Circuit"
    assert alpha["circuit"]["length_m"] == 4100
    assert beta["status"] == "ready"
    assert beta["circuit"]["name"] == "Beta Circuit"
    assert beta["circuit"]["length_m"] == 5200
    assert alpha["circuit"]["points"] != beta["circuit"]["points"]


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


def test_championship_baseline_uses_the_round_before_current_race(
    tmp_path,
    monkeypatch,
):
    loader = RaceContextLoader(tmp_path / "circuits.json", tmp_path / "cache")
    monkeypatch.setattr(
        loader,
        "_resolve_jolpica_circuit",
        lambda http, circuit: "hungaroring",
    )
    payloads = {
        "2026.json": {
            "MRData": {
                "RaceTable": {
                    "Races": [
                        {
                            "round": "11",
                            "Circuit": {"circuitId": "hungaroring"},
                        }
                    ]
                }
            }
        },
        "2026/10/driverstandings.json": {
            "MRData": {
                "StandingsTable": {
                    "StandingsLists": [
                        {
                            "DriverStandings": [
                                {
                                    "position": "1",
                                    "points": "204",
                                    "wins": "6",
                                    "Driver": {
                                        "driverId": "antonelli",
                                        "permanentNumber": "12",
                                        "code": "ANT",
                                        "givenName": "Andrea Kimi",
                                        "familyName": "Antonelli",
                                    },
                                    "Constructors": [
                                        {
                                            "constructorId": "mercedes",
                                            "name": "Mercedes",
                                        }
                                    ],
                                }
                            ]
                        }
                    ]
                }
            }
        },
        "2026/10/constructorstandings.json": {
            "MRData": {
                "StandingsTable": {
                    "StandingsLists": [
                        {
                            "ConstructorStandings": [
                                {
                                    "position": "1",
                                    "points": "358",
                                    "wins": "8",
                                    "Constructor": {
                                        "constructorId": "mercedes",
                                        "name": "Mercedes",
                                    },
                                }
                            ]
                        }
                    ]
                }
            }
        },
    }
    monkeypatch.setattr(
        loader,
        "_fetch_json",
        lambda http, path, limit=100: payloads[path],
    )

    championship = loader.load_championship(
        {"year": 2026},
        {"name": "Hungaroring", "location": "Budapest"},
    )

    assert championship["status"] == "ready"
    assert championship["round"] == 11
    assert championship["baseline_round"] == 10
    assert championship["drivers"][0]["code"] == "ANT"
    assert championship["drivers"][0]["points"] == 204
    assert championship["constructors"][0]["points"] == 358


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


def test_complete_grand_prix_snapshot_is_saved_and_loaded(tmp_path):
    path = tmp_path / "last-completed-race.json"
    store = FinalSnapshotStore(path)
    finished = completed_race_state()

    assert is_complete_race_state(finished) is True
    saved = store.save(
        finished,
        datetime(2026, 7, 26, 15, 0, tzinfo=timezone.utc),
    )
    restored = store.load()

    assert path.exists()
    assert saved["meeting_identity"] == "2026:circuit:10"
    assert restored is not None
    assert restored["saved_at"] == "2026-07-26T15:00:00+00:00"
    assert restored["state"]["session"]["meeting"] == "Hungarian Grand Prix"
    assert restored["state"]["drivers"]["4"]["position"] == "1"
    assert restored["state"]["recorder"] == {"active": False, "file": None}


def test_final_snapshot_survives_restart_until_next_fp1_starts(tmp_path):
    snapshot_path = tmp_path / "cache" / "last-completed-race.json"
    config = Settings(
        recording_dir=tmp_path / "recordings",
        diagnostics_dir=tmp_path / "diagnostics",
        context_cache_dir=tmp_path / "context",
        final_snapshot_path=snapshot_path,
        enable_live_source=False,
        enable_context_history=False,
        enable_history_database=False,
    )
    first_service = TimingService(config)
    asyncio.run(first_service.ingest(completed_race_batch()))
    assert first_service.state()["connection"]["status"] == "archived_final"
    assert first_service.state()["playback"]["static_final"] is True

    restarted = TimingService(config)
    displayed = restarted.state()
    assert displayed["connection"]["status"] == "archived_final"
    assert displayed["archive"]["status"] == "last_completed_race"
    assert displayed["session"]["meeting"] == "Hungarian Grand Prix"
    assert displayed["drivers"]["4"]["position"] == "1"
    assert displayed["playback"]["static_final"] is True

    fp1_info = {
        "R": {
            "SessionInfo": {
                "Type": "Practice",
                "Name": "Practice 1",
                "Year": 2026,
                "Meeting": {
                    "Name": "Belgian Grand Prix",
                    "Circuit": {
                        "Key": 7,
                        "ShortName": "Spa-Francorchamps",
                    },
                },
            },
            "SessionStatus": {"Status": "Inactive"},
        }
    }
    current = restarted.normalizer.apply(fp1_info)
    restarted._update_final_snapshot(
        current,
        fp1_info,
        datetime(2026, 7, 31, 8, 0, tzinfo=timezone.utc),
    )
    assert restarted._final_snapshot is not None
    assert restarted.state()["session"]["meeting"] == "Hungarian Grand Prix"

    fp1_started = {
        "M": [
            {
                "A": [
                    "SessionStatus",
                    {"Status": "Started"},
                ]
            }
        ]
    }
    current = restarted.normalizer.apply(fp1_started)
    restarted._update_final_snapshot(
        current,
        fp1_started,
        datetime(2026, 7, 31, 11, 30, tzinfo=timezone.utc),
    )

    assert restarted._final_snapshot is None
    assert snapshot_path.exists() is False
    assert restarted.state()["session"]["meeting"] == "Belgian Grand Prix"
    assert restarted.state()["session"]["is_race"] is False
    first_service.recorder.close()
    first_service.diagnostics.close()
    restarted.diagnostics.close()


def test_later_session_proves_next_weekend_already_started(tmp_path):
    snapshot_path = tmp_path / "cache" / "last-completed-race.json"
    store = FinalSnapshotStore(snapshot_path)
    store.save(completed_race_state())
    service = TimingService(
        Settings(
            recording_dir=tmp_path / "recordings",
            diagnostics_dir=tmp_path / "diagnostics",
            context_cache_dir=tmp_path / "context",
            final_snapshot_path=snapshot_path,
            enable_live_source=False,
            enable_context_history=False,
            enable_history_database=False,
        )
    )
    qualifying = {
        "R": {
            "SessionInfo": {
                "Type": "Qualifying",
                "Name": "Qualifying",
                "Year": 2026,
                "Meeting": {
                    "Name": "Belgian Grand Prix",
                    "Circuit": {"Key": 7, "ShortName": "Spa-Francorchamps"},
                },
            },
            "SessionStatus": {"Status": "Inactive"},
        }
    }

    current = service.normalizer.apply(qualifying)
    service._update_final_snapshot(
        current,
        qualifying,
        datetime(2026, 8, 1, 8, 0, tzinfo=timezone.utc),
    )

    assert service._final_snapshot is None
    assert snapshot_path.exists() is False
    service.diagnostics.close()


def test_delay_never_falls_back_to_current_spoiler_state(tmp_path):
    service = TimingService(
        Settings(
            recording_dir=tmp_path,
            final_snapshot_path=tmp_path / "last-completed-race.json",
            enable_live_source=False,
            buffer_seconds=300,
        )
    )
    service.normalizer.state["drivers"]["4"] = {"position": "1"}

    state = service.state(delay_seconds=30)

    assert state["playback"]["ready"] is False
    assert state["drivers"] == {}
    assert state["session"]["name"] == "Buffering"
