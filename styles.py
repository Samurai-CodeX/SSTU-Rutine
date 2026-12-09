# ──────────────────────────────────────────────────────────────────────────────
# SSTU Prohor — Design System
# Dark Slate + Indigo accent  (Tailwind-inspired)
#
# Palette:
#   BG_BASE    #0f172a   Slate-900 — app / page background
#   BG_SIDEBAR #090e1d   Darker    — navigation rail
#   BG_CARD    #1e293b   Slate-800 — cards, form panels
#   BG_ROW_ALT #172033   Darker    — table alternate rows
#   ACCENT     #6366f1   Indigo-500 — primary CTA, active nav
#   ACCENT_HV  #4f46e5   Indigo-600 — hover
#   ACCENT_DIM #1e1b4b   Indigo-950 — active nav background
#   DANGER     #ef4444   Red-500
#   TEXT       #f1f5f9   Slate-100 — primary text
#   MUTED      #94a3b8   Slate-400 — secondary text
#   BORDER     #334155   Slate-700 — borders / dividers
# ──────────────────────────────────────────────────────────────────────────────

APP_STYLE = """
    QWidget {
        background-color: #0f172a;
        color: #f1f5f9;
        font-size: 13px;
    }
    QDialog {
        background-color: #1e293b;
    }
    QMessageBox {
        background-color: #1e293b;
    }
    QMessageBox QLabel {
        color: #f1f5f9;
        font-size: 13px;
        min-width: 300px;
        padding: 4px;
        background-color: transparent;
    }
    QMessageBox QPushButton {
        background-color: #6366f1;
        color: white;
        border: none;
        border-radius: 6px;
        padding: 8px 20px;
        min-width: 80px;
        font-size: 13px;
        font-weight: bold;
    }
    QMessageBox QPushButton:hover {
        background-color: #4f46e5;
    }
    QScrollBar:vertical {
        background: #0f172a;
        width: 10px;
        border: none;
        margin: 0;
    }
    QScrollBar::handle:vertical {
        background: #475569;
        border-radius: 5px;
        min-height: 35px;
    }
    QScrollBar::handle:vertical:hover {
        background: #6366f1;
    }
    QScrollBar::add-line:vertical,
    QScrollBar::sub-line:vertical {
        height: 0px;
        background: none;
    }
    QScrollBar:horizontal {
        background: #0f172a;
        height: 10px;
        border: none;
    }
    QScrollBar::handle:horizontal {
        background: #475569;
        border-radius: 5px;
    }
    QScrollBar::handle:horizontal:hover {
        background: #6366f1;
    }
    QScrollBar::add-line:horizontal,
    QScrollBar::sub-line:horizontal {
        width: 0px;
    }
    QLineEdit {
        background-color: #0f172a;
        color: #f1f5f9;
        border: 1px solid #334155;
        border-radius: 8px;
        padding: 9px 13px;
        font-size: 13px;
        min-height: 18px;
        selection-background-color: #4f46e5;
        selection-color: #ffffff;
    }
    QLineEdit:focus {
        border: 1px solid #6366f1;
        background-color: #0a0f1e;
    }
    QLineEdit:hover {
        border: 1px solid #475569;
    }
    QLineEdit:focus:hover {
        border: 1px solid #6366f1;
    }
    QSpinBox {
        background-color: #0f172a;
        color: #f1f5f9;
        border: 1px solid #334155;
        border-radius: 8px;
        padding: 9px 13px;
        font-size: 13px;
        min-height: 18px;
        selection-background-color: #4f46e5;
    }
    QSpinBox:focus {
        border: 1px solid #6366f1;
        background-color: #0a0f1e;
    }
    QSpinBox:hover {
        border: 1px solid #475569;
    }
    QSpinBox:focus:hover {
        border: 1px solid #6366f1;
    }
    QSpinBox::up-button,
    QSpinBox::down-button {
        background-color: #1e293b;
        border: none;
        width: 22px;
    }
    QSpinBox::up-button:hover,
    QSpinBox::down-button:hover {
        background-color: #334155;
    }
    QDoubleSpinBox {
        background-color: #0f172a;
        color: #f1f5f9;
        border: 1px solid #334155;
        border-radius: 8px;
        padding: 9px 13px;
        font-size: 13px;
        min-height: 18px;
        selection-background-color: #4f46e5;
    }
    QDoubleSpinBox:focus {
        border: 1px solid #6366f1;
        background-color: #0a0f1e;
    }
    QDoubleSpinBox:hover {
        border: 1px solid #475569;
    }
    QDoubleSpinBox:focus:hover {
        border: 1px solid #6366f1;
    }
    QDoubleSpinBox::up-button,
    QDoubleSpinBox::down-button {
        background-color: #1e293b;
        border: none;
        width: 22px;
    }
    QDoubleSpinBox::up-button:hover,
    QDoubleSpinBox::down-button:hover {
        background-color: #334155;
    }
    QComboBox {
        background-color: #0f172a;
        color: #f1f5f9;
        border: 1px solid #334155;
        border-radius: 8px;
        padding: 9px 13px;
        font-size: 13px;
        min-height: 18px;
    }
    QComboBox:focus {
        border: 1px solid #6366f1;
        background-color: #0a0f1e;
    }
    QComboBox:hover {
        border: 1px solid #475569;
    }
    QComboBox:focus:hover {
        border: 1px solid #6366f1;
    }
    QComboBox::drop-down {
        border: none;
        width: 26px;
    }
    QComboBox QAbstractItemView {
        background-color: #1e293b;
        color: #f1f5f9;
        border: 1px solid #334155;
        outline: none;
        selection-background-color: #312e81;
        selection-color: #e0e7ff;
        padding: 4px;
    }
    QToolTip {
        background-color: #1e293b;
        color: #f1f5f9;
        border: 1px solid #334155;
        border-radius: 6px;
        padding: 6px 10px;
        font-size: 12px;
    }
"""

SIDEBAR_STYLE = """
    QWidget {
        background-color: #090e1d;
        border: none;
    }
    QLabel {
        background-color: transparent;
        color: #475569;
        font-size: 11px;
    }
    QPushButton {
        background-color: transparent;
        color: #94a3b8;
        border: none;
        border-radius: 8px;
        padding: 11px 14px;
        text-align: left;
        font-size: 13px;
    }
    QPushButton:hover {
        background-color: #131c2e;
        color: #e2e8f0;
    }
    QPushButton:checked {
        background-color: #1e1b4b;
        color: #c7d2fe;
        font-weight: bold;
        border-left: 3px solid #6366f1;
        padding-left: 11px;
    }
"""

TITLE_STYLE = """
    font-size: 24px;
    font-weight: bold;
    color: #f1f5f9;
    padding-bottom: 4px;
    background-color: transparent;
"""

CARD_STYLE = """
    QGroupBox {
        background-color: #1e293b;
        border: 1px solid #334155;
        border-radius: 12px;
        margin-top: 22px;
        padding: 20px 16px 16px 16px;
        color: #94a3b8;
        font-size: 11px;
        font-weight: bold;
    }
    QGroupBox::title {
        subcontrol-origin: margin;
        subcontrol-position: top left;
        left: 16px;
        padding: 0 8px;
        color: #94a3b8;
    }
    QGroupBox QLabel {
        color: #94a3b8;
        font-size: 12px;
        background-color: transparent;
    }
"""

PRIMARY_BUTTON_STYLE = """
    QPushButton {
        background-color: #6366f1;
        color: white;
        border: none;
        border-radius: 8px;
        padding: 10px 20px;
        font-size: 13px;
        font-weight: bold;
        min-height: 18px;
    }
    QPushButton:hover {
        background-color: #4f46e5;
    }
    QPushButton:pressed {
        background-color: #4338ca;
    }
    QPushButton:disabled {
        background-color: #1e293b;
        color: #475569;
    }
"""

DANGER_BUTTON_STYLE = """
    QPushButton {
        background-color: transparent;
        color: #f87171;
        border: 1px solid #450a0a;
        border-radius: 8px;
        padding: 10px 20px;
        font-size: 13px;
        font-weight: bold;
        min-height: 18px;
    }
    QPushButton:hover {
        background-color: #450a0a;
        color: #fca5a5;
        border-color: #ef4444;
    }
    QPushButton:pressed {
        background-color: #7f1d1d;
    }
"""

CANCEL_BUTTON_STYLE = """
    QPushButton {
        background-color: transparent;
        color: #94a3b8;
        border: 1px solid #334155;
        border-radius: 8px;
        padding: 10px 20px;
        font-size: 13px;
        min-height: 18px;
    }
    QPushButton:hover {
        background-color: #1e293b;
        color: #e2e8f0;
        border-color: #475569;
    }
    QPushButton:pressed {
        background-color: #334155;
    }
"""

SECONDARY_BUTTON_STYLE = """
    QPushButton {
        background-color: #1e293b;
        color: #e2e8f0;
        border: 1px solid #334155;
        border-radius: 8px;
        padding: 10px 20px;
        font-size: 13px;
        min-height: 18px;
    }
    QPushButton:hover {
        background-color: #273549;
        color: #f1f5f9;
        border-color: #475569;
    }
    QPushButton:pressed {
        background-color: #334155;
    }
    QPushButton:disabled {
        background-color: #131c2e;
        color: #475569;
        border-color: #1e293b;
    }
"""

SUCCESS_BUTTON_STYLE = """
    QPushButton {
        background-color: #059669;
        color: #ffffff;
        font-weight: bold;
        border: none;
        border-radius: 8px;
        padding: 10px 20px;
        font-size: 13px;
        min-height: 18px;
    }
    QPushButton:hover {
        background-color: #047857;
    }
    QPushButton:pressed {
        background-color: #065f46;
    }
    QPushButton:disabled {
        background-color: #1e293b;
        color: #475569;
    }
"""

TABLE_STYLE = """
    QTableWidget {
        background-color: #1e293b;
        alternate-background-color: #172033;
        color: #f1f5f9;
        gridline-color: #273549;
        border: 1px solid #334155;
        border-radius: 10px;
        outline: none;
        font-size: 13px;
    }
    QTableWidget::item {
        padding: 10px 12px;
        border: none;
    }
    QTableWidget::item:selected {
        background-color: #312e81;
        color: #e0e7ff;
    }
    QTableWidget::item:hover:!selected {
        background-color: #1e3a5f;
    }
    QHeaderView {
        background-color: #0f172a;
        border: none;
    }
    QHeaderView::section {
        background-color: #0c1829;
        color: #64748b;
        border: none;
        border-bottom: 2px solid #334155;
        border-right: 1px solid #1e293b;
        padding: 10px 12px;
        font-weight: bold;
        font-size: 11px;
        text-transform: uppercase;
        letter-spacing: 0.5px;
    }
    QHeaderView::section:first {
        border-top-left-radius: 10px;
    }
    QHeaderView::section:last {
        border-top-right-radius: 10px;
        border-right: none;
    }
"""

TAB_STYLE = """
    QTabWidget::pane {
        border: 1px solid #334155;
        border-top: none;
        background-color: #0f172a;
    }
    QTabBar {
        background-color: transparent;
    }
    QTabBar::tab {
        background-color: #0f172a;
        color: #64748b;
        padding: 10px 24px;
        border: 1px solid #334155;
        border-bottom: none;
        border-radius: 8px 8px 0 0;
        margin-right: 3px;
        font-size: 13px;
    }
    QTabBar::tab:selected {
        background-color: #1e293b;
        color: #a5b4fc;
        border-color: #4f46e5;
        border-bottom-color: #1e293b;
        font-weight: bold;
    }
    QTabBar::tab:hover:!selected {
        background-color: #1a2540;
        color: #c7d2fe;
        border-color: #475569;
    }
"""

# Backward-compatible aliases
START_BUTTON_STYLE = PRIMARY_BUTTON_STYLE
CLOSE_BUTTON_STYLE = CANCEL_BUTTON_STYLE
