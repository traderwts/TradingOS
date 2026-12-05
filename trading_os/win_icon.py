"""Windows exe + HWND icon branding for TradingOS."""

from __future__ import annotations

import struct
import sys
from pathlib import Path

from trading_os.paths import ROOT

ICO_PATH = ROOT / "assets" / "trading_os.ico"

# Keep HICONs alive for the process lifetime
_HICON_KEEPALIVE: list[int] = []


def _parse_ico(data: bytes) -> tuple[bytes, list[bytes]]:
    """Return (GRPICONDIR bytes, list of RT_ICON image payloads)."""
    if len(data) < 6:
        raise ValueError("ico too small")
    reserved, itype, count = struct.unpack_from("<HHH", data, 0)
    if reserved != 0 or itype != 1 or count < 1:
        raise ValueError("not a valid .ico")
    entries: list[tuple[int, int, int, int, int, int, int]] = []
    off = 6
    for _ in range(count):
        w, h, colors, _res, planes, bitcount, nbytes, img_off = struct.unpack_from(
            "<BBBBHHII", data, off
        )
        entries.append((w, h, colors, planes, bitcount, nbytes, img_off))
        off += 16

    images: list[bytes] = []
    group = bytearray(struct.pack("<HHH", 0, 1, count))
    for i, (w, h, colors, planes, bitcount, nbytes, img_off) in enumerate(entries):
        blob = data[img_off : img_off + nbytes]
        if len(blob) != nbytes:
            raise ValueError("ico image truncated")
        images.append(blob)
        # GRPICONDIRENTRY ends with nID (WORD), not dwImageOffset
        group += struct.pack(
            "<BBBBHHIH",
            w,
            h,
            colors,
            0,
            planes or 1,
            bitcount or 32,
            nbytes,
            i + 1,
        )
    return bytes(group), images


def embed_icon_in_exe(exe: Path, ico: Path | None = None) -> bool:
    """Write trading_os.ico into a PE as RT_GROUP_ICON #1 + RT_ICON #1..N.

    Must run while the target exe is not locked (before launching it).
    """
    if sys.platform != "win32":
        return False
    exe = Path(exe)
    ico = Path(ico) if ico else ICO_PATH
    if not exe.is_file() or not ico.is_file():
        return False
    try:
        import win32api  # type: ignore
        import win32con  # type: ignore
    except ImportError:
        return False

    try:
        group, images = _parse_ico(ico.read_bytes())
    except (OSError, ValueError):
        return False

    try:
        handle = win32api.BeginUpdateResource(str(exe), 0)
    except Exception:
        return False
    discarded = True
    try:
        lang = 1033  # en-US
        for i, img in enumerate(images, start=1):
            win32api.UpdateResource(handle, win32con.RT_ICON, i, img, lang)
        win32api.UpdateResource(handle, win32con.RT_GROUP_ICON, 1, group, lang)
        # Also publish as named icon some shells look for
        try:
            win32api.UpdateResource(handle, win32con.RT_GROUP_ICON, "IDI_ICON1", group, lang)
        except Exception:
            pass
        discarded = False
        win32api.EndUpdateResource(handle, 0)
        return True
    except Exception:
        try:
            win32api.EndUpdateResource(handle, 1 if discarded else 0)
        except Exception:
            pass
        return False


def apply_hwnd_icon(hwnd: int, ico: Path | None = None) -> bool:
    """Force taskbar / Alt-Tab icon via WM_SETICON (works with custom chrome)."""
    if sys.platform != "win32" or not hwnd:
        return False
    ico = Path(ico) if ico else ICO_PATH
    if not ico.is_file():
        return False
    try:
        import win32con  # type: ignore
        import win32gui  # type: ignore
    except ImportError:
        return False

    WM_SETICON = 0x0080
    ICON_SMALL = 0
    ICON_BIG = 1
    try:
        hbig = win32gui.LoadImage(
            0,
            str(ico),
            win32con.IMAGE_ICON,
            0,
            0,
            win32con.LR_LOADFROMFILE | win32con.LR_DEFAULTSIZE,
        )
        hsmall = win32gui.LoadImage(
            0,
            str(ico),
            win32con.IMAGE_ICON,
            16,
            16,
            win32con.LR_LOADFROMFILE,
        )
    except Exception:
        return False
    if not hbig:
        return False
    _HICON_KEEPALIVE.extend([int(hbig), int(hsmall or hbig)])
    try:
        win32gui.SendMessage(int(hwnd), WM_SETICON, ICON_BIG, int(hbig))
        win32gui.SendMessage(int(hwnd), WM_SETICON, ICON_SMALL, int(hsmall or hbig))
    except Exception:
        return False
    return True


def brand_named_exe(python_exe: Path | None = None) -> Path | None:
    """Ensure sibling TradingOS.exe exists, embed icon, return its path."""
    if sys.platform != "win32":
        return None
    src = Path(python_exe or sys.executable).resolve()
    # Prefer pythonw as the silent host
    pyw = src.with_name("pythonw.exe")
    if pyw.is_file():
        src = pyw
    target = src.with_name("TradingOS.exe")
    try:
        import shutil

        if not target.is_file() or target.stat().st_size != src.stat().st_size:
            shutil.copy2(src, target)
    except OSError:
        return None
    embed_icon_in_exe(target, ICO_PATH)
    return target
