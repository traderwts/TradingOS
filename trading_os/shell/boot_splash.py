"""启动 / 退出进度条 — 慢可以，别未响应。"""

from __future__ import annotations

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (
    QDialog,
    QLabel,
    QProgressBar,
    QVBoxLayout,
    QWidget,
)


class ProgressSplash(QDialog):
    """模态但不挡 processEvents：显示步骤 + 百分比。"""

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        window_title: str = "TRADING OS",
        heading: str = "处理中",
        steps: tuple[str, ...] = ("准备", "完成"),
    ):
        super().__init__(parent)
        self.STEPS = tuple(steps) if steps else ("准备", "完成")
        self.setWindowTitle(window_title)
        self.setModal(True)
        self.setWindowFlags(
            Qt.Dialog | Qt.CustomizeWindowHint | Qt.WindowTitleHint
        )
        # 用户关不掉：退出流程必须跑完
        self.setWindowFlag(Qt.WindowCloseButtonHint, False)
        self.setFixedSize(420, 160)
        self.setStyleSheet(
            "QDialog{background:#0a0a0a; color:#f5f5f5;}"
            "QLabel{color:#f5f5f5;}"
            "QProgressBar{border:1px solid #2a2a2a; background:#111; height:18px;"
            " text-align:center; color:#f5f5f5;}"
            "QProgressBar::chunk{background:#3dd68c;}"
        )

        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(10)

        self.title = QLabel(heading)
        self.title.setStyleSheet(
            "font-size:15px; font-weight:700; letter-spacing:2px;"
        )
        lay.addWidget(self.title)

        self.detail = QLabel("准备…")
        self.detail.setStyleSheet("color:#8a8a8a; font-size:12px;")
        self.detail.setWordWrap(True)
        lay.addWidget(self.detail)

        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setValue(0)
        self.bar.setFormat("%p%")
        lay.addWidget(self.bar)

        self.step_label = QLabel("")
        self.step_label.setStyleSheet("color:#555; font-size:11px;")
        lay.addWidget(self.step_label)

        self._n = len(self.STEPS)
        self._heading = heading

    def pump(self) -> None:
        """刷一帧，避免 Windows 标成未响应。"""
        from PyQt5.QtWidgets import QApplication

        self.repaint()
        QApplication.processEvents()

    def set_step(self, index: int, detail: str = "") -> None:
        """index 0-based；detail 覆盖副标题。"""
        idx = max(0, min(int(index), self._n - 1))
        name = self.STEPS[idx]
        pct = int(round((idx / max(self._n - 1, 1)) * 100))
        if idx >= self._n - 1:
            pct = 100
        self.bar.setValue(pct)
        self.title.setText(f"{self._heading} · {name}")
        self.detail.setText(detail or name)
        self.step_label.setText(f"步骤 {idx + 1}/{self._n}")
        self.pump()

    def bump(self, detail: str, frac_within: float = 0.0) -> None:
        """同一步内细进度（0~1），只改文案和微移进度。"""
        cur = self.bar.value()
        self.detail.setText(detail)
        if frac_within > 0:
            self.bar.setValue(min(cur + 1, 99))
        self.pump()

    def finish(self, ok: bool = True, detail: str | None = None) -> None:
        msg = detail
        if msg is None:
            msg = "就绪" if ok else "部分失败，仍可进入"
        self.set_step(len(self.STEPS) - 1, msg)
        self.bar.setValue(100)
        self.pump()


class BootSplash(ProgressSplash):
    """启动预热进度条。"""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(
            parent,
            window_title="TRADING OS · 启动中",
            heading="内核启动中",
            steps=("账本", "QUANT", "图表自选", "完成"),
        )


class ExitSplash(ProgressSplash):
    """关闭退出进度条。"""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(
            parent,
            window_title="TRADING OS · 退出中",
            heading="正在退出",
            steps=("保存", "账本服务", "图表服务", "完成"),
        )
