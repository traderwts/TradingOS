from __future__ import annotations

import sys
import traceback
from pathlib import Path


def _icon_path() -> Path:
    return Path(__file__).resolve().parents[1] / "assets" / "trading_os.ico"


def main(argv: list[str] | None = None) -> int:
    from trading_os.win_chrome import ensure_tradingos_process, set_app_user_model_id

    # Replace python.exe → TradingOS.exe before any Qt init
    ensure_tradingos_process()
    set_app_user_model_id()

    argv = list(sys.argv if argv is None else argv)

    # QtWebEngine must be imported before QApplication
    from PyQt5.QtCore import Qt
    from PyQt5.QtGui import QColor, QIcon, QPalette
    from PyQt5.QtWidgets import QApplication, QStyleFactory
    from PyQt5.QtWebEngineWidgets import QWebEngineView  # noqa: F401

    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    QApplication.setAttribute(Qt.AA_ShareOpenGLContexts, True)

    app = QApplication(argv)
    app.setApplicationName("TRADING OS")
    app.setApplicationDisplayName("TRADING OS")
    app.setOrganizationName("TradingOS")
    if "Fusion" in QStyleFactory.keys():
        app.setStyle(QStyleFactory.create("Fusion"))

    # Dark native palette so title bar / dialogs don't flash light gray
    pal = QPalette()
    pal.setColor(QPalette.Window, QColor("#000000"))
    pal.setColor(QPalette.WindowText, QColor("#f5f5f5"))
    pal.setColor(QPalette.Base, QColor("#111111"))
    pal.setColor(QPalette.AlternateBase, QColor("#0c0c0c"))
    pal.setColor(QPalette.Text, QColor("#f5f5f5"))
    pal.setColor(QPalette.Button, QColor("#111111"))
    pal.setColor(QPalette.ButtonText, QColor("#f5f5f5"))
    pal.setColor(QPalette.Highlight, QColor("#333333"))
    pal.setColor(QPalette.HighlightedText, QColor("#ffffff"))
    pal.setColor(QPalette.ToolTipBase, QColor("#0c0c0c"))
    pal.setColor(QPalette.ToolTipText, QColor("#f5f5f5"))
    app.setPalette(pal)

    ico = _icon_path()
    if ico.is_file():
        app.setWindowIcon(QIcon(str(ico)))

    from trading_os.paths import ensure_data_dirs
    from trading_os.store import init_db
    from trading_os.theme import QSS
    from trading_os.shell.main_window import MainWindow

    ensure_data_dirs()
    init_db()
    app.setStyleSheet(QSS)

    try:
        from PyQt5.QtCore import QTimer
        from trading_os.web.engine import prewarm

        win = MainWindow()
        if ico.is_file():
            win.setWindowIcon(QIcon(str(ico)))
        win.show()
        QTimer.singleShot(0, prewarm)
        # 内核自启动：等 Chromium 起来后再串行预热网页（慢但加载完）
        QTimer.singleShot(600, win.warmup_web_modules)
    except Exception:
        traceback.print_exc()
        return 1

    return app.exec_()


if __name__ == "__main__":
    raise SystemExit(main())
