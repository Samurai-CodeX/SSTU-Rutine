"""SSTU Prohor's shared, flat Expandable List design system (logical pixels)."""
import re
from PySide6.QtGui import QColor, QFontDatabase


def installed_monospace_family():
    """Choose an installed font without triggering Qt's missing-family aliases."""
    families = QFontDatabase.families()
    available = {family.casefold(): family for family in families}
    for preferred in ('Menlo', 'Cascadia Mono', 'Consolas', 'DejaVu Sans Mono',
                      'Liberation Mono', 'Courier New'):
        if preferred.casefold() in available:
            return available[preferred.casefold()]
    return next((family for family in families if QFontDatabase.isFixedPitch(family)),None)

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
QAbstractSpinBox {{ padding-right: 38px; }}
QAbstractSpinBox::up-button, QAbstractSpinBox::down-button {{
    subcontrol-origin: border; width: 30px; background: {BG_INSET};
    border: none; border-left: 1px solid {BORDER}; margin-right: 1px;
}}
QAbstractSpinBox::up-button {{ subcontrol-position: top right;
    border-top-right-radius: 7px; border-bottom: 1px solid {BORDER}; margin-top: 1px; }}
QAbstractSpinBox::down-button {{ subcontrol-position: bottom right;
    border-bottom-right-radius: 7px; margin-bottom: 1px; }}
QAbstractSpinBox::up-button:hover:enabled, QAbstractSpinBox::down-button:hover:enabled {{ background: {BG_CARD}; }}
QAbstractSpinBox::up-button:pressed, QAbstractSpinBox::down-button:pressed {{ background: {ACCENT_DIM}; }}
QAbstractSpinBox::up-arrow, QAbstractSpinBox::down-arrow {{ width: 16px; height: 10px; }}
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

# The original navy/indigo palette remains the canonical source for existing
# components. Light colors are resolved at display time, without changing data.
LIGHT = {
    'base': '#F3F8F5', 'sidebar': '#E4EFE8', 'card': '#FFFFFF', 'inset': '#EDF4EF',
    'border': '#B8CDC0', 'accent': '#016837', 'accent_hover': '#00512A',
    'accent_dim': '#DDEFE3', 'text': '#172E23', 'secondary': '#486357',
    'muted': '#586F62', 'danger': '#B52D43', 'danger_dim': '#FCE9ED',
    'success': '#087B46', 'success_dim': '#E0F2E6', 'success_text': '#12643A',
}
DEFAULT_THEME = 'light'
_active_theme = DEFAULT_THEME


def theme_name():
    return _active_theme


def set_theme_name(name):
    global _active_theme
    if name not in ('dark','light'):
        raise ValueError('Choose dark or light mode.')
    _active_theme = name


def _canonical(value):
    value = value.lower()
    return _LEGACY_COLORS.get(value,value).lower()


def solid_accent(background):
    if not background or not QColor(background).isValid():
        return False
    value = _canonical(background)
    if value in (ACCENT.lower(),ACCENT_HOVER.lower()):
        return True
    color = QColor(value)
    return color.saturationF() > .35 and color.lightnessF() > .34 and color.lightnessF() < .7


def theme_color(value, role='text', *, on_accent=False):
    """Resolve a source color by its UI role; images and PDFs do not use this."""
    if _active_theme == 'dark':
        return value
    source = QColor(value)
    if not source.isValid():
        return value
    key = _canonical(source.name())
    semantic = {
        BG_BASE.lower():'base',BG_SIDEBAR.lower():'sidebar',BG_CARD.lower():'card',
        BG_INSET.lower():'inset',BORDER.lower():'border',ACCENT.lower():'accent',
        ACCENT_HOVER.lower():'accent_hover',ACCENT_DIM.lower():'accent_dim',
        TEXT.lower():'text',SECONDARY.lower():'secondary',MUTED.lower():'muted',
        DANGER.lower():'danger',DANGER_DIM.lower():'danger_dim',SUCCESS.lower():'success',
        SUCCESS_DIM.lower():'success_dim',SUCCESS_TEXT.lower():'success_text',
        '#14283d':'card','#172a40':'card','#112438':'inset','#122438':'inset',
        '#36536b':'border','#3d556e':'border','#c4d8f3':'secondary','#c2d1e5':'secondary',
    }
    if on_accent and role in ('text','icon'):
        return '#FFFFFF'
    if key in semantic:
        token = semantic[key]
        # A muted dark border used as text needs a readable foreground.
        if role in ('text','icon') and token in ('base','sidebar','card','inset','border'):
            return LIGHT['secondary']
        return LIGHT[token]
    color = QColor(key)
    hue = color.hsvHue()
    saturation = color.hsvSaturationF()
    if role == 'surface':
        if saturation < .18 or hue < 0:
            return LIGHT['card'] if color.lightnessF() > .6 else LIGHT['inset']
        if hue < 15 or hue >= 330:
            return LIGHT['danger_dim']
        if hue < 65:
            return '#FFF2D9'
        if hue < 170:
            return LIGHT['success_dim']
        if hue < 235:
            return '#E4F0F7'
        return '#EDE9F5'
    if role == 'strong':
        if 65 <= hue < 170:
            return LIGHT['accent']
        if 170 <= hue < 235:
            return '#246E99'
        if 235 <= hue < 330:
            return '#705294'
        if hue < 15 or hue >= 330:
            return LIGHT['danger']
        return '#8B590C'
    if role == 'border':
        if saturation < .35 or color.lightnessF() < .3:
            return LIGHT['border']
        if hue < 15 or hue >= 330:
            return '#C67586'
        if hue < 65:
            return '#BE994E'
        if hue < 170:
            return '#6AA886'
        if hue < 235:
            return '#7CA7BF'
        return '#A597C0'
    if saturation < .26 or color.lightnessF() < .25:
        return LIGHT['text'] if color.lightnessF() > .75 else LIGHT['secondary']
    if hue < 15 or hue >= 330:
        return LIGHT['danger']
    if hue < 65:
        return '#885B10'
    if hue < 170:
        return LIGHT['success_text']
    if hue < 235:
        return '#236482'
    return '#655083'


def themed_color(value, role='text', *, on_accent=False):
    source = QColor(value)
    result = QColor(theme_color(source.name(),role,on_accent=on_accent))
    result.setAlpha(source.alpha())
    return result


def _light_declarations(body):
    match = re.search(r'(?:^|;)\s*background(?:-color)?\s*:\s*(#[0-9a-fA-F]{6})',body)
    strong = bool(match and solid_accent(match[1]))
    def declaration(match):
        name, value = match[1], match[2]
        key = name.strip().lower()
        role = ('strong' if strong else 'surface') if 'background' in key else 'border' if 'border' in key or key=='gridline-color' else 'text'
        # Selection is always a light tint, even within a solid primary control.
        if key == 'selection-background-color':
            role = 'surface'
        converted = re.sub(r'#[0-9a-fA-F]{6}',lambda m:theme_color(m[0],role,
                           on_accent=strong and key=='color'),value)
        return name + ':' + converted
    rendered = re.sub(r'([\w-]+)\s*:([^;{}]+)',declaration,body)
    # State rules often inherit their foreground from the unselected base rule.
    if strong and not re.search(r'(?:^|;)\s*color\s*:',body):
        rendered = rendered.rstrip().rstrip(';') + '; color: #FFFFFF; '
    return rendered


def light_stylesheet(style):
    if '{' not in style:
        return _light_declarations(style)
    return re.sub(r'\{([^{}]*)\}',lambda m:'{'+_light_declarations(m[1])+'}',style)


def theme_stylesheet(style, *, max_font_size=28, max_radius=12):
    """Resolve retained component styles through the same palette and type scale."""
    if 'QAbstractSpinBox' in style:
        from config import ASSETS_DIR
        for direction in ('up','down'):
            path = (ASSETS_DIR / f'spin-{direction}-{_active_theme}.svg').as_posix().replace('"', '\\"')
            style += f'\nQAbstractSpinBox::{direction}-arrow {{ image: url("{path}"); }}'
    style = re.sub(r'qlineargradient\([^)]*\)', BG_CARD, style, flags=re.S)
    style = re.sub(r'#[0-9a-fA-F]{6}', lambda m: _LEGACY_COLORS.get(m[0].lower(), m[0]), style)
    style = re.sub(r'font-size:\s*(\d+(?:\.\d+)?)px',
                   lambda m: f'font-size: {max(12, min(max_font_size, float(m[1]))):g}px', style)
    style = style.replace('font-weight: bold', 'font-weight: 600')
    style = re.sub(r'letter-spacing:[^;]+;', '', style)
    style = re.sub(r'border-radius:\s*(\d+)px',lambda m:f'border-radius: {min(max_radius,int(m[1]))}px',style)
    if 'QPushButton' in style and 'QPushButton:focus' not in style:
        style += f'\nQPushButton:focus {{ border: 1px solid {ACCENT}; }}'
    if _active_theme == 'light':
        style = light_stylesheet(style)
    return style
