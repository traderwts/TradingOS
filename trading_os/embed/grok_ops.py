"""Thin hands for Grok Bot: paste-send / vision-copy / vision-switch. No LLM."""

from __future__ import annotations

import time

from trading_os.embed import grok_vision as gv
from trading_os.embed import window_picker as wp

try:
    import win32api
    import win32clipboard
    import win32con
    import win32gui

    HAS_WIN32 = True
except ImportError:
    HAS_WIN32 = False

_KEYEVENTF_KEYUP = 0x0002

DEFAULT_CHATS = ("Grok大小姐", "学习助手", "Grok小助理", "科研助手", "基本面助理")


def find_grok_hwnd() -> int:
    for sub in ("Grok Bot", "Grok"):
        hits = wp.find_by_title_substr(sub)
        if hits:
            return int(hits[0][0])
    return 0


def chat_names(raw: str | None = None) -> list[str]:
    if raw:
        parts = [p.strip() for p in str(raw).replace("，", ",").split(",") if p.strip()]
        if parts:
            return parts
    return list(DEFAULT_CHATS)


def _clipboard_set_text(text: str) -> None:
    win32clipboard.OpenClipboard()
    try:
        win32clipboard.EmptyClipboard()
        win32clipboard.SetClipboardData(win32con.CF_UNICODETEXT, text)
    finally:
        win32clipboard.CloseClipboard()


def _clipboard_get_text() -> str:
    win32clipboard.OpenClipboard()
    try:
        if win32clipboard.IsClipboardFormatAvailable(win32con.CF_UNICODETEXT):
            return win32clipboard.GetClipboardData(win32con.CF_UNICODETEXT) or ""
        return ""
    finally:
        win32clipboard.CloseClipboard()


def _key_down(vk: int) -> None:
    win32api.keybd_event(vk, 0, 0, 0)


def _key_up(vk: int) -> None:
    win32api.keybd_event(vk, 0, _KEYEVENTF_KEYUP, 0)


def _tap(vk: int) -> None:
    _key_down(vk)
    _key_up(vk)


def _ctrl_combo(vk: int) -> None:
    _key_down(win32con.VK_CONTROL)
    _tap(vk)
    _key_up(win32con.VK_CONTROL)


def _cursor_pos() -> tuple[int, int]:
    try:
        return win32api.GetCursorPos()
    except Exception:
        return (0, 0)


def _set_cursor(pos: tuple[int, int]) -> None:
    try:
        win32api.SetCursorPos((int(pos[0]), int(pos[1])))
    except Exception:
        pass


def _click_screen(x: int, y: int) -> None:
    win32api.SetCursorPos((int(x), int(y)))
    win32api.mouse_event(win32con.MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
    win32api.mouse_event(win32con.MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)


def _foreground(hwnd: int) -> bool:
    try:
        if win32gui.IsIconic(hwnd):
            win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
        win32gui.ShowWindow(hwnd, win32con.SW_SHOW)
        win32gui.SetForegroundWindow(hwnd)
        time.sleep(0.12)
        return True
    except Exception:
        return False


def _restore_hwnd(hwnd: int | None) -> None:
    if not hwnd:
        return
    try:
        win32gui.SetForegroundWindow(int(hwnd))
    except Exception:
        pass


def _window_box(hwnd: int) -> tuple[int, int, int, int]:
    l, t, r, b = win32gui.GetWindowRect(hwnd)
    return l, t, r - l, b - t


def send_text(text: str, *, restore: int | None = None) -> tuple[bool, str]:
    """Paste into Grok input (bottom) and Enter."""
    if not HAS_WIN32:
        return False, "需要 pywin32"
    text = (text or "").strip()
    if not text:
        return False, "没有要发送的内容"
    hwnd = find_grok_hwnd()
    if not hwnd:
        return False, "未找到 Grok 窗口"
    saved_pos = _cursor_pos()
    try:
        _clipboard_set_text(text)
        if not _foreground(hwnd):
            _set_cursor(saved_pos)
            return False, "无法前置 Grok"
        l, t, w, h = _window_box(hwnd)
        # 发送仍点底部输入；若 OCR 到「发消息」则跟视觉走
        click_x, click_y = l + w // 2, t + h - 56
        bgr, hits, _msg = gv.capture_and_ocr(hwnd)
        if bgr is not None and hits:
            ih, iw = bgr.shape[:2]
            for hit in hits:
                if "发消息" in hit.text or (hit.text.startswith("给") and "发" in hit.text):
                    click_x, click_y = gv.img_to_screen(hwnd, hit.cx, hit.cy, iw, ih)
                    break
        _click_screen(click_x, click_y)
        time.sleep(0.08)
        _ctrl_combo(ord("A"))
        time.sleep(0.04)
        _ctrl_combo(ord("V"))
        time.sleep(0.08)
        _tap(win32con.VK_RETURN)
        time.sleep(0.05)
        _restore_hwnd(restore)
        _set_cursor(saved_pos)
        return True, "已发送到 Grok"
    except Exception as e:  # noqa: BLE001
        _restore_hwnd(restore)
        _set_cursor(saved_pos)
        return False, f"发送失败：{e}"


def copy_latest(*, restore: int | None = None) -> tuple[bool, str]:
    """视觉定位最新消息 → 三击复制；失败则退回 OCR 文本。鼠标归位。"""
    if not HAS_WIN32:
        return False, "需要 pywin32"
    hwnd = find_grok_hwnd()
    if not hwnd:
        return False, "未找到 Grok 窗口"
    saved_pos = _cursor_pos()
    try:
        marker = f"__tos_mark_{int(time.time())}__"
        _clipboard_set_text(marker)
        if not _foreground(hwnd):
            _set_cursor(saved_pos)
            return False, "无法前置 Grok"

        bgr, hits, msg = gv.capture_and_ocr(hwnd)
        if bgr is None:
            _restore_hwnd(restore)
            _set_cursor(saved_pos)
            return False, msg
        ih, iw = bgr.shape[:2]
        latest = gv.find_latest_message_hit(hits, iw, ih)
        if latest is None:
            _restore_hwnd(restore)
            _set_cursor(saved_pos)
            return False, "视觉未找到最新消息"

        sx, sy = gv.img_to_screen(hwnd, latest.cx, latest.cy, iw, ih)
        _click_screen(sx, sy)
        time.sleep(0.1)
        for _ in range(3):
            win32api.mouse_event(win32con.MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
            win32api.mouse_event(win32con.MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
            time.sleep(0.04)
        time.sleep(0.06)
        _ctrl_combo(ord("C"))
        time.sleep(0.12)
        got = _clipboard_get_text().strip()
        _restore_hwnd(restore)
        _set_cursor(saved_pos)

        if got and got != marker:
            return True, got
        # 剪贴板失败：用 OCR 拼附近行当兜底
        near = [
            h
            for h in hits
            if abs(h.cy - latest.cy) < 90
            and iw * 0.28 <= h.cx <= iw * 0.88
        ]
        near.sort(key=lambda x: (x.cy, x.cx))
        ocr_text = "\n".join(h.text for h in near).strip()
        if ocr_text:
            _clipboard_set_text(ocr_text)
            return True, ocr_text + "\n（OCR 兜底）"
        return False, "没拷到内容（可再点一次）"
    except Exception as e:  # noqa: BLE001
        _restore_hwnd(restore)
        _set_cursor(saved_pos)
        return False, f"复制失败：{e}"


def switch_next(
    current: int,
    *,
    names: list[str] | None = None,
    restore: int | None = None,
) -> tuple[bool, str, int]:
    """头像指纹识别左栏会话 → 点下一个（缩放无关）。返回 (ok, msg, new_index)。"""
    if not HAS_WIN32:
        return False, "需要 pywin32", current
    names = names or list(DEFAULT_CHATS)
    hwnd = find_grok_hwnd()
    if not hwnd:
        return False, "未找到 Grok 窗口", current
    saved_pos = _cursor_pos()
    try:
        if not _foreground(hwnd):
            _set_cursor(saved_pos)
            return False, "无法前置 Grok", current

        from trading_os.embed.window_mirror import capture_hwnd_bgr

        bgr = capture_hwnd_bgr(hwnd)
        if bgr is None:
            _restore_hwnd(restore)
            _set_cursor(saved_pos)
            return False, "截窗失败（窗口最小化？）", current
        ih, iw = bgr.shape[:2]

        # 名用 OCR 定序，点击落在名左侧头像（图像定位，抗缩放）
        hits: list = []
        try:
            hits = gv._run_ocr(bgr)  # noqa: SLF001
        except Exception:
            hits = []
        targets = gv.find_chat_avatar_targets(bgr, hits, names)
        if len(targets) < 2:
            _restore_hwnd(restore)
            _set_cursor(saved_pos)
            return False, "未识别到会话头像", current

        n = len(targets)
        nxt = (int(current) + 1) % n
        label, av = targets[nxt]
        sx, sy = gv.img_to_screen(hwnd, av.cx, av.cy, iw, ih)
        _click_screen(sx, sy)
        time.sleep(0.18)
        _restore_hwnd(restore)
        _set_cursor(saved_pos)
        return True, f"已切换 → {label}（头像 {nxt + 1}/{n}）", nxt
    except Exception as e:  # noqa: BLE001
        _restore_hwnd(restore)
        _set_cursor(saved_pos)
        return False, f"切换失败：{e}", current
