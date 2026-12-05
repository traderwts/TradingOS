"""Pure-black custom title bar — replaces the gray native Windows chrome."""

from __future__ import annotations

from PyQt5.QtCore import QPoint, QRect, Qt
from PyQt5.QtGui import QMouseEvent
from PyQt5.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QWidget,
)

_BG = "#000000"
_FG = "#c8c8c8"
_FG_HOVER = "#ffffff"
_BTN = """
QPushButton {{
    background: transparent;
    color: {fg};
    border: none;
    font-size: 12px;
    font-weight: 600;
    padding: 0;
}}
QPushButton:hover {{
    background: #1a1a1a;
    color: {fg_h};
}}
"""
_CLOSE = """
QPushButton {
    background: transparent;
    color: #c8c8c8;
    border: none;
    font-size: 12px;
    font-weight: 600;
    padding: 0;
}
QPushButton:hover {
    background: #e81123;
    color: #ffffff;
}
"""


class TitleBar(QWidget):
    """Drag / double-click maximize / window controls on pure black."""

    def __init__(self, host: QWidget, parent: QWidget | None = None):
        super().__init__(parent)
        self._host = host
        self._drag_pos: QPoint | None = None
        self.setObjectName("TitleBar")
        self.setFixedHeight(32)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setStyleSheet(
            f"QWidget#TitleBar {{ background: {_BG}; border: none; "
            f"border-bottom: 1px solid #141414; }}"
        )
        self.setCursor(Qt.ArrowCursor)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 0, 0, 0)
        lay.setSpacing(0)

        self._title = QLabel("TRADING OS")
        self._title.setStyleSheet(
            "color:#8a8a8a; font-size:11px; font-weight:700; letter-spacing:2px;"
        )
        lay.addWidget(self._title, 1)

        self._btn_min = self._mk_btn("─", self._minimize)
        self._btn_max = self._mk_btn("□", self._toggle_max)
        self._btn_close = self._mk_btn("✕", self._host.close, close=True)
        for b in (self._btn_min, self._btn_max, self._btn_close):
            lay.addWidget(b)

    def _mk_btn(self, text: str, slot, close: bool = False) -> QPushButton:
        b = QPushButton(text)
        b.setFixedSize(46, 32)
        b.setCursor(Qt.ArrowCursor)
        b.setFocusPolicy(Qt.NoFocus)
        b.setStyleSheet(_CLOSE if close else _BTN.format(fg=_FG, fg_h=_FG_HOVER))
        b.clicked.connect(slot)
        return b

    def _minimize(self) -> None:
        self._host.showMinimized()

    def _toggle_max(self) -> None:
        if self._host.isMaximized():
            self._host.showNormal()
            self._btn_max.setText("□")
        else:
            self._host.showMaximized()
            self._btn_max.setText("❐")

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton:
            # Global pos for drag even when maximized→restore on move
            self._drag_pos = event.globalPos() - self._host.frameGeometry().topLeft()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self._drag_pos is not None and event.buttons() & Qt.LeftButton:
            if self._host.isMaximized():
                self._host.showNormal()
                self._btn_max.setText("□")
                # Re-anchor so the cursor stays on the title bar
                geo = self._host.frameGeometry()
                x = event.globalPos().x() - geo.width() // 2
                y = event.globalPos().y() - 16
                self._host.move(x, y)
                self._drag_pos = event.globalPos() - self._host.frameGeometry().topLeft()
            else:
                self._host.move(event.globalPos() - self._drag_pos)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        self._drag_pos = None
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton:
            self._toggle_max()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def sync_max_button(self) -> None:
        self._btn_max.setText("❐" if self._host.isMaximized() else "□")


_EDGE = 6


class FramelessMixin:
    """Edge / corner resize for a frameless QWidget host (self)."""

    _resize_edge: str | None = None
    _resize_origin: QPoint | None = None
    _resize_geo: QRect | None = None

    def _hit_edge(self, pos: QPoint) -> str | None:
        if self.isMaximized():  # type: ignore[attr-defined]
            return None
        r = self.rect()  # type: ignore[attr-defined]
        x, y, w, h = pos.x(), pos.y(), r.width(), r.height()
        left, right = x <= _EDGE, x >= w - _EDGE
        top, bottom = y <= _EDGE, y >= h - _EDGE
        if top and left:
            return "tl"
        if top and right:
            return "tr"
        if bottom and left:
            return "bl"
        if bottom and right:
            return "br"
        if left:
            return "l"
        if right:
            return "r"
        if top:
            return "t"
        if bottom:
            return "b"
        return None

    def _edge_cursor(self, edge: str | None):
        mapping = {
            "l": Qt.SizeHorCursor,
            "r": Qt.SizeHorCursor,
            "t": Qt.SizeVerCursor,
            "b": Qt.SizeVerCursor,
            "tl": Qt.SizeFDiagCursor,
            "br": Qt.SizeFDiagCursor,
            "tr": Qt.SizeBDiagCursor,
            "bl": Qt.SizeBDiagCursor,
        }
        return mapping.get(edge or "", Qt.ArrowCursor)

    def frameless_mouse_press(self, event: QMouseEvent) -> bool:
        if event.button() != Qt.LeftButton:
            return False
        edge = self._hit_edge(event.pos())
        if not edge:
            return False
        self._resize_edge = edge
        self._resize_origin = event.globalPos()
        self._resize_geo = QRect(self.geometry())  # type: ignore[attr-defined]
        return True

    def frameless_mouse_move(self, event: QMouseEvent) -> bool:
        if self._resize_edge and self._resize_origin and self._resize_geo:
            delta = event.globalPos() - self._resize_origin
            g = QRect(self._resize_geo)
            e = self._resize_edge
            min_w, min_h = self.minimumWidth(), self.minimumHeight()  # type: ignore[attr-defined]
            if "l" in e:
                new_x = g.x() + delta.x()
                new_w = g.width() - delta.x()
                if new_w >= min_w:
                    g.setX(new_x)
                    g.setWidth(new_w)
            if "r" in e:
                g.setWidth(max(min_w, g.width() + delta.x()))
            if "t" in e:
                new_y = g.y() + delta.y()
                new_h = g.height() - delta.y()
                if new_h >= min_h:
                    g.setY(new_y)
                    g.setHeight(new_h)
            if "b" in e:
                g.setHeight(max(min_h, g.height() + delta.y()))
            self.setGeometry(g)  # type: ignore[attr-defined]
            return True
        edge = self._hit_edge(event.pos())
        self.setCursor(self._edge_cursor(edge))  # type: ignore[attr-defined]
        return False

    def frameless_mouse_release(self, event: QMouseEvent) -> bool:
        if self._resize_edge:
            self._resize_edge = None
            self._resize_origin = None
            self._resize_geo = None
            return True
        return False
