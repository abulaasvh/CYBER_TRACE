"""YAML configuration loader for risk rules, fraud categories, and blacklist sources."""

from pathlib import Path
from typing import Any

import yaml

from app.core.config import settings


def _resolve_config_dir() -> Path:
    configured = settings.config_path
    if configured.exists():
        return configured
    # Fallback relative to repository root during local pytest runs
    return Path(__file__).resolve().parents[3] / "config"


def load_yaml_config(filename: str) -> dict[str, Any]:
    """Load a YAML configuration file from the config directory."""
    path = _resolve_config_dir() / filename
    if not path.exists():
        raise FileNotFoundError(f"Configuration file not found: {path}")
    with path.open("r", encoding="utf-8") as handle:
        data = yaml.safe_load(handle) or {}
    return data


def save_yaml_config(filename: str, data: dict[str, Any]) -> Path:
    """Persist validated configuration back to YAML."""
    path = _resolve_config_dir() / filename
    with path.open("w", encoding="utf-8") as handle:
        yaml.safe_dump(data, handle, sort_keys=False, allow_unicode=True)
    return path
