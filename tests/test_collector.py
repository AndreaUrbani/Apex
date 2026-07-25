import asyncio
import base64
import gzip
import json
import zlib
from datetime import datetime, timedelta, timezone

import pytest

from collector.buffer import DelayBuffer
from collector.config import Settings
from collector.diagnostics import DiagnosticsLog
from collector.normalizer import StateNormalizer
from collector.recorder import RawRecorder
from collector.service import TimingService
from collector.source import RECORD_SEPARATOR, iter_core_batches


def encode_position_payload(payload):
    compressor = zlib.compressobj(wbits=-zlib.MAX_WBITS)
    compressed = compressor.compress(json.dumps(payload).encode()) + compressor.flush()
    return base64.b64encode(compressed).decode()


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
    normalizer.apply({"R": {"LapCount": {"CurrentLap": 24, "TotalLaps": 70}}})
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
    assert saved_report["recent_events"][-1]["details"]["stale_for_seconds"] == 12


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


def test_position_z_is_decoded_without_using_microsector_estimates():
    normalizer = StateNormalizer()
    encoded = encode_position_payload(
        {
            "Position": [
                {
                    "Timestamp": "2026-07-25T14:58:38.100Z",
                    "Entries": {
                        "44": {
                            "Status": "OnTrack",
                            "X": -1378,
                            "Y": -188,
                            "Z": 2380,
                        },
                        "1": {"Status": "OnTrack", "X": 0, "Y": 0, "Z": 0},
                    },
                },
                {
                    "Timestamp": "2026-07-25T14:58:38.380Z",
                    "Entries": {
                        "44": {
                            "Status": "OnTrack",
                            "X": -1510,
                            "Y": -80,
                            "Z": 2380,
                        }
                    },
                },
            ]
        }
    )

    normalizer.apply({"M": [{"A": ["Position.z", encoded]}]})
    map_state = normalizer.snapshot()["map"]

    assert map_state["status"] == "verified"
    assert map_state["source"] == "f1-position-z"
    assert map_state["sample_rate_hz"] == pytest.approx(3.57, abs=0.01)
    assert map_state["positions"]["44"]["x"] == -1510
    assert "progress" not in normalizer.snapshot()["drivers"].get("44", {})


def test_map_watchdog_hides_stale_position_dots(tmp_path):
    async def scenario():
        service = TimingService(
            Settings(
                recording_dir=tmp_path / "recordings",
                diagnostics_dir=tmp_path / "diagnostics",
                enable_live_source=False,
            )
        )
        await service.start()
        encoded = encode_position_payload(
            {
                "Position": [
                    {
                        "Timestamp": "2026-07-25T14:58:38.100Z",
                        "Entries": {
                            "44": {
                                "Status": "OnTrack",
                                "X": -1378,
                                "Y": -188,
                                "Z": 2380,
                            }
                        },
                    }
                ]
            }
        )
        await service.ingest({"M": [{"A": ["Position.z", encoded]}]})
        last_update = datetime.fromisoformat(
            service.normalizer.state["map"]["last_transport_update"]
        )

        await service.evaluate_map_health(last_update + timedelta(seconds=3))

        assert service.normalizer.state["map"]["status"] == "stale"
        codes = [event["code"] for event in service.diagnostics.events]
        assert "MAP_POSITION_READY" in codes
        assert "MAP_POSITION_STALE" in codes
        await service.stop()

    asyncio.run(scenario())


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
