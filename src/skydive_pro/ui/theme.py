"""Modern obsidian dark design system for Skydive Pro."""

DARK_STYLESHEET = """
QWidget {
    background-color: #0F1117;
    color: #E8ECF4;
    font-family: 'Segoe UI', 'Inter', -apple-system, sans-serif;
    font-size: 13px;
}

QMainWindow, QDialog {
    background-color: #0F1117;
}

QTabWidget::pane {
    border: 1px solid #222736;
    border-radius: 10px;
    background-color: #131620;
    top: -1px;
}

QTabBar::tab {
    background-color: transparent;
    color: #93A0B8;
    padding: 9px 18px;
    margin-right: 4px;
    border-top-left-radius: 8px;
    border-top-right-radius: 8px;
    font-weight: 600;
}

QTabBar::tab:selected {
    background-color: #1A1F2E;
    color: #FFFFFF;
    border-bottom: 2px solid #F95B34;
}

QTabBar::tab:hover:!selected {
    color: #DCE3F0;
    background-color: #171B26;
}

QFrame[card="true"] {
    background-color: #161A25;
    border: 1px solid #23293A;
    border-radius: 10px;
}

QFrame[card="true"] > QLabel,
QFrame[alert="approval"] > QLabel,
QFrame[alert="consent"] > QLabel {
    border: none;
    background: transparent;
}

QFrame[alert="approval"] {
    background-color: #1F1B18;
    border: 1.5px solid #F59E0B;
    border-radius: 10px;
}

QFrame[alert="consent"] {
    background-color: #171B2B;
    border: 1.5px solid #6366F1;
    border-radius: 10px;
}

QLineEdit, QTextEdit, QPlainTextEdit, QComboBox, QSpinBox, QDoubleSpinBox {
    background-color: #0B0D12;
    border: 1px solid #2A3144;
    border-radius: 8px;
    padding: 7px 10px;
    color: #F2F5FA;
    selection-background-color: #F95B34;
}

QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus, QComboBox:focus {
    border: 1.5px solid #F95B34;
}

QComboBox::drop-down {
    border: none;
    width: 24px;
}

QComboBox QAbstractItemView {
    background-color: #151924;
    border: 1px solid #2A3144;
    selection-background-color: #2A3148;
    color: #F2F5FA;
}

QPushButton {
    background-color: #1E2434;
    border: 1px solid #2F374E;
    border-radius: 8px;
    padding: 7px 14px;
    font-weight: 600;
    color: #E8ECF4;
}

QPushButton:hover {
    background-color: #272F44;
    border-color: #424D6B;
}

QPushButton:disabled {
    background-color: #141720;
    color: #5C667D;
    border-color: #1F2433;
}

QPushButton[role="primary"] {
    background-color: #F95B34;
    border: none;
    color: #FFFFFF;
}

QPushButton[role="primary"]:hover {
    background-color: #FF6E4A;
}

QPushButton[role="approve"] {
    background-color: #16A34A;
    border: none;
    color: #FFFFFF;
}

QPushButton[role="approve"]:hover {
    background-color: #22C55E;
}

QPushButton[role="approve"]:disabled {
    background-color: #1D2922;
    color: #5E7366;
    border: 1px solid #2A3B31;
}

QPushButton[role="danger"] {
    background-color: #DC2626;
    border: none;
    color: #FFFFFF;
}

QPushButton[role="danger"]:hover {
    background-color: #EF4444;
}

QPushButton[role="mode"] {
    background-color: #131722;
    border: 1px solid #262C3D;
    border-radius: 7px;
    padding: 5px 12px;
    color: #9DA9C0;
}

QPushButton[role="mode"]:checked {
    background-color: #242A3E;
    border: 1.5px solid #F95B34;
    color: #FFFFFF;
}

QListWidget, QTableWidget {
    background-color: #0C0E14;
    border: 1px solid #222736;
    border-radius: 8px;
    gridline-color: #1F2433;
    alternate-background-color: #111520;
}

QListWidget::item {
    padding: 7px 10px;
    border-radius: 6px;
}

QListWidget::item:selected {
    background-color: #232B40;
    color: #FFFFFF;
}

QHeaderView::section {
    background-color: #171B26;
    color: #9AA7BF;
    border: none;
    border-bottom: 1px solid #242B3D;
    padding: 6px 8px;
    font-weight: 600;
}

QProgressBar {
    background-color: #141824;
    border: 1px solid #252C3E;
    border-radius: 5px;
    height: 10px;
    text-align: center;
}

QProgressBar::chunk {
    background-color: #22C55E;
    border-radius: 4px;
}

QLabel[role="title"] {
    font-size: 19px;
    font-weight: 700;
    color: #FFFFFF;
}

QLabel[role="section"] {
    font-size: 12px;
    font-weight: 700;
    color: #8D99B2;
    text-transform: uppercase;
    letter-spacing: 0.7px;
}

QLabel[role="muted"] {
    color: #8B97AF;
    font-size: 12px;
}

QLabel[badge="ready"] {
    background-color: #123322;
    color: #4ADE80;
    border: 1px solid #1E5A38;
    border-radius: 6px;
    padding: 2px 8px;
    font-weight: 600;
}

QLabel[badge="warn"] {
    background-color: #362811;
    color: #FBBF24;
    border: 1px solid #6B4D17;
    border-radius: 6px;
    padding: 2px 8px;
    font-weight: 600;
}

QLabel[badge="error"] {
    background-color: #3A1619;
    color: #F87171;
    border: 1px solid #75272C;
    border-radius: 6px;
    padding: 2px 8px;
    font-weight: 600;
}

QLabel[badge="info"] {
    background-color: #1B2040;
    color: #A5B4FC;
    border: 1px solid #353E78;
    border-radius: 6px;
    padding: 2px 8px;
    font-weight: 600;
}

QCheckBox {
    spacing: 8px;
    color: #D8E0EF;
}

QScrollBar:vertical {
    background: #0F1117;
    width: 9px;
    margin: 2px;
}

QScrollBar::handle:vertical {
    background: #2A3246;
    border-radius: 4px;
    min-height: 24px;
}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}
"""
