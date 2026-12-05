"""AGENTS · Grok 投屏 + 发送。"""

from __future__ import annotations

from pathlib import Path

from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtGui import QColor, QFont, QPainter, QPixmap, QTextCursor
from PyQt5.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSizePolicy,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from trading_os import store
from trading_os.embed import grok_ops
from trading_os.embed import window_picker as wp
from trading_os.embed.process_launcher import launch_detached
from trading_os.embed.window_mirror import WindowMirror, attach_hwnd
from trading_os.paths import ROOT

PANEL_H = 160


class AgentsPage(QWidget):
    def __init__(self, apps: dict, parent: QWidget | None = None):
        super().__init__(parent)
        self.apps = apps
        self.prefer_title = "Grok"
        self._saved_key = "cast_hwnd_title_Grok"
        bg = ROOT / "assets" / "agents_bg.png"
        self._bg = QPixmap(str(bg)) if bg.is_file() else QPixmap()
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setStyleSheet("background:#000000;")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        bar = QHBoxLayout()
        bar.setContentsMargins(16, 10, 16, 10)
        title = QLabel("AGENTS · Grok Bot")
        title.setObjectName("ModuleTitle")
        bar.addWidget(title)
        self.hint = QLabel("投屏")
        self.hint.setObjectName("ModuleHint")
        bar.addWidget(self.hint, 1)

        for text, slot in [
            ("启动 Grok", self.launch_grok),
            ("选择窗口", self.choose_window),
            ("停止投屏", self.stop_cast),
        ]:
            b = QPushButton(text)
            b.setProperty("class", "Flat")
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(slot)
            bar.addWidget(b)
        layout.addLayout(bar)

        self.mirror = WindowMirror(self)
        self.mirror.set_idle_transparent(True)  # 未投屏时透出背景图
        self.mirror.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.mirror.setMinimumHeight(60)
        layout.addWidget(self.mirror, 1)

        panel = QWidget()
        panel.setObjectName("GrokHandsPanel")
        panel.setStyleSheet(
            "#GrokHandsPanel{background:#0a0a0a; border-top:1px solid #2a2a2a;}"
        )
        panel.setFixedHeight(PANEL_H)
        panel.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        pl = QVBoxLayout(panel)
        pl.setContentsMargins(12, 8, 12, 10)
        pl.setSpacing(6)

        head = QLabel("发送到 Grok")
        head.setStyleSheet(
            "color:#8a8a8a; font-size:11px; letter-spacing:2px; font-weight:700;"
        )
        pl.addWidget(head)

        self.log = QTextEdit()
        self.log.setReadOnly(True)
        self.log.setStyleSheet(
            "QTextEdit{background:#050505; color:#d0d0d0; border:1px solid #2a2a2a;"
            " font-size:12px; padding:6px;}"
        )
        self.log.setFont(QFont("Consolas", 10))
        pl.addWidget(self.log, 1)

        row = QHBoxLayout()
        self.cmd = QLineEdit()
        self.cmd.setPlaceholderText("打字发送给 Grok…")
        self.cmd.setStyleSheet(
            "QLineEdit{background:#111; color:#f5f5f5; border:1px solid #2a2a2a;"
            " padding:8px 10px; font-size:13px;}"
        )
        self.cmd.setMinimumHeight(36)
        self.cmd.returnPressed.connect(self.do_send)
        row.addWidget(self.cmd, 1)
        send = QPushButton("发送")
        send.setProperty("class", "Flat")
        send.setCursor(Qt.PointingHandCursor)
        send.setMinimumWidth(64)
        send.clicked.connect(self.do_send)
        row.addWidget(send)
        pl.addLayout(row)

        layout.addWidget(panel, 0)
        self._panel = panel

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#000000"))
        if not self._bg.isNull():
            # 缩小 50%；抬高，避开底栏口令区 + 缩放条
            target_h = max(int(self.height() * 0.5), 1)
            scaled = self._bg.scaledToHeight(target_h, Qt.SmoothTransformation)
            x = 12
            lift = PANEL_H + 56  # 口令栏 + 缩放条之上
            y = self.height() - scaled.height() - lift
            if y < 48:
                y = 48
            p.setOpacity(0.45)
            p.drawPixmap(x, y, scaled)
            p.setOpacity(1.0)
        super().paintEvent(event)

    def _pin_panel(self) -> None:
        self._panel.setFixedHeight(PANEL_H)
        self._panel.show()
        self._panel.raise_()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._pin_panel()
        self.update()

    def _tos_hwnd(self) -> int:
        try:
            return int(self.window().winId())
        except Exception:
            return 0

    def _append(self, who: str, text: str) -> None:
        self.log.append(f"<span style='color:#666'>{who}</span>  {text}")
        self.log.moveCursor(QTextCursor.End)

    def do_send(self) -> None:
        line = self.cmd.text().strip()
        if not line:
            return
        self.cmd.clear()
        self._append("你", line)
        self.hint.setText("正在发送…")
        ok, msg = grok_ops.send_text(line, restore=self._tos_hwnd())
        self.hint.setText(msg)
        self._append("手", msg if ok else f"失败：{msg}")
        self._pin_panel()

    def launch_grok(self) -> None:
        exe = self.apps.get("grokbot", "")
        ok, msg = launch_detached(exe)
        self.hint.setText(msg + " · 启动后自动/手动选窗投屏")
        self._append("手", msg)
        if ok:
            QTimer.singleShot(2500, self.auto_cast)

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
        ok, msg = attach_hwnd(self.mirror, hwnd)
        self.hint.setText(msg)
        self._pin_panel()
        if ok:
            try:
                import win32gui

                title = win32gui.GetWindowText(hwnd) or self.prefer_title
                store.set_kv(self._saved_key, title)
            except Exception:
                pass

    def stop_cast(self) -> None:
        self.mirror.stop()
        self.hint.setText("已停止投屏")

    def auto_cast(self) -> None:
        if self.mirror.is_mirroring:
            return
        saved = store.get_kv(self._saved_key, "") or self.prefer_title
        hits = wp.find_by_title_substr(saved) if saved else []
        if not hits:
            for sub in ("Grok Bot", "Grok"):
                hits = wp.find_by_title_substr(sub)
                if hits:
                    break
        if not hits:
            self.hint.setText("未找到 Grok，请启动后点「选择窗口」")
            return
        self._start_hwnd(hits[0][0])

    def on_show(self) -> None:
        self._pin_panel()
        QTimer.singleShot(120, self.auto_cast)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._pin_panel()

    def hideEvent(self, event) -> None:  # noqa: N802
        self.mirror.stop()
        super().hideEvent(event)


class _WindowPickDialog(QDialog):
    def __init__(self, parent: QWidget | None = None, prefer: str = ""):
        super().__init__(parent)
        self.setWindowTitle("选择要投屏的窗口")
        self.resize(520, 420)
        lay = QVBoxLayout(self)
        tip = QLabel("按窗口标题选择")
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
