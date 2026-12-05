# -*- coding: utf-8 -*-
"""基本面目录扫描 + 评分缓存。"""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from trading_os.paths import DATA_DIR

HALF_NAMES = ("上半年", "下半年", "H1", "H2", "h1", "h2")
PDF_RE = re.compile(
    r"^(?P<code>\d{6})[-_‐–—]?(?P<name>.+?)[-_‐–—]?问答报告$",
    re.IGNORECASE,
)


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def cache_path() -> Path:
    return DATA_DIR / "fundamentals" / "scores.json"


def load_cache() -> dict[str, Any]:
    path = cache_path()
    if not path.exists():
        return {"updated_at": "", "items": {}}
    try:
        with path.open("r", encoding="utf-8") as f:
            data = json.load(f) or {}
    except (OSError, json.JSONDecodeError):
        return {"updated_at": "", "items": {}}
    if "items" not in data or not isinstance(data["items"], dict):
        data["items"] = {}
    return data


def save_cache(data: dict[str, Any]) -> None:
    path = cache_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    data["updated_at"] = _now()
    with path.open("w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def parse_pdf_name(path: Path) -> tuple[str, str]:
    stem = path.stem.strip()
    m = PDF_RE.match(stem)
    if m:
        return m.group("code"), m.group("name").strip(" -_‐–—")
    # fallback: split first -
    parts = re.split(r"[-_‐–—]", stem, maxsplit=2)
    if parts and parts[0].isdigit() and len(parts[0]) == 6:
        code = parts[0]
        name = parts[1] if len(parts) > 1 else stem
        return code, name
    return "", stem


def list_periods(root: Path) -> list[dict[str, Any]]:
    """期目录：基本面/2026.2 等。"""
    if not root.exists():
        return []
    out: list[dict[str, Any]] = []
    for p in sorted(root.iterdir(), key=lambda x: x.name, reverse=True):
        if not p.is_dir() or p.name.startswith("."):
            continue
        halves = list_halves(p)
        out.append(
            {
                "id": p.name,
                "name": p.name,
                "path": str(p),
                "halves": halves,
            }
        )
    return out


def list_halves(period_dir: Path) -> list[dict[str, Any]]:
    """期下上/下半年文件夹；若无子目录则把整期当作一个『全部』。"""
    if not period_dir.is_dir():
        return []
    found: list[dict[str, Any]] = []
    for p in sorted(period_dir.iterdir(), key=lambda x: x.name):
        if p.is_dir() and not p.name.startswith("."):
            label = p.name
            if p.name.lower() in ("h1", "上半年"):
                label = "上半年"
            elif p.name.lower() in ("h2", "下半年"):
                label = "下半年"
            found.append({"id": p.name, "name": label, "path": str(p)})
    if found:
        return found
    # 无子文件夹：PDF 直接在期目录
    return [{"id": "_all", "name": "全部", "path": str(period_dir)}]


def list_reports(folder: Path) -> list[dict[str, Any]]:
    if not folder.is_dir():
        return []
    rows: list[dict[str, Any]] = []
    for pdf in sorted(folder.glob("*.pdf")):
        code, name = parse_pdf_name(pdf)
        key = str(pdf.resolve())
        rows.append(
            {
                "key": key,
                "path": str(pdf),
                "file": pdf.name,
                "code": code,
                "name": name,
            }
        )
    return rows


def merge_scores(reports: list[dict[str, Any]], cache: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    cache = cache or load_cache()
    items = cache.get("items") or {}
    out: list[dict[str, Any]] = []
    for r in reports:
        scored = dict(items.get(r["key"]) or {})
        row = {**r, **scored}
        # defaults
        row.setdefault("fish_score", None)
        row.setdefault("fundamental_score", None)
        row.setdefault("invest_score", None)
        row.setdefault("core_conflict", "")
        row.setdefault("business_desc", "")
        row.setdefault("business_mix", "")
        row.setdefault("updated_at", "")
        out.append(row)
    # fish_rank within current list
    ranked = sorted(
        [x for x in out if isinstance(x.get("fish_score"), (int, float))],
        key=lambda x: float(x["fish_score"]),
        reverse=True,
    )
    rank_map = {x["key"]: i + 1 for i, x in enumerate(ranked)}
    for x in out:
        x["fish_rank"] = rank_map.get(x["key"])
    return out


def upsert_score(key: str, payload: dict[str, Any]) -> None:
    cache = load_cache()
    cur = dict(cache["items"].get(key) or {})
    cur.update(payload)
    cur["updated_at"] = _now()
    cache["items"][key] = cur
    save_cache(cache)


def list_all_reports(root: Path) -> list[dict[str, Any]]:
    """扫描基本面根目录下全部 PDF（各期各半年），去重 key。"""
    if not root.exists():
        return []
    seen: set[str] = set()
    rows: list[dict[str, Any]] = []
    for pdf in sorted(root.rglob("*.pdf")):
        if not pdf.is_file():
            continue
        key = str(pdf.resolve())
        if key in seen:
            continue
        seen.add(key)
        code, name = parse_pdf_name(pdf)
        rows.append(
            {
                "key": key,
                "path": str(pdf),
                "file": pdf.name,
                "code": code,
                "name": name,
            }
        )
    return rows


def list_favorites(root: Path) -> list[dict[str, Any]]:
    """收藏票 = 基本面目录有 PDF 的股票，合并评分缓存。"""
    return merge_scores(list_all_reports(root))
