"""Background-start the existing ledger Node server. Never modify ledger source/data."""

from __future__ import annotations

import os
import shutil
import socket
import subprocess
import time
from pathlib import Path

from trading_os.paths import DATA_DIR


def _find_node() -> str | None:
    found = shutil.which("node")
    if found:
        return found
    candidates = [
        Path(r"C:\Program Files\nodejs\node.exe"),
        Path(r"C:\Program Files (x86)\nodejs\node.exe"),
    ]
    for p in candidates:
        if p.exists():
            return str(p)
    return None


class LedgerService:
    def __init__(self, root: str, port: int = 4173):
        self.root = Path(root)
        self.port = port
        self._proc: subprocess.Popen | None = None

    @property
    def server_js(self) -> Path:
        return self.root / "server.mjs"

    @property
    def data_json(self) -> Path:
        return self.root / "data" / "hengji.json"

    @property
    def log_path(self) -> Path:
        return DATA_DIR / "ledger_server.log"

    def is_running(self) -> bool:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(0.4)
            return s.connect_ex(("127.0.0.1", self.port)) == 0

    def ensure_running(self) -> tuple[bool, str]:
        if self.is_running():
            return True, "账本服务已就绪"
        if not self.server_js.exists():
            return False, f"找不到服务文件：{self.server_js}"

        node = _find_node()
        if not node:
            return False, "未找到 Node.js"

        DATA_DIR.mkdir(parents=True, exist_ok=True)
        logf = self.log_path.open("a", encoding="utf-8")
        env = os.environ.copy()
        env["HENGJI_NO_OPEN"] = "1"  # 不弹系统浏览器，由 Trading OS 内嵌打开
        try:
            creation = 0
            if hasattr(subprocess, "CREATE_NO_WINDOW"):
                creation |= subprocess.CREATE_NO_WINDOW
            self._proc = subprocess.Popen(
                [node, str(self.server_js)],
                cwd=str(self.root),
                env=env,
                stdout=logf,
                stderr=logf,
                creationflags=creation,
            )
        except OSError as e:
            logf.close()
            return False, f"启动失败：{e}"

        for _ in range(50):
            if self.is_running():
                return True, "账本服务已启动"
            if self._proc.poll() is not None:
                return False, f"账本进程退出，详见 {self.log_path}"
            time.sleep(0.1)
        return False, "账本服务启动超时"

    def stop_owned(self) -> None:
        if self._proc and self._proc.poll() is None:
            self._proc.terminate()
            try:
                self._proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self._proc.kill()
        self._proc = None
