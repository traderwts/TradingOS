"""Stable browser host: Qt WebEngine only (no WebView2)."""

from __future__ import annotations

from pathlib import Path

from PyQt5.QtCore import QTimer, QUrl, Qt, pyqtSignal
from PyQt5.QtWidgets import QLabel, QStackedLayout, QWidget

try:
    from PyQt5.QtWebEngineWidgets import QWebEnginePage, QWebEngineSettings, QWebEngineView

    HAS_WEBENGINE = True
except ImportError:  # pragma: no cover
    QWebEngineView = None  # type: ignore
    QWebEngineSettings = None  # type: ignore
    QWebEnginePage = None  # type: ignore
    HAS_WEBENGINE = False

from trading_os.web.engine import paint_black, persistent_profile

# Kept so older imports don't break; always False — we no longer use Edge WebView2.
HAS_WEBVIEW2 = False


class WebViewPage(QWidget):
    load_finished = pyqtSignal(bool)
    url_changed = pyqtSignal(str)

    def __init__(self, parent: QWidget | None = None, *, profile: str = "default"):
        super().__init__(parent)
        self.setStyleSheet("background:#000000;")
        root = QStackedLayout(self)
        root.setContentsMargins(0, 0, 0, 0)

        self.placeholder = QLabel("加载中…")
        self.placeholder.setAlignment(Qt.AlignCenter)
        self.placeholder.setStyleSheet(
            "background:#000000; color:#555555; font-size:13px; letter-spacing:2px;"
        )
        root.addWidget(self.placeholder)

        self.view = None
        if not HAS_WEBENGINE:
            self.placeholder.setText("本机未安装 PyQtWebEngine")
            return

        self.view = QWebEngineView(self)
        page = QWebEnginePage(persistent_profile(), self.view)
        self.view.setPage(page)
        paint_black(self.view)
        settings = self.view.settings()
        settings.setAttribute(QWebEngineSettings.JavascriptEnabled, True)
        settings.setAttribute(QWebEngineSettings.LocalStorageEnabled, True)
        settings.setAttribute(QWebEngineSettings.LocalContentCanAccessRemoteUrls, True)
        settings.setAttribute(QWebEngineSettings.LocalContentCanAccessFileUrls, True)
        settings.setAttribute(QWebEngineSettings.PluginsEnabled, True)
        settings.setAttribute(QWebEngineSettings.JavascriptCanOpenWindows, True)
        settings.setAttribute(QWebEngineSettings.JavascriptCanAccessClipboard, True)
        self.view.loadStarted.connect(self._on_started)
        self.view.loadFinished.connect(self._on_finished)
        self.view.urlChanged.connect(lambda u: self.url_changed.emit(u.toString()))
        root.addWidget(self.view)
        root.setCurrentWidget(self.placeholder)

    def _on_started(self) -> None:
        self.layout().setCurrentWidget(self.placeholder)  # type: ignore[union-attr]

    def _on_finished(self, ok: bool) -> None:
        if self.view is not None:
            self.layout().setCurrentWidget(self.view)  # type: ignore[union-attr]
            # Chart.js often paints at 0×0 inside QtWebEngine; nudge after layout
            QTimer.singleShot(80, self._nudge_charts)
            QTimer.singleShot(400, self._nudge_charts)
        self.load_finished.emit(ok)

    def _nudge_charts(self) -> None:
        if self.view is None:
            return
        js = """
        (function(){
          try {
            if (typeof mountWeatherChart === 'function') { mountWeatherChart(); }
            if (window.__weatherNavChart) { window.__weatherNavChart.resize(); }
            if (typeof Chart !== 'undefined' && Chart.helpers && Chart.helpers.each && Chart.instances) {
              Chart.helpers.each(Chart.instances, function(c){ try{c.resize();}catch(e){} });
            }
            window.dispatchEvent(new Event('resize'));
          } catch (e) {}
        })();
        """
        try:
            self.view.page().runJavaScript(js)
        except Exception:
            pass

    def load_url(self, url: str) -> None:
        if self.view is None:
            return
        paint_black(self.view)
        self.layout().setCurrentWidget(self.placeholder)  # type: ignore[union-attr]
        self.view.setUrl(QUrl(url))

    def load_file(self, path: str) -> None:
        if self.view is None:
            return
        paint_black(self.view)
        self.layout().setCurrentWidget(self.placeholder)  # type: ignore[union-attr]
        self.view.setUrl(QUrl.fromLocalFile(str(Path(path).resolve())))

    def _wait_after_nav(self, timeout_ms: int = 90000) -> bool:
        """在 load_url/load_file 之后调用：等到 loadFinished。"""
        if self.view is None:
            return False
        from PyQt5.QtCore import QEventLoop

        loop = QEventLoop(self)
        result = {"ok": False, "done": False}

        def _fin(ok: bool) -> None:
            result["ok"] = bool(ok)
            result["done"] = True
            loop.quit()

        self.load_finished.connect(_fin)
        timer = QTimer(self)
        timer.setSingleShot(True)
        timer.timeout.connect(loop.quit)
        timer.start(max(int(timeout_ms), 1000))
        loop.exec_()
        try:
            self.load_finished.disconnect(_fin)
        except Exception:
            pass
        timer.stop()
        return bool(result["done"] and result["ok"])

    def load_url_wait(self, url: str, timeout_ms: int = 90000) -> bool:
        """导航并等到加载完成（先挂监听再 setUrl，避免竞态）。"""
        if self.view is None:
            return False
        from PyQt5.QtCore import QEventLoop

        loop = QEventLoop(self)
        result = {"ok": False, "done": False}

        def _fin(ok: bool) -> None:
            result["ok"] = bool(ok)
            result["done"] = True
            loop.quit()

        self.load_finished.connect(_fin)
        self.load_url(url)
        timer = QTimer(self)
        timer.setSingleShot(True)
        timer.timeout.connect(loop.quit)
        timer.start(max(int(timeout_ms), 1000))
        loop.exec_()
        try:
            self.load_finished.disconnect(_fin)
        except Exception:
            pass
        timer.stop()
        return bool(result["done"] and result["ok"])

    def load_file_wait(self, path: str, timeout_ms: int = 90000) -> bool:
        if self.view is None:
            return False
        from PyQt5.QtCore import QEventLoop

        loop = QEventLoop(self)
        result = {"ok": False, "done": False}

        def _fin(ok: bool) -> None:
            result["ok"] = bool(ok)
            result["done"] = True
            loop.quit()

        self.load_finished.connect(_fin)
        self.load_file(path)
        timer = QTimer(self)
        timer.setSingleShot(True)
        timer.timeout.connect(loop.quit)
        timer.start(max(int(timeout_ms), 1000))
        loop.exec_()
        try:
            self.load_finished.disconnect(_fin)
        except Exception:
            pass
        timer.stop()
        return bool(result["done"] and result["ok"])

    def wait_loaded(self, timeout_ms: int = 90000) -> bool:
        return self._wait_after_nav(timeout_ms)

    def reload(self) -> None:
        if self.view is not None:
            self.layout().setCurrentWidget(self.placeholder)  # type: ignore[union-attr]
            self.view.reload()

    def run_js(self, script: str) -> None:
        if self.view is None:
            return
        try:
            self.view.page().runJavaScript(script)
        except Exception:
            pass

    def teardown(self) -> None:
        """No-op on QtWebEngine (kept for call-site compatibility)."""
        return
