"""OBS-style window list for WGC — pick by title, not by process."""

from __future__ import annotations

try:
    import win32con
    import win32gui

    HAS_WIN32 = True
except ImportError:
    HAS_WIN32 = False


def _normal_size(hwnd: int) -> tuple[int, int]:
    """Client-ish size; minimized windows use restored placement (OBS-like)."""
    try:
        if win32gui.IsIconic(hwnd):
            place = win32gui.GetWindowPlacement(hwnd)
            # place[4] = rcNormalPosition (left, top, right, bottom)
            l, t, r, b = place[4]
            return max(0, r - l), max(0, b - t)
        left, top, right, bottom = win32gui.GetWindowRect(hwnd)
        return max(0, right - left), max(0, bottom - top)
    except Exception:
        return 0, 0


def list_windows(*, min_w: int = 400, min_h: int = 300) -> list[tuple[int, str]]:
    """Top-level titled windows — OBS window source list (title only)."""
    if not HAS_WIN32:
        return []
    rows: list[tuple[int, int, str]] = []

    def enum_cb(hwnd, _) -> None:
        if win32gui.GetParent(hwnd):
            return
        visible = bool(win32gui.IsWindowVisible(hwnd))
        iconic = bool(win32gui.IsIconic(hwnd))
        # Minimized still listed (taskbar apps); skip fully hidden
        if not (visible or iconic):
            return
        title = (win32gui.GetWindowText(hwnd) or "").strip()
        if not title:
            return
        # Skip tool windows without caption style when tiny
        try:
            style = win32gui.GetWindowLong(hwnd, win32con.GWL_STYLE)
        except Exception:
            style = 0
        w, h = _normal_size(hwnd)
        if w < min_w or h < min_h:
            # Still keep minimized apps with a real restored size below filter
            # only if they look like a main window (has caption / thickframe)
            if not (iconic and (style & win32con.WS_CAPTION) and w >= 200 and h >= 100):
                return
        rows.append((w * h, int(hwnd), title))

    win32gui.EnumWindows(enum_cb, None)
    rows.sort(reverse=True)
    return [(hwnd, title) for _area, hwnd, title in rows]


def find_by_title_substr(substr: str) -> list[tuple[int, str]]:
    sub = (substr or "").strip()
    if not sub:
        return []
    # Looser size so minimized 东方财富终端 still matches
    hits = [(h, t) for h, t in list_windows(min_w=200, min_h=100) if sub in t]
    return hits
