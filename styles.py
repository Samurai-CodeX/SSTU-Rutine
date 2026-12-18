"""SSTU Prohor's shared, flat Expandable List design system (logical pixels)."""
import re

BG_BASE = '#0D172A'
BG_SIDEBAR = '#080F1E'
BG_CARD = '#1B293E'
BG_INSET = '#111D30'
BORDER = '#34445C'
ACCENT = '#6860F5'
ACCENT_HOVER = '#5951DC'
ACCENT_DIM = '#252746'
TEXT = '#F1F5F9'
SECONDARY = '#A7B4C8'
MUTED = '#7F8DA3'
DANGER = '#F87171'
SUCCESS = '#10B981'
SUCCESS_DIM = '#064E3B'
SUCCESS_TEXT = '#6EE7B7'
DANGER_DIM = '#3B1820'
PAGE_MARGIN = 24
SECTION_GAP = 20
CARD_PADDING = 20
CONTROL_GAP = 10

APP_STYLE = f'''
QWidget {{ background: {BG_BASE}; color: {TEXT}; font-size: 13px; }}
QLabel {{ background: transparent; border: none; }}
QDialog, QMessageBox {{ background: {BG_CARD}; }}
QLineEdit, QComboBox, QAbstractSpinBox {{
    background: {BG_INSET}; color: {TEXT}; border: 1px solid {BORDER};
    border-radius: 8px; padding: 9px 12px; min-height: 20px;
    selection-background-color: {ACCENT_DIM};
}}
QLineEdit:focus, QComboBox:focus, QAbstractSpinBox:focus {{ border-color: {ACCENT}; }}
QLineEdit QToolButton {{ padding: 0; min-height: 0; min-width: 0; border: none; background: transparent; }}
QComboBox::drop-down {{ border: none; width: 24px; }}
QComboBox QAbstractItemView {{ background: {BG_CARD}; color: {TEXT}; selection-background-color: {ACCENT_DIM}; padding: 6px; }}
QPushButton, QToolButton {{
    background: {BG_INSET}; color: {SECONDARY}; border: 1px solid {BORDER};
    border-radius: 8px; padding: 9px 14px; min-height: 20px;
}}
QPushButton:hover, QToolButton:hover {{ background: {BG_CARD}; color: {TEXT}; border-color: {MUTED}; }}
QPushButton:focus, QToolButton:focus {{ border: 1px solid {ACCENT}; }}
QPushButton:disabled, QToolButton:disabled {{ color: {MUTED}; background: {BG_INSET}; border-color: {BORDER}; }}
QCheckBox {{ background: transparent; spacing: 8px; }}
QCheckBox:focus {{ color: {ACCENT}; }}
QScrollArea {{ background: transparent; border: none; }}
QScrollBar:vertical {{ background: transparent; width: 10px; border: none; }}
QScrollBar::handle:vertical {{ background: {BORDER}; border-radius: 5px; min-height: 36px; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; border: none; }}
QScrollBar::handle:horizontal {{ background: {BORDER}; border-radius: 5px; min-width: 36px; }}
QScrollBar::handle:hover {{ background: {MUTED}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QToolTip, QMenu {{ background: {BG_CARD}; color: {TEXT}; border: 1px solid {BORDER}; padding: 6px; }}
QMenu::item {{ padding: 8px 20px; border-radius: 4px; }}
QMenu::item:selected {{ background: {ACCENT_DIM}; }}
QSlider::groove:horizontal {{ height: 4px; background: {BORDER}; border-radius: 2px; }}
QSlider::handle:horizontal {{ width: 16px; margin: -6px 0; background: {ACCENT}; border-radius: 8px; }}
QSlider:focus::handle:horizontal {{ border: 1px solid {TEXT}; }}
'''

SIDEBAR_STYLE = f'''
QWidget {{ background: {BG_SIDEBAR}; border: none; }}
QLabel {{ background: transparent; color: {MUTED}; }}
QPushButton {{ background: transparent; color: {SECONDARY}; border: 1px solid transparent;
    border-radius: 8px; padding: 12px 14px; text-align: left; font-size: 13px; }}
QPushButton:hover {{ background: {BG_INSET}; color: {TEXT}; }}
QPushButton:checked {{ background: {ACCENT_DIM}; color: {TEXT}; border-left: 2px solid {ACCENT}; font-weight: 600; }}
QPushButton:focus {{ border: 1px solid {ACCENT}; }}
'''
TITLE_STYLE = f'font-size: 28px; font-weight: 600; color: {TEXT}; background: transparent;'
SECTION_TITLE_STYLE = f'font-size: 20px; font-weight: 600; color: {TEXT}; background: transparent;'
DESCRIPTION_STYLE = f'font-size: 13px; color: {MUTED}; background: transparent;'
CARD_STYLE = f'''
QGroupBox {{ background: {BG_CARD}; border: 1px solid {BORDER}; border-radius: 12px;
    margin-top: 18px; padding: 20px 18px 18px; color: {SECONDARY}; font-size: 14px; font-weight: 600; }}
QGroupBox::title {{ subcontrol-origin: margin; subcontrol-position: top left; left: 16px; padding: 0 6px; }}
QGroupBox QLabel {{ background: transparent; color: {SECONDARY}; font-size: 13px; font-weight: 400; }}
'''
SURFACE_STYLE = f'QFrame#surface {{ background: {BG_CARD}; border: 1px solid {BORDER}; border-radius: 12px; }}'
BADGE_STYLE = f'background: {BG_INSET}; color: {SECONDARY}; border: 1px solid {BORDER}; border-radius: 6px; padding: 3px 8px; font-size: 12px;'


def _button(background, color, border, hover):
    return f'''QPushButton {{ background: {background}; color: {color}; border: 1px solid {border};
        border-radius: 8px; padding: 9px 16px; min-height: 20px; font-size: 13px; font-weight: 600; }}
        QPushButton:hover {{ background: {hover}; }}
        QPushButton:focus {{ border: 1px solid {TEXT}; }}
        QPushButton:disabled {{ background: {BG_INSET}; color: {MUTED}; border-color: {BORDER}; }}'''


PRIMARY_BUTTON_STYLE = _button(ACCENT, TEXT, ACCENT, ACCENT_HOVER)
SECONDARY_BUTTON_STYLE = _button(BG_INSET, SECONDARY, BORDER, BG_CARD)
CANCEL_BUTTON_STYLE = SECONDARY_BUTTON_STYLE
DAY_BUTTON_STYLE = f'''
QPushButton {{ background: {DANGER_DIM}; color: {DANGER}; border: 1px solid {DANGER};
    border-radius: 8px; padding: 9px 12px; min-height: 20px; font-size: 13px; }}
QPushButton:hover {{ background: #4A222B; border-color: {DANGER}; }}
QPushButton:checked {{ background: {SUCCESS_DIM}; color: {SUCCESS_TEXT}; border-color: {SUCCESS}; }}
QPushButton:checked:hover {{ background: #0B4837; border-color: {SUCCESS}; }}
QPushButton:focus {{ border: 2px solid {DANGER}; }}
QPushButton:checked:focus {{ border: 2px solid {SUCCESS}; }}
QPushButton:disabled {{ background: {DANGER_DIM}; color: {DANGER}; border-color: #794953; }}
QPushButton:checked:disabled {{ background: {SUCCESS_DIM}; color: {SUCCESS_TEXT}; border-color: #2D715A; }}
'''
DANGER_BUTTON_STYLE = _button('transparent', DANGER, BORDER, '#392B3D')
SUCCESS_BUTTON_STYLE = PRIMARY_BUTTON_STYLE
START_BUTTON_STYLE = PRIMARY_BUTTON_STYLE
CLOSE_BUTTON_STYLE = CANCEL_BUTTON_STYLE
ICON_BUTTON_STYLE = f'''QToolButton, QPushButton {{ background: transparent; border: 1px solid transparent;
    border-radius: 8px; padding: 0; min-height: 0; }}
    QToolButton:hover, QPushButton:hover {{ background: {BG_INSET}; border-color: {BORDER}; }}
    QToolButton:focus, QPushButton:focus {{ border-color: {ACCENT}; }}'''
TABLE_STYLE = f'''
QTableWidget {{ background: {BG_CARD}; alternate-background-color: {BG_CARD}; color: {TEXT};
    gridline-color: {BORDER}; border: 1px solid {BORDER}; border-radius: 12px; font-size: 13px; outline: none; }}
QTableWidget::item {{ padding: 10px 12px; border: none; border-bottom: 1px solid {BORDER}; }}
QTableWidget::item:selected {{ background: {ACCENT_DIM}; color: {TEXT}; }}
QTableWidget::item:hover:!selected {{ background: {BG_INSET}; }}
QHeaderView {{ background: {BG_CARD}; border: none; }}
QHeaderView::section {{ background: {BG_INSET}; color: {MUTED}; border: none;
    border-bottom: 1px solid {BORDER}; padding: 12px; font-size: 12px; font-weight: 600; }}
'''
TAB_STYLE = f'''
QTabWidget::pane {{ border: none; background: transparent; }}
QTabBar {{ background: transparent; }}
QTabBar::tab {{ background: transparent; color: {MUTED}; border: none; border-bottom: 2px solid transparent;
    padding: 12px 16px; margin-right: 4px; font-size: 13px; }}
QTabBar::tab:selected {{ background: {ACCENT_DIM}; color: {TEXT}; border-bottom-color: {ACCENT}; font-weight: 600; }}
QTabBar::tab:hover:!selected {{ background: {BG_INSET}; color: {SECONDARY}; }}
QTabBar::tab:focus {{ border-bottom-color: {ACCENT}; }}
QTabBar QToolButton {{ background: {BG_BASE}; border: 1px solid {BORDER}; padding: 0; min-height: 0; min-width: 0; }}
'''

_LEGACY_COLORS = {
    '#0f172a': BG_BASE, '#090e1d': BG_SIDEBAR, '#1e293b': BG_CARD,
    '#172033': BG_INSET, '#131c2e': BG_INSET, '#111c2e': BG_INSET,
    '#0c1829': BG_INSET, '#334155': BORDER, '#273549': BORDER,
    '#263449': BORDER, '#1a2540': BG_CARD, '#1e1b4b': ACCENT_DIM,
    '#312e81': ACCENT_DIM, '#6366f1': ACCENT, '#4f46e5': ACCENT_HOVER,
    '#94a3b8': SECONDARY, '#64748b': MUTED, '#475569': MUTED,
}


def theme_stylesheet(style, *, max_font_size=28, max_radius=12):
    """Resolve retained component styles through the same palette and type scale."""
    style = re.sub(r'qlineargradient\([^)]*\)', BG_CARD, style, flags=re.S)
    style = re.sub(r'#[0-9a-fA-F]{6}', lambda m: _LEGACY_COLORS.get(m[0].lower(), m[0]), style)
    style = re.sub(r'font-size:\s*(\d+(?:\.\d+)?)px',
                   lambda m: f'font-size: {max(12, min(max_font_size, float(m[1]))):g}px', style)
    style = style.replace('font-weight: bold', 'font-weight: 600')
    style = re.sub(r'letter-spacing:[^;]+;', '', style)
    style = re.sub(r'border-radius:\s*(\d+)px',lambda m:f'border-radius: {min(max_radius,int(m[1]))}px',style)
    if 'QPushButton' in style and 'QPushButton:focus' not in style:
        style += f'\nQPushButton:focus {{ border: 1px solid {ACCENT}; }}'
    return style
