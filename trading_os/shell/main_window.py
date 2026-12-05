from __future__ import annotations

import sys
from pathlib import Path

from PyQt5.QtCore import QEvent, QObject, Qt, QTimer
from PyQt5.QtGui import QMouseEvent
from PyQt5.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QMainWindow,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from trading_os.config import load_apps, load_settings, save_settings
from trading_os.modules.accounts import AccountsPage
from trading_os.modules.agents import AgentsPage
from trading_os.modules.fundamentals import FundamentalsPage
from trading_os.modules.indicators import IndicatorsPage
from trading_os.modules.journal import JournalPage
from trading_os import store
from trading_os.modules.ledger_stats import compute_nav_stats
from trading_os.modules.market import MarketPage
from trading_os.shell.mascot import attach_pet_mascots
from trading_os.shell.nav_bar import NavBar
from trading_os.shell.top_bar import TopBar
from trading_os.shell.window_chrome import FramelessMixin, TitleBar
from trading_os.win_chrome import install_custom_chrome


class MainWindow(FramelessMixin, QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("TRADING OS")
        # 不用 FramelessWindowHint：会剥掉 WS_THICKFRAME，切屏/输入法必闪。
        # 保留原生 Window，show 后用 DWM + WM_NCCALCSIZE 收成纯黑自定义栏。
        self.setWindowFlags(Qt.Window)
        self.setMouseTracking(True)
        self.setAttribute(Qt.WA_Hover, True)
        # 顶层窗口不要设 border：1px 边框会在 IME/DPI 时和几何互相顶，整窗闪
        self.setStyleSheet("QMainWindow{background:#000000;}")
        self._chrome_ready = False
        self.apps = load_apps()
        self.settings = load_settings()
        self._booting = True
        self._exiting = False
        self._exit_done = False
        self._mascots: list = []  # resizeEvent 可能早于 spawn
        self._mascots_hidden = False
        self._mascot_restore_btn: QPushButton | None = None

        central = QWidget()
        central.setStyleSheet("background:#000000;")
        self.setCentralWidget(central)
        outer = QVBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self.title_bar = TitleBar(self)
        outer.addWidget(self.title_bar)

        self.top = TopBar()
        outer.addWidget(self.top)

        self.body_wrap = QWidget()
        self.body_wrap.setObjectName("WorkArea")
        body = QHBoxLayout(self.body_wrap)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        outer.addWidget(self.body_wrap, 1)

        self.nav = NavBar()
        body.addWidget(self.nav)

        self.stack = QStackedWidget()
        body.addWidget(self.stack, 1)

        self.pages = {
            "market": MarketPage(self.apps),
            "accounts": AccountsPage(self.apps),
            "journal": JournalPage(),
            "agents": AgentsPage(self.apps),
            "fundamentals": FundamentalsPage(self.apps),
            "indicators": IndicatorsPage(self.apps),
        }
        self._index = {}
        for key, page in self.pages.items():
            self._index[key] = self.stack.addWidget(page)

        self.nav.module_changed.connect(self._switch)
        self.top.expand_requested.connect(self._on_home)
        self.top.collapsed_changed.connect(self._on_top_collapsed)
        self.top.status_changed.connect(lambda _s: self._refresh_nav_stats())

        # 全局监听：点下方工作区任意处 → 收起顶栏
        QApplication.instance().installEventFilter(self)

        self._nav_stats_timer = QTimer(self)
        self._nav_stats_timer.setInterval(5000)
        self._nav_stats_timer.timeout.connect(self._refresh_nav_stats)
        self._nav_stats_timer.start()

        self.statusBar().showMessage("首页 · 点下方工作区进入模块；点顶栏小条回到首页")

        geo = self.settings.get("window") or {}
        self.setGeometry(
            int(geo.get("x", 80)),
            int(geo.get("y", 60)),
            int(geo.get("w", 1440)),
            int(geo.get("h", 900)),
        )
        if geo.get("maximized"):
            self.showMaximized()

        last = self.settings.get("last_module") or "accounts"
        if last not in self.pages:
            last = "accounts"
        self.nav.select(last, emit=True)
        self.top.expand(animate=False)
        self.nav.set_workspace_enlarged(False)
        self._refresh_nav_stats()
        self._booting = False
        # 防止投屏/网页把窗口最小高度撑爆，底栏被裁掉
        self.setMinimumSize(640, 480)
        # 尽早建 HWND 并套自定义栏，避免首帧露出系统灰标题栏
        if sys.platform == "win32":
            self.winId()
            install_custom_chrome(self)
            self._chrome_ready = True
            self._apply_native_icon()
        QTimer.singleShot(0, self._clamp_min_size)
        QTimer.singleShot(0, self._apply_native_icon)
        QTimer.singleShot(400, self._spawn_mascots)

    def _clamp_min_size(self) -> None:
        self.setMinimumSize(640, 480)
        for page in self.pages.values():
            try:
                page.setMinimumSize(0, 0)
            except Exception:
                pass

    def _spawn_mascots(self) -> None:
        def go(module_id: str) -> None:
            if module_id in self._index:
                self.nav.select(module_id, emit=True)
                label = "Grok娘" if module_id == "agents" else "DeepSeek娘"
                self.statusBar().showMessage(f"{label} → {module_id}", 2500)

        # 挂在 central（整窗），不挂工作区，避免和页面重绘互相打架闪屏
        host = self.centralWidget() or self.body_wrap
        self._mascots = attach_pet_mascots(host, go)
        for m in self._mascots:
            m.hide_all_requested.connect(self._hide_mascots)
            m.raise_()

        btn = QPushButton("显示桌宠", host)
        btn.setCursor(Qt.PointingHandCursor)
        btn.setFocusPolicy(Qt.NoFocus)
        btn.setFixedHeight(28)
        btn.setStyleSheet(
            "QPushButton{background:#1a1a1a;color:#c8c8c8;border:1px solid #333;"
            "border-radius:4px;padding:0 12px;font-size:12px;}"
            "QPushButton:hover{background:#2a2a2a;color:#fff;}"
        )
        btn.clicked.connect(self._show_mascots)
        btn.hide()
        self._mascot_restore_btn = btn
        self._place_mascot_restore_btn()

    def _place_mascot_restore_btn(self) -> None:
        btn = self._mascot_restore_btn
        if btn is None:
            return
        host = btn.parentWidget()
        if host is None:
            return
        btn.adjustSize()
        margin = 12
        btn.move(host.width() - btn.width() - margin, host.height() - btn.height() - margin)
        if self._mascots_hidden:
            btn.raise_()
            btn.show()

    def _hide_mascots(self) -> None:
        if not self._mascots or self._mascots_hidden:
            return
        self._mascots_hidden = True
        for m in self._mascots:
            m.set_paused(True)
        self._place_mascot_restore_btn()
        self.statusBar().showMessage("桌宠已隐藏 · 右下角可再显示", 3000)

    def _show_mascots(self) -> None:
        if not self._mascots or not self._mascots_hidden:
            return
        self._mascots_hidden = False
        for m in self._mascots:
            m.set_paused(False)
            m.raise_()
        if self._mascot_restore_btn is not None:
            self._mascot_restore_btn.hide()
        self.statusBar().showMessage("桌宠已显示", 2000)

    def _apply_native_icon(self) -> None:
        if sys.platform != "win32":
            return
        try:
            from trading_os.win_icon import apply_hwnd_icon

            hwnd = int(self.winId())
            apply_hwnd_icon(hwnd)
        except Exception:
            pass

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if not self._chrome_ready and sys.platform == "win32":
            self._chrome_ready = True
            install_custom_chrome(self)
        self._apply_native_icon()

    def changeEvent(self, event) -> None:  # noqa: N802
        super().changeEvent(event)
        if event.type() == QEvent.WindowStateChange and hasattr(self, "title_bar"):
            self.title_bar.sync_max_button()
            # 最大化/还原后重套一次，避免 DWM 把系统灰条顶回来
            if self._chrome_ready and sys.platform == "win32":
                QTimer.singleShot(0, lambda: install_custom_chrome(self))

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self.frameless_mouse_press(event):
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self.frameless_mouse_move(event):
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self.frameless_mouse_release(event):
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def nativeEvent(self, eventType, message):  # noqa: N802
        if sys.platform != "win32":
            return super().nativeEvent(eventType, message)
        try:
            et = bytes(eventType) if not isinstance(eventType, bytes) else eventType
        except Exception:
            et = eventType
        if et not in (b"windows_generic_MSG", "windows_generic_MSG"):
            return super().nativeEvent(eventType, message)

        import ctypes
        from ctypes import wintypes

        msg = wintypes.MSG.from_address(int(message))
        # 整窗当客户区 → 系统灰标题栏不占位，视觉仍是纯黑自定义栏
        if msg.message == 0x0083:  # WM_NCCALCSIZE
            if msg.wParam:
                return True, 0
            return super().nativeEvent(eventType, message)
        # 挡住非客户区默认绘制，激活/失活时不闪灰边
        if msg.message in (0x0085, 0x0086):  # WM_NCPAINT / WM_NCACTIVATE
            if msg.message == 0x0086:
                return True, 1
            return True, 0
        # 边缘缩放（子控件盖住边时仍可用）
        if msg.message == 0x0084 and not self.isMaximized():  # WM_NCHITTEST
            x = ctypes.c_int16(msg.lParam & 0xFFFF).value
            y = ctypes.c_int16((msg.lParam >> 16) & 0xFFFF).value
            g = self.frameGeometry()
            edge = 6
            left = abs(x - g.left()) <= edge
            right = abs(x - g.right()) <= edge
            top = abs(y - g.top()) <= edge
            bottom = abs(y - g.bottom()) <= edge
            hit = None
            if top and left:
                hit = 13  # HTTOPLEFT
            elif top and right:
                hit = 14  # HTTOPRIGHT
            elif bottom and left:
                hit = 16  # HTBOTTOMLEFT
            elif bottom and right:
                hit = 17  # HTBOTTOMRIGHT
            elif left:
                hit = 10  # HTLEFT
            elif right:
                hit = 11  # HTRIGHT
            elif top:
                hit = 12  # HTTOP
            elif bottom:
                hit = 15  # HTBOTTOM
            if hit is not None:
                return True, hit
        return super().nativeEvent(eventType, message)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        for m in getattr(self, "_mascots", []) or []:
            if self._mascots_hidden:
                continue
            min_x, min_y, max_x, max_y = m._bounds()
            m._x = max(min_x, min(max_x, m._x))
            m._y = max(min_y, min(max_y, m._y))
            m._tx = max(min_x, min(max_x, m._tx))
            m._ty = max(min_y, min(max_y, m._ty))
            m._apply_pos()
            m.raise_()
        self._place_mascot_restore_btn()

    def warmup_web_modules(self) -> None:
        """内核自启动：账本 + QUANT + 图表自选；弹进度条（算法不在此重算）。"""
        from datetime import datetime

        from trading_os.shell.boot_splash import BootSplash

        self._booting = True
        splash = BootSplash(self)
        splash.show()
        splash.set_step(0, "准备内核…")

        def pump() -> None:
            splash.pump()

        def tick(step: int, detail: str) -> None:
            splash.set_step(step, detail)
            self.statusBar().showMessage(detail)
            pump()

        # 1) 账本
        accounts = self.pages.get("accounts")
        if accounts is not None:
            try:
                tick(0, "启动账本服务…")
                ok_srv, msg = accounts.server.ensure_running()
                if not ok_srv:
                    tick(0, f"账本服务失败：{msg}")
                else:
                    tick(0, "加载账本页面…")
                    base = self.apps.get(
                        "ledger_url", f"http://127.0.0.1:{accounts.server.port}/"
                    )
                    url = base.rstrip("/") + "/?v=" + datetime.now().strftime("%Y%m%d%H%M%S")
                    ok = accounts.web.load_url_wait(url, 120000)
                    accounts._loaded = True
                    accounts.hint.setText("账本已载入 · 功能对齐原版" if ok else "账本预热超时")
                    tick(0, "账本就绪" if ok else "账本超时（仍可进）")
            except Exception as e:  # noqa: BLE001
                tick(0, f"账本异常：{e}")

        # 2) QUANT：只加载上一期结果，不重算（重算在 QUANT 页按钮）
        indicators = self.pages.get("indicators")
        if indicators is not None:
            try:
                path = indicators._html_path() if hasattr(indicators, "_html_path") else None
                if path is not None and path.exists():
                    tick(1, "加载上一期 QUANT…")
                    ok = indicators.web.load_file_wait(str(path), 90000)
                    indicators._loaded = True
                    tick(1, "QUANT 就绪" if ok else "QUANT 超时")
            except Exception as e:  # noqa: BLE001
                tick(1, f"QUANT 异常：{e}")

        # 3) 图表自选（OpenStock）
        market = self.pages.get("market")
        if market is not None and hasattr(market, "warmup_openstock"):
            try:
                tick(2, "启动图表自选…")
                ok, msg = market.warmup_openstock(
                    on_status=lambda m: tick(2, m),
                    pump=pump,
                )
                tick(2, msg if ok else f"图表自选：{msg}")
            except Exception as e:  # noqa: BLE001
                tick(2, f"图表自选异常：{e}")

        splash.finish(True)
        pump()
        QTimer.singleShot(400, splash.accept)

        self._booting = False
        self.statusBar().showMessage("内核就绪 · 网页已预热", 5000)
        self._refresh_nav_stats()

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:  # noqa: N802
        if (
            event.type() == QEvent.MouseButtonPress
            and not self._booting
            and not self._exiting
            and self.top.is_expanded()
            and isinstance(obj, QWidget)
        ):
            if self._is_under(obj, self.body_wrap) and not self._is_under(obj, self.top):
                self.top.collapse(animate=True)
                self.statusBar().showMessage("工作区 · 点击顶栏回到首页", 2500)
        return super().eventFilter(obj, event)

    @staticmethod
    def _is_under(obj: QObject, ancestor: QWidget) -> bool:
        w: QObject | None = obj
        while w is not None:
            if w is ancestor:
                return True
            w = w.parent()
        return False

    def _switch(self, module_id: str) -> None:
        if module_id not in self._index:
            return
        self.stack.setCurrentIndex(self._index[module_id])
        page = self.pages[module_id]
        if hasattr(page, "on_show"):
            try:
                page.on_show()
            except Exception as e:  # noqa: BLE001
                self.statusBar().showMessage(f"{module_id} 加载异常：{e}", 8000)
        self.settings["last_module"] = module_id
        save_settings(self.settings)
        if not self._booting and self.top.is_expanded():
            self.top.collapse(animate=True)
        self._refresh_nav_stats()
        self.statusBar().showMessage(module_id, 2000)

    def _on_home(self) -> None:
        self.statusBar().showMessage("首页", 2000)

    def _on_top_collapsed(self, collapsed: bool) -> None:
        # 顶栏收起 = 工作区放大；MODULES 栏下方仓位饼图 / 本月盈亏仅此时显示
        self.nav.set_workspace_enlarged(bool(collapsed))
        if collapsed:
            self._refresh_nav_stats()
        # 点工作区收顶栏时，强制 AGENTS 口令栏还在
        agents = self.pages.get("agents")
        if agents is not None and hasattr(agents, "_pin_panel"):
            try:
                agents._pin_panel()
            except Exception:
                pass

    def _ledger_json(self) -> Path:
        return Path(
            self.apps.get("ledger_json")
            or Path(self.apps.get("ledger_root", r"D:\衡纪\hengji")) / "data" / "hengji.json"
        )

    def _refresh_nav_stats(self) -> None:
        try:
            stats = compute_nav_stats(self._ledger_json())
            stats["month_modes"] = store.month_status_modes()
            self.nav.update_stats(stats)
        except Exception:
            pass

    def closeEvent(self, event) -> None:  # noqa: N802
        # 第二次进来：退出序列已完成，真正关窗
        if self._exit_done:
            event.accept()
            super().closeEvent(event)
            return
        # 正在退：忽略重复关闭，避免叠进度条
        if self._exiting:
            event.ignore()
            return
        event.ignore()
        self._exiting = True
        self._booting = True  # 挡住工作区交互
        QTimer.singleShot(0, self._run_graceful_exit)

    def _run_graceful_exit(self) -> None:
        """带进度条慢慢退：宁可慢，不要未响应。"""
        from trading_os.shell.boot_splash import ExitSplash

        self.setEnabled(False)
        splash = ExitSplash(self)
        splash.show()
        splash.raise_()
        splash.activateWindow()

        def pump() -> None:
            splash.pump()

        def tick(step: int, detail: str) -> None:
            splash.set_step(step, detail)
            self.statusBar().showMessage(detail)

        try:
            tick(0, "保存窗口与设置…")
            try:
                self._autosave()
            except Exception as e:  # noqa: BLE001
                tick(0, f"保存异常：{e}")
            pump()

            tick(1, "关闭账本服务…")
            accounts = self.pages.get("accounts")
            if accounts and hasattr(accounts, "shutdown"):
                try:
                    accounts.shutdown(pump=pump)
                except Exception as e:  # noqa: BLE001
                    tick(1, f"账本关闭异常：{e}")
            else:
                tick(1, "无账本服务")
            pump()

            tick(2, "关闭图表服务…")
            market = self.pages.get("market")
            if market is not None and hasattr(market, "openstock_service"):
                try:
                    market.openstock_service.stop(
                        pump=pump,
                        on_status=lambda m: tick(2, m),
                    )
                except Exception as e:  # noqa: BLE001
                    tick(2, f"图表关闭异常：{e}")
            else:
                tick(2, "无图表服务")
            pump()

            splash.finish(True, "再见")
            pump()
        finally:
            self._exit_done = True
            self._exiting = False
            try:
                splash.accept()
            except Exception:
                pass
            # 真正退出：再走 closeEvent(_exit_done) → 交给 Qt/Chromium 收尾
            QTimer.singleShot(80, self.close)

    def _autosave(self) -> None:
        if self.isMaximized():
            self.settings["window"] = {
                **(self.settings.get("window") or {}),
                "maximized": True,
            }
        else:
            g = self.geometry()
            self.settings["window"] = {
                "x": g.x(),
                "y": g.y(),
                "w": g.width(),
                "h": g.height(),
                "maximized": False,
            }
        save_settings(self.settings)
