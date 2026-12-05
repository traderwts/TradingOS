"""Windows process branding + dark title-bar chrome."""

from __future__ import annotations

import os
import sys
from pathlib import Path


def ensure_tradingos_process() -> None:
    """Re-launch under TradingOS.exe so Task Manager is not 'python'."""
    if sys.platform != "win32":
        return
    if os.environ.get("TRADINGOS_REBRANDED") == "1":
        return
    # Keep debugger attached when launched from an IDE
    if sys.gettrace() is not None:
        return

    exe = Path(sys.executable).resolve()
    stem = exe.stem.lower()
    if stem not in ("python", "pythonw"):
        return

    from trading_os.win_icon import brand_named_exe

    target = brand_named_exe(exe)
    if target is None or not target.is_file():
        return

    root = Path(__file__).resolve().parents[1]
    env = os.environ.copy()
    env["TRADINGOS_REBRANDED"] = "1"
    pp = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = str(root) if not pp else str(root) + os.pathsep + pp
    # Always re-enter as a package module (stable imports)
    args = [str(target), "-m", "trading_os.app", *sys.argv[1:]]
    try:
        os.chdir(root)
        os.execve(str(target), args, env)
    except OSError:
        return

def set_app_user_model_id(app_id: str = "TradingOS.Desktop") -> None:
    if sys.platform != "win32":
        return
    try:
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(app_id)
    except Exception:
        pass


def apply_dark_titlebar(widget) -> None:
    """Native Windows dark title bar (matches black shell)."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        from ctypes import wintypes

        hwnd = int(widget.winId())
        if not hwnd:
            return
        value = wintypes.BOOL(1)
        dwm = ctypes.windll.dwmapi
        # 20 = Win10 20H1+; 19 = earlier immersive dark mode
        for attr in (20, 19):
            try:
                dwm.DwmSetWindowAttribute(
                    wintypes.HWND(hwnd),
                    ctypes.c_uint(attr),
                    ctypes.byref(value),
                    ctypes.sizeof(value),
                )
            except Exception:
                pass
    except Exception:
        pass


def install_custom_chrome(widget) -> None:
    """纯黑自定义标题栏，但保留 WS_THICKFRAME。

    Qt.FramelessWindowHint 会剥掉 thick-frame，切屏 DPI / 输入法候选框
    时 DWM 无法平滑合成，整窗容易闪。这里留住原生边框能力，再用
    WM_NCCALCSIZE 把非客户区收成 0，视觉上仍是无边框纯黑。
    """
    if sys.platform != "win32":
        return
    try:
        import ctypes
        from ctypes import wintypes

        hwnd = int(widget.winId())
        if not hwnd:
            return

        user32 = ctypes.windll.user32
        dwm = ctypes.windll.dwmapi

        GWL_STYLE = -16
        WS_CAPTION = 0x00C00000
        WS_THICKFRAME = 0x00040000
        WS_MAXIMIZEBOX = 0x00010000
        WS_MINIMIZEBOX = 0x00020000
        WS_SYSMENU = 0x00080000

        style = user32.GetWindowLongW(hwnd, GWL_STYLE)
        style |= WS_CAPTION | WS_THICKFRAME | WS_MAXIMIZEBOX | WS_MINIMIZEBOX | WS_SYSMENU
        user32.SetWindowLongW(hwnd, GWL_STYLE, style)

        class MARGINS(ctypes.Structure):
            _fields_ = [
                ("cxLeftWidth", ctypes.c_int),
                ("cxRightWidth", ctypes.c_int),
                ("cyTopHeight", ctypes.c_int),
                ("cyBottomHeight", ctypes.c_int),
            ]

        # 1px 延伸即可启用 DWM 合成，避免无边框整窗重绘闪烁
        margins = MARGINS(1, 1, 1, 1)
        dwm.DwmExtendFrameIntoClientArea(wintypes.HWND(hwnd), ctypes.byref(margins))

        # 关掉最大化/还原过渡动画（也会闪一下）
        disabled = wintypes.BOOL(1)
        try:
            dwm.DwmSetWindowAttribute(
                wintypes.HWND(hwnd),
                ctypes.c_uint(3),  # DWMWA_TRANSITIONS_FORCEDISABLED
                ctypes.byref(disabled),
                ctypes.sizeof(disabled),
            )
        except Exception:
            pass

        apply_dark_titlebar(widget)

        SWP_NOSIZE = 0x0001
        SWP_NOMOVE = 0x0002
        SWP_NOZORDER = 0x0004
        SWP_FRAMECHANGED = 0x0020
        user32.SetWindowPos(
            hwnd,
            0,
            0,
            0,
            0,
            0,
            SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_FRAMECHANGED,
        )
    except Exception:
        pass
