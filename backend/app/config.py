"""Application settings (environment variables / .env, prefix LEDGERLENS_)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="LEDGERLENS_", env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://ledgerlens:ledgerlens@localhost:5432/ledgerlens"
    data_dir: Path = ROOT / "data"
    artifacts_dir: Path = ROOT / "artifacts" / "models"
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:5173", "http://127.0.0.1:5173"])
    log_level: str = "INFO"
    # cap on nodes returned to the browser by graph endpoints
    max_graph_nodes: int = 400
    # rows used to estimate global SHAP importance
    shap_global_sample: int = 600

    @property
    def processed_dir(self) -> Path:
        return self.data_dir / "processed"


@lru_cache
def get_settings() -> Settings:
    return Settings()
