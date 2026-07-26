from __future__ import annotations

from collector.config import Settings
from collector.demo import build_demo_envelopes, bundled_demo_context
from collector.normalizer import StateNormalizer
from collector.service import TimingService


def fake_roster() -> dict[str, dict[str, object]]:
    codes = [
        ("16", "LEC", "Ferrari"),
        ("81", "PIA", "McLaren"),
        ("4", "NOR", "McLaren"),
        ("63", "RUS", "Mercedes"),
        ("44", "HAM", "Ferrari"),
        ("1", "VER", "Red Bull Racing"),
        ("14", "ALO", "Aston Martin"),
        ("18", "STR", "Aston Martin"),
        ("55", "SAI", "Williams"),
        ("23", "ALB", "Williams"),
        ("10", "GAS", "Alpine"),
        ("43", "COL", "Alpine"),
        ("27", "HUL", "Kick Sauber"),
        ("5", "BOR", "Kick Sauber"),
        ("31", "OCO", "Haas F1 Team"),
        ("87", "BEA", "Haas F1 Team"),
        ("22", "TSU", "Red Bull Racing"),
        ("30", "LAW", "Racing Bulls"),
    ]
    return {
        number: {
            "RacingNumber": number,
            "Tla": code,
            "BroadcastName": code,
            "TeamName": team,
            "TeamColour": f"{index + 1:06X}",
            "Line": index,
        }
        for index, (number, code, team) in enumerate(codes, start=1)
    }


def fake_session() -> dict[str, object]:
    return {
        "Type": "Race",
        "Name": "Race",
        "Path": "2026/Example/2026-01-01_Race/",
        "Meeting": {
            "Name": "Example Grand Prix",
            "Location": "Example City",
            "Country": {"Name": "Example Country"},
            "Circuit": {"Key": 999, "ShortName": "Example Circuit"},
        },
    }


def test_demo_covers_race_states_and_finishes_with_leclerc_first():
    normalizer = StateNormalizer()
    phases = []
    segment_statuses = set()
    envelopes = build_demo_envelopes(
        fake_session(),
        fake_roster(),
        circuit_length_m=5000,
    )

    for envelope in envelopes:
        state = normalizer.apply(envelope["batch"])
        phases.append(state["race"]["phase"])
        for driver in state["drivers"].values():
            for sector in driver.get("sectors") or []:
                segment_statuses.update(sector.get("segments") or [])

    state = normalizer.snapshot()
    leclerc = next(
        driver for driver in state["drivers"].values() if driver.get("code") == "LEC"
    )
    messages = [item["message"] for item in state["race_control"]]

    assert state["session"]["meeting"] == "Example Grand Prix · DEMO"
    assert state["session"]["lap"] == 10
    assert state["session"]["total_laps"] == 10
    assert state["session"]["status"] == "Finished"
    assert state["race"]["phase"] == "finished"
    assert leclerc["position"] == "1"
    assert leclerc["position_change"] == 3
    assert len(state["drivers"]) == len(fake_roster())
    assert {"yellow", "safety_car", "vsc", "vsc_ending", "red_flag", "chequered"} <= set(
        phases
    )
    assert {0, 2048, 2049, 2052, 2064} <= segment_statuses
    assert any("5 SECOND TIME PENALTY" in message for message in messages)
    assert any("BLACK AND WHITE FLAG" in message for message in messages)
    assert any("RED FLAG" in message for message in messages)
    assert messages[-1] == "RACE FINISHED - CHARLES LECLERC WINS"


def test_demo_segment_counts_follow_circuit_length():
    short = build_demo_envelopes(
        fake_session(),
        fake_roster(),
        circuit_length_m=3600,
    )
    long = build_demo_envelopes(
        fake_session(),
        fake_roster(),
        circuit_length_m=6000,
    )

    def segment_count(envelopes):
        timing = envelopes[0]["batch"]["R"]["TimingData"]["Lines"]["16"]
        return sum(
            len(sector["Segments"])
            for sector in timing["Sectors"]
        )

    assert segment_count(short) == 18
    assert segment_count(long) == 30


def test_demo_mode_is_explicit_and_never_reports_live(tmp_path):
    service = TimingService(
        Settings(
            recording_dir=tmp_path / "recordings",
            diagnostics_dir=tmp_path / "diagnostics",
            replay_file=tmp_path / "demo.ndjson.gz",
            demo_mode=True,
            enable_live_source=False,
        )
    )

    assert service.mode == "demo"
    assert service.source.status == "demo"


def test_bundled_demo_context_is_ready_for_a_fresh_clone():
    session, drivers = bundled_demo_context()

    assert session["Meeting"]["Circuit"]["ShortName"] == "Hungaroring"
    assert len(drivers) >= 18
    assert any(driver["Tla"] == "LEC" for driver in drivers.values())
    assert all(driver["TeamColour"] for driver in drivers.values())
