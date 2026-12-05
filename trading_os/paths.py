from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFIG_DIR = ROOT / "config"
DATA_DIR = ROOT / "data"
APPS_YAML = CONFIG_DIR / "apps.yaml"
SETTINGS_JSON = CONFIG_DIR / "settings.json"


def ensure_data_dirs() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    (DATA_DIR / "journal").mkdir(parents=True, exist_ok=True)
    (DATA_DIR / "journal" / "attachments").mkdir(parents=True, exist_ok=True)
    (DATA_DIR / "exports").mkdir(parents=True, exist_ok=True)
    (DATA_DIR / "fundamentals").mkdir(parents=True, exist_ok=True)
    # OpenStock local: disk Mongo + JSON watchlist mirror
    (DATA_DIR / "openstock").mkdir(parents=True, exist_ok=True)
    (DATA_DIR / "openstock" / "mongo").mkdir(parents=True, exist_ok=True)
