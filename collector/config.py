from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="APEX_", env_file=".env", extra="ignore")

    recording_dir: Path = Path("recordings")
    diagnostics_dir: Path = Path("diagnostics")
    diagnostics_event_limit: int = 200
    circuit_catalog_path: Path = Path("data/circuits.geojson")
    context_cache_dir: Path = Path(".cache/race-context")
    final_snapshot_path: Path = Path(".cache/last-completed-race.json")
    context_history_sample_size: int = 15
    enable_context_history: bool = True
    history_database_path: Path = Path("data/f1-history.sqlite")
    history_database_start_year: int = 2000
    enable_history_database: bool = True
    # The public F1 feed normally emits Heartbeat around every 15 seconds.
    # Keep enough margin to avoid flagging its normal cadence as an outage.
    stale_warning_seconds: float = 25.0
    stale_critical_seconds: float = 60.0
    buffer_seconds: int = 300
    default_delay_seconds: float = 30.0
    enable_live_source: bool = True
    replay_file: Path | None = None
    replay_speed: float = 4.0
    replay_loop: bool = True
    demo_mode: bool = False
    reconnect_min_seconds: float = 1.0
    reconnect_max_seconds: float = 30.0


settings = Settings()
