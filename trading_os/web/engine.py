"""QtWebEngine shared profile + light prewarm."""

from __future__ import annotations

from PyQt5.QtCore import QTimer, QUrl
from PyQt5.QtGui import QColor
from PyQt5.QtWidgets import QApplication

from trading_os.paths import DATA_DIR

_PROFILE = None
_PREWARM_VIEW = None


def persistent_profile():
    global _PROFILE
    if _PROFILE is not None:
        return _PROFILE
    from PyQt5.QtWebEngineWidgets import QWebEngineProfile

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    storage = DATA_DIR / "web_profile"
    cache = DATA_DIR / "web_cache"
    storage.mkdir(parents=True, exist_ok=True)
    cache.mkdir(parents=True, exist_ok=True)

    profile = QWebEngineProfile("trading_os", QApplication.instance())
    profile.setPersistentStoragePath(str(storage))
    profile.setCachePath(str(cache))
    profile.setPersistentCookiesPolicy(QWebEngineProfile.ForcePersistentCookies)
    profile.setHttpCacheType(QWebEngineProfile.DiskHttpCache)
    _PROFILE = profile
    return profile


def paint_black(view) -> None:
    try:
        view.setStyleSheet("background:#000000;")
        page = view.page()
        if page is not None:
            page.setBackgroundColor(QColor("#000000"))
    except Exception:
        pass


def prewarm() -> None:
    """Spin Chromium once at startup (hidden). Do not create multiple live pages."""
    global _PREWARM_VIEW
    if _PREWARM_VIEW is not None:
        return
    try:
        from PyQt5.QtWebEngineWidgets import QWebEnginePage, QWebEngineView

        profile = persistent_profile()
        view = QWebEngineView()
        view.setPage(QWebEnginePage(profile, view))
        paint_black(view)
        view.resize(1, 1)
        view.setVisible(False)
        view.setUrl(QUrl("about:blank"))
        _PREWARM_VIEW = view
        QTimer.singleShot(8000, _release_prewarm)
    except Exception:
        return


def _release_prewarm() -> None:
    global _PREWARM_VIEW
    if _PREWARM_VIEW is not None:
        try:
            _PREWARM_VIEW.deleteLater()
        except Exception:
            pass
    _PREWARM_VIEW = None
