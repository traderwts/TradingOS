from __future__ import annotations

import shutil
from datetime import datetime
from pathlib import Path

from PyQt5.QtGui import QGuiApplication
from PyQt5.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from trading_os.modules.ledger_server import LedgerServer
from trading_os.paths import DATA_DIR
from trading_os.web.webview_page import WebViewPage


class AccountsPage(QWidget):
    """交易账本：功能对齐原源码，数据仍写原 hengji.json。"""

    def __init__(self, apps: dict, parent: QWidget | None = None):
        super().__init__(parent)
        self.apps = apps
        json_path = apps.get("ledger_json") or str(
            Path(apps.get("ledger_root", r"D:\衡纪\hengji")) / "data" / "hengji.json"
        )
        self.server = LedgerServer(json_path, int(apps.get("ledger_ui_port", 4174)))
        self._loaded = False

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        bar = QHBoxLayout()
        bar.setContentsMargins(16, 10, 16, 10)
        title = QLabel("ACCOUNTS · 交易账本")
        title.setObjectName("ModuleTitle")
        bar.addWidget(title)
        self.hint = QLabel("读写原 JSON · 全景 / 策略 / 账户")
        self.hint.setObjectName("ModuleHint")
        bar.addWidget(self.hint, 1)

        for text, slot in [
            ("刷新", self.reload),
            ("复制 JSON", self.copy_json),
            ("导出 JSON", self.export_json),
        ]:
            b = QPushButton(text)
            b.setProperty("class", "Flat")
            b.clicked.connect(slot)
            bar.addWidget(b)
        root.addLayout(bar)

        self.web = WebViewPage(self)
        self.web.load_finished.connect(self._on_load)
        self._workspace_enlarged = False
        root.addWidget(self.web, 1)
        self.setStyleSheet("background:#000000;")

    @property
    def data_json(self) -> Path:
        return Path(self.server.json_path)

    def warmup(self) -> None:
        ok, msg = self.server.ensure_running()
        self.hint.setText(msg if ok else f"服务预热失败：{msg}")

    def on_show(self) -> None:
        if not self._loaded:
            self.reload()

    def reload(self) -> None:
        self.hint.setText("正在启动账本…")
        ok, msg = self.server.ensure_running()
        if not ok:
            self.hint.setText(msg)
            QMessageBox.warning(self, "交易账本", msg)
            return
        base = self.apps.get("ledger_url", f"http://127.0.0.1:{self.server.port}/")
        url = base.rstrip("/") + "/?v=" + datetime.now().strftime("%Y%m%d%H%M%S")
        self.hint.setText(msg)
        self.web.load_url(url)
        self._loaded = True

    def _on_load(self, ok: bool) -> None:
        self.hint.setText(
            "账本已载入 · 功能对齐原版" if ok else "加载失败，点刷新重试"
        )
        if ok:
            self.set_workspace_enlarged(self._workspace_enlarged)

    def set_workspace_enlarged(self, enlarged: bool) -> None:
        """True when Trading OS top bar is collapsed (工作区放大); hide foot on 首页."""
        self._workspace_enlarged = bool(enlarged)
        flag = "true" if enlarged else "false"
        self.web.run_js(
            f"document.body.classList.toggle('workspace-enlarged', {flag});"
        )

    def copy_json(self) -> None:
        if not self.data_json.exists():
            QMessageBox.warning(self, "交易账本", f"找不到：\n{self.data_json}")
            return
        QGuiApplication.clipboard().setText(self.data_json.read_text(encoding="utf-8"))
        self.hint.setText("已复制原始 JSON")

    def export_json(self) -> None:
        if not self.data_json.exists():
            QMessageBox.warning(self, "交易账本", f"找不到：\n{self.data_json}")
            return
        default = DATA_DIR / "exports" / f"ledger_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        default.parent.mkdir(parents=True, exist_ok=True)
        path, _ = QFileDialog.getSaveFileName(
            self, "导出交易账本 JSON", str(default), "JSON (*.json)"
        )
        if not path:
            return
        shutil.copy2(self.data_json, path)
        QMessageBox.information(self, "交易账本", f"已导出：\n{path}")

    def shutdown(self, pump=None) -> None:
        self.server.stop(pump=pump)
