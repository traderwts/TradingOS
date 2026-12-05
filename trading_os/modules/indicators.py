from __future__ import annotations

import shutil
from datetime import datetime
from pathlib import Path

from PyQt5.QtCore import Qt, QThread, pyqtSignal
from PyQt5.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from trading_os.paths import DATA_DIR, ROOT
from trading_os.shell.boot_splash import ProgressSplash
from trading_os.web.webview_page import WebViewPage


class _QuantUpdateWorker(QThread):
    """后台逐步跑流水线，避免卡住 UI。"""

    step = pyqtSignal(int, str)  # index, detail
    status = pyqtSignal(str)
    finished_ok = pyqtSignal(bool, str)

    def __init__(self, apps: dict, project: dict | None, parent=None):
        super().__init__(parent)
        self.apps = apps
        self.project = project

    def run(self) -> None:
        from trading_os.modules.quant_refresh import run_pipeline

        def on_step(index: int, _name: str, detail: str) -> None:
            self.step.emit(index, detail)
            self.status.emit(detail)

        try:
            ok, msg = run_pipeline(
                self.apps,
                project=self.project,
                on_step=on_step,
                on_status=lambda m: self.status.emit(m),
                pump=None,
                timeout_sec=3600,
            )
            self.finished_ok.emit(ok, msg)
        except Exception as e:  # noqa: BLE001
            self.finished_ok.emit(False, str(e))


class IndicatorsPage(QWidget):
    """QUANT：多看板切换；启动只读上一期 HTML，手动点「更新算法」按项目重算。"""

    def __init__(self, apps: dict, parent: QWidget | None = None):
        super().__init__(parent)
        self.apps = apps
        self.projects = list(apps.get("indicator_projects") or [])
        self.project = self.projects[0] if self.projects else None
        self._loaded = False
        self._busy = False
        self._worker: _QuantUpdateWorker | None = None
        self._splash: ProgressSplash | None = None
        self._n_steps = 3

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        bar = QHBoxLayout()
        bar.setContentsMargins(16, 10, 16, 10)
        title = QLabel("QUANT")
        title.setObjectName("ModuleTitle")
        bar.addWidget(title)

        self.combo = QComboBox()
        self.combo.setMinimumWidth(180)
        for p in self.projects:
            self.combo.addItem(p.get("name") or p.get("id") or "未命名", p)
        self.combo.currentIndexChanged.connect(self._on_project_changed)
        bar.addWidget(self.combo)

        self.hint = QLabel((self.project or {}).get("description") or "指标与策略")
        self.hint.setObjectName("ModuleHint")
        bar.addWidget(self.hint, 1)

        self.btn_update = QPushButton("更新算法")
        self.btn_update.setProperty("class", "Flat")
        self.btn_update.setCursor(Qt.PointingHandCursor)
        self.btn_update.clicked.connect(self.update_algorithm)
        bar.addWidget(self.btn_update)

        for text, slot in [
            ("刷新页面", self.reload),
            ("导出 HTML", self.export_html),
            ("打开数据目录", self.open_data_dir),
        ]:
            b = QPushButton(text)
            b.setProperty("class", "Flat")
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(slot)
            bar.addWidget(b)
        layout.addLayout(bar)

        prog_row = QHBoxLayout()
        prog_row.setContentsMargins(16, 0, 16, 8)
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setFixedHeight(10)
        self.progress.setTextVisible(False)
        self.progress.setVisible(False)
        self.progress.setStyleSheet(
            "QProgressBar{border:1px solid #2a2a2a; background:#111; border-radius:2px;}"
            "QProgressBar::chunk{background:#3dd68c;}"
        )
        prog_row.addWidget(self.progress)
        layout.addLayout(prog_row)

        self.web = WebViewPage(self)
        layout.addWidget(self.web, 1)
        self.setStyleSheet("background:#000000;")

    def _on_project_changed(self, _index: int) -> None:
        self.project = self.combo.currentData()
        self._loaded = False
        self.reload()

    def _html_path(self) -> Path | None:
        if not self.project:
            return None
        p = Path(self.project["path"])
        if not p.is_absolute():
            p = (ROOT / p).resolve()
        return p

    def _step_names(self) -> tuple[str, ...]:
        from trading_os.modules.quant_refresh import project_pipeline_steps

        steps = project_pipeline_steps(self.apps, self.project)
        names = tuple(n for n, _, _ in steps) + ("完成",)
        return names if names else ("更新", "完成")

    def on_show(self) -> None:
        if not self._loaded:
            self.reload()

    def reload(self) -> None:
        path = self._html_path()
        if path is None:
            self.hint.setText("未配置指标项目（config/apps.yaml）")
            return
        if not path.exists():
            self.hint.setText(f"找不到看板：{path}")
            QMessageBox.warning(self, "QUANT", f"找不到看板文件：\n{path}")
            return
        self.web.load_file(str(path))
        mtime = datetime.fromtimestamp(path.stat().st_mtime).strftime("%Y-%m-%d %H:%M")
        desc = (self.project or {}).get("description") or ""
        self.hint.setText(f"{desc} · 上一期 {mtime}" if desc else f"上一期结果 · 生成于 {mtime}")
        self._loaded = True

    def update_algorithm(self) -> None:
        if self._busy:
            return
        if not self.project:
            QMessageBox.warning(self, "QUANT", "未配置项目")
            return
        self._busy = True
        self.btn_update.setEnabled(False)
        self.combo.setEnabled(False)
        self.progress.setVisible(True)
        self.progress.setValue(0)

        step_names = self._step_names()
        self._n_steps = max(1, len(step_names) - 1)  # 最后一项是「完成」
        self.hint.setText(f"算法更新 · {(self.project or {}).get('name', '')}…")

        self._splash = ProgressSplash(
            self.window(),
            window_title="QUANT · 更新算法",
            heading="算法更新中",
            steps=step_names,
        )
        self._splash.show()
        self._splash.set_step(0, "准备启动…")
        QApplication.processEvents()

        self._worker = _QuantUpdateWorker(self.apps, self.project, self)
        self._worker.step.connect(self._on_step)
        self._worker.status.connect(self._on_status)
        self._worker.finished_ok.connect(self._on_finished)
        self._worker.start()

    def _on_step(self, index: int, detail: str) -> None:
        if self._splash is not None:
            self._splash.set_step(index, detail)
        n = max(self._n_steps, 1)
        base = int(round((index / n) * 100))
        self.progress.setValue(min(base + 5, 95))
        self.hint.setText(detail[:120] if detail else f"步骤 {index + 1}/{n}")

    def _on_status(self, msg: str) -> None:
        if not msg:
            return
        self.hint.setText(msg[:120])
        if self._splash is not None:
            self._splash.bump(msg[:120], 0.05)
        v = self.progress.value()
        if v < 95:
            self.progress.setValue(min(v + 1, 95))

    def _on_finished(self, ok: bool, msg: str) -> None:
        if self._splash is not None:
            self._splash.finish(ok=ok, detail=msg if ok else f"失败：{msg}")
            self._splash.close()
            self._splash = None

        self.progress.setValue(100 if ok else self.progress.value())
        self.progress.setVisible(False)
        self._busy = False
        self.btn_update.setEnabled(True)
        self.combo.setEnabled(True)
        self._worker = None

        if ok:
            self.reload()
            self.hint.setText(f"算法已更新 · {msg}" if msg else "算法已更新")
        else:
            self.hint.setText(f"更新失败：{msg}")
            QMessageBox.warning(self, "QUANT", f"算法更新失败：\n{msg}")

    def export_html(self) -> None:
        src = self._html_path()
        if src is None or not src.exists():
            QMessageBox.warning(self, "QUANT", "没有可导出的 HTML")
            return
        pid = (self.project or {}).get("id") or "quant"
        default = DATA_DIR / "exports" / f"{pid}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.html"
        default.parent.mkdir(parents=True, exist_ok=True)
        dest, _ = QFileDialog.getSaveFileName(self, "导出 QUANT HTML", str(default), "HTML (*.html)")
        if not dest:
            return
        shutil.copy2(src, dest)
        assets = src.parent / "assets"
        if assets.is_dir():
            target_assets = Path(dest).with_name(Path(dest).stem + "_assets")
            if target_assets.exists():
                shutil.rmtree(target_assets)
            shutil.copytree(assets, target_assets)
        QMessageBox.information(self, "QUANT", f"已导出：\n{dest}")

    def open_data_dir(self) -> None:
        path = self._html_path()
        if path is None:
            return
        folder = path.parent
        # 市场状态：打开项目根；综合看板：优先 data
        proj_root = folder.parent
        data = folder.parent / "data"
        cache = proj_root / "cache"
        if cache.is_dir():
            target = proj_root
        elif data.is_dir():
            target = data
        else:
            target = folder
        from PyQt5.QtCore import QUrl
        from PyQt5.QtGui import QDesktopServices

        QDesktopServices.openUrl(QUrl.fromLocalFile(str(target)))
