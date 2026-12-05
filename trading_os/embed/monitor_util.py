"""副屏 / 虚拟屏分辨率对齐 + 移窗。投屏用：避免 VDD 停在 800×600 导致东财「不全」。"""

from __future__ import annotations

try:
    import win32api
    import win32con
    import win32gui

    HAS_WIN32 = True
except ImportError:
    HAS_WIN32 = False


def _monitors() -> list[dict]:
    if not HAS_WIN32:
        return []
    out: list[dict] = []
    for hmon, _hdc, _rect in win32api.EnumDisplayMonitors(None, None):
        try:
            info = win32api.GetMonitorInfo(hmon)
        except Exception:
            continue
        l, t, r, b = info["Monitor"]
        w, h = r - l, b - t
        if w < 200 or h < 200:
            continue
        out.append(
            {
                "hmon": hmon,
                "device": info.get("Device") or "",
                "left": l,
                "top": t,
                "width": w,
                "height": h,
                "primary": bool(info.get("Flags", 0) & win32con.MONITORINFOF_PRIMARY),
                "work": info.get("Work") or info["Monitor"],
            }
        )
    return out


def _device_string(device_name: str) -> str:
    try:
        i = 0
        while True:
            d = win32api.EnumDisplayDevices(None, i)
            if not d.DeviceName:
                break
            if d.DeviceName == device_name:
                return str(d.DeviceString or "")
            i += 1
    except Exception:
        pass
    return ""


def _is_virtual_device(device_name: str) -> bool:
    s = _device_string(device_name).lower()
    name = (device_name or "").lower()
    keys = ("virtual display", "idd", "usb mobile", "mirage", "spacedesk", "vdd")
    return any(k in s for k in keys) or "display29" in name or "display30" in name


def primary_monitor() -> dict | None:
    mons = _monitors()
    for m in mons:
        if m["primary"]:
            return m
    return mons[0] if mons else None


def secondary_monitors() -> list[dict]:
    return [m for m in _monitors() if not m["primary"]]


def secondary_work_area() -> tuple[int, int, int, int] | None:
    """副屏工作区 (left, top, width, height)；优先虚拟屏。"""
    secs = secondary_monitors()
    if not secs:
        return None
    secs.sort(
        key=lambda m: (0 if _is_virtual_device(m["device"]) else 1, -(m["width"] * m["height"]))
    )
    m = secs[0]
    wl, wt, wr, wb = m["work"]
    return int(wl), int(wt), int(wr - wl), int(wb - wt)


def _current_mode(device: str):
    try:
        return win32api.EnumDisplaySettings(device, win32con.ENUM_CURRENT_SETTINGS)
    except Exception:
        return None


def _iter_modes(device: str):
    j = 0
    while True:
        try:
            yield win32api.EnumDisplaySettings(device, j)
        except Exception:
            break
        j += 1
        if j > 200:
            break


def _pick_mode(device: str, tw: int, th: int):
    """选最接近主屏的模式：优先同比例，再比面积，默认 ~60Hz。"""
    target_area = max(tw * th, 1)
    target_ratio = tw / max(th, 1)
    best = None
    best_score = None
    for m in _iter_modes(device):
        w, h = int(m.PelsWidth), int(m.PelsHeight)
        if w < 1280 or h < 720:
            continue
        freq = int(m.DisplayFrequency or 0)
        bpp = int(m.BitsPerPel or 0)
        area = w * h
        ratio = w / max(h, 1)
        # 比例权重大：主屏 3072×1920=16:10，不要误锁到 1080p
        area_pen = abs(area - target_area) / target_area
        ratio_pen = abs(ratio - target_ratio) * 2.5
        over_pen = 0.25 if area > target_area * 1.35 else 0.0
        under_pen = 0.45 if area < target_area * 0.45 else 0.0
        freq_pen = 0.0 if 55 <= freq <= 75 else (0.12 if freq > 0 else 0.4)
        bpp_pen = 0.0 if bpp >= 32 else 0.2
        score = area_pen + ratio_pen + over_pen + under_pen + freq_pen + bpp_pen
        key = (score, abs(area - target_area), abs(freq - 60))
        if best is None or key < best_score:
            best = m
            best_score = key
    return best


def set_display_resolution(device: str, width: int, height: int) -> tuple[bool, str]:
    if not HAS_WIN32 or not device:
        return False, "无设备"
    cur = _current_mode(device)
    if cur is not None and int(cur.PelsWidth) == width and int(cur.PelsHeight) == height:
        return True, f"{device} 已是 {width}×{height}"

    mode = _pick_mode(device, width, height)
    if mode is None:
        return False, f"{device} 无可用模式"

    # 若 pick 已接近，直接用 pick；若调用方指定了精确宽高且存在则覆盖
    exact = None
    for m in _iter_modes(device):
        if int(m.PelsWidth) == width and int(m.PelsHeight) == height:
            if exact is None or abs(int(m.DisplayFrequency) - 60) < abs(
                int(exact.DisplayFrequency) - 60
            ):
                exact = m
    if exact is not None:
        mode = exact

    try:
        mode.Fields = (
            win32con.DM_PELSWIDTH
            | win32con.DM_PELSHEIGHT
            | win32con.DM_BITSPERPEL
            | win32con.DM_DISPLAYFREQUENCY
        )
        flags = win32con.CDS_UPDATEREGISTRY
        rc = int(win32api.ChangeDisplaySettingsEx(device, mode, flags))
    except Exception as e:  # noqa: BLE001
        return False, f"改分辨率失败：{e}"

    if rc not in (win32con.DISP_CHANGE_SUCCESSFUL, 0):
        return False, f"改分辨率返回 {rc}"

    after = _current_mode(device)
    if after is None:
        return True, f"{device} → {int(mode.PelsWidth)}×{int(mode.PelsHeight)}"
    return (
        True,
        f"{device} → {int(after.PelsWidth)}×{int(after.PelsHeight)}@{int(after.DisplayFrequency)}",
    )


def align_virtual_display_resolution() -> tuple[bool, str]:
    """把虚拟屏分辨率拉到接近主屏，避免 800×600 把东财挤残。"""
    if not HAS_WIN32:
        return False, "需要 pywin32"
    primary = primary_monitor()
    if primary is None:
        return False, "无主屏"

    # 物理目标：用当前模式的真实像素（EnumDisplaySettings），不是 DPI 逻辑尺寸
    tw, th = primary["width"], primary["height"]
    try:
        pm = _current_mode(primary["device"])
        if pm is not None:
            tw, th = int(pm.PelsWidth), int(pm.PelsHeight)
    except Exception:
        pass

    secs = secondary_monitors()
    if not secs:
        return False, "无副屏"

    # 只自动改虚拟屏；真副屏不擅自改
    targets = [m for m in secs if _is_virtual_device(m["device"])]
    if not targets:
        return False, "未检测到虚拟屏"

    msgs: list[str] = []
    any_ok = False
    for m in targets:
        ok, msg = set_display_resolution(m["device"], tw, th)
        msgs.append(msg)
        any_ok = any_ok or ok
    return any_ok, "；".join(msgs)


def move_hwnd_to_secondary(hwnd: int, *, maximize: bool = True) -> tuple[bool, str]:
    """把窗口移到副屏（优先虚拟屏）并最大化。"""
    if not HAS_WIN32 or not hwnd or not win32gui.IsWindow(hwnd):
        return False, "无效窗口"
    area = secondary_work_area()
    if area is None:
        return False, "未检测到副屏"
    l, t, w, h = area
    try:
        if win32gui.IsIconic(hwnd):
            win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
        win32gui.SetWindowPos(
            int(hwnd),
            win32con.HWND_TOP,
            int(l + 4),
            int(t + 4),
            int(max(w - 8, 400)),
            int(max(h - 8, 300)),
            win32con.SWP_SHOWWINDOW | win32con.SWP_NOACTIVATE,
        )
        if maximize:
            win32gui.ShowWindow(hwnd, win32con.SW_SHOWMAXIMIZED)
        return True, f"已放到副屏 {w}×{h}"
    except Exception as e:  # noqa: BLE001
        return False, f"移屏失败：{e}"


def prepare_cast_display(hwnd: int | None = None) -> tuple[bool, str]:
    """投屏前：对齐虚拟屏分辨率，可选把源窗放到副屏并最大化。"""
    ok_res, msg_res = align_virtual_display_resolution()
    parts = [msg_res]
    if hwnd:
        ok_mv, msg_mv = move_hwnd_to_secondary(int(hwnd), maximize=True)
        parts.append(msg_mv)
        return ok_res or ok_mv, "；".join(parts)
    return ok_res, msg_res
