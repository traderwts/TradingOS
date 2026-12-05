from __future__ import annotations

import json
import shutil
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from trading_os.paths import DATA_DIR

JOURNAL_DIR = DATA_DIR / "journal"
INDEX_PATH = JOURNAL_DIR / "index.json"


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _empty_index() -> dict[str, Any]:
    return {"notebooks": [], "updated_at": _now()}


def load_index() -> dict[str, Any]:
    JOURNAL_DIR.mkdir(parents=True, exist_ok=True)
    (JOURNAL_DIR / "attachments").mkdir(parents=True, exist_ok=True)
    if not INDEX_PATH.exists():
        data = _empty_index()
        # seed one notebook
        nb_id = str(uuid.uuid4())
        sec_id = str(uuid.uuid4())
        page_id = str(uuid.uuid4())
        data["notebooks"] = [
            {
                "id": nb_id,
                "name": "交易笔记",
                "sections": [
                    {
                        "id": sec_id,
                        "name": "日常",
                        "pages": [
                            {
                                "id": page_id,
                                "title": "欢迎",
                                "tags": [],
                                "updated_at": _now(),
                            }
                        ],
                    }
                ],
            }
        ]
        save_index(data)
        write_page(
            page_id,
            "<h2>交易笔记</h2><p>这里是独立的笔记本系统，与交易账本里的策略备注分开。</p>",
        )
        return data
    try:
        return json.loads(INDEX_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return _empty_index()


def save_index(data: dict[str, Any]) -> None:
    JOURNAL_DIR.mkdir(parents=True, exist_ok=True)
    data["updated_at"] = _now()
    INDEX_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def page_path(page_id: str) -> Path:
    return JOURNAL_DIR / "pages" / f"{page_id}.html"


def read_page(page_id: str) -> str:
    p = page_path(page_id)
    if not p.exists():
        return ""
    return p.read_text(encoding="utf-8")


def write_page(page_id: str, html: str) -> None:
    p = page_path(page_id)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(html, encoding="utf-8")


def add_notebook(name: str) -> str:
    data = load_index()
    nid = str(uuid.uuid4())
    data["notebooks"].append({"id": nid, "name": name, "sections": []})
    save_index(data)
    return nid


def rename_notebook(nid: str, name: str) -> None:
    data = load_index()
    for nb in data["notebooks"]:
        if nb["id"] == nid:
            nb["name"] = name
            break
    save_index(data)


def delete_notebook(nid: str) -> None:
    data = load_index()
    for nb in list(data["notebooks"]):
        if nb["id"] != nid:
            continue
        for sec in nb.get("sections", []):
            for pg in sec.get("pages", []):
                page_path(pg["id"]).unlink(missing_ok=True)
        data["notebooks"].remove(nb)
        break
    save_index(data)


def add_section(nid: str, name: str) -> str:
    data = load_index()
    sid = str(uuid.uuid4())
    for nb in data["notebooks"]:
        if nb["id"] == nid:
            nb.setdefault("sections", []).append({"id": sid, "name": name, "pages": []})
            break
    save_index(data)
    return sid


def rename_section(sid: str, name: str) -> None:
    data = load_index()
    for nb in data["notebooks"]:
        for sec in nb.get("sections", []):
            if sec["id"] == sid:
                sec["name"] = name
                save_index(data)
                return


def delete_section(sid: str) -> None:
    data = load_index()
    for nb in data["notebooks"]:
        for sec in list(nb.get("sections", [])):
            if sec["id"] != sid:
                continue
            for pg in sec.get("pages", []):
                page_path(pg["id"]).unlink(missing_ok=True)
            nb["sections"].remove(sec)
            save_index(data)
            return


def add_page(sid: str, title: str) -> str:
    data = load_index()
    pid = str(uuid.uuid4())
    for nb in data["notebooks"]:
        for sec in nb.get("sections", []):
            if sec["id"] == sid:
                sec.setdefault("pages", []).append(
                    {"id": pid, "title": title, "tags": [], "updated_at": _now()}
                )
                write_page(pid, f"<h2>{title}</h2><p></p>")
                save_index(data)
                return pid
    return pid


def rename_page(pid: str, title: str) -> None:
    data = load_index()
    for nb in data["notebooks"]:
        for sec in nb.get("sections", []):
            for pg in sec.get("pages", []):
                if pg["id"] == pid:
                    pg["title"] = title
                    pg["updated_at"] = _now()
                    save_index(data)
                    return


def touch_page(pid: str) -> None:
    data = load_index()
    for nb in data["notebooks"]:
        for sec in nb.get("sections", []):
            for pg in sec.get("pages", []):
                if pg["id"] == pid:
                    pg["updated_at"] = _now()
                    save_index(data)
                    return


def delete_page(pid: str) -> None:
    data = load_index()
    for nb in data["notebooks"]:
        for sec in nb.get("sections", []):
            for pg in list(sec.get("pages", [])):
                if pg["id"] != pid:
                    continue
                sec["pages"].remove(pg)
                page_path(pid).unlink(missing_ok=True)
                save_index(data)
                return


def search(keyword: str) -> list[dict[str, str]]:
    kw = keyword.strip().lower()
    if not kw:
        return []
    hits: list[dict[str, str]] = []
    data = load_index()
    for nb in data["notebooks"]:
        for sec in nb.get("sections", []):
            for pg in sec.get("pages", []):
                body = read_page(pg["id"]).lower()
                title = (pg.get("title") or "").lower()
                tags = " ".join(pg.get("tags") or []).lower()
                if kw in title or kw in body or kw in tags:
                    hits.append(
                        {
                            "page_id": pg["id"],
                            "title": pg.get("title", ""),
                            "notebook": nb.get("name", ""),
                            "section": sec.get("name", ""),
                        }
                    )
    return hits


def export_page_markdown(pid: str, dest: Path) -> Path:
    from html.parser import HTMLParser

    class _T(HTMLParser):
        def __init__(self):
            super().__init__()
            self.parts: list[str] = []

        def handle_data(self, data: str) -> None:
            self.parts.append(data)

    html = read_page(pid)
    parser = _T()
    parser.feed(html)
    text = "".join(parser.parts).strip() + "\n"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(text, encoding="utf-8")
    return dest


def export_notebook(nid: str, dest_dir: Path) -> Path:
    data = load_index()
    nb = next((x for x in data["notebooks"] if x["id"] == nid), None)
    if not nb:
        raise FileNotFoundError("notebook not found")
    dest_dir.mkdir(parents=True, exist_ok=True)
    for sec in nb.get("sections", []):
        sec_dir = dest_dir / _safe(sec.get("name", "section"))
        sec_dir.mkdir(parents=True, exist_ok=True)
        for pg in sec.get("pages", []):
            export_page_markdown(pg["id"], sec_dir / f"{_safe(pg.get('title', 'page'))}.md")
            shutil.copy2(page_path(pg["id"]), sec_dir / f"{_safe(pg.get('title', 'page'))}.html")
    # copy attachments wholesale
    att = JOURNAL_DIR / "attachments"
    if att.is_dir():
        target = dest_dir / "attachments"
        if target.exists():
            shutil.rmtree(target)
        shutil.copytree(att, target)
    return dest_dir


def _safe(name: str) -> str:
    bad = '<>:"/\\|?*'
    out = "".join("_" if c in bad else c for c in name).strip() or "untitled"
    return out[:80]
