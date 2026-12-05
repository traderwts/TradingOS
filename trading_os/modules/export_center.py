from __future__ import annotations

import shutil
from datetime import datetime
from pathlib import Path

from PyQt5.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from trading_os import store
from trading_os.modules import journal_store as js
from trading_os.paths import DATA_DIR


class ExportCenterPage(QWidget):
    def __init__(self, apps: dict, parent: QWidget | None = None):
        super().__init__(parent)
        self.apps = apps
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        title = QLabel("统一导出中心")
        title.setStyleSheet("font-size:18px; color:#c9a227; font-weight:600;")
        layout.addWidget(title)
        tip = QLabel("按模块导出；不修改原项目文件。每次导出都会让你选择保存位置。")
        tip.setStyleSheet("color:#9a9a9a;")
        tip.setWordWrap(True)
        layout.addWidget(tip)

        for label, slot in [
            ("个人状态 → JSON", lambda: self._status("json")),
            ("个人状态 → CSV", lambda: self._status("csv")),
            ("交易账本 → 原始 JSON", self._ledger),
            ("交易笔记 → 当前笔记本", self._journal),
            ("指标看板 → HTML", self._indicators),
        ]:
            row = QHBoxLayout()
            lab = QLabel(label)
            row.addWidget(lab, 1)
            btn = QPushButton("导出")
            btn.setProperty("class", "Flat")
            btn.clicked.connect(slot)
            row.addWidget(btn)
            layout.addLayout(row)

        layout.addStretch(1)

    def _ask(self, default_name: str, filt: str) -> str | None:
        default = DATA_DIR / "exports" / default_name
        default.parent.mkdir(parents=True, exist_ok=True)
        path, _ = QFileDialog.getSaveFileName(self, "导出", str(default), filt)
        return path or None

    def _status(self, kind: str) -> None:
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        if kind == "json":
            path = self._ask(f"status_{stamp}.json", "JSON (*.json)")
            if path:
                store.export_status_json(Path(path))
                QMessageBox.information(self, "导出", f"已保存：\n{path}")
        else:
            path = self._ask(f"status_{stamp}.csv", "CSV (*.csv)")
            if path:
                store.export_status_csv(Path(path))
                QMessageBox.information(self, "导出", f"已保存：\n{path}")

    def _ledger(self) -> None:
        src = Path(
            self.apps.get("ledger_json")
            or (Path(self.apps.get("ledger_root", "")) / "data" / "hengji.json")
        )
        if not src.exists():
            QMessageBox.warning(self, "导出", f"找不到账本：\n{src}")
            return
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        path = self._ask(f"ledger_{stamp}.json", "JSON (*.json)")
        if not path:
            return
        shutil.copy2(src, path)
        QMessageBox.information(self, "导出", f"已复制原始 JSON：\n{path}")

    def _journal(self) -> None:
        data = js.load_index()
        nbs = data.get("notebooks") or []
        if not nbs:
            QMessageBox.information(self, "导出", "没有笔记本")
            return
        dest = QFileDialog.getExistingDirectory(self, "选择导出目录", str(DATA_DIR / "exports"))
        if not dest:
            return
        out = js.export_notebook(nbs[0]["id"], Path(dest) / "journal_export")
        QMessageBox.information(self, "导出", f"已导出：\n{out}")

    def _indicators(self) -> None:
        projects = self.apps.get("indicator_projects") or []
        if not projects:
            QMessageBox.information(self, "导出", "未配置指标项目")
            return
        src = Path(projects[0]["path"])
        if not src.exists():
            QMessageBox.warning(self, "导出", f"找不到：\n{src}")
            return
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        path = self._ask(f"indicators_{stamp}.html", "HTML (*.html)")
        if not path:
            return
        shutil.copy2(src, path)
        QMessageBox.information(self, "导出", f"已保存：\n{path}")
