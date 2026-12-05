from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path
from typing import Any

import yaml

from trading_os.paths import APPS_YAML, SETTINGS_JSON, ROOT


DEFAULT_SETTINGS: dict[str, Any] = {
    "last_module": "market",
    "window": {"x": 80, "y": 60, "w": 1440, "h": 900, "maximized": False},
    "theme": "dark",
    "embed_native": True,
}


def load_apps() -> dict[str, Any]:
    with APPS_YAML.open("r", encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    # Resolve relative indicator paths against Trading OS root
    projects = data.get("indicator_projects") or []
    for p in projects:
        raw = Path(p.get("path", ""))
        if not raw.is_absolute():
            p["path"] = str((ROOT / raw).resolve())
    return data


def load_settings() -> dict[str, Any]:
    if not SETTINGS_JSON.exists():
        return deepcopy(DEFAULT_SETTINGS)
    try:
        with SETTINGS_JSON.open("r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError):
        return deepcopy(DEFAULT_SETTINGS)
    out = deepcopy(DEFAULT_SETTINGS)
    out.update(data or {})
    if isinstance(data.get("window"), dict):
        out["window"] = {**DEFAULT_SETTINGS["window"], **data["window"]}
    return out


def save_settings(settings: dict[str, Any]) -> None:
    SETTINGS_JSON.parent.mkdir(parents=True, exist_ok=True)
    with SETTINGS_JSON.open("w", encoding="utf-8") as f:
        json.dump(settings, f, ensure_ascii=False, indent=2)
