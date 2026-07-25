from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="APEX_", env_file=".env", extra="ignore")

    recording_dir: Path = Path("recordings")
    diagnostics_dir: Path = Path("diagnostics")
    diagnostics_event_limit: int = 200
    stale_warning_seconds: float = 10.0
    stale_critical_seconds: float = 30.0
    buffer_seconds: int = 300
    default_delay_seconds: float = 30.0
    enable_live_source: bool = True
    replay_file: Path | None = None
    replay_speed: float = 4.0
    replay_loop: bool = True
    reconnect_min_seconds: float = 1.0
    reconnect_max_seconds: float = 30.0


settings = Settings()
