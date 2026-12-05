from __future__ import annotations

from PyQt5.QtWidgets import QLabel, QVBoxLayout, QWidget


class PlaceholderPage(QWidget):
    def __init__(self, title: str, detail: str = "", parent: QWidget | None = None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        h = QLabel(title)
        h.setStyleSheet("font-size:18px; font-weight:600; color:#c9a227;")
        layout.addWidget(h)
        d = QLabel(detail or "模块接入中…")
        d.setStyleSheet("color:#9a9a9a;")
        d.setWordWrap(True)
        layout.addWidget(d)
        layout.addStretch(1)
