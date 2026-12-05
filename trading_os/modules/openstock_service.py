"""Start / wait for local OpenStock (npm run dev:local) when TradingOS boots."""

from __future__ import annotations

import os
import socket
import subprocess
import time
from pathlib import Path
from typing import Callable
from urllib.error import URLError
from urllib.request import urlopen

from trading_os.paths import DATA_DIR, ensure_data_dirs

DEFAULT_ROOT = Path(r"C:\Users\wts\Desktop\量化交易路\10_OpenStock\OpenStock-main")
DEFAULT_URL = "http://127.0.0.1:3000/terminal"
DEFAULT_PORT = 3000
# Survives OpenStock restarts: WiredTiger Mongo + watchlist.json mirror
OPENSTOCK_PERSIST_DIR = DATA_DIR / "openstock"

PumpFn = Callable[[], None]


def _idle(pump: PumpFn | None, seconds: float) -> None:
    """Wait without freezing the UI — short slices + optional pump."""
    deadline = time.time() + max(seconds, 0.0)
    while True:
        if pump:
            try:
                pump()
            except Exception:
                pass
        left = deadline - time.time()
        if left <= 0:
            break
        time.sleep(min(0.15, left))


class OpenStockService:
    def __init__(
        self,
        root: str | Path | None = None,
        url: str | None = None,
        port: int = DEFAULT_PORT,
    ):
        self.root = Path(root) if root else DEFAULT_ROOT
        self.url = (url or DEFAULT_URL).strip() or DEFAULT_URL
        self.port = int(port)
        self._proc: subprocess.Popen | None = None

    @property
    def log_path(self) -> Path:
        return DATA_DIR / "openstock_server.log"

    def is_up(self) -> bool:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(0.4)
            return s.connect_ex(("127.0.0.1", self.port)) == 0

    def _http_ok(self) -> bool:
        try:
            with urlopen(f"http://127.0.0.1:{self.port}/", timeout=2) as r:
                return 200 <= int(getattr(r, "status", 200)) < 500
        except (URLError, OSError, TimeoutError, ValueError):
            return self.is_up()

    def ensure_running(
        self,
        *,
        timeout_sec: float = 90.0,
        on_status: Callable[[str], None] | None = None,
        pump: PumpFn | None = None,
    ) -> tuple[bool, str]:
        def say(msg: str) -> None:
            if on_status:
                on_status(msg)
            if pump:
                try:
                    pump()
                except Exception:
                    pass

        if self.is_up():
            say("OpenStock 已在运行")
            return True, f"OpenStock 就绪 :{self.port}"

        if not self.root.is_dir():
            return False, f"找不到 OpenStock 目录：{self.root}"
        pkg = self.root / "package.json"
        if not pkg.is_file():
            return False, f"找不到 package.json：{pkg}"

        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        ensure_data_dirs()
        OPENSTOCK_PERSIST_DIR.mkdir(parents=True, exist_ok=True)
        say("正在启动 OpenStock（npm run dev:local）…")
        try:
            log_f = self.log_path.open("a", encoding="utf-8", errors="replace")
            log_f.write(f"\n--- start {time.strftime('%Y-%m-%d %H:%M:%S')} ---\n")
            log_f.write(f"persist={OPENSTOCK_PERSIST_DIR}\n")
            log_f.flush()
            # Windows: npm.cmd via shell; CREATE_NEW_PROCESS_GROUP so TradingOS exit doesn't always kill it mid-boot
            creation = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            child_env = {
                **os.environ,
                "OPENSTOCK_PERSIST_DIR": str(OPENSTOCK_PERSIST_DIR),
                "OPENSTOCK_LOCAL_BYPASS": "1",
            }
            self._proc = subprocess.Popen(
                ["npm", "run", "dev:local"],
                cwd=str(self.root),
                stdout=log_f,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
                shell=True,
                creationflags=creation,
                env=child_env,
            )
        except OSError as e:
            return False, f"无法启动 OpenStock：{e}"

        deadline = time.time() + max(timeout_sec, 15.0)
        while time.time() < deadline:
            if self._proc.poll() is not None:
                return False, f"OpenStock 进程退出（code {self._proc.returncode}），见 {self.log_path}"
            if self._http_ok():
                say("OpenStock HTTP 已通")
                return True, f"OpenStock 已启动 :{self.port}"
            say("等待 OpenStock 编译…")
            _idle(pump, 1.0)

        return False, f"OpenStock 启动超时（{int(timeout_sec)}s），日志：{self.log_path}"

    def stop(self, pump: PumpFn | None = None, on_status: Callable[[str], None] | None = None) -> None:
        """Stop the OpenStock process we own (TradingOS exit). Yields via pump."""

        def say(msg: str) -> None:
            if on_status:
                on_status(msg)
            if pump:
                try:
                    pump()
                except Exception:
                    pass

        def _taskkill(pid: int) -> None:
            try:
                # Non-blocking start + poll so UI can breathe
                p = subprocess.Popen(
                    ["taskkill", "/PID", str(pid), "/T", "/F"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                deadline = time.time() + 20.0
                while p.poll() is None and time.time() < deadline:
                    _idle(pump, 0.2)
                if p.poll() is None:
                    try:
                        p.kill()
                    except OSError:
                        pass
            except OSError:
                pass

        proc = self._proc
        self._proc = None
        if proc is not None and proc.poll() is None:
            say(f"结束 OpenStock 进程 {proc.pid}…")
            _taskkill(proc.pid)
            try:
                proc.kill()
            except OSError:
                pass
            _idle(pump, 0.3)

        # If boot reused an already-running server, free the port on exit too.
        if self.is_up():
            say(f"释放端口 {self.port}…")
            try:
                out = subprocess.check_output(
                    ["cmd", "/c", f"netstat -ano | findstr :{self.port}"],
                    text=True,
                    stderr=subprocess.DEVNULL,
                    timeout=8,
                )
            except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired):
                return
            pids: set[int] = set()
            for line in out.splitlines():
                if "LISTENING" not in line.upper():
                    continue
                parts = line.split()
                if not parts:
                    continue
                try:
                    pids.add(int(parts[-1]))
                except ValueError:
                    continue
            for pid in pids:
                if pid <= 0:
                    continue
                say(f"结束监听进程 {pid}…")
                _taskkill(pid)
                _idle(pump, 0.15)
