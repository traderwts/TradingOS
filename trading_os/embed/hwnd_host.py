"""Best-effort native window hosting. Falls back cleanly when embed fails."""

from __future__ import annotations

import ctypes
import subprocess
import time
from pathlib import Path

from PyQt5.QtCore import QTimer
from PyQt5.QtWidgets import QLabel, QVBoxLayout, QWidget

try:
    import win32con
    import win32gui
    import win32process

    HAS_WIN32 = True
except ImportError:  # pragma: no cover
    HAS_WIN32 = False


user32 = ctypes.windll.user32 if hasattr(ctypes, "windll") else None


class HwndHost(QWidget):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._hwnd = 0
        self._proc: subprocess.Popen | None = None
        self._embedded = False
        self._orig_style = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.hint = QLabel("等待嵌入…")
        self.hint.setStyleSheet("color:#9a9a9a; padding:16px;")
        layout.addWidget(self.hint)
        self._resize_timer = QTimer(self)
        self._resize_timer.setInterval(400)
        self._resize_timer.timeout.connect(self._fit)

    def launch_and_embed(self, exe: str, timeout: float = 12.0) -> tuple[bool, str]:
        if not HAS_WIN32:
            return False, "未安装 pywin32，无法嵌入"
        path = Path(exe)
        if not path.exists():
            return False, f"找不到程序：{exe}"
        try:
            self._proc = subprocess.Popen(
                [str(path)],
                cwd=str(path.parent),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except OSError as e:
            return False, f"启动失败：{e}"

        pid = self._proc.pid
        deadline = time.time() + timeout
        hwnd = 0
        while time.time() < deadline:
            hwnd = self._find_main_hwnd(pid)
            if hwnd:
                break
            if self._proc.poll() is not None:
                return False, "进程已退出，无法嵌入"
            time.sleep(0.25)

        if not hwnd:
            return False, "超时未找到主窗口，请改用独立窗口模式"

        return self.attach(hwnd)

    def attach(self, hwnd: int) -> tuple[bool, str]:
        if not HAS_WIN32 or not hwnd:
            return False, "无效 HWND"
        try:
            self.hint.hide()
            host = int(self.winId())
            self._orig_style = win32gui.GetWindowLong(hwnd, win32con.GWL_STYLE)
            style = self._orig_style
            style &= ~win32con.WS_CAPTION
            style &= ~win32con.WS_THICKFRAME
            style |= win32con.WS_CHILD
            win32gui.SetWindowLong(hwnd, win32con.GWL_STYLE, style)
            win32gui.SetParent(hwnd, host)
            self._hwnd = hwnd
            self._embedded = True
            self._fit()
            self._resize_timer.start()
            return True, "嵌入成功"
        except Exception as e:  # noqa: BLE001
            self._embedded = False
            return False, f"嵌入失败：{e}"

    def detach(self) -> None:
        self._resize_timer.stop()
        if not self._embedded or not self._hwnd or not HAS_WIN32:
            self._hwnd = 0
            self._embedded = False
            return
        try:
            win32gui.SetParent(self._hwnd, 0)
            if self._orig_style is not None:
                win32gui.SetWindowLong(self._hwnd, win32con.GWL_STYLE, self._orig_style)
            win32gui.ShowWindow(self._hwnd, win32con.SW_RESTORE)
        except Exception:
            pass
        self._hwnd = 0
        self._embedded = False
        self.hint.show()
        self.hint.setText("已解除嵌入")

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._fit()

    def _fit(self) -> None:
        if not self._embedded or not self._hwnd or not HAS_WIN32:
            return
        try:
            if not win32gui.IsWindow(self._hwnd):
                self._embedded = False
                self._resize_timer.stop()
                self.hint.show()
                self.hint.setText("目标窗口已关闭")
                return
            w, h = self.width(), self.height()
            win32gui.MoveWindow(self._hwnd, 0, 0, max(w, 1), max(h, 1), True)
        except Exception:
            pass

    @staticmethod
    def _find_main_hwnd(pid: int) -> int:
        found = []

        def enum_cb(hwnd, _):
            if not win32gui.IsWindowVisible(hwnd):
                return
            _, wpid = win32process.GetWindowThreadProcessId(hwnd)
            if wpid != pid:
                return
            # skip tiny tool windows
            try:
                l, t, r, b = win32gui.GetWindowRect(hwnd)
                if (r - l) < 200 or (b - t) < 150:
                    return
            except Exception:
                return
            title = win32gui.GetWindowText(hwnd) or ""
            # prefer titled top-level-ish windows
            found.append((1 if title else 0, (r - l) * (b - t), hwnd))

        win32gui.EnumWindows(enum_cb, None)
        if not found:
            return 0
        found.sort(reverse=True)
        return found[0][2]
