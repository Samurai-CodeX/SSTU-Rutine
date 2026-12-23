"""Native application appearance, persisted separately from academic SQLite data."""
import re
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, QSettings, QTimer, Qt, Signal
from PySide6.QtGui import QBrush, QIcon, QPalette
from PySide6.QtWidgets import QApplication, QAbstractButton, QLabel, QTableWidget, QWidget, QComboBox, QTabBar, QToolTip

import styles

_SOURCE_BG = int(Qt.ItemDataRole.UserRole) + 512
_SOURCE_FG = _SOURCE_BG + 1
_PAINTED_BG = _SOURCE_BG + 2
_PAINTED_FG = _SOURCE_BG + 3


class ThemeManager(QObject):
    changed = Signal(str)

    def __init__(self, app, settings_path):
        super().__init__(app)
        self.app = app
        self.settings = QSettings(str(settings_path),QSettings.Format.IniFormat)
        saved = self.settings.value('appearance/theme',styles.DEFAULT_THEME)
        self.name = saved if saved in ('dark','light') else styles.DEFAULT_THEME
        self._painting_items = False
        self._pending_tables = set()
        self._table_timer = QTimer(self)
        self._table_timer.setSingleShot(True)
        self._table_timer.timeout.connect(self._flush_tables)
        app.installEventFilter(self)

    def toggle(self):
        self.set_theme('light' if self.name=='dark' else 'dark')

    def set_theme(self, name, *, persist=True):
        if name not in ('dark','light'):
            raise ValueError('Choose dark or light mode.')
        self.name = name
        styles.set_theme_name(name)
        if persist:
            self.settings.setValue('appearance/theme',name)
            self.settings.sync()
        from config import get_logo_path
        self.app.setWindowIcon(QIcon(str(get_logo_path())))
        palette = self.palette()
        self.app.setPalette(palette)
        # Native tooltips retain a separate static palette (and paint using its
        # Inactive group), so an application palette change alone is insufficient.
        QToolTip.setPalette(palette)
        QToolTip.setFont(self.app.font())
        self.app.setStyleSheet(styles.APP_STYLE)
        from responsive_ui import scale_fonts
        scale_fonts(self.app)
        for window in self.app.topLevelWidgets():
            scale_fonts(window)
            for widget in [window,*window.findChildren(QWidget)]:
                self.refresh_widget(widget)
                widget.update()
        self.changed.emit(name)

    def palette(self):
        palette = QPalette()
        colors = {
            QPalette.ColorRole.Window:(styles.BG_BASE,'surface'),
            QPalette.ColorRole.WindowText:(styles.TEXT,'text'),
            QPalette.ColorRole.Base:(styles.BG_INSET,'surface'),
            QPalette.ColorRole.AlternateBase:(styles.BG_CARD,'surface'),
            QPalette.ColorRole.Text:(styles.TEXT,'text'),
            QPalette.ColorRole.Button:(styles.BG_INSET,'surface'),
            QPalette.ColorRole.ButtonText:(styles.TEXT,'text'),
            QPalette.ColorRole.ToolTipBase:(styles.BG_CARD,'surface'),
            QPalette.ColorRole.ToolTipText:(styles.TEXT,'text'),
            QPalette.ColorRole.Highlight:(styles.ACCENT_DIM,'surface'),
            QPalette.ColorRole.HighlightedText:(styles.TEXT,'text'),
            QPalette.ColorRole.Link:(styles.ACCENT,'text'),
            QPalette.ColorRole.PlaceholderText:(styles.MUTED,'text'),
        }
        for role,(source,kind) in colors.items():
            palette.setColor(role,styles.themed_color(source,kind))
        palette.setColor(QPalette.ColorGroup.Disabled,QPalette.ColorRole.Text,styles.themed_color(styles.MUTED))
        palette.setColor(QPalette.ColorGroup.Disabled,QPalette.ColorRole.ButtonText,styles.themed_color(styles.MUTED))
        return palette

    def refresh_widget(self, widget):
        if widget.windowType() == Qt.WindowType.ToolTip:
            widget.setPalette(self.palette())
            # A native QTipLabel can retain platform styling or inherit a local
            # button foreground. Give only the tooltip its complete theme roles.
            widget.setStyleSheet(f'QLabel {{ background-color: {styles.BG_CARD}; color: {styles.TEXT}; '
                                f'border: 1px solid {styles.BORDER}; border-radius: 6px; padding: 6px 8px; }}')
            from responsive_ui import scale_fonts
            scale_fonts(widget)
            return
        if isinstance(widget,QTableWidget):
            self.track_table(widget)
            self.refresh_table(widget)
        refresh = getattr(widget,'refresh_theme',None)
        if callable(refresh):
            refresh()
        if isinstance(widget,QAbstractButton):
            self.refresh_button_icon(widget)
        if isinstance(widget,QTabBar):
            self.track_tab_bar(widget)
            self.refresh_tab_icons(widget)
        if isinstance(widget,QComboBox):
            from ui_components import icon_source, outline_icon
            for index in range(widget.count()):
                source = icon_source(widget.itemIcon(index))
                if source:
                    widget.setItemIcon(index,outline_icon(source[0],source[1]))
        if isinstance(widget,QLabel) and widget.textFormat()==Qt.TextFormat.RichText:
            previous = widget.property('themePaintedText')
            source = widget.property('themeSourceText') if widget.text()==previous else widget.text()
            if source:
                rendered = re.sub(r'#[0-9a-fA-F]{6}',lambda m:styles.theme_color(m[0]),source)
                widget.setProperty('themeSourceText',source)
                widget.setProperty('themePaintedText',rendered)
                if rendered!=widget.text():
                    widget.setText(rendered)

    def track_tab_bar(self, bar):
        if not bar.property('themeTabTracked'):
            bar.setProperty('themeTabTracked',True)
            bar.currentChanged.connect(lambda *_:self.refresh_tab_icons(bar))

    def refresh_tab_icons(self, bar):
        from ui_components import icon_source, outline_icon
        source_style = bar.property('responsiveSourceStyle') or bar.styleSheet()
        if not source_style and bar.parentWidget():
            source_style = bar.parentWidget().property('responsiveSourceStyle') or bar.parentWidget().styleSheet()
        selected = re.search(r'QTabBar::tab:selected\s*\{([^{}]*)\}',source_style)
        background = re.search(r'background(?:-color)?\s*:\s*(#[0-9a-fA-F]{6})',selected[1]) if selected else None
        strong = bool(background and styles.solid_accent(background[1]))
        originals = bar.property('themeTabIconSources') or {}
        for index in range(bar.count()):
            key = str(index)
            source = originals.get(key) or icon_source(bar.tabIcon(index))
            if source:
                originals[key] = list(source)
                white = self.name=='light' and strong and index==bar.currentIndex()
                bar.setTabIcon(index,outline_icon(source[0],'#FFFFFF' if white else source[1],resolve_theme=not white))
        bar.setProperty('themeTabIconSources',originals)

    def refresh_button_icon(self, widget):
        from ui_components import icon_source, outline_icon
        source_icon = icon_source(widget.icon())
        painted_key = widget.property('themePaintedIconKey')
        if source_icon and widget.icon().cacheKey()!=painted_key:
            name, color, _ = source_icon
            widget.setProperty('outlineName',name)
            widget.setProperty('outlineColor',color)
        name = widget.property('outlineName')
        if not name:
            return
        source = widget.property('responsiveSourceStyle') or widget.styleSheet()
        block = re.search(r'QPushButton\s*\{([^{}]*)\}',source)
        base = block[1] if block else source.split('}')[0]
        background = re.search(r'background(?:-color)?\s*:\s*(#[0-9a-fA-F]{6})',base)
        primary = bool(background and styles.solid_accent(background[1]))
        original = widget.property('outlineColor') or styles.SECONDARY
        color = '#FFFFFF' if primary else styles.theme_color(original,'icon')
        key = (name,color,self.name)
        if widget.property('themeIconKey')==list(key) and widget.icon().cacheKey()==painted_key:
            return
        # Preserve the original semantic color; Qt stores only the painted icon.
        widget.setProperty('themeIconKey',list(key))
        widget.setIcon(outline_icon(name,color,resolve_theme=False))
        widget.setProperty('themePaintedIconKey',widget.icon().cacheKey())
        widget.setProperty('outlineColor',original)

    def track_table(self, table):
        if table.property('themeTracked'):
            return
        table.setProperty('themeTracked',True)
        def schedule(*_):
            if not self._painting_items and self.name=='light':
                self._pending_tables.add(table)
                self._table_timer.start(0)
        table.model().dataChanged.connect(schedule)
        table.model().rowsInserted.connect(schedule)
        table.destroyed.connect(lambda *_:self._pending_tables.discard(table))
        schedule()

    def _flush_tables(self):
        tables = list(self._pending_tables)
        self._pending_tables.clear()
        for table in tables:
            self.refresh_table(table)

    def refresh_table(self, table):
        self._painting_items = True
        try:
            for row in range(table.rowCount()):
                for column in range(table.columnCount()):
                    item = table.item(row,column)
                    if item is None:
                        continue
                    bg = self._source_brush(item,True)
                    on_accent = bg is not None and styles.solid_accent(bg.color().name())
                    for background in (True,False):
                        source = bg if background else self._source_brush(item,False)
                        if source is None:
                            continue
                        role = 'strong' if background and on_accent else 'surface' if background else 'text'
                        brush = QBrush(styles.themed_color(source.color(),role,on_accent=not background and on_accent))
                        painted_role = _PAINTED_BG if background else _PAINTED_FG
                        current = item.background() if background else item.foreground()
                        if current!=brush:
                            (item.setBackground if background else item.setForeground)(brush)
                        item.setData(painted_role,brush)
        finally:
            self._painting_items = False

    @staticmethod
    def _source_brush(item, background):
        current = item.background() if background else item.foreground()
        if current.style()==Qt.BrushStyle.NoBrush:
            return None
        source_role = _SOURCE_BG if background else _SOURCE_FG
        painted_role = _PAINTED_BG if background else _PAINTED_FG
        source = item.data(source_role)
        if source is None or current!=item.data(painted_role):
            source = QBrush(current)
            item.setData(source_role,source)
        return source

    def eventFilter(self, watched, event):
        if event.type()==QEvent.Type.ApplicationFontChange and watched is self.app:
            QToolTip.setFont(self.app.font())
        elif (event.type() in (QEvent.Type.Polish,QEvent.Type.Show) and isinstance(watched,QWidget)
                and watched.windowType() == Qt.WindowType.ToolTip):
            self.refresh_widget(watched)
        elif event.type()==QEvent.Type.Polish and isinstance(watched,QTableWidget):
            self.track_table(watched)
        elif event.type()==QEvent.Type.Polish and isinstance(watched,QTabBar):
            self.track_tab_bar(watched)
            self.refresh_tab_icons(watched)
        elif event.type()==QEvent.Type.Polish and isinstance(watched,(QLabel,QAbstractButton)):
            self.refresh_widget(watched)
        return False


def install_theme(app=None, *, settings_path=None):
    app = app or QApplication.instance()
    if not hasattr(app,'_theme_manager'):
        if settings_path is None:
            from config import get_data_dir
            settings_path = get_data_dir()/'appearance.ini'
        manager = ThemeManager(app,Path(settings_path))
        app._theme_manager = manager
        manager.set_theme(manager.name,persist=False)
    return app._theme_manager
