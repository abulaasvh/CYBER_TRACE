"""Application configuration loaded from environment variables."""

from pathlib import Path
from typing import List

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime settings for the CYBERTRACE backend."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "CYBERTRACE API"
    app_version: str = "0.1.0"
    database_url: str = "postgresql+asyncpg://cybertrace:cybertrace_dev_pass@postgres:5432/cybertrace"
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"
    evidence_dir: str = "/app/evidence_data"
    config_dir: str = "/app/config"
    data_dir: str = "/app/data"
    offline_mode: bool = True

    scanner_url: str = "http://scanner:8001"
    scanner_timeout_seconds: int = 12

    ollama_base_url: str = "http://ollama:11434"
    ollama_model: str = "qwen2.5:3b"
    ollama_timeout_seconds: int = 8

    @property
    def cors_origin_list(self) -> List[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def evidence_path(self) -> Path:
        return Path(self.evidence_dir)

    @property
    def config_path(self) -> Path:
        return Path(self.config_dir)

    @property
    def data_path(self) -> Path:
        return Path(self.data_dir)


settings = Settings()
