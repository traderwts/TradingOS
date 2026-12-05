from __future__ import annotations

from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSizePolicy,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from trading_os import store
from trading_os.embed import window_picker as wp
from trading_os.embed.window_mirror import WindowMirror, attach_hwnd
from trading_os.modules.openstock_service import (
    DEFAULT_ROOT as OPENSTOCK_DEFAULT_ROOT,
    DEFAULT_URL as OPENSTOCK_DEFAULT_URL,
    OpenStockService,
)
from trading_os.web.webview_page import WebViewPage

DEFAULT_OPENSTOCK = OPENSTOCK_DEFAULT_URL


class _WindowPickDialog(QDialog):
    """OBS-like: pick a titled visible window."""

    def __init__(self, parent: QWidget | None = None, prefer: str = ""):
        super().__init__(parent)
        self.setWindowTitle("选择要投屏的窗口")
        self.resize(520, 420)
        self._hwnd = 0
        lay = QVBoxLayout(self)
        tip = QLabel("和 OBS 一样按窗口标题选择（不按进程猜）")
        tip.setStyleSheet("color:#8a8a8a;")
        lay.addWidget(tip)
        self.list = QListWidget()
        self.list.setStyleSheet(
            "QListWidget{background:#0a0a0a; color:#f5f5f5; border:1px solid #2a2a2a;}"
            "QListWidget::item:selected{background:#222;}"
        )
        lay.addWidget(self.list, 1)
        prefer_idx = 0
        for i, (hwnd, title) in enumerate(wp.list_windows()):
            item = QListWidgetItem(f"{title}    ({hex(hwnd)})")
            item.setData(Qt.UserRole, hwnd)
            self.list.addItem(item)
            if prefer and prefer in title:
                prefer_idx = i
        if self.list.count():
            self.list.setCurrentRow(prefer_idx)
        self.list.itemDoubleClicked.connect(self.accept)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

    def selected_hwnd(self) -> int:
        item = self.list.currentItem()
        if not item:
            return 0
        return int(item.data(Qt.UserRole) or 0)


class _MirrorAppTab(QWidget):
    def __init__(
        self,
        name: str,
        prefer_title: str,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.name = name
        self.prefer_title = prefer_title
        self._saved_key = f"cast_hwnd_title_{prefer_title}"

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        bar = QHBoxLayout()
        bar.setContentsMargins(16, 10, 16, 10)
        title = QLabel(name)
        title.setObjectName("ModuleTitle")
        bar.addWidget(title)
        self.hint = QLabel("选择窗口投屏（PrintWindow，不弹窗）")
        self.hint.setObjectName("ModuleHint")
        bar.addWidget(self.hint, 1)

        for text, slot in [
            ("选择窗口", self.choose_window),
            ("停止", self.stop_cast),
        ]:
            b = QPushButton(text)
            b.setProperty("class", "Flat")
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(slot)
            bar.addWidget(b)
        layout.addLayout(bar)

        self.mirror = WindowMirror(self)
        self.mirror.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        layout.addWidget(self.mirror, 1)

    def choose_window(self) -> None:
        dlg = _WindowPickDialog(self, prefer=self.prefer_title)
        if dlg.exec_() != QDialog.Accepted:
            return
        hwnd = dlg.selected_hwnd()
        if not hwnd:
            self.hint.setText("未选择窗口")
            return
        self._start_hwnd(hwnd)

    def _start_hwnd(self, hwnd: int) -> None:
        self.hint.setText("正在投屏…")
        try:
            import win32gui

            if win32gui.IsIconic(hwnd):
                self.hint.setText("东方财富已最小化 — 请在任务栏点一下还原，再点「选择窗口」")
                return
        except Exception:
            pass
        ok, msg = attach_hwnd(self.mirror, hwnd)
        self.hint.setText(msg)
        if ok:
            try:
                import win32gui

                title = win32gui.GetWindowText(hwnd) or self.prefer_title
                store.set_kv(self._saved_key, title)
            except Exception:
                pass

    def stop_cast(self) -> None:
        self.mirror.stop()
        self.hint.setText("已停止")

    def auto_cast(self, *, force: bool = False) -> None:
        """Resume by last title / prefer title — East Money style."""
        if self.mirror.is_mirroring and not force:
            return
        if force:
            self.mirror.stop()
        saved = store.get_kv(self._saved_key, "") or self.prefer_title
        hits = wp.find_by_title_substr(saved) if saved else []
        if not hits and self.prefer_title:
            hits = wp.find_by_title_substr(self.prefer_title)
        if not hits and self.prefer_title == "东方财富":
            hits = wp.find_by_title_substr("东方财富终端")
        if not hits:
            self.hint.setText(f"未找到「{self.prefer_title}」窗口，请点「选择窗口」")
            return
        self._start_hwnd(hits[0][0])


class MarketPage(QWidget):
    def __init__(self, apps: dict, parent: QWidget | None = None):
        super().__init__(parent)
        self.apps = apps
        self._openstock_loaded = False
        self.setStyleSheet("background:#000000;")

        self.openstock_url = apps.get("openstock_url") or DEFAULT_OPENSTOCK
        self.openstock_service = OpenStockService(
            root=apps.get("openstock_root") or OPENSTOCK_DEFAULT_ROOT,
            url=self.openstock_url,
            port=int(apps.get("openstock_port") or 3000),
        )

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        layout.addWidget(self.tabs, 1)

        self.em = _MirrorAppTab("东方财富", "东方财富")
        self.openstock = WebViewPage(self)

        self.tabs.addTab(self.openstock, "图表自选")
        self.tabs.addTab(self.em, "东方财富")
        self.tabs.currentChanged.connect(self._on_tab)
        self.tabs.setCurrentWidget(self.openstock)

    def _ensure_openstock(self) -> None:
        ok, msg = self.openstock_service.ensure_running(timeout_sec=90)
        if not ok:
            self.openstock.placeholder.setText(msg)
            return
        if self._openstock_loaded:
            return
        self.openstock.load_url(self.openstock_service.url)
        self._openstock_loaded = True

    def warmup_openstock(self, on_status=None, pump=None) -> tuple[bool, str]:
        """Boot splash: start local OpenStock then preload terminal in WebView."""
        ok, msg = self.openstock_service.ensure_running(
            timeout_sec=120, on_status=on_status, pump=pump
        )
        if not ok:
            self.openstock.placeholder.setText(msg)
            return False, msg
        if on_status:
            on_status("预加载图表自选…")
        if pump:
            try:
                pump()
            except Exception:
                pass
        loaded = self.openstock.load_url_wait(self.openstock_service.url, 120000)
        self._openstock_loaded = True
        return loaded, ("图表自选就绪" if loaded else "图表自选超时（服务已起）")

    def _on_tab(self, index: int) -> None:
        w = self.tabs.widget(index)
        if w is not self.em:
            self.em.stop_cast()
        if w is self.openstock:
            self._ensure_openstock()
        elif isinstance(w, _MirrorAppTab):
            QTimer.singleShot(80, lambda: w.auto_cast(force=True))
            QTimer.singleShot(500, lambda: w.auto_cast(force=True))

    def on_show(self) -> None:
        cur = self.tabs.currentWidget()
        if cur is self.openstock:
            self._ensure_openstock()
        elif isinstance(cur, _MirrorAppTab):
            QTimer.singleShot(80, lambda: cur.auto_cast(force=True))
            QTimer.singleShot(500, lambda: cur.auto_cast(force=True))

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        QTimer.singleShot(100, self.on_show)

    def hideEvent(self, event) -> None:  # noqa: N802
        self.em.stop_cast()
        super().hideEvent(event)
