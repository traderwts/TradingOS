"""Trading OS visual language — pure black terminal, mockup-aligned."""

BG = "#000000"
BG_PANEL = "#000000"
BG_ELEVATED = "#0c0c0c"
BG_INPUT = "#111111"
BORDER = "#2a2a2a"
TEXT = "#f5f5f5"
TEXT_DIM = "#8a8a8a"
ACCENT = "#ffffff"
DANGER = "#ff5c5c"
OK = "#3dd68c"
NAV_ACTIVE = "#111111"

QSS = f"""
QMainWindow, QWidget {{
    background-color: {BG};
    color: {TEXT};
    font-family: "Segoe UI", "Microsoft YaHei UI", sans-serif;
    font-size: 13px;
}}
QFrame#TopBar, QFrame#NavBar, QFrame#StatusStrip, QWidget#TitleBar {{
    background-color: {BG_PANEL};
    border: none;
}}
QFrame#TopBar {{
    border-bottom: 1px solid {BORDER};
}}
QFrame#NavBar {{
    border-right: 1px solid {BORDER};
}}
QFrame#StatusStrip {{
    border-bottom: 1px solid {BORDER};
}}
QWidget#WorkArea {{
    background-color: {BG};
}}
QLabel#Brand {{
    color: {TEXT};
    font-size: 18px;
    font-weight: 800;
    letter-spacing: 2px;
}}
QLabel#OnlineBadge {{
    color: {OK};
    background: rgba(61,214,140,0.12);
    border: 1px solid rgba(61,214,140,0.35);
    padding: 4px 10px;
    font-size: 10px;
    font-weight: 700;
    letter-spacing: 1px;
}}
QLabel#DateLabel {{
    color: {TEXT_DIM};
    font-size: 11px;
    letter-spacing: 2px;
    font-weight: 600;
}}
QLabel#Clock {{
    color: {TEXT};
    font-size: 42px;
    font-weight: 700;
    letter-spacing: 1px;
}}
QLabel#QuoteEn {{
    color: {TEXT};
    font-size: 17px;
    font-style: italic;
    font-weight: 500;
    letter-spacing: 0.2px;
}}
QLabel#QuoteZh {{
    color: {TEXT_DIM};
    font-size: 14px;
    line-height: 1.45;
}}
QLabel#StatusKey {{
    color: {TEXT_DIM};
    font-size: 10px;
    letter-spacing: 2px;
    font-weight: 600;
}}
QLabel#StatusVal {{
    color: {TEXT};
    font-size: 22px;
    font-weight: 700;
}}
QLabel#StatusSub {{
    color: {TEXT_DIM};
    font-size: 11px;
}}
QLabel#ModuleTitle {{
    color: {TEXT};
    font-size: 14px;
    font-weight: 800;
    letter-spacing: 1px;
}}
QLabel#ModuleHint {{
    color: {TEXT_DIM};
    font-size: 12px;
}}
QLineEdit#ModuleSearch {{
    background: #0a0a0a;
    color: {TEXT};
    border: 1px solid {BORDER};
    padding: 6px 10px;
}}
QFrame.StatusCard {{
    background: {BG};
    border: 1px solid {BORDER};
}}
QPushButton[class="NavBtn"] {{
    background: transparent;
    color: {TEXT_DIM};
    border: 1px solid transparent;
    text-align: left;
    padding: 14px 16px;
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 1.5px;
}}
QPushButton[class="NavBtn"]:hover {{
    color: {TEXT};
    background: {BG_ELEVATED};
    border: 1px solid {TEXT};
}}
QPushButton[class="NavBtn"][active="true"] {{
    color: {TEXT};
    background: {NAV_ACTIVE};
    border: 1px solid transparent;
    border-left: 2px solid {TEXT};
}}
QPushButton[class="NavBtn"][active="true"]:hover {{
    border: 1px solid {TEXT};
    border-left: 2px solid {TEXT};
}}
QPushButton[class="Flat"] {{
    background: transparent;
    color: {TEXT};
    border: 1px solid {BORDER};
    padding: 6px 12px;
    font-weight: 600;
}}
QPushButton[class="Flat"]:hover {{
    border-color: {TEXT};
    background: rgba(255,255,255,0.04);
}}
QComboBox, QLineEdit, QPlainTextEdit, QTextEdit {{
    background: {BG_INPUT};
    color: {TEXT};
    border: 1px solid {BORDER};
    padding: 4px 8px;
    selection-background-color: #333;
}}
QTabWidget::pane {{
    border: none;
    border-top: 1px solid {BORDER};
    background: {BG};
}}
QTabBar::tab {{
    background: transparent;
    color: {TEXT_DIM};
    padding: 10px 16px;
    border: none;
    border-bottom: 2px solid transparent;
    margin-right: 2px;
    font-weight: 600;
}}
QTabBar::tab:selected {{
    color: {TEXT};
    border-bottom: 2px solid {TEXT};
}}
QTabBar::tab:hover {{
    color: {TEXT};
}}
QStatusBar {{
    background: {BG};
    color: {TEXT_DIM};
    border-top: 1px solid {BORDER};
}}
QToolTip {{
    background: {BG_ELEVATED};
    color: {TEXT};
    border: 1px solid {BORDER};
}}
QScrollArea {{
    border: none;
}}
QMessageBox {{
    background: {BG};
}}
QDialog {{
    background: {BG};
}}
"""
