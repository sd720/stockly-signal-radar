from __future__ import annotations

from pathlib import Path
from typing import Any
import yaml

from backend.models import SignalDefinition

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = PROJECT_ROOT / "config"


def load_yaml(path: Path) -> dict[str, Any]:
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def load_signals(config_dir: Path = CONFIG_DIR) -> list[SignalDefinition]:
    data = load_yaml(config_dir / "signals.yaml")
    return [SignalDefinition(**item) for item in data.get("signals", [])]


def load_icp_config(config_dir: Path = CONFIG_DIR) -> dict[str, Any]:
    return load_yaml(config_dir / "icp.yaml")


def load_scoring_config(config_dir: Path = CONFIG_DIR) -> dict[str, Any]:
    return load_yaml(config_dir / "scoring.yaml")


def load_sources_config(config_dir: Path = CONFIG_DIR) -> dict[str, Any]:
    return load_yaml(config_dir / "sources.yaml")
