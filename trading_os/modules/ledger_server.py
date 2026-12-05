"""Serve rebuilt ledger UI; persist to the original hengji.json (schema unchanged)."""

from __future__ import annotations

import json
import socket
import threading
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from trading_os.paths import ROOT

UI_DIR = Path(__file__).resolve().parent / "ledger_ui"
DEFAULT_PORT = 4174


class LedgerServer:
    def __init__(self, json_path: str | Path, port: int = DEFAULT_PORT):
        self.json_path = Path(json_path)
        self.port = port
        self._httpd: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    @property
    def backup_dir(self) -> Path:
        return self.json_path.parent / "backup"

    def is_running(self) -> bool:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(0.3)
            return s.connect_ex(("127.0.0.1", self.port)) == 0

    def read_ledger(self) -> dict[str, Any]:
        empty = {"accounts": [], "strategies": [], "records": [], "view": "home", "id": None}
        if not self.json_path.exists():
            return empty
        try:
            data = json.loads(self.json_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return empty
        if not isinstance(data, dict) or not isinstance(data.get("accounts"), list):
            return empty
        return {
            "accounts": data.get("accounts") or [],
            "strategies": data.get("strategies") or [],
            "records": data.get("records") or [],
            "view": data.get("view") if isinstance(data.get("view"), str) else "home",
            "id": data.get("id"),
        }

    def write_ledger(self, data: dict[str, Any]) -> None:
        payload = {
            "accounts": data.get("accounts") if isinstance(data.get("accounts"), list) else [],
            "strategies": data.get("strategies") if isinstance(data.get("strategies"), list) else [],
            "records": data.get("records") if isinstance(data.get("records"), list) else [],
            "view": data.get("view") if isinstance(data.get("view"), str) else "home",
            "id": data.get("id"),
        }
        text = json.dumps(payload, ensure_ascii=False, indent=2)
        self.json_path.parent.mkdir(parents=True, exist_ok=True)
        self.json_path.write_text(text + "\n", encoding="utf-8")
        self.backup_dir.mkdir(parents=True, exist_ok=True)
        day = date.today().isoformat()
        (self.backup_dir / f"hengji-{day}.json").write_text(text + "\n", encoding="utf-8")

    def ensure_running(self) -> tuple[bool, str]:
        if self.is_running():
            return True, f"账本 UI 服务就绪 :{self.port}"
        if not (UI_DIR / "index.html").exists():
            return False, f"找不到账本 UI：{UI_DIR / 'index.html'}"
        if not self.json_path.parent.exists():
            return False, f"找不到账本目录：{self.json_path.parent}"

        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, fmt: str, *args) -> None:  # noqa: A003
                return

            def _send(self, code: int, body: bytes, ctype: str) -> None:
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self) -> None:  # noqa: N802
                path = urlparse(self.path).path
                if path in ("/", "/index.html", "/hengji.html"):
                    html = (UI_DIR / "index.html").read_bytes()
                    self._send(200, html, "text/html; charset=utf-8")
                    return
                if path == "/api/ledger":
                    body = json.dumps(outer.read_ledger(), ensure_ascii=False).encode("utf-8")
                    self._send(200, body, "application/json; charset=utf-8")
                    return
                self._send(404, b"not found", "text/plain")

            def do_PUT(self) -> None:  # noqa: N802
                path = urlparse(self.path).path
                if path != "/api/ledger":
                    self._send(404, b"not found", "text/plain")
                    return
                length = int(self.headers.get("Content-Length") or 0)
                if length > 20_000_000:
                    self._send(413, b"too large", "text/plain")
                    return
                raw = self.rfile.read(length) if length else b"{}"
                try:
                    data = json.loads(raw.decode("utf-8"))
                    if not isinstance(data, dict) or not isinstance(data.get("accounts"), list):
                        raise ValueError("bad")
                    outer.write_ledger(data)
                except Exception:
                    self._send(400, b"bad ledger", "text/plain")
                    return
                self.send_response(204)
                self.send_header("Cache-Control", "no-store")
                self.end_headers()

        try:
            self._httpd = ThreadingHTTPServer(("127.0.0.1", self.port), Handler)
        except OSError as e:
            return False, f"无法绑定端口 {self.port}：{e}"

        self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)
        self._thread.start()
        return True, f"账本 UI 服务已启动 :{self.port}"

    def stop(self, pump=None) -> None:
        """Stop HTTP server. Optional pump() keeps UI alive during shutdown()."""
        httpd = self._httpd
        self._httpd = None
        thread = self._thread
        self._thread = None
        if not httpd:
            return

        import threading
        import time

        done = {"ok": False}

        def _kill() -> None:
            try:
                httpd.shutdown()
            except Exception:
                pass
            try:
                httpd.server_close()
            except Exception:
                pass
            done["ok"] = True

        t = threading.Thread(target=_kill, daemon=True)
        t.start()
        deadline = time.time() + 8.0
        while t.is_alive() and time.time() < deadline:
            if pump:
                try:
                    pump()
                except Exception:
                    pass
            time.sleep(0.05)
        if thread is not None and thread.is_alive():
            # daemon serve thread; give it a moment after shutdown
            if pump:
                try:
                    pump()
                except Exception:
                    pass


def default_json_path() -> Path:
    # Prefer live ledger; never invent a second schema.
    return Path(r"D:\衡纪\hengji\data\hengji.json")
