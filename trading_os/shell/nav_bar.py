from __future__ import annotations

from PyQt5.QtCore import QRectF, Qt, pyqtSignal
from PyQt5.QtGui import QColor, QFont, QPainter, QPen
from PyQt5.QtWidgets import (
    QFrame,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

MODULES = [
    ("market", "MARKET", "行情"),
    ("accounts", "ACCOUNTS", "账本"),
    ("journal", "JOURNAL", "笔记"),
    ("agents", "AGENTS", "智能体"),
    ("fundamentals", "MENTALS", "基本面"),
    ("indicators", "QUANT", "指标与策略"),
]


class _Pie(QWidget):
    """Tiny position pie: held vs cash."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._ratio: float | None = None
        self.setFixedSize(88, 88)

    def set_ratio(self, ratio: float | None) -> None:
        self._ratio = ratio
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        rect = QRectF(6, 6, self.width() - 12, self.height() - 12)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#1a1a1a"))
        p.drawEllipse(rect)
        if self._ratio is None or self._ratio <= 0:
            p.setPen(QPen(QColor("#444"), 1))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(rect)
            p.setPen(QColor("#666"))
            p.setFont(QFont("Segoe UI", 8))
            p.drawText(self.rect(), Qt.AlignCenter, "空仓")
            return
        held = max(0.0, min(1.0, float(self._ratio)))
        # Qt: 0° = 3 o'clock, counter-clockwise; start from 12 o'clock
        start = 90 * 16
        span = -int(held * 360 * 16)
        p.setBrush(QColor("#f5f5f5"))
        p.drawPie(rect, start, span)
        if held < 0.999:
            p.setBrush(QColor("#2a2a2a"))
            p.drawPie(rect, start + span, -(360 * 16 - abs(span)))
        # hole
        hole = QRectF(rect.center().x() - 18, rect.center().y() - 18, 36, 36)
        p.setBrush(QColor("#050505"))
        p.drawEllipse(hole)
        p.setPen(QColor("#f5f5f5"))
        p.setFont(QFont("Segoe UI", 9, QFont.Bold))
        p.drawText(self.rect(), Qt.AlignCenter, f"{held * 100:.0f}%")


class NavBar(QFrame):
    module_changed = pyqtSignal(str)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("NavBar")
        self.setFixedWidth(124)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 16, 0, 12)
        layout.setSpacing(2)

        tip = QLabel("MODULES")
        tip.setStyleSheet(
            "color:#555; padding: 0 16px 10px; font-size:10px; letter-spacing:2px; font-weight:700;"
        )
        layout.addWidget(tip)

        self._buttons: dict[str, QPushButton] = {}
        for mid, title, sub in MODULES:
            btn = QPushButton(f"{title}\n{sub}")
            btn.setProperty("class", "NavBtn")
            btn.setCheckable(True)
            btn.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            btn.setMinimumHeight(56)
            btn.clicked.connect(lambda _=False, m=mid: self.select(m))
            layout.addWidget(btn)
            self._buttons[mid] = btn

        # 空位再偏上：上 stretch 更小、下 stretch 更大
        layout.addStretch(1)

        self.stats = QFrame()
        self.stats.setObjectName("NavStats")
        self.stats.setStyleSheet(
            "QFrame#NavStats{background:transparent;}"
        )
        s_lay = QVBoxLayout(self.stats)
        s_lay.setContentsMargins(10, 8, 10, 8)
        s_lay.setSpacing(4)
        s_lay.setAlignment(Qt.AlignHCenter | Qt.AlignVCenter)

        k1 = QLabel("仓位")
        k1.setAlignment(Qt.AlignCenter)
        k1.setStyleSheet(
            "color:#555; font-size:10px; letter-spacing:2px; font-weight:700;"
        )
        s_lay.addWidget(k1)

        self.pie = _Pie()
        self.pie.setFixedSize(76, 76)
        s_lay.addWidget(self.pie, 0, Qt.AlignHCenter)

        self.pos_lbl = QLabel("—")
        self.pos_lbl.setAlignment(Qt.AlignCenter)
        self.pos_lbl.setWordWrap(True)
        self.pos_lbl.setStyleSheet("color:#8a8a8a; font-size:11px;")
        s_lay.addWidget(self.pos_lbl)

        k2 = QLabel("本月盈亏")
        k2.setAlignment(Qt.AlignCenter)
        k2.setStyleSheet(
            "color:#555; font-size:10px; letter-spacing:2px; font-weight:700; margin-top:10px;"
        )
        s_lay.addWidget(k2)

        self.pnl_lbl = QLabel("—")
        self.pnl_lbl.setAlignment(Qt.AlignCenter)
        self.pnl_lbl.setWordWrap(True)
        self.pnl_lbl.setStyleSheet("color:#f5f5f5; font-size:12px; font-weight:700;")
        s_lay.addWidget(self.pnl_lbl)

        # 本月众数：情绪 / 风险 / 市场环境（按当月 status 出现最多的值）
        mode_head = QLabel("本月众数")
        mode_head.setAlignment(Qt.AlignCenter)
        mode_head.setStyleSheet(
            "color:#555; font-size:10px; letter-spacing:2px; font-weight:700; margin-top:12px;"
        )
        s_lay.addWidget(mode_head)

        self._mood_rows: list[tuple[QLabel, QLabel]] = []
        for title in ("情绪", "风险", "市场"):
            row = QWidget()
            rl = QVBoxLayout(row)
            rl.setContentsMargins(0, 4, 0, 0)
            rl.setSpacing(1)
            k = QLabel(title)
            k.setAlignment(Qt.AlignCenter)
            k.setStyleSheet("color:#666; font-size:10px; letter-spacing:1px;")
            v = QLabel("—")
            v.setAlignment(Qt.AlignCenter)
            v.setWordWrap(True)
            v.setStyleSheet("color:#f5f5f5; font-size:12px; font-weight:700;")
            rl.addWidget(k)
            rl.addWidget(v)
            s_lay.addWidget(row)
            self._mood_rows.append((k, v))

        layout.addWidget(self.stats, 0, Qt.AlignHCenter)
        layout.addStretch(4)
        self.stats.hide()
        self._current = ""

    @staticmethod
    def _status_color(kind: str, value: str) -> str:
        if not value or value == "待填写":
            return "#8a8a8a"
        if kind == "risk":
            return {
                "低风险": "#3dd68c",
                "中风险": "#f0c14b",
                "高风险": "#ff5c5c",
            }.get(value, "#f5f5f5")
        if kind == "psychology":
            return {
                "平静": "#3dd68c",
                "兴奋": "#f0c14b",
                "焦虑": "#ff5c5c",
                "疲惫": "#8a8a8a",
            }.get(value, "#f5f5f5")
        if kind == "market":
            if "强" in value and "偏弱" not in value:
                return "#ff5c5c"  # A-share convention: strong = red-ish up
            if "弱" in value:
                return "#3dd68c"
            if "震荡" in value:
                return "#f0c14b"
            return "#f5f5f5"
        return "#f5f5f5"

    def set_workspace_enlarged(self, enlarged: bool) -> None:
        self.stats.setVisible(bool(enlarged))

    def update_stats(self, stats: dict) -> None:
        ratio = stats.get("ratio")
        self.pie.set_ratio(ratio if isinstance(ratio, (int, float)) else None)
        if ratio is None:
            self.pos_lbl.setText("待记收盘价")
        else:
            pos = stats.get("position") or 0
            self.pos_lbl.setText(f"{ratio * 100:.1f}%")
            self.pos_lbl.setToolTip(
                f"持仓约 ¥{pos:,.0f} / 总资产 ¥{(stats.get('total') or 0):,.0f}"
            )

        pnl = stats.get("month_pnl")
        ret = stats.get("month_ret")
        if pnl is None:
            self.pnl_lbl.setText("—")
            self.pnl_lbl.setStyleSheet("color:#8a8a8a; font-size:12px; font-weight:700;")
        else:
            sign = "+" if pnl > 0 else ""
            txt = f"{sign}¥{pnl:,.0f}"
            if ret is not None:
                txt += f"\n{sign}{ret * 100:.2f}%"
            color = "#3dd68c" if pnl > 0 else ("#ff5c5c" if pnl < 0 else "#f5f5f5")
            self.pnl_lbl.setText(txt)
            self.pnl_lbl.setStyleSheet(
                f"color:{color}; font-size:12px; font-weight:700;"
            )

        modes = stats.get("month_modes") or {}
        mapping = [
            ("psychology", "本月情绪众数"),
            ("risk", "本月风险众数"),
            ("market", "本月市场众数"),
        ]
        for (key, tip), (_k, v) in zip(mapping, self._mood_rows):
            val = modes.get(key) or "—"
            v.setText(val)
            v.setToolTip(tip)
            color = self._status_color(key, val if val != "—" else "")
            v.setStyleSheet(f"color:{color}; font-size:12px; font-weight:700;")

    def select(self, module_id: str, emit: bool = True) -> None:
        if module_id not in self._buttons:
            return
        self._current = module_id
        for mid, btn in self._buttons.items():
            active = mid == module_id
            btn.setChecked(active)
            btn.setProperty("active", "true" if active else "false")
            btn.style().unpolish(btn)
            btn.style().polish(btn)
        if emit:
            self.module_changed.emit(module_id)

    @property
    def current(self) -> str:
        return self._current
