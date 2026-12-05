from __future__ import annotations

from pathlib import Path

from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtGui import QBrush, QColor, QFont, QTextCharFormat, QTextListFormat
from PyQt5.QtWidgets import (
    QApplication,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSplitter,
    QTextEdit,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from trading_os.modules import journal_store as js
from trading_os.paths import DATA_DIR


class JournalPage(QWidget):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._current_page: str | None = None
        self._dirty = False
        self.setStyleSheet("background:#000000;")

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # —— header (align ACCOUNTS) ——
        bar = QHBoxLayout()
        bar.setContentsMargins(16, 10, 16, 10)
        title = QLabel("JOURNAL · 交易笔记")
        title.setObjectName("ModuleTitle")
        bar.addWidget(title)
        tip = QLabel("独立笔记本 · 与账本策略备注分离")
        tip.setObjectName("ModuleHint")
        bar.addWidget(tip, 1)
        self.search = QLineEdit()
        self.search.setPlaceholderText("全局搜索…")
        self.search.setFixedWidth(220)
        self.search.setObjectName("ModuleSearch")
        self.search.returnPressed.connect(self._do_search)
        bar.addWidget(self.search)
        root.addLayout(bar)

        split = QSplitter()
        split.setHandleWidth(1)
        split.setStyleSheet(
            "QSplitter::handle{background:#1a1a1a;}"
            "QSplitter::handle:hover{background:#333;}"
        )
        root.addWidget(split, 1)

        # —— left: tree panel ——
        left = QFrame()
        left.setObjectName("JournalSide")
        left.setStyleSheet(
            """
            QFrame#JournalSide {
                background: #050505;
                border-right: 1px solid #1a1a1a;
            }
            QTreeWidget {
                background: transparent;
                border: none;
                outline: none;
                color: #cfcfcf;
                font-size: 13px;
                padding: 4px 2px;
            }
            QTreeWidget::item {
                padding: 6px 8px;
                border-radius: 0px;
                margin: 1px 4px;
            }
            QTreeWidget::item:hover { background: #121212; color: #f5f5f5; }
            QTreeWidget::item:selected { background: #1a1a1a; color: #ffffff; }
            """
        )
        left_l = QVBoxLayout(left)
        left_l.setContentsMargins(10, 8, 10, 10)
        left_l.setSpacing(8)

        tree_bar = QHBoxLayout()
        tree_bar.setSpacing(6)
        for text, tip_text, slot in [
            ("+ 本", "新建笔记本", self._add_notebook),
            ("+ 区", "新建分区", self._add_section),
            ("+ 页", "新建页面", self._add_page),
            ("删", "删除选中", self._delete_selected),
        ]:
            b = QPushButton(text)
            b.setProperty("class", "Flat")
            b.setToolTip(tip_text)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(slot)
            tree_bar.addWidget(b)
        tree_bar.addStretch(1)
        left_l.addLayout(tree_bar)

        side_cap = QLabel("NOTEBOOKS")
        side_cap.setStyleSheet(
            "color:#555; font-size:10px; letter-spacing:2px; font-weight:700; padding:4px 4px 0;"
        )
        left_l.addWidget(side_cap)

        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setIndentation(16)
        self.tree.setAnimated(True)
        self.tree.itemClicked.connect(self._on_tree_click)
        self.tree.itemDoubleClicked.connect(self._rename_selected)
        left_l.addWidget(self.tree, 1)
        split.addWidget(left)

        # —— right: editor ——
        right = QFrame()
        right.setObjectName("JournalEditor")
        right.setStyleSheet("QFrame#JournalEditor{background:#000000; border:none;}")
        right_l = QVBoxLayout(right)
        right_l.setContentsMargins(14, 8, 14, 10)
        right_l.setSpacing(8)

        self.page_title = QLineEdit()
        self.page_title.setPlaceholderText("页面标题")
        self.page_title.setObjectName("JournalTitle")
        self.page_title.setStyleSheet(
            """
            QLineEdit#JournalTitle {
                background: transparent;
                border: none;
                border-bottom: 1px solid #1f1f1f;
                color: #f5f5f5;
                font-size: 20px;
                font-weight: 700;
                padding: 8px 2px 10px;
            }
            QLineEdit#JournalTitle:focus { border-bottom: 1px solid #555; }
            """
        )
        self.page_title.editingFinished.connect(self._rename_page_title)
        right_l.addWidget(self.page_title)

        tools = QFrame()
        tools.setObjectName("JournalTools")
        tools.setStyleSheet(
            """
            QFrame#JournalTools {
                background: #0a0a0a;
                border: 1px solid #1f1f1f;
            }
            QToolButton {
                background: transparent;
                color: #b0b0b0;
                border: none;
                padding: 6px 10px;
                font-size: 12px;
                font-weight: 600;
            }
            QToolButton:hover { color: #ffffff; background: #161616; }
            QLabel#ToolSep { color: #2a2a2a; padding: 0 2px; }
            """
        )
        tb = QHBoxLayout(tools)
        tb.setContentsMargins(4, 2, 4, 2)
        tb.setSpacing(0)

        def _tool(text: str, tip: str, slot) -> None:
            btn = QToolButton()
            btn.setText(text)
            btn.setToolTip(tip)
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(slot)
            tb.addWidget(btn)

        def _sep() -> None:
            s = QLabel("│")
            s.setObjectName("ToolSep")
            tb.addWidget(s)

        _tool("B", "加粗", lambda: self.editor.setFontWeight(
            QFont.Bold if self.editor.fontWeight() != QFont.Bold else QFont.Normal
        ))
        _tool("I", "斜体", lambda: self.editor.setFontItalic(not self.editor.fontItalic()))
        _tool("H2", "标题", self._heading)
        _tool("列表", "项目符号", self._bullet)
        _tool("标红", "红色底高亮（再点一次取消）", self._toggle_red_bg)
        _sep()
        _tool("复制", "复制正文", self._copy_body)
        _tool("导出 MD", "导出 Markdown", self._export_md)
        _tool("导出本", "导出整本笔记本", self._export_notebook)
        tb.addStretch(1)
        right_l.addWidget(tools)

        self.editor = QTextEdit()
        self.editor.setAcceptRichText(True)
        self.editor.setStyleSheet(
            """
            QTextEdit {
                background: #000000;
                color: #e8e8e8;
                border: none;
                padding: 8px 4px;
                font-size: 14px;
                selection-background-color: #333;
            }
            """
        )
        self.editor.textChanged.connect(self._mark_dirty)
        right_l.addWidget(self.editor, 1)

        self.status = QLabel("自动保存已开启")
        self.status.setObjectName("ModuleHint")
        self.status.setStyleSheet("color:#555; font-size:11px; padding:2px 2px 0;")
        right_l.addWidget(self.status)
        split.addWidget(right)
        split.setSizes([280, 920])

        self._save_timer = QTimer(self)
        self._save_timer.setInterval(1200)
        self._save_timer.timeout.connect(self._autosave)
        self._save_timer.start()

        self.reload_tree()

    def on_show(self) -> None:
        if self.tree.topLevelItemCount() == 0:
            self.reload_tree()

    def reload_tree(self, select_page: str | None = None) -> None:
        self.tree.clear()
        data = js.load_index()
        select_item = None
        for nb in data.get("notebooks", []):
            nb_item = QTreeWidgetItem([nb.get("name", "笔记本")])
            nb_item.setData(0, Qt.UserRole, ("notebook", nb["id"]))
            font = nb_item.font(0)
            font.setBold(True)
            nb_item.setFont(0, font)
            self.tree.addTopLevelItem(nb_item)
            for sec in nb.get("sections", []):
                sec_item = QTreeWidgetItem([sec.get("name", "分区")])
                sec_item.setData(0, Qt.UserRole, ("section", sec["id"], nb["id"]))
                nb_item.addChild(sec_item)
                for pg in sec.get("pages", []):
                    pg_item = QTreeWidgetItem([pg.get("title", "页面")])
                    pg_item.setData(0, Qt.UserRole, ("page", pg["id"], sec["id"], nb["id"]))
                    sec_item.addChild(pg_item)
                    if select_page and pg["id"] == select_page:
                        select_item = pg_item
        self.tree.expandAll()
        if select_item:
            self.tree.setCurrentItem(select_item)
            self._open_page(select_item.data(0, Qt.UserRole)[1])

    def _on_tree_click(self, item: QTreeWidgetItem, _col: int) -> None:
        data = item.data(0, Qt.UserRole)
        if not data:
            return
        if data[0] == "page":
            self._autosave()
            self._open_page(data[1])

    def _open_page(self, page_id: str) -> None:
        self._current_page = page_id
        html = js.read_page(page_id)
        self.editor.blockSignals(True)
        self.editor.setHtml(html)
        self.editor.blockSignals(False)
        for i in range(self.tree.topLevelItemCount()):
            nb = self.tree.topLevelItem(i)
            for j in range(nb.childCount()):
                sec = nb.child(j)
                for k in range(sec.childCount()):
                    pg = sec.child(k)
                    d = pg.data(0, Qt.UserRole)
                    if d and d[0] == "page" and d[1] == page_id:
                        self.page_title.setText(pg.text(0))
        self._dirty = False
        self.status.setText("已打开")

    def _mark_dirty(self) -> None:
        self._dirty = True
        self.status.setText("未保存…")

    def _autosave(self) -> None:
        if not self._dirty or not self._current_page:
            return
        js.write_page(self._current_page, self.editor.toHtml())
        js.touch_page(self._current_page)
        self._dirty = False
        self.status.setText("已自动保存")

    def _selected(self):
        item = self.tree.currentItem()
        if not item:
            return None
        return item, item.data(0, Qt.UserRole)

    def _add_notebook(self) -> None:
        name, ok = QInputDialog.getText(self, "新建笔记本", "名称：")
        if ok and name.strip():
            js.add_notebook(name.strip())
            self.reload_tree()

    def _add_section(self) -> None:
        sel = self._selected()
        if not sel:
            QMessageBox.information(self, "笔记", "请先选中一个笔记本")
            return
        _item, data = sel
        if data[0] == "notebook":
            nid = data[1]
        elif data[0] in ("section", "page"):
            nid = data[-1]
        else:
            return
        name, ok = QInputDialog.getText(self, "新建分区", "名称：")
        if ok and name.strip():
            js.add_section(nid, name.strip())
            self.reload_tree()

    def _add_page(self) -> None:
        sel = self._selected()
        if not sel:
            QMessageBox.information(self, "笔记", "请先选中一个分区")
            return
        _item, data = sel
        if data[0] == "section":
            sid = data[1]
        elif data[0] == "page":
            sid = data[2]
        else:
            QMessageBox.information(self, "笔记", "请先选中分区")
            return
        name, ok = QInputDialog.getText(self, "新建页面", "标题：", text="新页面")
        if ok and name.strip():
            pid = js.add_page(sid, name.strip())
            self.reload_tree(select_page=pid)

    def _delete_selected(self) -> None:
        sel = self._selected()
        if not sel:
            return
        item, data = sel
        kind = data[0]
        if QMessageBox.question(self, "删除", f"确认删除「{item.text(0)}」？") != QMessageBox.Yes:
            return
        if kind == "notebook":
            js.delete_notebook(data[1])
        elif kind == "section":
            js.delete_section(data[1])
        elif kind == "page":
            if self._current_page == data[1]:
                self._current_page = None
                self.editor.clear()
            js.delete_page(data[1])
        self.reload_tree()

    def _rename_selected(self, item: QTreeWidgetItem, _col: int) -> None:
        data = item.data(0, Qt.UserRole)
        if not data:
            return
        name, ok = QInputDialog.getText(self, "重命名", "新名称：", text=item.text(0))
        if not ok or not name.strip():
            return
        if data[0] == "notebook":
            js.rename_notebook(data[1], name.strip())
        elif data[0] == "section":
            js.rename_section(data[1], name.strip())
        elif data[0] == "page":
            js.rename_page(data[1], name.strip())
            if self._current_page == data[1]:
                self.page_title.setText(name.strip())
        self.reload_tree(select_page=self._current_page)

    def _rename_page_title(self) -> None:
        if not self._current_page:
            return
        title = self.page_title.text().strip()
        if title:
            js.rename_page(self._current_page, title)
            self.reload_tree(select_page=self._current_page)

    def _heading(self) -> None:
        cursor = self.editor.textCursor()
        fmt = QTextCharFormat()
        fmt.setFontPointSize(16)
        fmt.setFontWeight(QFont.Bold)
        cursor.mergeCharFormat(fmt)

    def _bullet(self) -> None:
        cursor = self.editor.textCursor()
        cursor.createList(QTextListFormat.ListDisc)

    def _toggle_red_bg(self) -> None:
        """选中文字切换红色底；未选中则作用于当前输入位置。"""
        red = QColor("#e53935")
        cursor = self.editor.textCursor()
        brush = cursor.charFormat().background()
        on = (
            brush.style() != Qt.NoBrush
            and brush.color().isValid()
            and brush.color().name().lower() == red.name().lower()
        )

        fmt = QTextCharFormat()
        if on:
            fmt.setBackground(QBrush(Qt.NoBrush))
        else:
            fmt.setBackground(QBrush(red))
            fmt.setForeground(QColor("#ffffff"))
        cursor.mergeCharFormat(fmt)
        self.editor.mergeCurrentCharFormat(fmt)
        self._mark_dirty()

    def _copy_body(self) -> None:
        QApplication.clipboard().setText(self.editor.toPlainText())
        self.status.setText("正文已复制")

    def _export_md(self) -> None:
        if not self._current_page:
            return
        self._autosave()
        default = DATA_DIR / "exports" / f"note_{self._current_page[:8]}.md"
        path, _ = QFileDialog.getSaveFileName(
            self, "导出 Markdown", str(default), "Markdown (*.md);;Text (*.txt)"
        )
        if not path:
            return
        js.export_page_markdown(self._current_page, Path(path))
        self.status.setText(f"已导出：{path}")

    def _export_notebook(self) -> None:
        sel = self._selected()
        if not sel:
            return
        _item, data = sel
        if data[0] == "notebook":
            nid = data[1]
        elif data[0] in ("section", "page"):
            nid = data[-1]
        else:
            return
        dest = QFileDialog.getExistingDirectory(self, "选择导出目录", str(DATA_DIR / "exports"))
        if not dest:
            return
        out = js.export_notebook(nid, Path(dest) / "journal_export")
        QMessageBox.information(self, "笔记", f"笔记本已导出到：\n{out}")

    def _do_search(self) -> None:
        hits = js.search(self.search.text())
        if not hits:
            QMessageBox.information(self, "搜索", "无结果")
            return
        lines = [f"{h['notebook']} / {h['section']} / {h['title']}" for h in hits[:30]]
        QMessageBox.information(self, "搜索结果", "\n".join(lines) + "\n\n点击树节点打开对应页。")
        if hits:
            self.reload_tree(select_page=hits[0]["page_id"])
