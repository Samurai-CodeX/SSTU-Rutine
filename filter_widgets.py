"""Native checkbox facets and a responsive catalog-style filter sidebar."""
from PySide6.QtCore import QEvent, QPointF, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QPainter, QPen
from PySide6.QtWidgets import (
    QCheckBox, QFrame, QHBoxLayout, QLabel, QSizePolicy,
    QVBoxLayout, QWidget,
)

from responsive_ui import WIDE, ResponsiveDialog, WrappingLabel, font_scale
from styles import ACCENT, BG_CARD, BG_INSET, BORDER, DESCRIPTION_STYLE, SECONDARY, TEXT, themed_color
from ui_components import AppButton, action_button, outline_icon


class FacetCheckBox(QCheckBox):
    """Native focus/keyboard semantics, elided text and a full-label tooltip."""
    def __init__(self, caption):
        super().__init__(caption)
        self.setAccessibleName(caption)
        self.setToolTip(caption)
        self.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Fixed)
        self.setStyleSheet('QCheckBox { background: transparent; border: none; padding: 6px 0; }')

    def minimumSizeHint(self):
        return QSize(30,max(super().minimumSizeHint().height(),self.fontMetrics().height()+12))

    def hitButton(self, position):
        return self.rect().contains(position)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self.isEnabled():
            painter.setOpacity(.45)
        side = max(16,round(self.fontMetrics().height()*.9))
        indicator = QRectF(2,(self.height()-side)/2,side,side)
        border = ACCENT if self.hasFocus() or self.isChecked() else SECONDARY if self.underMouse() else BORDER
        painter.setPen(QPen(themed_color(border,'border'),2 if self.hasFocus() else 1))
        painter.setBrush(themed_color(ACCENT if self.isChecked() else BG_INSET,'surface'))
        painter.drawRoundedRect(indicator,4,4)
        if self.isChecked():
            painter.setPen(QPen(themed_color(TEXT,on_accent=True),1.8))
            x,y,w,h = indicator.x(),indicator.y(),indicator.width(),indicator.height()
            painter.drawLine(QPointF(x+w*.22,y+h*.5),QPointF(x+w*.43,y+h*.71))
            painter.drawLine(QPointF(x+w*.43,y+h*.71),QPointF(x+w*.8,y+h*.3))
        left = indicator.right()+8
        text_rect = QRectF(left,0,max(0,self.width()-left-2),self.height())
        text = self.fontMetrics().elidedText(self.text(),Qt.TextElideMode.ElideRight,round(text_rect.width()))
        painter.setPen(themed_color(TEXT if self.isChecked() else SECONDARY))
        painter.drawText(text_rect,Qt.AlignmentFlag.AlignVCenter,text)
        painter.end()


class FacetSection(QFrame):
    def __init__(self, key, caption, on_toggle, *, expanded=False):
        super().__init__()
        self.key, self.caption, self.on_toggle = key,caption,on_toggle
        self.rows, self.checkboxes, self.counts = {},{},{}
        self._order = []
        self._show_all = False
        self.setObjectName('filterFacet')
        self.setStyleSheet(f'QFrame#filterFacet {{ background: {BG_CARD}; border: 1px solid {BORDER}; border-radius: 8px; }}')
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12,6,12,8)
        layout.setSpacing(2)
        self.header = AppButton(caption)
        self.header.setCheckable(True)
        self.header.setChecked(expanded)
        self.header.setAccessibleName(f'Expand or collapse {caption.lower()} filters')
        self.header.setStyleSheet(f'QPushButton {{ background: transparent; color: {TEXT}; border: none; padding: 8px 0; text-align: left; font-weight: 600; }}')
        layout.addWidget(self.header)
        self.body = QWidget()
        self.body.setObjectName('facetOptionsBody')
        self.body.setStyleSheet('QWidget#facetOptionsBody { background: transparent; }')
        body = QVBoxLayout(self.body)
        body.setContentsMargins(0,0,0,0)
        body.setSpacing(2)
        from PySide6.QtWidgets import QLineEdit
        self.search = QLineEdit()
        self.search.setPlaceholderText(f'Find {caption.lower()}…')
        self.search.setAccessibleName(f'Search {caption.lower()} filter options')
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._show_rows)
        body.addWidget(self.search)
        self.options = QVBoxLayout()
        self.options.setContentsMargins(0,0,0,0)
        self.options.setSpacing(0)
        body.addLayout(self.options)
        self.more_button = action_button('Show more','chevron-down')
        self.more_button.setStyleSheet(f'QPushButton {{ background: transparent; border: none; color: {SECONDARY}; text-align: left; padding: 6px 0; }}')
        self.more_button.clicked.connect(self._toggle_more)
        body.addWidget(self.more_button)
        self.no_options = WrappingLabel('No options available.')
        self.no_options.setStyleSheet(DESCRIPTION_STYLE)
        body.addWidget(self.no_options)
        layout.addWidget(self.body)
        self.header.toggled.connect(self._expand)
        self._expand(expanded)

    def _expand(self, checked):
        self.body.setVisible(checked)
        self.header.setIcon(outline_icon('chevron-down' if checked else 'chevron-right'))
        self.header.setToolTip(('Collapse ' if checked else 'Expand ')+self.caption.lower())

    def update_options(self, options, selected, counts):
        self._order = [value for value,_ in options]
        wanted = set(self._order)
        for value in list(self.rows):
            if value not in wanted:
                row = self.rows.pop(value)
                self.options.removeWidget(row)
                row.hide()
                row.deleteLater()
                del self.checkboxes[value],self.counts[value]
        for index,(value,caption) in enumerate(options):
            if value not in self.rows:
                row = QWidget()
                row.setObjectName('facetOption')
                row.setStyleSheet('QWidget#facetOption { background: transparent; }')
                line = QHBoxLayout(row)
                line.setContentsMargins(0,0,0,0)
                line.setSpacing(6)
                check = FacetCheckBox(caption)
                check.toggled.connect(lambda checked,v=value:self.on_toggle(self.key,v,checked))
                count = QLabel()
                count.setStyleSheet(DESCRIPTION_STYLE)
                line.addWidget(check,1)
                line.addWidget(count)
                self.rows[value],self.checkboxes[value],self.counts[value] = row,check,count
            if self.options.indexOf(self.rows[value])!=index:
                self.options.insertWidget(index,self.rows[value])
            check = self.checkboxes[value]
            check.setText(caption)
            check.setAccessibleName(caption)
            check.setToolTip(caption)
            check.blockSignals(True)
            check.setChecked(value in selected)
            check.blockSignals(False)
            check.setEnabled(counts.get(value,0)>0 or value in selected)
            self.counts[value].setText(str(counts.get(value,0)))
            self.counts[value].setToolTip('Matching records for this option')
        self.header.setText(self.caption+(f' ({len(selected)})' if selected else ''))
        self.search.setVisible(len(options)>8 or bool(self.search.text()))
        self._show_rows()

    def _toggle_more(self):
        self._show_all = not self._show_all
        self._show_rows()

    def _show_rows(self, *_):
        query = self.search.text().strip().casefold()
        matching = [(value,self.checkboxes[value]) for value in self._order
                    if not query or query in self.checkboxes[value].text().casefold()]
        visible = {value for index,(value,check) in enumerate(matching)
                   if query or self._show_all or index<6 or check.isChecked()}
        for value,row in self.rows.items():
            row.setVisible(value in visible)
        self.more_button.setVisible(len(matching)>6 and not query)
        self.more_button.setText('Show less' if self._show_all else f'Show all {len(matching)} options')
        self.no_options.setText('No options match this search.' if query else 'No options available.')
        self.no_options.setVisible(not matching)


class FilterResults(QWidget):
    """Wide: facets beside results. Compact: the same facets in a native drawer."""
    def __init__(self, toolbar, content):
        super().__init__()
        self.toolbar = toolbar
        self.content = content
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Policy.Expanding,QSizePolicy.Policy.Preferred)
        self.row = QHBoxLayout(self)
        self.row.setContentsMargins(0,0,0,0)
        self.row.setSpacing(20)
        self.row.addWidget(content,1)
        toolbar._results_host = self
        self._wide = None
        self._layout_timer = QTimer(self)
        self._layout_timer.setSingleShot(True)
        self._layout_timer.timeout.connect(self.sync)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._layout_timer.start(0)

    def showEvent(self, event):
        super().showEvent(event)
        self.sync()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type()==QEvent.Type.FontChange:
            self._layout_timer.start(0)

    def sync(self):
        wide = self.width()>=round(WIDE*font_scale()) and not self.toolbar.isHidden()
        if wide:
            self.toolbar.panel.setFixedWidth(round(240*font_scale()))
            self.toolbar.panel.setMaximumHeight(round(580*font_scale()))
            self.toolbar.panel.setMinimumHeight(round(480*font_scale()))
        if wide==self._wide:
            return
        self._wide = wide
        toolbar = self.toolbar
        if wide:
            toolbar.drawer.hide()
            toolbar.drawer_body.removeWidget(toolbar.panel)
            self.row.insertWidget(0,toolbar.panel,0,Qt.AlignmentFlag.AlignTop)
            toolbar.panel.setVisible(toolbar.filter_button.isChecked())
            toolbar.filter_button.setToolTip('Show or hide filter sidebar')
        else:
            self.row.removeWidget(toolbar.panel)
            toolbar.panel.setMinimumWidth(0)
            toolbar.panel.setMinimumHeight(0)
            toolbar.panel.setMaximumWidth(16777215)
            toolbar.panel.setMaximumHeight(16777215)
            toolbar.drawer_body.addWidget(toolbar.panel,1)
            toolbar.panel.show()
            toolbar.filter_button.setToolTip('Open filters')
            toolbar.filter_button.setChecked(False)
        toolbar.filter_button.setAccessibleName('Hide filters' if toolbar.filter_button.isChecked() else 'Open filters')


def make_filter_drawer(toolbar):
    drawer = ResponsiveDialog(toolbar)
    drawer.scroll_body = False
    drawer.setWindowTitle('Filters')
    drawer.resize(380,620)
    outer = QVBoxLayout(drawer)
    outer.setContentsMargins(16,16,16,16)
    outer.setSpacing(12)
    header = QHBoxLayout()
    title = QLabel('Filters')
    title.setStyleSheet(f'font-size: 20px; font-weight: 600; color: {TEXT};')
    header.addWidget(title,1)
    reset = action_button('Clear All','refresh')
    reset.clicked.connect(toolbar.clear)
    header.addWidget(reset)
    outer.addLayout(header)
    toolbar.drawer_body = QVBoxLayout()
    outer.addLayout(toolbar.drawer_body,1)
    toolbar.drawer_summary = WrappingLabel()
    toolbar.drawer_summary.setStyleSheet(DESCRIPTION_STYLE)
    outer.addWidget(toolbar.drawer_summary)
    done = action_button('Show results','check',primary=True)
    done.clicked.connect(drawer.accept)
    outer.addWidget(done)
    toolbar.drawer_done = done
    drawer.finished.connect(lambda *_:toolbar.filter_button.setChecked(False))
    return drawer


class FilterChip(AppButton):
    def __init__(self, caption, callback):
        super().__init__('')
        self.caption = caption
        self.setIcon(outline_icon('close'))
        self.setToolTip(caption+' · Click to remove')
        self.setAccessibleName('Remove '+caption)
        self.setStyleSheet(f'QPushButton {{ background: {BG_INSET}; color: {SECONDARY}; border: 1px solid {BORDER}; border-radius: 8px; padding: 6px 10px; text-align: left; }}')
        self.clicked.connect(callback)
        self.setText(caption)

    def minimumSizeHint(self):
        return QSize(64,super().minimumSizeHint().height())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.setText(self.fontMetrics().elidedText(self.caption,Qt.TextElideMode.ElideRight,max(0,self.width()-48)))


class ActiveFilters(QWidget):
    def __init__(self):
        super().__init__()
        from responsive_ui import CardLayout
        self.flow = CardLayout(self,card_width=200,max_columns=4)
        self.flow.setSpacing(8)
        self._text = ''
        self.chips = {}

    def text(self):
        return self._text

    def update_filters(self, filters):
        """One removable chip per facet keeps many selected options compact."""
        wanted = {key for key,_,_ in filters}
        for key in list(self.chips):
            if key not in wanted:
                widget = self.chips.pop(key)
                self.flow.removeWidget(widget)
                widget.hide()
                widget.deleteLater()
        for key,caption,callback in filters:
            if key not in self.chips:
                chip = FilterChip(caption,callback)
                self.chips[key] = chip
                self.flow.addWidget(chip)
            chip = self.chips[key]
            if chip.caption!=caption:
                chip.caption = caption
                chip.setText(caption)
                chip.setToolTip(caption+' · Click to remove')
                chip.setAccessibleName('Remove '+caption)
        self._text = 'Active filters · '+' · '.join(caption for _,caption,_ in filters)
        self.setAccessibleDescription(self._text)
        self.setVisible(bool(filters))
