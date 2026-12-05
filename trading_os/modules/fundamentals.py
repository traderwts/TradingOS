# -*- coding: utf-8 -*-
"""MENTALS · 基本面：期目录 / 可排序表 / 摘要；双击打开 PDF；DeepSeek 更新评分。"""

from __future__ import annotations

from pathlib import Path

from PyQt5.QtCore import QEasingCurve, QPropertyAnimation, Qt, QThread, QUrl, pyqtSignal
from PyQt5.QtGui import QColor, QDesktopServices, QFont, QPainter, QPixmap
from PyQt5.QtWidgets import (
    QAbstractItemView,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from trading_os.modules import fundamentals_ai as fai
from trading_os.modules import fundamentals_store as fs
from trading_os.paths import ROOT

COLS = [
    ("code", "代码", 78),
    ("name", "名称", 110),
    ("fish_rank", "鱼序", 64),
    ("fish_score", "鱼分", 64),
    ("fundamental_score", "基本面", 72),
    ("invest_score", "投资", 64),
]

# 背景偏左下角色，面板靠右，别糊死
_PANEL = "rgba(8,10,14,0.78)"
_PANEL_EDGE = "#2a3140"
_TEXT = "#e8eaef"
_DIM = "#8b93a7"
_ACCENT = "#5b9dff"
_ROW = "#0c1018"
_ROW_ALT = "#10161f"
_SELECT = "#1a2740"


class _Bg(QWidget):
    def __init__(self, image: Path, parent: QWidget | None = None):
        super().__init__(parent)
        self._pix = QPixmap(str(image)) if image.is_file() else QPixmap()
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.lower()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        p.fillRect(self.rect(), QColor("#07090e"))
        if self._pix.isNull():
            return
        # 缩小 50%；抬高一点，别贴死底边被面板挡住
        target_h = max(int(self.height() * 0.5), 1)
        scaled = self._pix.scaledToHeight(target_h, Qt.SmoothTransformation)
        x = 12
        lift = 120
        y = self.height() - scaled.height() - lift
        if y < 48:
            y = 48
        p.setOpacity(0.55)
        p.drawPixmap(x, y, scaled)
        p.setOpacity(1.0)


class _ScoreWorker(QThread):
    progress = pyqtSignal(str)
    finished_ok = pyqtSignal(int, int, list)

    def __init__(self, rows, api_key, api_base, model, parent=None):
        super().__init__(parent)
        self.rows = rows
        self.api_key = api_key
        self.api_base = api_base
        self.model = model

    def run(self) -> None:
        def on_prog(msg: str) -> None:
            self.progress.emit(msg)

        def on_one(key: str, payload: dict) -> None:
            fs.upsert_score(key, payload)

        ok, fail, errs = fai.score_batch(
            self.rows,
            api_key=self.api_key,
            api_base=self.api_base,
            model=self.model,
            on_progress=on_prog,
            on_one=on_one,
        )
        self.finished_ok.emit(ok, fail, errs)


class _AskWorker(QThread):
    finished_ok = pyqtSignal(str)
    failed = pyqtSignal(str)

    def __init__(self, question, rows, api_key, api_base, model, parent=None):
        super().__init__(parent)
        self.question = question
        self.rows = rows
        self.api_key = api_key
        self.api_base = api_base
        self.model = model

    def run(self) -> None:
        try:
            ans = fai.ask_favorites(
                self.question,
                self.rows,
                api_key=self.api_key,
                api_base=self.api_base,
                model=self.model,
            )
            self.finished_ok.emit(ans)
        except Exception as e:  # noqa: BLE001
            self.failed.emit(str(e))


class FundamentalsPage(QWidget):
    def __init__(self, apps: dict, parent: QWidget | None = None):
        super().__init__(parent)
        self.apps = apps
        self.root = Path(apps.get("fundamentals_root") or r"C:\Users\wts\Desktop\基本面")
        self._folder: Path | None = None
        self._rows: list[dict] = []
        self._worker: _ScoreWorker | None = None
        self._ask_worker: _AskWorker | None = None
        self._last_ask_q: str = ""
        self._sort_col = 2
        self._sort_asc = True
        self._selected_key: str | None = None
        self._fade: QPropertyAnimation | None = None

        self.setObjectName("MentalPage")
        self.setStyleSheet("QWidget#MentalPage{background:#07090e;}")

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self._layer = QWidget(self)
        self._layer.setStyleSheet("background:transparent;")
        outer.addWidget(self._layer, 1)

        # 本机 Qt 无 JPEG 插件，必须用 PNG
        bg_path = ROOT / "assets" / "fundamentals_bg.png"
        if not bg_path.is_file():
            bg_path = ROOT / "assets" / "fundamentals_bg.jpg"
        self._bg = _Bg(bg_path, self._layer)
        self._content = QWidget(self._layer)
        self._content.setStyleSheet("background:transparent;")

        lay = QVBoxLayout(self._content)
        lay.setContentsMargins(20, 14, 20, 14)
        lay.setSpacing(12)

        bar = QHBoxLayout()
        bar.setSpacing(12)
        title = QLabel("MENTALS")
        title.setStyleSheet(
            "color:#f4f6fa; font-size:18px; font-weight:800; letter-spacing:2px;"
            'font-family:"Segoe UI","Microsoft YaHei UI";'
        )
        bar.addWidget(title)
        sub = QLabel("基本面")
        sub.setStyleSheet(
            "color:#7f8799; font-size:13px; font-weight:600; letter-spacing:2px;"
            'font-family:"Microsoft YaHei UI"; padding-top:4px;'
        )
        bar.addWidget(sub)
        self.hint = QLabel("双击打开 PDF · 点表头箭头排序 ·「更新评分」才调 DeepSeek")
        self.hint.setStyleSheet(
            "color:#6a7388; font-size:12px; font-family:'Microsoft YaHei UI';"
        )
        bar.addWidget(self.hint, 1)

        for text, slot in (("刷新目录", self.reload_tree), ("更新评分", self.update_scores)):
            b = QPushButton(text)
            b.setCursor(Qt.PointingHandCursor)
            b.setStyleSheet(
                "QPushButton{background:rgba(20,26,38,0.9); color:#d5dbe8; border:1px solid #2f3a4d;"
                "padding:7px 14px; font-size:12px; font-weight:600;"
                'font-family:"Microsoft YaHei UI";}'
                f"QPushButton:hover{{border-color:{_ACCENT}; color:#fff;}}"
                "QPushButton:disabled{color:#555; border-color:#222;}"
            )
            b.clicked.connect(slot)
            bar.addWidget(b)
            if text == "更新评分":
                self.btn_update = b
        lay.addLayout(bar)

        split = QSplitter(Qt.Horizontal)
        split.setHandleWidth(1)
        split.setStyleSheet("QSplitter::handle{background:#1c2433;}")

        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setMinimumWidth(150)
        self.tree.setMaximumWidth(220)
        self.tree.setFocusPolicy(Qt.NoFocus)
        self.tree.setStyleSheet(
            f"QTreeWidget{{background:{_PANEL}; color:{_TEXT}; border:1px solid {_PANEL_EDGE};"
            "padding:8px 4px; outline:0;"
            'font-family:"Microsoft YaHei UI"; font-size:13px;}'
            "QTreeWidget::item{height:28px; padding-left:6px; border-radius:2px;}"
            f"QTreeWidget::item:selected{{background:{_SELECT}; color:#fff;}}"
            "QTreeWidget::item:hover{background:rgba(40,50,70,0.55);}"
        )
        self.tree.itemClicked.connect(self._on_tree)
        split.addWidget(self.tree)

        mid = QWidget()
        mid.setStyleSheet("background:transparent;")
        mid_l = QHBoxLayout(mid)
        mid_l.setContentsMargins(0, 0, 0, 0)
        mid_l.setSpacing(12)

        self.table = QTableWidget(0, len(COLS))
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.setFocusPolicy(Qt.NoFocus)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(36)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.horizontalHeader().setHighlightSections(False)
        self.table.horizontalHeader().setSectionsClickable(True)
        self.table.horizontalHeader().setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.table.horizontalHeader().sectionClicked.connect(self._on_header)
        self.table.setStyleSheet(
            f"QTableWidget{{background:{_PANEL}; color:{_TEXT}; border:1px solid {_PANEL_EDGE};"
            f"alternate-background-color:{_ROW_ALT};"
            'font-family:"Cascadia Mono","Consolas","Microsoft YaHei UI"; font-size:13px;'
            "outline:none;}"
            f"QHeaderView::section{{background:#121826; color:{_DIM}; border:none;"
            "border-bottom:1px solid #243044; padding:10px 12px; font-size:11px; font-weight:700;"
            'letter-spacing:1px; font-family:"Microsoft YaHei UI";}}'
            f"QTableWidget::item{{padding:6px 12px; border-bottom:1px solid #151b28;}}"
            f"QTableWidget::item:selected{{background:{_SELECT}; color:#fff;}}"
            "QTableWidget::item:hover{background:rgba(30,40,58,0.65);}"
        )
        for i, (_k, _t, w) in enumerate(COLS):
            self.table.setColumnWidth(i, w)
        self.table.itemSelectionChanged.connect(self._on_select_row)
        self.table.cellDoubleClicked.connect(self._on_double)
        self._refresh_headers()
        mid_l.addWidget(self.table, 3)

        side = QWidget()
        side.setMinimumWidth(280)
        side.setMaximumWidth(380)
        side.setStyleSheet(
            f"QWidget{{background:{_PANEL}; border:1px solid {_PANEL_EDGE};}}"
        )
        side_l = QVBoxLayout(side)
        side_l.setContentsMargins(16, 14, 16, 14)
        side_l.setSpacing(8)
        cap = QLabel("CORE CONFLICT")
        cap.setStyleSheet(
            f"color:{_DIM}; font-size:10px; letter-spacing:2px; font-weight:700;"
            "border:none; background:transparent;"
        )
        side_l.addWidget(cap)
        tip = QLabel("核心矛盾")
        tip.setStyleSheet(
            "color:#c5cad6; font-size:14px; font-weight:700; border:none;"
            'background:transparent; font-family:"Microsoft YaHei UI";'
        )
        side_l.addWidget(tip)
        self.summary = QTextEdit()
        self.summary.setReadOnly(True)
        self.summary.setFrameStyle(0)
        self.summary.setStyleSheet(
            "QTextEdit{background:transparent; color:#eef1f7; border:none;"
            'padding:4px 0; font-size:14px; line-height:1.4;'
            'font-family:"Microsoft YaHei UI";}'
        )
        self._summary_fx = QGraphicsOpacityEffect(self.summary)
        self.summary.setGraphicsEffect(self._summary_fx)
        self._summary_fx.setOpacity(1.0)
        side_l.addWidget(self.summary, 2)
        self.meta = QLabel("单击看摘要 · 双击打开 PDF")
        self.meta.setWordWrap(True)
        self.meta.setStyleSheet(
            f"color:{_DIM}; font-size:11px; border:none; background:transparent;"
            'font-family:"Microsoft YaHei UI";'
        )
        side_l.addWidget(self.meta)

        qa_cap = QLabel("ASK FAVORITES")
        qa_cap.setStyleSheet(
            f"color:{_DIM}; font-size:10px; letter-spacing:2px; font-weight:700;"
            "border:none; background:transparent; margin-top:6px;"
        )
        side_l.addWidget(qa_cap)
        qa_tip = QLabel("问概念 / 行业")
        qa_tip.setStyleSheet(
            "color:#c5cad6; font-size:13px; font-weight:700; border:none;"
            'background:transparent; font-family:"Microsoft YaHei UI";'
        )
        side_l.addWidget(qa_tip)

        ask_row = QHBoxLayout()
        ask_row.setSpacing(8)
        self.ask_input = QLineEdit()
        self.ask_input.setPlaceholderText("例：谁和国产替代沾边？")
        self.ask_input.setStyleSheet(
            f"QLineEdit{{background:#0c1018; color:{_TEXT}; border:1px solid {_PANEL_EDGE};"
            "padding:7px 10px; font-size:12px;"
            'font-family:"Microsoft YaHei UI";}'
            f"QLineEdit:focus{{border-color:{_ACCENT};}}"
        )
        self.ask_input.returnPressed.connect(self.ask_favorites)
        ask_row.addWidget(self.ask_input, 1)
        self.btn_ask = QPushButton("问")
        self.btn_ask.setCursor(Qt.PointingHandCursor)
        self.btn_ask.setFixedWidth(44)
        self.btn_ask.setStyleSheet(
            "QPushButton{background:rgba(20,26,38,0.9); color:#d5dbe8; border:1px solid #2f3a4d;"
            "padding:7px 0; font-size:12px; font-weight:700;"
            'font-family:"Microsoft YaHei UI";}'
            f"QPushButton:hover{{border-color:{_ACCENT}; color:#fff;}}"
            "QPushButton:disabled{color:#555; border-color:#222;}"
        )
        self.btn_ask.clicked.connect(self.ask_favorites)
        ask_row.addWidget(self.btn_ask)
        side_l.addLayout(ask_row)

        self.ask_answer = QTextEdit()
        self.ask_answer.setReadOnly(True)
        self.ask_answer.setFrameStyle(0)
        self.ask_answer.setPlaceholderText("回答会出现在这里 · 只查本地收藏票")
        self.ask_answer.setMinimumHeight(110)
        self.ask_answer.setStyleSheet(
            "QTextEdit{background:#0a0e16; color:#dce1ea; border:1px solid #1c2433;"
            'padding:8px; font-size:12px; font-family:"Microsoft YaHei UI";}'
        )
        side_l.addWidget(self.ask_answer, 2)
        mid_l.addWidget(side, 2)

        split.addWidget(mid)
        split.setSizes([180, 980])
        lay.addWidget(split, 1)

        self.reload_tree()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._layout_layers()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._layout_layers()
        self._bg.show()
        self._bg.lower()
        self._content.raise_()

    def _layout_layers(self) -> None:
        if not hasattr(self, "_layer"):
            return
        r = self._layer.rect()
        self._bg.setGeometry(r)
        self._content.setGeometry(r)
        self._bg.lower()
        self._content.raise_()
        self._bg.update()

    def on_show(self) -> None:
        self._layout_layers()
        if self.tree.topLevelItemCount() == 0:
            self.reload_tree()

    def _refresh_headers(self) -> None:
        labels = []
        for i, (_k, title, _w) in enumerate(COLS):
            if i == self._sort_col:
                arrow = " ▲" if self._sort_asc else " ▼"
                labels.append(title + arrow)
            else:
                labels.append(title)
        self.table.setHorizontalHeaderLabels(labels)

    def reload_tree(self) -> None:
        self.tree.clear()
        if not self.root.exists():
            self.hint.setText(f"未找到目录：{self.root}")
            return
        periods = fs.list_periods(self.root)
        first_half = None
        for per in periods:
            pit = QTreeWidgetItem([per["name"]])
            pit.setData(0, Qt.UserRole, ("period", per["path"]))
            f = pit.font(0)
            f.setBold(True)
            pit.setFont(0, f)
            self.tree.addTopLevelItem(pit)
            for h in per["halves"]:
                hit = QTreeWidgetItem([h["name"]])
                hit.setData(0, Qt.UserRole, ("folder", h["path"]))
                pit.addChild(hit)
                if first_half is None:
                    first_half = hit
            pit.setExpanded(True)
        self.hint.setText(f"{self.root}  ·  双击打开 PDF")
        if first_half is not None:
            self.tree.setCurrentItem(first_half)
            self._on_tree(first_half, 0)

    def _on_tree(self, item: QTreeWidgetItem, _col: int) -> None:
        data = item.data(0, Qt.UserRole)
        if not data or data[0] != "folder":
            return
        self._folder = Path(data[1])
        self._load_folder()

    def _load_folder(self) -> None:
        if not self._folder:
            return
        reports = fs.list_reports(self._folder)
        self._rows = fs.merge_scores(reports)
        self._apply_sort()
        self._fill_table()
        self._set_summary("点选一行看：做什么 / 主营 / 核心矛盾。双击打开 PDF。")
        self.meta.setText(f"{self._folder.name} · {len(self._rows)} 份")
        if self._rows:
            self.table.blockSignals(True)
            self.table.selectRow(0)
            self.table.blockSignals(False)
            self._on_select_row()

    def _fill_table(self) -> None:
        self.table.setUpdatesEnabled(False)
        try:
            self._refresh_headers()
            keep = self._selected_key
            self.table.setRowCount(len(self._rows))
            name_font = QFont("Microsoft YaHei UI", 10)
            num_font = QFont("Cascadia Mono", 10)
            if not num_font.exactMatch():
                num_font = QFont("Consolas", 10)
            for r, row in enumerate(self._rows):
                vals = [
                    row.get("code") or "",
                    row.get("name") or "",
                    "—" if row.get("fish_rank") is None else str(row["fish_rank"]),
                    "—" if row.get("fish_score") is None else f"{row['fish_score']:.0f}",
                    "—"
                    if row.get("fundamental_score") is None
                    else f"{row['fundamental_score']:.0f}",
                    "—" if row.get("invest_score") is None else f"{row['invest_score']:.0f}",
                ]
                for c, text in enumerate(vals):
                    item = QTableWidgetItem(text)
                    item.setData(Qt.UserRole, row["key"])
                    item.setFont(num_font if c != 1 else name_font)
                    if c >= 2:
                        item.setTextAlignment(Qt.AlignCenter | Qt.AlignVCenter)
                    else:
                        item.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
                    if c == 2 and row.get("fish_rank") == 1:
                        item.setForeground(QColor("#7eb6ff"))
                    self.table.setItem(r, c, item)
            if keep:
                for r in range(self.table.rowCount()):
                    it = self.table.item(r, 0)
                    if it and it.data(Qt.UserRole) == keep:
                        self.table.selectRow(r)
                        break
        finally:
            self.table.setUpdatesEnabled(True)

    def _on_header(self, col: int) -> None:
        if col == self._sort_col:
            self._sort_asc = not self._sort_asc
        else:
            self._sort_col = col
            self._sort_asc = col in (0, 1, 2)
        self._apply_sort()
        self._fill_table()

    def _apply_sort(self) -> None:
        key = COLS[self._sort_col][0]

        def key_fn(row: dict):
            v = row.get(key)
            if key in ("fish_rank", "fish_score", "fundamental_score", "invest_score"):
                if v is None or v == "":
                    return (1, 0.0)
                try:
                    return (0, float(v))
                except (TypeError, ValueError):
                    return (1, 0.0)
            return (0, str(v or ""))

        self._rows = sorted(self._rows, key=key_fn, reverse=not self._sort_asc)

    def _row_by_key(self, key: str) -> dict | None:
        for r in self._rows:
            if r["key"] == key:
                return r
        return None

    def _set_summary(self, text: str) -> None:
        self.summary.setPlainText(text)
        if self._fade is not None:
            self._fade.stop()
        self._summary_fx.setOpacity(0.35)
        anim = QPropertyAnimation(self._summary_fx, b"opacity", self)
        anim.setDuration(220)
        anim.setStartValue(0.35)
        anim.setEndValue(1.0)
        anim.setEasingCurve(QEasingCurve.OutCubic)
        anim.start()
        self._fade = anim

    def _format_summary(self, row: dict) -> str:
        desc = (row.get("business_desc") or "").strip()
        mix = (row.get("business_mix") or "").strip()
        conflict = (row.get("core_conflict") or "").strip()
        parts: list[str] = []
        if desc:
            parts.append(f"【做什么】\n{desc}")
        if mix:
            parts.append(f"【主营】\n{mix}")
        if conflict:
            parts.append(f"【核心矛盾】\n{conflict}")
        if parts:
            missing = []
            if not desc:
                missing.append("做什么")
            if not mix:
                missing.append("主营")
            text = "\n\n".join(parts)
            if missing:
                text += f"\n\n（缺「{' / '.join(missing)}」→ 点「更新评分」）"
            return text
        return "尚无摘要。点右上角「更新评分」拉取做什么 / 主营 / 核心矛盾。"

    def _on_select_row(self) -> None:
        items = self.table.selectedItems()
        if not items:
            return
        key = items[0].data(Qt.UserRole)
        self._selected_key = key
        row = self._row_by_key(key)
        if not row:
            return
        self._set_summary(self._format_summary(row))
        bits = [f"{row.get('code','')} {row.get('name','')}".strip()]
        if row.get("fish_rank"):
            bits.append(f"鱼序 #{row['fish_rank']}")
        if row.get("updated_at"):
            bits.append(str(row["updated_at"]))
        bits.append("双击打开 PDF")
        self.meta.setText("  ·  ".join(bits))

    def _on_double(self, row: int, _col: int) -> None:
        item = self.table.item(row, 0)
        if not item:
            return
        data = self._row_by_key(item.data(Qt.UserRole))
        if not data:
            return
        path = Path(data["path"])
        if not path.is_file():
            self.hint.setText(f"文件不存在：{path.name}")
            return
        ok = QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.resolve())))
        self.hint.setText("已打开 PDF" if ok else "无法打开 PDF")

    def update_scores(self) -> None:
        if self._worker and self._worker.isRunning():
            QMessageBox.information(self, "MENTALS", "正在评分，请稍候")
            return
        if not self._folder or not self._rows:
            QMessageBox.information(self, "MENTALS", "请先选择有 PDF 的文件夹")
            return
        api_key = (self.apps.get("deepseek_api_key") or "").strip()
        if not api_key:
            QMessageBox.warning(self, "MENTALS", "未配置 deepseek_api_key")
            return
        api_base = self.apps.get("deepseek_api_base") or "https://api.deepseek.com"
        model = self.apps.get("deepseek_model") or "deepseek-chat"

        self.btn_update.setEnabled(False)
        self.hint.setText("DeepSeek 评分中…")
        self._worker = _ScoreWorker(
            list(self._rows),
            api_key=api_key,
            api_base=api_base,
            model=model,
            parent=self,
        )
        self._worker.progress.connect(lambda m: self.hint.setText(m))
        self._worker.finished_ok.connect(self._on_batch_done)
        self._worker.start()

    def _on_batch_done(self, ok: int, fail: int, errs: list) -> None:
        self.btn_update.setEnabled(True)
        self._load_folder()
        msg = f"完成：成功 {ok}，失败 {fail}"
        self.hint.setText(msg)
        if fail and errs:
            QMessageBox.warning(self, "MENTALS", msg + "\n\n" + "\n".join(errs[:8]))
        else:
            QMessageBox.information(self, "MENTALS", msg)

    def ask_favorites(self) -> None:
        if self._ask_worker and self._ask_worker.isRunning():
            return
        q = self.ask_input.text().strip()
        if not q:
            self.ask_answer.setPlainText("先输入问题，例如：谁和新能源沾边？")
            return
        api_key = (self.apps.get("deepseek_api_key") or "").strip()
        if not api_key:
            QMessageBox.warning(self, "MENTALS", "未配置 deepseek_api_key")
            return
        rows = fs.list_favorites(self.root)
        if not rows:
            self.ask_answer.setPlainText(f"本地没有收藏票：{self.root}")
            return
        api_base = self.apps.get("deepseek_api_base") or "https://api.deepseek.com"
        model = self.apps.get("deepseek_model") or "deepseek-chat"
        self._last_ask_q = q
        self.ask_input.clear()
        self.btn_ask.setEnabled(False)
        self.ask_input.setEnabled(False)
        self.ask_answer.setPlainText(f"问：{q}\n\n检索 {len(rows)} 份收藏报告中…")
        self._ask_worker = _AskWorker(
            q,
            rows,
            api_key=api_key,
            api_base=api_base,
            model=model,
            parent=self,
        )
        self._ask_worker.finished_ok.connect(self._on_ask_ok)
        self._ask_worker.failed.connect(self._on_ask_fail)
        self._ask_worker.start()

    def _on_ask_ok(self, text: str) -> None:
        self.btn_ask.setEnabled(True)
        self.ask_input.setEnabled(True)
        q = self._last_ask_q.strip()
        body = (text or "").strip()
        # 模型若已复述问题则去掉，统一由 UI 置顶「问：」
        if q and body.startswith("问："):
            rest = body[2:].lstrip()
            if rest.startswith(q):
                rest = rest[len(q) :].lstrip("\n：: \t")
                body = rest
        display = f"问：{q}\n\n{body}" if q else body
        self.ask_answer.setPlainText(display)

    def _on_ask_fail(self, err: str) -> None:
        self.btn_ask.setEnabled(True)
        self.ask_input.setEnabled(True)
        q = self._last_ask_q.strip()
        prefix = f"问：{q}\n\n" if q else ""
        self.ask_answer.setPlainText(f"{prefix}失败：{err}")
