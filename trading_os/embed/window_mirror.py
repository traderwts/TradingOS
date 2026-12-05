"""PrintWindow mirror — no ShowWindow, no WGC; canvas never resizes the main window."""

from __future__ import annotations

import ctypes
from ctypes import wintypes

import numpy as np
from PyQt5.QtCore import QSize, Qt, QTimer
from PyQt5.QtGui import QColor, QImage, QPainter, QPixmap
from PyQt5.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from trading_os.embed import window_focus as wf

try:
    import win32con
    import win32gui
    import win32ui

    HAS_WIN32 = True
except ImportError:
    HAS_WIN32 = False

# user32.PrintWindow — not always exposed on win32gui
_PW_RENDERFULLCONTENT = 0x00000002
_DWMWA_EXTENDED_FRAME_BOUNDS = 9
_PrintWindow = None
_DwmGetWindowAttribute = None
_GetDpiForWindow = None
if HAS_WIN32:
    _PrintWindow = ctypes.windll.user32.PrintWindow
    _PrintWindow.argtypes = [wintypes.HWND, wintypes.HDC, wintypes.UINT]
    _PrintWindow.restype = wintypes.BOOL
    try:
        _DwmGetWindowAttribute = ctypes.windll.dwmapi.DwmGetWindowAttribute
        _DwmGetWindowAttribute.argtypes = [
            wintypes.HWND,
            wintypes.DWORD,
            ctypes.c_void_p,
            wintypes.DWORD,
        ]
        _DwmGetWindowAttribute.restype = ctypes.c_long
    except Exception:
        _DwmGetWindowAttribute = None
    try:
        _GetDpiForWindow = ctypes.windll.user32.GetDpiForWindow
        _GetDpiForWindow.argtypes = [wintypes.HWND]
        _GetDpiForWindow.restype = wintypes.UINT
    except Exception:
        _GetDpiForWindow = None


def _rect_size(l: int, t: int, r: int, b: int) -> tuple[int, int]:
    return max(0, int(r) - int(l)), max(0, int(b) - int(t))


def _dwm_frame_size(hwnd: int) -> tuple[int, int] | None:
    """Physical outer size (handles Per-Monitor DPI). Prefer over GetWindowRect."""
    if not _DwmGetWindowAttribute:
        return None
    rect = wintypes.RECT()
    try:
        hr = int(
            _DwmGetWindowAttribute(
                int(hwnd),
                _DWMWA_EXTENDED_FRAME_BOUNDS,
                ctypes.byref(rect),
                ctypes.sizeof(rect),
            )
        )
    except Exception:
        return None
    if hr != 0:
        return None
    w, h = _rect_size(rect.left, rect.top, rect.right, rect.bottom)
    if w < 64 or h < 64:
        return None
    return w, h


def _process_dpi_unaware() -> bool:
    """True when Win32 rects are virtualized (need DPI upscale)."""
    try:
        ctx = int(ctypes.windll.user32.GetThreadDpiAwarenessContext())
        # USER_DEFAULT / UNAWARE / UNAWARE_GDISCALED → virtualized coords
        # Compare against UNAWARE (-1) via AreDpiAwarenessContextsEqual when possible
        are = getattr(ctypes.windll.user32, "AreDpiAwarenessContextsEqual", None)
        if are:
            for unaware in (-1, -5):  # UNAWARE, UNAWARE_GDISCALED
                if bool(are(ctx, unaware)):
                    return True
            return False
    except Exception:
        pass
    return False


def _dpi_scale_for(hwnd: int) -> float:
    """Window DPI / 96 — only apply when this process is DPI-unaware."""
    if not _process_dpi_unaware() or not _GetDpiForWindow:
        return 1.0
    try:
        dpi = int(_GetDpiForWindow(int(hwnd)) or 96)
    except Exception:
        return 1.0
    if dpi < 48:
        return 1.0
    return max(dpi / 96.0, 1.0)


def _window_size(hwnd: int) -> tuple[int, int]:
    """Capture bitmap size in *physical* pixels (自适应主屏/副屏/虚拟屏 DPI)."""
    try:
        if win32gui.IsIconic(hwnd):
            place = win32gui.GetWindowPlacement(hwnd)
            l, t, r, b = place[4]
            w, h = _rect_size(l, t, r, b)
            scale = _dpi_scale_for(hwnd)
            return max(0, int(round(w * scale))), max(0, int(round(h * scale)))

        # DWM 扩展边框 = 真实物理像素，换屏/换 DPI 都准
        phys = _dwm_frame_size(hwnd)
        if phys is not None:
            return phys

        l, t, r, b = win32gui.GetWindowRect(hwnd)
        w, h = _rect_size(l, t, r, b)
        if w < 64 or h < 64:
            place = win32gui.GetWindowPlacement(hwnd)
            l, t, r, b = place[4]
            w, h = _rect_size(l, t, r, b)
        scale = _dpi_scale_for(hwnd)
        return max(0, int(round(w * scale))), max(0, int(round(h * scale)))
    except Exception:
        return 0, 0


def _frame_ok(arr: np.ndarray) -> bool:
    """Reject empty / mostly-black PrintWindow results (GPU/最小化常见)."""
    h, w = arr.shape[:2]
    sample = arr[:: max(h // 32, 1), :: max(w // 32, 1), :3]
    if sample.size == 0:
        return False
    if int(sample.max()) < 12:
        return False
    # 整幅几乎全黑也丢（偶尔只有边角噪点也能过 max）
    if float(sample.mean()) < 6.0:
        return False
    return True


def capture_hwnd_bgr(hwnd: int) -> np.ndarray | None:
    """PrintWindow → BGR uint8 (H,W,3). For mirror + OCR. Never ShowWindow."""
    if not HAS_WIN32 or not _PrintWindow or not hwnd or not win32gui.IsWindow(hwnd):
        return None
    try:
        if win32gui.IsIconic(hwnd):
            return None
    except Exception:
        pass
    w, h = _window_size(hwnd)
    if w < 64 or h < 64 or w > 8192 or h > 8192:
        return None

    hwnd_dc = None
    mfc_dc = None
    save_dc = None
    bitmap = None
    try:
        hwnd_dc = win32gui.GetWindowDC(hwnd)
        if not hwnd_dc:
            return None
        mfc_dc = win32ui.CreateDCFromHandle(hwnd_dc)
        save_dc = mfc_dc.CreateCompatibleDC()
        bitmap = win32ui.CreateBitmap()
        bitmap.CreateCompatibleBitmap(mfc_dc, w, h)
        save_dc.SelectObject(bitmap)

        hdc = save_dc.GetSafeHdc()
        ok = bool(_PrintWindow(int(hwnd), int(hdc), _PW_RENDERFULLCONTENT))
        if not ok:
            ok = bool(_PrintWindow(int(hwnd), int(hdc), 0))
        if not ok:
            try:
                save_dc.BitBlt((0, 0), (w, h), mfc_dc, (0, 0), win32con.SRCCOPY)
            except Exception:
                return None

        bmp_str = bitmap.GetBitmapBits(True)
        raw = np.frombuffer(bmp_str, dtype=np.uint8)
        if raw.size < w * h * 4:
            return None
        arr = np.array(raw.reshape((h, w, 4)), copy=True)
        arr[:, :, 3] = 255
        if not _frame_ok(arr):
            return None
        return arr[:, :, :3].copy()  # BGR
    except Exception:
        return None
    finally:
        try:
            if bitmap is not None:
                win32gui.DeleteObject(bitmap.GetHandle())
        except Exception:
            pass
        try:
            if save_dc is not None:
                save_dc.DeleteDC()
        except Exception:
            pass
        try:
            if mfc_dc is not None:
                mfc_dc.DeleteDC()
        except Exception:
            pass
        try:
            if hwnd_dc is not None:
                win32gui.ReleaseDC(hwnd, hwnd_dc)
        except Exception:
            pass


def capture_hwnd_printwindow(hwnd: int) -> QImage | None:
    """Grab one frame via PrintWindow → QImage."""
    bgr = capture_hwnd_bgr(hwnd)
    if bgr is None:
        return None
    h, w = bgr.shape[:2]
    # BGRA for Qt Format_RGB32 (LE reads B,G,R)
    bgra = np.dstack([bgr, np.full((h, w), 255, dtype=np.uint8)])
    return QImage(bgra.data, w, h, w * 4, QImage.Format_RGB32).copy()


class _MirrorCanvas(QWidget):
    """只负责把当前帧画满自己；尺寸由外层缩放控制。"""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._img: QImage | None = None
        self._placeholder = "未投屏"
        self._idle_transparent = False
        self.setStyleSheet("background:#050505;")
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.setAttribute(Qt.WA_OpaquePaintEvent, True)

    def set_idle_transparent(self, on: bool) -> None:
        self._idle_transparent = bool(on)
        self.setAttribute(Qt.WA_OpaquePaintEvent, not self._idle_transparent)
        self.setStyleSheet(
            "background:transparent;" if self._idle_transparent else "background:#050505;"
        )
        self.update()

    def set_placeholder(self, text: str) -> None:
        self._img = None
        self._placeholder = text
        self.update()

    def set_frame(self, img: QImage) -> None:
        self._img = img
        self._placeholder = ""
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        has = self._img is not None and not self._img.isNull()
        if has:
            p.fillRect(self.rect(), QColor("#050505"))
        elif not self._idle_transparent:
            p.fillRect(self.rect(), QColor("#050505"))
        if not has:
            p.setPen(QColor("#6a7388" if self._idle_transparent else "#555555"))
            p.drawText(self.rect(), Qt.AlignCenter, self._placeholder or "未投屏")
            return
        dpr = float(self.devicePixelRatioF() or 1.0)
        if dpr < 0.5:
            dpr = 1.0
        tw = max(int(self.width() * dpr), 1)
        th = max(int(self.height() * dpr), 1)
        scaled = self._img.scaled(tw, th, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
        pix = QPixmap.fromImage(scaled)
        pix.setDevicePixelRatio(dpr)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        p.drawPixmap(0, 0, pix)


class WindowMirror(QWidget):
    """投屏：滚动区内自由缩放，不再抠边界。zoom=100% = 刚好适应视口。"""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._hwnd = 0
        self._running = False
        self._black_streak = 0
        self._zoom = 1.0  # 相对「适应窗口」
        self.setStyleSheet("background:#050505;")
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMinimumSize(0, 0)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        self.scroll = QScrollArea(self)
        self.scroll.setWidgetResizable(False)
        self.scroll.setAlignment(Qt.AlignCenter)
        self.scroll.setStyleSheet(
            "QScrollArea{border:none; background:#050505;}"
            "QScrollBar:vertical,QScrollBar:horizontal{background:#111; width:10px; height:10px;}"
            "QScrollBar::handle{background:#333;}"
        )
        self.canvas = _MirrorCanvas()
        self.scroll.setWidget(self.canvas)
        lay.addWidget(self.scroll, 1)
        self._idle_transparent = False

        zoom_row = QHBoxLayout()
        zoom_row.setContentsMargins(10, 4, 10, 6)
        tip = QLabel("缩放")
        tip.setStyleSheet("color:#666; font-size:11px;")
        zoom_row.addWidget(tip)
        self._zoom_slider = QSlider(Qt.Horizontal)
        self._zoom_slider.setRange(40, 250)  # 40% ~ 250%
        self._zoom_slider.setValue(100)
        self._zoom_slider.setStyleSheet(
            "QSlider::groove:horizontal{height:4px; background:#2a2a2a;}"
            "QSlider::handle:horizontal{width:12px; margin:-5px 0; background:#aaa;}"
        )
        self._zoom_slider.valueChanged.connect(self._on_zoom_slider)
        zoom_row.addWidget(self._zoom_slider, 1)
        self._zoom_label = QLabel("100%")
        self._zoom_label.setStyleSheet("color:#8a8a8a; font-size:11px; min-width:40px;")
        zoom_row.addWidget(self._zoom_label)
        fit_btn = QPushButton("适应")
        fit_btn.setProperty("class", "Flat")
        fit_btn.setCursor(Qt.PointingHandCursor)
        fit_btn.clicked.connect(self.reset_zoom)
        zoom_row.addWidget(fit_btn)
        lay.addLayout(zoom_row)

        self._tick = QTimer(self)
        self._tick.setInterval(100)
        self._tick.timeout.connect(self._grab)
        self._watch = QTimer(self)
        self._watch.setInterval(1500)
        self._watch.timeout.connect(self._ensure_alive)

    def set_idle_transparent(self, on: bool) -> None:
        """未投屏时透出底层背景（AGENTS 背景图）。"""
        self._idle_transparent = bool(on)
        if self._idle_transparent:
            self.setStyleSheet("background:transparent;")
            self.scroll.setStyleSheet(
                "QScrollArea{border:none; background:transparent;}"
                "QScrollBar:vertical,QScrollBar:horizontal{background:#111; width:10px; height:10px;}"
                "QScrollBar::handle{background:#333;}"
            )
        else:
            self.setStyleSheet("background:#050505;")
            self.scroll.setStyleSheet(
                "QScrollArea{border:none; background:#050505;}"
                "QScrollBar:vertical,QScrollBar:horizontal{background:#111; width:10px; height:10px;}"
                "QScrollBar::handle{background:#333;}"
            )
        self.canvas.set_idle_transparent(self._idle_transparent)

    @property
    def is_mirroring(self) -> bool:
        return self._running and bool(self._hwnd)

    def reset_zoom(self) -> None:
        self._zoom_slider.blockSignals(True)
        self._zoom_slider.setValue(100)
        self._zoom_slider.blockSignals(False)
        self._zoom = 1.0
        self._zoom_label.setText("100%")
        self._relayout()

    def _on_zoom_slider(self, value: int) -> None:
        self._zoom = max(value, 1) / 100.0
        self._zoom_label.setText(f"{value}%")
        self._relayout()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._relayout()

    def _relayout(self) -> None:
        img = self.canvas._img
        vp = self.scroll.viewport().size()
        vw, vh = max(vp.width(), 1), max(vp.height(), 1)
        if img is None or img.isNull():
            self.canvas.setFixedSize(vw, vh)
            self.canvas.update()
            return
        sw, sh = img.width(), img.height()
        if sw < 1 or sh < 1:
            return
        fit = min(vw / float(sw), vh / float(sh))
        scale = max(fit * self._zoom, 0.05)
        self.canvas.setFixedSize(max(int(sw * scale), 1), max(int(sh * scale), 1))
        self.canvas.update()

    def start(self, hwnd: int) -> tuple[bool, str]:
        if not HAS_WIN32 or not _PrintWindow:
            return False, "需要 pywin32"
        if not hwnd or not win32gui.IsWindow(hwnd):
            return False, "无效窗口"

        self.stop()
        self._hwnd = int(hwnd)

        try:
            if win32gui.IsIconic(self._hwnd):
                self._hwnd = 0
                return False, "窗口已最小化 — 请先还原（不要关进托盘），再投屏"
        except Exception:
            pass

        img = capture_hwnd_printwindow(self._hwnd)
        if img is None or img.isNull():
            self._hwnd = 0
            return False, "PrintWindow 无画面（请把东财/Grok 还原到桌面，勿最小化）"

        self._running = True
        self.canvas.set_frame(img)
        self._relayout()
        self._tick.start()
        self._watch.start()
        self._black_streak = 0

        title = ""
        try:
            title = win32gui.GetWindowText(self._hwnd) or ""
        except Exception:
            pass
        return True, f"投屏中 · {title or hex(self._hwnd)}"

    def stop(self) -> None:
        self._tick.stop()
        self._watch.stop()
        self._running = False
        self._hwnd = 0
        self.canvas.set_placeholder("未投屏")
        self._relayout()

    def _grab(self) -> None:
        if not self._running or not self._hwnd:
            return
        if not win32gui.IsWindow(self._hwnd):
            self.canvas.set_placeholder("窗口已关闭")
            self.stop()
            return
        try:
            if win32gui.IsIconic(self._hwnd):
                self.canvas.set_placeholder("窗口已最小化 — 请还原")
                self._black_streak += 1
                if self._black_streak > 20:
                    self.stop()
                return
        except Exception:
            pass
        img = capture_hwnd_printwindow(self._hwnd)
        if img is not None and not img.isNull():
            self._black_streak = 0
            # 源窗换屏/换分辨率 → 重排；大幅变化时自动回到「适应」
            old = self.canvas._img
            size_changed = (
                old is None
                or old.isNull()
                or old.width() != img.width()
                or old.height() != img.height()
            )
            big_change = False
            if size_changed and old is not None and not old.isNull():
                ow, oh = max(old.width(), 1), max(old.height(), 1)
                nw, nh = max(img.width(), 1), max(img.height(), 1)
                big_change = abs(nw / ow - 1.0) > 0.08 or abs(nh / oh - 1.0) > 0.08
            self.canvas.set_frame(img)
            if big_change and abs(self._zoom - 1.0) > 1e-3:
                self.reset_zoom()
            elif size_changed:
                self._relayout()
        else:
            self._black_streak += 1
            if self._black_streak >= 30:
                self.canvas.set_placeholder("画面丢失 — 点「选择窗口」重连")
                self.stop()

    def _ensure_alive(self) -> None:
        if not self._running or not self._hwnd:
            return
        if not win32gui.IsWindow(self._hwnd):
            self.canvas.set_placeholder("窗口已关闭")
            self._running = False
            self._tick.stop()
            self._watch.stop()


def attach_hwnd(mirror: WindowMirror, hwnd: int) -> tuple[bool, str]:
    """Attach PrintWindow mirror to an explicit HWND."""
    if not hwnd:
        return False, "无效窗口"
    return mirror.start(int(hwnd))


def attach_running_app(
    mirror: WindowMirror,
    exe: str,
    app_key: str,
    hints: tuple[str, ...] = (),
    *,
    launch_if_missing: bool = False,
) -> tuple[bool, str]:
    hits = wf.find_cast_targets(app_key, exe)
    if not hits:
        if launch_if_missing and exe:
            ok, msg = wf.launch_or_focus(
                exe, hints or wf.TITLE_HINTS.get(app_key, ()), app_key=app_key
            )
            hits = wf.find_cast_targets(app_key, exe)
            if not hits:
                return False, msg
        else:
            return False, "未找到主窗口 — 请用「选择窗口」手动抓"

    last = "无法捕捉"
    for hwnd, title, _pid in hits[:5]:
        ok, msg = mirror.start(hwnd)
        if ok:
            return True, msg
        last = msg
    return False, last + " — 请用「选择窗口」"


def start_mirror_for_app(mirror, exe, app_key, hints):
    return attach_running_app(mirror, exe, app_key, hints, launch_if_missing=False)
