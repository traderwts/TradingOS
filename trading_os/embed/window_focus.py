"""Find / launch / focus native market apps. Cast targets exclude dialogs."""

from __future__ import annotations

import ctypes
import subprocess
import time
from ctypes import wintypes
from pathlib import Path

try:
    import win32con
    import win32gui
    import win32process

    HAS_WIN32 = True
except ImportError:  # pragma: no cover
    HAS_WIN32 = False


TITLE_HINTS: dict[str, tuple[str, ...]] = {
    "eastmoney": ("东方财富", "东方财富终端", "Choice"),
    # 远航版标题经常为空 / Hidden Window，主要靠进程 happExe
    "ths": ("同花顺", "远航", "iFinD", "Hexin"),
}

PROC_HINTS: dict[str, tuple[str, ...]] = {
    "eastmoney": ("mainfree.exe", "eastmoney.exe", "dfcf.exe"),
    # 同花顺远航版主进程是 happExe.exe（配置里常写 happ.exe）
    "ths": ("happexe.exe", "happ.exe"),
}

# Never treat these as the main quote UI (showing them causes popup spam)
_SKIP_TITLES = {
    "",
    "Hidden Window",
    "TradeModule",
    "TradeMainManager",
    "XgqChooseTypeDialog",
    "预警",
    "Dialog",
    "ShortDecision",
    "DlgBulletScreenList",
    "设置交易宝",
}
_SKIP_CLASSES = {
    "#32770",
    "TradeModuleClassName",
    "TradeMainManagerClassName",
    "XgqChooseTypeDialog",
    "DlgBulletScreenList",
}

_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000


def _process_image_name(pid: int) -> str:
    if not HAS_WIN32:
        return ""
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(260)
        size = wintypes.DWORD(260)
        if kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            return Path(buf.value).name.lower()
    finally:
        kernel32.CloseHandle(handle)
    return ""


def _is_junk(title: str, cls: str) -> bool:
    if title in _SKIP_TITLES:
        return True
    if cls in _SKIP_CLASSES:
        return True
    if cls.startswith("Afx:") and "终端" not in title and "同花顺" not in title:
        # many EM tool windows; keep only if titled as main product
        if not any(k in title for k in ("东方财富", "同花顺", "远航", "Choice")):
            return True
    return False


def find_cast_targets(app_key: str, exe: str = "") -> list[tuple[int, str, int]]:
    """Main UI candidates only — no dialogs, no ShowWindow side effects."""
    if not HAS_WIN32:
        return []
    titles = TITLE_HINTS.get(app_key, ())
    procs = list(PROC_HINTS.get(app_key, ()))
    prefer = ""
    if exe:
        prefer = Path(exe).name.lower()
        procs.append(prefer)
        if prefer == "happ.exe":
            procs.append("happexe.exe")
            prefer = "happexe.exe"
    procs_set = {p.lower() for p in procs}
    rows: list[tuple[int, int, str, int]] = []

    def enum_cb(hwnd, _) -> None:
        if not win32gui.IsWindow(hwnd):
            return
        try:
            left, top, right, bottom = win32gui.GetWindowRect(hwnd)
            w, h = right - left, bottom - top
        except Exception:
            return
        if w < 640 or h < 400:
            return
        title = win32gui.GetWindowText(hwnd) or ""
        try:
            cls = win32gui.GetClassName(hwnd) or ""
        except Exception:
            cls = ""
        _, pid = win32process.GetWindowThreadProcessId(hwnd)
        image = _process_image_name(pid)
        if image not in procs_set:
            return
        # 远航: Chrome_WidgetWin / HwndWrapper[happExe] 才是主壳；标题常空
        is_yuanhang_shell = (
            image in ("happexe.exe", "happ.exe")
            and (cls.startswith("Chrome_WidgetWin") or cls.startswith("HwndWrapper[happExe"))
        )
        is_shell = cls.startswith("Chrome_WidgetWin") or "HwndWrapper" in cls
        if _is_junk(title, cls) and not (is_shell and w >= 900 and h >= 500):
            return
        if image in ("happexe.exe", "happ.exe") and not is_yuanhang_shell:
            # 远航不要误抓其它杂窗
            if not any(t in title for t in titles):
                return
        area = w * h
        score = area
        if win32gui.IsWindowVisible(hwnd) and not win32gui.IsIconic(hwnd):
            score += 50_000_000
        if any(t in title for t in titles):
            score += 20_000_000
        if prefer and image == prefer:
            score += 10_000_000
        # 远航优先 Chromium 主视图
        if image in ("happexe.exe", "happ.exe") and cls.startswith("Chrome_WidgetWin"):
            score += 30_000_000
        elif cls.startswith("Chrome_WidgetWin"):
            score += 8_000_000
        if image in ("happexe.exe", "happ.exe") and cls.startswith("HwndWrapper[happExe"):
            score += 5_000_000
        rows.append((score, hwnd, title or cls, pid))

    win32gui.EnumWindows(enum_cb, None)
    rows.sort(reverse=True)
    return [(hwnd, title, pid) for _, hwnd, title, pid in rows]


def find_app_windows(app_key: str, exe: str = "", *, min_area: int = 0) -> list[tuple[int, str, int]]:
    """Alias used by mirror — cast-safe targets only."""
    hits = find_cast_targets(app_key, exe)
    if min_area <= 0:
        return hits
    out = []
    for hwnd, title, pid in hits:
        try:
            left, top, right, bottom = win32gui.GetWindowRect(hwnd)
            if (right - left) * (bottom - top) < min_area:
                continue
        except Exception:
            continue
        out.append((hwnd, title, pid))
    return out or hits


def find_windows_by_titles(hints: tuple[str, ...]) -> list[tuple[int, str, int]]:
    if not HAS_WIN32:
        return []
    found: list[tuple[int, str, int]] = []

    def enum_cb(hwnd, _) -> None:
        if not win32gui.IsWindowVisible(hwnd):
            return
        title = win32gui.GetWindowText(hwnd) or ""
        if not any(h in title for h in hints):
            return
        try:
            left, top, right, bottom = win32gui.GetWindowRect(hwnd)
            if (right - left) < 640 or (bottom - top) < 400:
                return
        except Exception:
            return
        _, pid = win32process.GetWindowThreadProcessId(hwnd)
        found.append((hwnd, title, pid))

    win32gui.EnumWindows(enum_cb, None)
    return found


def foreground(hwnd: int) -> tuple[bool, str]:
    if not HAS_WIN32 or not hwnd or not win32gui.IsWindow(hwnd):
        return False, "窗口无效"
    try:
        if win32gui.IsIconic(hwnd):
            win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
        win32gui.ShowWindow(hwnd, win32con.SW_SHOW)
        win32gui.SetForegroundWindow(hwnd)
        title = win32gui.GetWindowText(hwnd) or ""
        return True, f"已前置：{title or hex(hwnd)}"
    except Exception as e:  # noqa: BLE001
        return False, f"前置失败：{e}"


def launch_exe(exe: str) -> tuple[bool, str]:
    path = Path(exe)
    if not path.exists():
        return False, f"找不到程序：{exe}"
    try:
        subprocess.Popen(
            [str(path)],
            cwd=str(path.parent),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return True, f"已启动：{path.name}"
    except OSError as e:
        return False, f"启动失败：{e}"


def launch_or_focus(
    exe: str,
    hints: tuple[str, ...],
    wait_sec: float = 14.0,
    app_key: str = "",
) -> tuple[bool, str]:
    existing = find_cast_targets(app_key, exe) if app_key else find_windows_by_titles(hints)
    if existing:
        return foreground(existing[0][0])
    ok, msg = launch_exe(exe)
    if not ok:
        return False, msg
    deadline = time.time() + wait_sec
    while time.time() < deadline:
        hits = find_cast_targets(app_key, exe) if app_key else find_windows_by_titles(hints)
        if hits:
            ok2, msg2 = foreground(hits[0][0])
            return ok2, f"{msg} · {msg2}"
        time.sleep(0.35)
    return False, f"{msg}，超时未找到主窗口"


def soft_unminimize(hwnd: int) -> None:
    """Only restore if minimized — never broadcast-show dialogs."""
    if not HAS_WIN32 or not hwnd:
        return
    try:
        if win32gui.IsIconic(hwnd):
            win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
    except Exception:
        pass


def prepare_for_wgc(hwnd: int) -> None:
    """No-op: never ShowWindow / RESTORE — user keeps source window as-is (OBS-like)."""
    return


def root_window_from_point(x: int, y: int) -> int:
    """HWND of the top-level window under screen point (for 点选窗口)."""
    if not HAS_WIN32:
        return 0
    try:
        hwnd = win32gui.WindowFromPoint((int(x), int(y)))
        if not hwnd:
            return 0
        # GA_ROOT = 2
        root = win32gui.GetAncestor(hwnd, 2)
        return int(root or hwnd)
    except Exception:
        return 0


def describe_hwnd(hwnd: int) -> str:
    if not HAS_WIN32 or not hwnd or not win32gui.IsWindow(hwnd):
        return "无效窗口"
    title = win32gui.GetWindowText(hwnd) or ""
    try:
        cls = win32gui.GetClassName(hwnd) or ""
    except Exception:
        cls = ""
    _, pid = win32process.GetWindowThreadProcessId(hwnd)
    image = _process_image_name(pid)
    label = title or cls or image or hex(hwnd)
    return f"{label} · {image} · {hex(hwnd)}"


def pick_window_under_cursor() -> tuple[int, str]:
    """Capture the top-level window currently under the mouse."""
    if not HAS_WIN32:
        return 0, "无 win32"
    try:
        import win32api

        x, y = win32api.GetCursorPos()
    except Exception:
        return 0, "无法读取鼠标位置"
    hwnd = root_window_from_point(x, y)
    if not hwnd:
        return 0, "光标下没有窗口"
    return hwnd, describe_hwnd(hwnd)
