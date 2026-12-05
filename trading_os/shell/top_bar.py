from __future__ import annotations

from datetime import datetime

from PyQt5.QtCore import (
    QEasingCurve,
    QEvent,
    QObject,
    QParallelAnimationGroup,
    QPropertyAnimation,
    QTimer,
    Qt,
    pyqtSignal,
)
from PyQt5.QtGui import QMouseEvent
from PyQt5.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from trading_os import store
from trading_os.config import load_apps
from trading_os.modules.export_center import ExportCenterPage

MARKET_OPTS = ["待填写", "强势", "震荡偏强", "震荡", "震荡偏弱", "弱势", "趋势不明"]
PSYCH_OPTS = ["待填写", "平静", "兴奋", "焦虑", "疲惫"]
PLAN_OPTS = ["待填写", "未制定", "已制定", "执行中"]
RISK_OPTS = ["待填写", "低风险", "中风险", "高风险"]

WEEKDAYS = ["MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY", "FRIDAY", "SATURDAY", "SUNDAY"]
MONTHS = [
    "JANUARY", "FEBRUARY", "MARCH", "APRIL", "MAY", "JUNE",
    "JULY", "AUGUST", "SEPTEMBER", "OCTOBER", "NOVEMBER", "DECEMBER",
]


class QuoteManageDialog(QDialog):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle("交易警句")
        self.resize(640, 460)
        layout = QVBoxLayout(self)
        self.list_label = QLabel()
        self.list_label.setWordWrap(True)
        layout.addWidget(self.list_label, 1)
        row = QHBoxLayout()
        self.input = QLineEdit()
        self.input.setPlaceholderText("英文原文…")
        self.zh = QLineEdit()
        self.zh.setPlaceholderText("中文翻译…")
        self.cat = QLineEdit()
        self.cat.setPlaceholderText("作者")
        self.cat.setFixedWidth(100)
        add_btn = QPushButton("添加")
        add_btn.setProperty("class", "Flat")
        add_btn.clicked.connect(self._add)
        row.addWidget(self.input, 2)
        row.addWidget(self.zh, 2)
        row.addWidget(self.cat)
        row.addWidget(add_btn)
        layout.addLayout(row)
        self.cmd = QLineEdit()
        self.cmd.setPlaceholderText("del:ID")
        self.cmd.returnPressed.connect(self._cmd)
        layout.addWidget(self.cmd)
        close = QDialogButtonBox(QDialogButtonBox.Close)
        close.rejected.connect(self.reject)
        layout.addWidget(close)
        self._refresh()

    def _refresh(self) -> None:
        rows = store.list_quotes()
        lines = []
        for r in rows:
            zh = f"\n    {r.get('zh')}" if r.get("zh") else ""
            lines.append(f"#{r['id']} [{r['category']}] {r['text']}{zh}")
        self.list_label.setText("\n".join(lines) or "（暂无）")

    def _add(self) -> None:
        text = self.input.text().strip()
        if not text:
            return
        store.add_quote(text, self.cat.text().strip(), favorite=True, zh=self.zh.text().strip())
        self.input.clear()
        self.zh.clear()
        self._refresh()

    def _cmd(self) -> None:
        raw = self.cmd.text().strip().lower()
        self.cmd.clear()
        try:
            if raw.startswith("del:"):
                store.delete_quote(int(raw.split(":", 1)[1]))
            self._refresh()
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "警句", str(e))


class _StatusCard(QFrame):
    clicked = pyqtSignal(str)

    def __init__(self, field: str, title: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.field = field
        self.setObjectName("StatusCard")
        self.setCursor(Qt.PointingHandCursor)
        self._idle_qss()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(8)
        self.key = QLabel(title)
        self.key.setObjectName("StatusKey")
        self.val = QLabel("待填写")
        self.val.setObjectName("StatusVal")
        self.sub = QLabel("点击切换")
        self.sub.setObjectName("StatusSub")
        lay.addWidget(self.key)
        lay.addWidget(self.val)
        lay.addStretch(1)
        lay.addWidget(self.sub)
        self._flash = QTimer(self)
        self._flash.setSingleShot(True)
        self._flash.timeout.connect(self._idle_qss)

    def _idle_qss(self) -> None:
        self.setStyleSheet(
            "QFrame#StatusCard{border:1px solid #2a2a2a; background:rgba(255,255,255,0.02);}"
            "QFrame#StatusCard:hover{border:1px solid #5a5a5a; background:rgba(255,255,255,0.04);}"
        )

    def set_values(self, value: str, sub: str, color: str | None = None) -> None:
        self.val.setText(value)
        self.sub.setText(sub)
        self.val.setStyleSheet(
            f"color:{color or '#f5f5f5'}; font-size:22px; font-weight:700; letter-spacing:0.5px;"
        )

    def flash(self) -> None:
        self.setStyleSheet(
            "QFrame#StatusCard{border:1px solid #ffffff; background:rgba(255,255,255,0.08);}"
        )
        self._flash.start(180)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton:
            self.clicked.emit(self.field)
        super().mousePressEvent(event)


class TopBar(QFrame):
    status_changed = pyqtSignal(dict)
    quote_changed = pyqtSignal(str)
    expand_requested = pyqtSignal()
    collapsed_changed = pyqtSignal(bool)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("TopBar")
        self._expanded = True
        self._anim_group: QParallelAnimationGroup | None = None
        self._last_reset_day = ""
        self._home_height = 0

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # ========== COMPACT (精致小条) ==========
        self.compact = QFrame()
        self.compact.setObjectName("CompactBar")
        self.compact.setCursor(Qt.PointingHandCursor)
        self.compact.setFixedHeight(44)
        self.compact.setStyleSheet(
            """
            QFrame#CompactBar {
                background: #000000;
                border-bottom: 1px solid #1a1a1a;
            }
            QFrame#CompactBar:hover { background: #0a0a0a; }
            """
        )
        c = QHBoxLayout(self.compact)
        c.setContentsMargins(18, 0, 18, 0)
        c.setSpacing(14)

        self.c_brand = QLabel("TRADING OS")
        self.c_brand.setStyleSheet(
            "color:#ffffff; font-size:11px; font-weight:800; letter-spacing:2px;"
        )
        self.c_clock = QLabel("00:00:00")
        self.c_clock.setStyleSheet(
            "color:#ffffff; font-size:13px; font-weight:700; font-family:Consolas,'Segoe UI';"
        )
        self.c_dot = QLabel("·")
        self.c_dot.setStyleSheet("color:#333; font-weight:700;")

        self.c_tip = QLabel("")
        self.c_tip.setStyleSheet(
            "color:#c8c8c8; font-size:12px; font-weight:600; background:transparent; border:none;"
        )
        self.c_tip.setMaximumWidth(280)

        self.c_status = QLabel("")
        self.c_status.setTextFormat(Qt.RichText)
        self.c_status.setStyleSheet("font-size:12px; letter-spacing:0.3px;")

        self.c_quote = QLabel("")
        self.c_quote.setStyleSheet(
            "color:#e8e8e8; font-size:12px; font-weight:700; font-style:normal;"
        )
        self.c_quote.setAlignment(Qt.AlignRight | Qt.AlignVCenter)

        c_online = QLabel("● LIVE")
        c_online.setStyleSheet("color:#3dd68c; font-size:10px; font-weight:700; letter-spacing:1px;")

        c.addWidget(self.c_brand)
        c.addWidget(self.c_clock)
        c.addWidget(self.c_dot)
        c.addWidget(self.c_tip, 1)
        c.addWidget(self.c_status)
        c.addWidget(self.c_quote, 1)
        c.addWidget(c_online)
        self.compact.mousePressEvent = self._on_compact_click  # type: ignore[method-assign]
        outer.addWidget(self.compact)

        # ========== HOME ==========
        self.home = QWidget()
        home = QVBoxLayout(self.home)
        home.setContentsMargins(22, 16, 22, 14)
        home.setSpacing(12)

        # top actions
        row1 = QHBoxLayout()
        brand = QLabel("TRADING OS")
        brand.setObjectName("Brand")
        row1.addWidget(brand)
        row1.addStretch(1)
        online = QLabel("SYSTEM ONLINE")
        online.setObjectName("OnlineBadge")
        row1.addWidget(online)
        for text, slot in [
            ("历史", self._show_history),
            ("警句", self._manage_quotes),
            ("导出", self._export_center),
        ]:
            b = QPushButton(text)
            b.setProperty("class", "Flat")
            b.clicked.connect(slot)
            row1.addWidget(b)
        home.addLayout(row1)

        # time | tip | quote  —— 三栏
        hero = QHBoxLayout()
        hero.setSpacing(24)

        left = QVBoxLayout()
        left.setSpacing(2)
        self.date_label = QLabel()
        self.date_label.setObjectName("DateLabel")
        self.clock = QLabel()
        self.clock.setObjectName("Clock")
        left.addWidget(self.date_label)
        left.addWidget(self.clock)
        left.addStretch(1)
        hero.addLayout(left, 2)

        # tip：时间与警句之间，小而透明
        tip_wrap = QFrame()
        tip_wrap.setObjectName("TipGlass")
        tip_wrap.setStyleSheet(
            """
            QFrame#TipGlass {
                background: rgba(255,255,255,0.03);
                border: 1px solid rgba(255,255,255,0.08);
            }
            """
        )
        tip_lay = QVBoxLayout(tip_wrap)
        tip_lay.setContentsMargins(14, 12, 14, 12)
        tip_lay.setSpacing(6)
        tip_cap = QLabel("TIPS")
        tip_cap.setStyleSheet("color:#555; font-size:10px; letter-spacing:2px; font-weight:700;")
        self.tip_edit = QLineEdit()
        self.tip_edit.setPlaceholderText("对自己说一句…")
        self.tip_edit.setText(store.tip_text())
        self.tip_edit.setStyleSheet(
            """
            QLineEdit {
                background: transparent;
                border: none;
                color: #cfcfcf;
                font-size: 15px;
                padding: 0;
            }
            """
        )
        self.tip_edit.editingFinished.connect(self._save_tip)
        tip_lay.addWidget(tip_cap)
        tip_lay.addWidget(self.tip_edit)
        tip_lay.addStretch(1)
        hero.addWidget(tip_wrap, 2)

        motto = QVBoxLayout()
        motto.setSpacing(6)
        self.quote_en = QLabel()
        self.quote_en.setObjectName("QuoteEn")
        self.quote_en.setWordWrap(True)
        self.quote_en.setAlignment(Qt.AlignRight | Qt.AlignTop)
        self.quote_zh = QLabel()
        self.quote_zh.setObjectName("QuoteZh")
        self.quote_zh.setWordWrap(True)
        self.quote_zh.setAlignment(Qt.AlignRight | Qt.AlignTop)
        self.quote_author = QLabel()
        self.quote_author.setStyleSheet("color:#555; font-size:11px;")
        self.quote_author.setAlignment(Qt.AlignRight)
        motto.addWidget(self.quote_en)
        motto.addWidget(self.quote_zh)
        motto.addWidget(self.quote_author)
        motto.addStretch(1)
        hero.addLayout(motto, 3)
        home.addLayout(hero)

        # status cards
        strip = QFrame()
        strip.setObjectName("StatusStrip")
        grid = QGridLayout(strip)
        grid.setContentsMargins(0, 4, 0, 0)
        grid.setSpacing(10)
        self.card_market = _StatusCard("market", "MARKET ENVIRONMENT")
        self.card_psych = _StatusCard("psychology", "MENTAL STATE")
        self.card_plan = _StatusCard("plan", "TRADING PLAN")
        self.card_risk = _StatusCard("risk", "RISK LEVEL")
        for card in (self.card_market, self.card_psych, self.card_plan, self.card_risk):
            card.clicked.connect(self._cycle_field)
        grid.addWidget(self.card_market, 0, 0)
        grid.addWidget(self.card_psych, 0, 1)
        grid.addWidget(self.card_plan, 1, 0)
        grid.addWidget(self.card_risk, 1, 1)
        home.addWidget(strip)

        foot = QLabel("PERSONAL TRADING ENVIRONMENT · 点击下方工作区进入模块 · 早 8:00 新建当日状态（每日一条）")
        foot.setStyleSheet("color:#444; font-size:10px; letter-spacing:1px;")
        home.addWidget(foot)
        outer.addWidget(self.home)

        self.compact.hide()
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Maximum)

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(1000)

        store.ensure_status_period()
        self._tick()
        self.refresh_quote(force=True)
        self.refresh_status()

    def is_expanded(self) -> bool:
        return self._expanded

    def collapse(self, animate: bool = True) -> None:
        if not self._expanded:
            return
        self._expanded = False
        self._save_tip()
        self._refresh_compact()
        start_h = max(self.height(), self.sizeHint().height())
        self._home_height = start_h
        self.compact.show()
        self.collapsed_changed.emit(True)
        if not animate:
            self.home.hide()
            self.setFixedHeight(44)
            self.updateGeometry()
            return
        # keep home visible while height eases down → compact
        self._run_height_anim(start_h, 44, finished=self._after_collapse)

    def expand(self, animate: bool = True) -> None:
        if self._expanded:
            return
        self._expanded = True
        self.home.show()
        self.refresh_status()
        self.refresh_quote(force=False)
        self.tip_edit.setText(store.tip_text())
        self.collapsed_changed.emit(False)
        target = self._home_height or self.home.sizeHint().height() + 44
        target = max(target, self.home.sizeHint().height() + 20)
        if not animate:
            self.compact.hide()
            self.setMinimumHeight(0)
            self.setMaximumHeight(16777215)
            self.setFixedHeight(target)
            self.setMaximumHeight(16777215)
            self.updateGeometry()
            return
        self.compact.show()  # crossfade feel while rising
        self._run_height_anim(44, target, finished=self._after_expand)

    def _run_height_anim(self, start: int, end: int, finished=None) -> None:
        if self._anim_group is not None:
            self._anim_group.stop()
        self.setMinimumHeight(0)
        self.setMaximumHeight(16777215)
        self.setFixedHeight(start)
        anim = QPropertyAnimation(self, b"maximumHeight", self)
        anim.setDuration(320)
        anim.setStartValue(start)
        anim.setEndValue(end)
        anim.setEasingCurve(QEasingCurve.InOutCubic)
        # also drive fixed height via minimumHeight lock during anim
        anim2 = QPropertyAnimation(self, b"minimumHeight", self)
        anim2.setDuration(320)
        anim2.setStartValue(start)
        anim2.setEndValue(end)
        anim2.setEasingCurve(QEasingCurve.InOutCubic)
        group = QParallelAnimationGroup(self)
        group.addAnimation(anim)
        group.addAnimation(anim2)

        def _done() -> None:
            if finished:
                finished()
            self.updateGeometry()

        group.finished.connect(_done)
        self._anim_group = group
        group.start()

    def _after_collapse(self) -> None:
        self.home.hide()
        self.setFixedHeight(44)
        self.setMinimumHeight(44)
        self.setMaximumHeight(44)

    def _after_expand(self) -> None:
        self.compact.hide()
        self.setMinimumHeight(0)
        self.setMaximumHeight(16777215)
        # release fixed constraint so layout can breathe
        h = self.sizeHint().height()
        self.setFixedHeight(h)
        self.setMaximumHeight(16777215)

    def _on_compact_click(self, event: QMouseEvent) -> None:
        if event.button() == Qt.LeftButton:
            self.expand_requested.emit()
            self.expand(animate=True)

    def _tick(self) -> None:
        now = datetime.now()
        self.date_label.setText(
            f"{WEEKDAYS[now.weekday()]} · {MONTHS[now.month - 1]} {now.day}, {now.year}"
        )
        self.clock.setText(now.strftime("%H:%M:%S"))
        self.c_clock.setText(now.strftime("%H:%M:%S"))

        # 早八重置
        day = now.strftime("%Y-%m-%d")
        if now.hour >= 8 and self._last_reset_day != day:
            before = store.latest_status()
            after = store.ensure_status_period()
            self._last_reset_day = day
            if before is None or before.get("id") != after.get("id"):
                self.refresh_status()

        if store.get_kv("quote_hour") != store.quote_hour_key():
            self.refresh_quote(force=True)

        if not self._expanded:
            self._refresh_compact()

    def refresh_quote(self, force: bool = False) -> None:
        if force:
            store.set_kv("quote_hour", "")
        q = store.quote_for_hour()
        en = q.get("text") or ""
        zh = q.get("zh") or ""
        author = q.get("category") or ""
        # if stored text is Chinese-first pair, swap display
        if en and not zh and any("\u4e00" <= c <= "\u9fff" for c in en):
            zh, en = en, zh
        self.quote_en.setText(en)
        self.quote_zh.setText(zh)
        self.quote_author.setText(author)
        brief = zh or en
        self.c_quote.setText(brief if len(brief) <= 28 else brief[:26] + "…")
        self.quote_changed.emit(en)

    def refresh_status(self) -> None:
        self._apply_status(store.ensure_status_period())

    def _apply_status(self, s: dict) -> None:
        m, p, plan, risk = s["market"], s["psychology"], s["plan"], s["risk"]

        self.card_market.set_values(m, "点击切换", self._color_market(m))
        self.card_psych.set_values(p, "点击切换", self._color_psych(p))
        self.card_plan.set_values(plan, "点击切换", self._color_plan(plan))
        self.card_risk.set_values(risk, "点击切换", self._color_risk(risk))
        self._refresh_compact()

    @staticmethod
    def _color_market(v: str) -> str:
        if v == "待填写":
            return "#666666"
        if any(k in v for k in ("弱", "不明")):
            return "#ff5c5c"
        if "强" in v:
            return "#3dd68c"
        if "震" in v:
            return "#f0c14b"
        return "#f5f5f5"

    @staticmethod
    def _color_psych(v: str) -> str:
        return {
            "待填写": "#666666",
            "平静": "#3dd68c",
            "兴奋": "#5b9cff",
            "焦虑": "#ff5c5c",
            "疲惫": "#c77dff",
        }.get(v, "#f5f5f5")

    @staticmethod
    def _color_plan(v: str) -> str:
        return {
            "待填写": "#666666",
            "未制定": "#ff5c5c",
            "已制定": "#3dd68c",
            "执行中": "#5b9cff",
        }.get(v, "#f5f5f5")

    @staticmethod
    def _color_risk(v: str) -> str:
        return {
            "待填写": "#666666",
            "低风险": "#3dd68c",
            "中风险": "#f0c14b",
            "高风险": "#ff5c5c",
        }.get(v, "#f5f5f5")

    def _refresh_compact(self) -> None:
        s = store.latest_status() or {
            "market": "待填写",
            "psychology": "待填写",
            "plan": "待填写",
            "risk": "待填写",
        }
        tip = store.tip_text()
        self.c_tip.setText(tip if len(tip) <= 22 else tip[:20] + "…")
        parts = [
            (s["market"], self._color_market(s["market"])),
            (s["psychology"], self._color_psych(s["psychology"])),
            (s["plan"], self._color_plan(s["plan"])),
            (s["risk"], self._color_risk(s["risk"])),
        ]
        html = ' <span style="color:#333;font-weight:700;">·</span> '.join(
            f'<span style="color:{c};font-weight:700;">{v}</span>' for v, c in parts
        )
        self.c_status.setText(html)

    def _cycle_field(self, field: str) -> None:
        opts = {
            "market": MARKET_OPTS,
            "psychology": PSYCH_OPTS,
            "plan": PLAN_OPTS,
            "risk": RISK_OPTS,
        }[field]
        cur = store.ensure_status_period()
        current = cur[field]
        try:
            idx = opts.index(current)
        except ValueError:
            idx = 0
        nxt = opts[(idx + 1) % len(opts)]
        payload = {
            "market": cur["market"],
            "psychology": cur["psychology"],
            "plan": cur["plan"],
            "risk": cur["risk"],
            "note": "",
        }
        payload[field] = nxt
        row = store.save_status(**payload)
        self._apply_status(row)
        {
            "market": self.card_market,
            "psychology": self.card_psych,
            "plan": self.card_plan,
            "risk": self.card_risk,
        }[field].flash()
        self.status_changed.emit(row)

    def _save_tip(self) -> None:
        store.save_tip(self.tip_edit.text())
        self._refresh_compact()

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:  # noqa: N802
        return super().eventFilter(obj, event)

    def _show_history(self) -> None:
        rows = store.list_status(50)
        if not rows:
            QMessageBox.information(self, "状态历史", "暂无记录。")
            return
        lines = [
            f"{r['ts']}  {r['market']} / {r['psychology']} / {r['plan']} / {r['risk']}"
            + (f"  · {r['note']}" if r["note"] else "")
            for r in rows
        ]
        QMessageBox.information(self, "状态历史", "\n".join(lines))

    def _manage_quotes(self) -> None:
        QuoteManageDialog(self).exec_()
        self.refresh_quote(force=True)

    def _export_center(self) -> None:
        dlg = QDialog(self)
        dlg.setWindowTitle("统一导出中心")
        dlg.resize(560, 420)
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(ExportCenterPage(load_apps(), dlg))
        dlg.exec_()
