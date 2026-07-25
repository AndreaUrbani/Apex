import gzip
import json
from datetime import datetime, timedelta, timezone

import pytest

from collector.buffer import DelayBuffer
from collector.config import Settings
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


def test_raw_recorder_writes_gzipped_ndjson(tmp_path):
    recorder = RawRecorder(tmp_path)
    path = recorder.start()
    recorder.write({"R": {"LapCount": {"CurrentLap": 1}}})
    recorder.close()

    with gzip.open(path, "rt", encoding="utf-8") as handle:
        envelope = json.loads(handle.readline())
    assert envelope["sequence"] == 1
    assert envelope["batch"]["R"]["LapCount"]["CurrentLap"] == 1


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
