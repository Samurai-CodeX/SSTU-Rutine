"""Shared native Qt visual components; no services or database access."""
import re
from collections import OrderedDict

from PySide6.QtCore import QByteArray, QRectF, QSize, Qt
from PySide6.QtGui import QIcon, QIconEngine, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication, QLabel, QPushButton, QToolButton

from styles import BADGE_STYLE, DANGER, ICON_BUTTON_STYLE, SECONDARY, theme_color

_PATHS = {
    'sun': '<circle cx="12" cy="12" r="4"/><path d="M12 1v2m0 18v2M1 12h2m18 0h2M4 4l2 2m12 12 2 2M4 20l2-2M18 6l2-2"/>',
    'moon': '<path d="M21 13a9 9 0 0 1-10-10A9 9 0 1 0 21 13Z"/>',
    'info': '<circle cx="12" cy="12" r="9"/><path d="M12 11v6m0-10v1"/>',
    'home': '<path d="m3 10 9-7 9 7v10H14v-6h-4v6H3Z"/>',
    'academic': '<path d="M3 21V8h18v13M2 8l10-5 10 5M7 11v6m5-6v6m5-6v6M2 21h20"/>',
    'department': '<path d="M3 21V8h18v13M2 8l10-5 10 5M7 11v6m5-6v6m5-6v6M2 21h20"/>',
    'layers': '<path d="m3 7 9-5 9 5-9 5Zm0 5 9 5 9-5M3 17l9 5 9-5"/>',
    'database': '<ellipse cx="12" cy="5" rx="9" ry="3"/><path d="M3 5v14c0 4 18 4 18 0V5M3 12c0 4 18 4 18 0"/>',
    'batch': '<path d="m2 8 10-5 10 5-10 5Zm4 2v7q6 5 12 0v-7m4-2v8"/>',
    'calendar': '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M7 3v4m10-4v4M3 11h18m-13 4h2m4 0h2m-8 3h2"/>',
    'file': '<path d="M14 3H5v18h14V8Zm0 0v5h5M8 12h8m-8 4h8"/>',
    'user': '<circle cx="12" cy="8" r="4"/><path d="M4 21v-2a8 8 0 0 1 16 0v2"/>',
    'user-plus': '<circle cx="9" cy="7" r="4"/><path d="M2 21v-2a7 7 0 0 1 14 0v2M19 7v8m-4-4h8"/>',
    'drag': '<path d="M9 3H3v6m12-6h6v6M3 15v6h6m6 0h6v-6"/>',
    'users': '<circle cx="9" cy="8" r="3"/><path d="M3 20v-2a6 6 0 0 1 12 0v2m1-15a3 3 0 0 1 0 6m2 3a6 6 0 0 1 3 5v1"/>',
    'course': '<path d="M12 5Q7 2 3 5v15q4-3 9 0 5-3 9 0V5q-4-3-9 0Zm0 0v15"/>',
    'room': '<path d="M5 21V3h14v18M3 21h18M8 7h8m-8 4h8m-4 10v-5h4v5"/>',
    'settings': '<path d="M4 7h16M4 17h16"/><circle cx="9" cy="7" r="3"/><circle cx="16" cy="17" r="3"/>',
    'plus': '<path d="M12 5v14M5 12h14"/>',
    'search': '<circle cx="10" cy="10" r="6"/><path d="m15 15 6 6"/>',
    'edit': '<path d="m4 16-1 5 5-1L21 7l-4-4Zm10-10 4 4"/>',
    'trash': '<path d="M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15M10 10v7m4-7v7"/>',
    'more': '<circle cx="5" cy="12" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/>',
    'chevron-right': '<path d="m9 5 7 7-7 7"/>',
    'chevron-down': '<path d="m5 9 7 7 7-7"/>',
    'chevron-left': '<path d="m15 5-7 7 7 7"/>',
    'refresh': '<path d="M3 12a9 9 0 0 1 9-9 9.75 9.75 0 0 1 6.74 2.74L21 8M21 3v5h-5M21 12a9 9 0 0 1-9 9 9.75 9.75 0 0 1-6.74-2.74L3 16M8 16H3v5"/>',
    'save': '<path d="M3 3h15l3 3v15H3Zm4 0v6h10V3M7 21v-8h10v8"/>',
    'close': '<path d="m6 6 12 12M6 18 18 6"/>',
    'check': '<path d="m4 12 5 5L20 6"/>',
    'lock': '<rect x="5" y="10" width="14" height="11" rx="2"/><path d="M8 10V6a4 4 0 0 1 8 0v4m-4 5v2"/>',
    'logout': '<path d="M10 4H4v16h6m4-13 5 5-5 5m-6-5h12"/>',
    'photo': '<rect x="3" y="3" width="18" height="18" rx="2"/><circle cx="8" cy="8" r="2"/><path d="m3 17 6-5 4 3 4-5 4 5"/>',
    'upload': '<path d="M12 16V3m-5 5 5-5 5 5M3 16v5h18v-5"/>',
    'download': '<path d="M12 3v13m-5-5 5 5 5-5M3 17v4h18v-4"/>',
    'clock': '<circle cx="12" cy="12" r="9"/><path d="M12 6v6l4 2"/>',
    'chart': '<path d="M3 3v18h18M7 17v-5m5 5V6m5 11V9"/>',
    'print': '<path d="M6 8V3h12v5M6 18H3V9h18v9h-3M6 14h12v7H6Zm11-3h1"/>',
    'spark': '<path d="m12 3 2.5 6.5L21 12l-6.5 2.5L12 21l-2.5-6.5L3 12l6.5-2.5Z"/>',
}


class _OutlineEngine(QIconEngine):
    def __init__(self, name, color, resolve_theme=True):
        super().__init__()
        self.name, self.color, self.resolve_theme = name, color, resolve_theme
        self._rendered_color = None

    def _renderer(self):
        name = self.name
        color = theme_color(self.color, "icon") if self.resolve_theme else self.color
        if color == self._rendered_color:
            return self.renderer
        self._rendered_color = color
        self.renderer = QSvgRenderer(QByteArray((f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">'+_PATHS.get(name, _PATHS['file'])+'</svg>').encode()))
        return self.renderer

    def clone(self):
        return _OutlineEngine(self.name, self.color, self.resolve_theme)
    def paint(self, painter, rect, mode, state):
        painter.save()
        if mode == QIcon.Mode.Disabled:
            painter.setOpacity(0.4)
        self._renderer().render(painter, QRectF(rect))
        painter.restore()
    def pixmap(self, size, mode, state):
        result = QPixmap(size)
        result.fill(Qt.GlobalColor.transparent)
        painter = QPainter(result)
        self.paint(painter, result.rect(), mode, state)
        painter.end()
        return result
    def scaledPixmap(self, size, mode, state, scale):
        result = QPixmap(round(size.width()*scale), round(size.height()*scale))
        result.setDevicePixelRatio(scale)
        result.fill(Qt.GlobalColor.transparent)
        painter = QPainter(result)
        from PySide6.QtCore import QRect
        self.paint(painter, QRect(0,0,size.width(),size.height()), mode, state)
        painter.end()
        return result


_ICON_SOURCES = OrderedDict()

def outline_icon(name, color=SECONDARY, *, resolve_theme=True):
    icon = QIcon(_OutlineEngine(name, color, resolve_theme))
    _ICON_SOURCES[icon.cacheKey()] = (name, color, resolve_theme)
    if len(_ICON_SOURCES) > 16384:
        _ICON_SOURCES.popitem(last=False)
    return icon


def icon_source(icon):
    return _ICON_SOURCES.get(icon.cacheKey())


class IconLabel(QLabel):
    """Rasterized outline refreshed for appearance and device pixel ratio."""
    def __init__(self, name, size=24, color=SECONDARY, parent=None):
        super().__init__(parent)
        self._icon_name, self._icon_size, self._icon_color = name, size, color
        self.refresh_theme()

    def refresh_theme(self):
        ratio = self.devicePixelRatioF()
        icon = outline_icon(self._icon_name, self._icon_color)
        self.setPixmap(icon.pixmap(QSize(self._icon_size,self._icon_size),ratio))


class LogoLabel(QLabel):
    def __init__(self, size, parent=None):
        super().__init__(parent)
        self._logo_size = size
        self.setFixedSize(size,size)
        from config import APP_NAME
        self.setAccessibleName(f'{APP_NAME} logo')
        self.refresh_theme()

    def refresh_theme(self):
        from config import APP_NAME, get_logo_path
        path = get_logo_path()
        if path.exists():
            ratio = self.devicePixelRatioF()
            pixmap = QPixmap(str(path)).scaled(round(self._logo_size*ratio),round(self._logo_size*ratio),
                Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.SmoothTransformation)
            pixmap.setDevicePixelRatio(ratio)
            self.setPixmap(pixmap)
        else:
            self.setText(APP_NAME)
            self.setWordWrap(True)


_EMOJI_ICONS = {'🏠':'home','🏫':'database','🏢':'department','🎓':'batch','📚':'course','🗓':'calendar','📅':'calendar',
    '📄':'file','👤':'user','👩':'users','🔐':'lock','🔑':'lock','🛡':'lock','🔄':'refresh','♻':'refresh',
    '💾':'save','🗑':'trash','✏':'edit','📝':'edit','👁':'search','🖨':'print','📢':'upload','↩':'chevron-left','←':'chevron-left',
    '⚡':'spark','🤖':'spark','🧪':'course','◀':'chevron-left','▶':'chevron-right'}


class AppButton(QPushButton):
    """Native push button with scalable outline icons instead of emoji prefixes."""
    def __init__(self, text='', parent=None):
        super().__init__(parent)
        self.setIconSize(QSize(18,18))
        self.setText(text)
    def setText(self, text):
        icon_name = next((name for char,name in _EMOJI_ICONS.items() if text.startswith(char)), None)
        if icon_name:
            text = re.sub(r'^[^\w+]+', '', text, flags=re.UNICODE).strip()
        else:
            captions = {
                'save':'save', 'update':'save', 'edit':'edit', 'delete':'trash',
                'remove':'trash', 'upload':'upload', 'change photo':'photo',
                'sign out':'logout', 'print':'print', 'reset':'refresh',
                'refresh':'refresh', 'close':'close', 'preview':'search',
            }
            icon_name = next((name for caption,name in captions.items() if text.casefold().startswith(caption)),None)
        if icon_name:
            self.setIcon(outline_icon(icon_name, DANGER if icon_name=='trash' else SECONDARY))
        super().setText(text)
        # Save -> Update changes recreate the semantic icon without a StyleChange
        # event. Reapply its foreground against the button's existing surface.
        app = QApplication.instance()
        manager = getattr(app, '_theme_manager', None) if app else None
        if manager:
            manager.refresh_button_icon(self)

    def sizeHint(self):
        hint = super().sizeHint()
        return hint.expandedTo(self.layout().sizeHint()) if self.layout() else hint

    def minimumSizeHint(self):
        hint = super().minimumSizeHint()
        return hint.expandedTo(self.layout().minimumSize()) if self.layout() else hint

    def hasHeightForWidth(self):
        return bool(self.layout() and self.layout().hasHeightForWidth()) or super().hasHeightForWidth()

    def heightForWidth(self, width):
        if self.layout() and self.layout().hasHeightForWidth():
            return max(self.minimumSizeHint().height(), self.layout().heightForWidth(width))
        return super().heightForWidth(width)


def action_button(text, icon=None, *, primary=False):
    from styles import PRIMARY_BUTTON_STYLE, SECONDARY_BUTTON_STYLE
    adding = text.startswith('+ ')
    if adding:
        icon = icon or 'plus'
        text = text[2:]
    button = AppButton(text)
    if adding:
        button.setAccessibleName('Add '+text)
    if icon:
        button.setIcon(outline_icon(icon))
    button.setStyleSheet(PRIMARY_BUTTON_STYLE if primary else SECONDARY_BUTTON_STYLE)
    return button


def icon_button(name, tooltip, callback=None):
    button = QToolButton()
    button.setIcon(outline_icon(name, DANGER if name=='trash' else SECONDARY))
    button.setIconSize(QSize(16,16))
    button.setFixedSize(32,32)
    button.setStyleSheet(ICON_BUTTON_STYLE)
    button.setToolTip(tooltip)
    button.setAccessibleName(tooltip)
    button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    if callback:
        button.clicked.connect(callback)
    return button


def badge(text):
    label = QLabel(text)
    label.setProperty('badge', True)
    label.setStyleSheet(BADGE_STYLE)
    label.setSizePolicy(label.sizePolicy().horizontalPolicy(), label.sizePolicy().verticalPolicy())
    return label
