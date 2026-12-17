"""Shared directory presentation around each page's existing CRUD handlers."""
from PySide6.QtCore import QEvent, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
    QMenu, QStyle, QStyledItemDelegate, QTableWidgetItem, QToolTip, QVBoxLayout, QWidget,
)

from responsive_ui import ResponsiveDialog, ResponsiveRow, font_scale, scroll_page
from styles import (
    ACCENT_DIM, BG_INSET, BORDER, DESCRIPTION_STYLE, MUTED, SECONDARY,
    SECTION_TITLE_STYLE, TEXT,
)
from ui_components import action_button, icon_button, outline_icon


class DirectoryDelegate(QStyledItemDelegate):
    def __init__(self, kind, name_column, category_column, parent):
        super().__init__(parent)
        self.kind, self.name_column, self.category_column = kind, name_column, category_column

    def paint(self, painter, option, index):
        if index.column() == self.category_column:
            super().paint(painter, option, index)
            text = str(index.data() or '')
            rect = option.rect.adjusted(8, 7, -8, -7)
            painter.save()
            # Cover only the text area; preserve the native row selection background.
            painter.fillRect(rect, QColor(ACCENT_DIM if option.state & QStyle.StateFlag.State_Selected else '#1B293E'))
            width = min(rect.width(), option.fontMetrics.horizontalAdvance(text) + 18)
            pill = QRectF(rect.x(), rect.center().y()-12, width, 24)
            painter.setPen(QPen(QColor(BORDER), 1))
            painter.setBrush(QColor(BG_INSET))
            painter.drawRoundedRect(pill, 6, 6)
            painter.setPen(QColor(SECONDARY))
            painter.drawText(pill, Qt.AlignmentFlag.AlignCenter, option.fontMetrics.elidedText(text, Qt.TextElideMode.ElideRight, max(0,width-12)))
            painter.restore()
            return
        if self.kind == 'Teacher' and index.column() == self.name_column:
            adjusted = type(option)(option)
            self.initStyleOption(adjusted, index)
            text = adjusted.text
            adjusted.text = ''
            style = option.widget.style()
            style.drawControl(QStyle.ControlElement.CE_ItemViewItem, adjusted, painter, option.widget)
            painter.save()
            painter.setFont(option.font)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            center = option.rect.topLeft() + type(option.rect.topLeft())(25, option.rect.height()//2)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(ACCENT_DIM))
            painter.drawEllipse(center, 14, 14)
            words = text.split()
            initials = ''.join(word[0] for word in (words[:1]+words[-1:] if len(words)>1 else words))[:2].upper()
            painter.setPen(QColor(SECONDARY))
            painter.drawText(QRectF(center.x()-14,center.y()-14,28,28), Qt.AlignmentFlag.AlignCenter, initials)
            rect = option.rect.adjusted(48, 0, -10, 0)
            painter.setPen(QColor(TEXT))
            painter.drawText(rect, Qt.AlignmentFlag.AlignVCenter, option.fontMetrics.elidedText(text, Qt.TextElideMode.ElideRight, rect.width()))
            painter.restore()
            return
        super().paint(painter, option, index)

    def helpEvent(self, event, view, option, index):
        if event.type() == QEvent.Type.ToolTip and index.isValid():
            QToolTip.showText(event.globalPos(), str(index.data() or ''), view)
            return True
        return super().helpEvent(event, view, option, index)


class DirectoryController(QWidget):
    def __init__(self, page, *, kind, table, form, reset, edit, delete, name_column,
                 description, category_column=-1):
        super().__init__(page)
        self.page, self.kind, self.table = page, kind, table
        self.reset, self.edit, self.delete = reset, edit, delete
        self.name_column, self.category_column = name_column, category_column
        self._closing = False
        self._selection_id = None
        self._data_columns = table.columnCount()
        self._configured = False
        root = page.layout()
        # Existing widgets and fields are reused; only their layout/parent changes.
        root.removeWidget(form)
        root.setContentsMargins(0, 20, 0, 0)
        root.setSpacing(20)
        title = root.itemAt(0).widget()
        title.setStyleSheet(SECTION_TITLE_STYLE)
        intro = QLabel(description)
        intro.setWordWrap(True)
        intro.setStyleSheet(DESCRIPTION_STYLE)
        # Offerings already has an introductory label; retain that content once.
        if kind == 'Offering' and root.itemAt(1) and isinstance(root.itemAt(1).widget(), QLabel):
            old = root.takeAt(1).widget()
            old.hide()
        root.insertWidget(1, intro)
        toolbar = ResponsiveRow()
        self.search = QLineEdit()
        self.search.setPlaceholderText(f'Search {kind.lower()}s…')
        self.search.setAccessibleName(f'Search {kind.lower()}s')
        self.search.addAction(outline_icon('search'), QLineEdit.ActionPosition.LeadingPosition)
        self.filter = QComboBox()
        self.filter.setAccessibleName('Filter by department')
        self.filter.addItem('All departments', None)
        self.add_button = action_button(f'+ {kind}', primary=True)
        self.add_button.clicked.connect(self.add)
        toolbar.addWidget(self.search, 1)
        toolbar.addWidget(self.filter)
        toolbar.addWidget(self.add_button)
        root.insertLayout(2, toolbar)
        self.empty = QLabel()
        self.empty.setWordWrap(True)
        self.empty.setStyleSheet(DESCRIPTION_STYLE)
        root.addWidget(self.empty)
        self.count = QLabel()
        self.count.setStyleSheet(DESCRIPTION_STYLE)
        root.addWidget(self.count)
        self.dialog = ResponsiveDialog(page)
        self.dialog.scroll_body = False
        self.dialog.setWindowModality(Qt.WindowModality.WindowModal)
        self.dialog.resize(680, 640)
        outer = QVBoxLayout(self.dialog)
        outer.setContentsMargins(20,20,20,20)
        outer.setSpacing(20)
        self.editor_title = QLabel()
        self.editor_title.setStyleSheet(SECTION_TITLE_STYLE)
        outer.addWidget(self.editor_title)
        form.setTitle('')
        form.setStyleSheet('QGroupBox { border: none; background: transparent; padding: 0; margin: 0; }')
        form.layout().removeWidget(page.save_button)
        outer.addWidget(scroll_page(form), 1)
        footer = QHBoxLayout()
        footer.addStretch()
        self.cancel_button = action_button('Cancel')
        self.cancel_button.clicked.connect(self.dialog.reject)
        footer.addWidget(self.cancel_button)
        footer.addWidget(page.save_button)
        outer.addLayout(footer)
        QWidget.setTabOrder(self.cancel_button, page.save_button)
        self.dialog.rejected.connect(self.cancel)
        page.edit_button.clicked.disconnect()
        page.edit_button.clicked.connect(self.edit_selected)
        table.doubleClicked.connect(self.edit_selected)
        table.itemSelectionChanged.connect(self._actions)
        self.search.textChanged.connect(self.apply_filter)
        self.filter.currentIndexChanged.connect(self.apply_filter)
        table.setProperty('directory', True)
        table.setItemDelegate(DirectoryDelegate(kind,name_column,category_column,table))
        table.setShowGrid(False)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setProperty('responsiveRowHeight', 48)
        table.verticalHeader().setDefaultSectionSize(round(48*font_scale()))
        table.verticalHeader().hide()
        table.installEventFilter(self)
        page.directory = self
        self.refresh()

    def add(self):
        self._selection_id = self.selected_id()
        self.reset()
        self._open(False)

    def edit_selected(self, *_):
        if self.selected_id() is None:
            return
        self._selection_id = self.selected_id()
        self.edit()
        self._open(True)

    def _open(self, editing):
        title = f'{"Edit" if editing else "Add"} {self.kind}'
        self.dialog.setWindowTitle(title)
        self.editor_title.setText(title + (f' · #{self._selection_id}' if editing and self._selection_id else ''))
        self.dialog.open()
        self.dialog.raise_()

    def cancel(self):
        self._closing = True
        self.reset()
        self._closing = False
        self.select_id(self._selection_id)

    def finish_save(self):
        if self.dialog.isVisible() and not self._closing:
            self.dialog.accept()

    def selected_id(self):
        row = self.table.currentRow()
        item = self.table.item(row,0) if row >= 0 else None
        return item.text() if item and self.table.selectionModel().selectedRows() else None

    def select_id(self, value):
        for row in range(self.table.rowCount()):
            item = self.table.item(row,0)
            if item and item.text() == value:
                self.table.selectRow(row)
                return

    def refresh(self):
        selection = getattr(self, '_reload_selection', self.selected_id())
        previous = self.filter.currentData()
        self.filter.blockSignals(True)
        self.filter.clear()
        self.filter.addItem('All departments', None)
        values = sorted({self.table.item(r,1).text() for r in range(self.table.rowCount()) if self.table.item(r,1)})
        for value in values:
            self.filter.addItem(value, value)
        self.filter.setCurrentIndex(max(0,self.filter.findData(previous)))
        self.filter.blockSignals(False)
        if self.table.columnCount() == self._data_columns:
            self.table.insertColumn(self._data_columns)
        self.table.setHorizontalHeaderItem(self._data_columns, QTableWidgetItem('Actions'))
        header = self.table.horizontalHeader()
        if not self._configured:
            header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
            for col in range(self._data_columns):
                self.table.setColumnWidth(col, 64 if col==0 else (250 if col==self.name_column else 140))
            self.table.setColumnWidth(self._data_columns,88)
            self.table.hideColumn(0)
            for column in {'Teacher':(6,7),'Course':(4,5,7),'Offering':(1,3)}.get(self.kind,()):
                self.table.hideColumn(column)
            if self.kind=='Offering':
                self.table.setHorizontalHeaderItem(2,QTableWidgetItem('Context'))
                self.table.setColumnWidth(2,230)
            self._configured = True
        for row in range(self.table.rowCount()):
            if self.kind=='Offering':
                batch = self.table.item(row,2)
                # Preserve the source batch text if a presentation refresh runs twice.
                original = batch.data(Qt.ItemDataRole.UserRole)
                if original is None:
                    original = batch.text()
                    batch.setData(Qt.ItemDataRole.UserRole, original)
                context = ' · '.join((self.table.item(row,1).text(), original, self.table.item(row,3).text()))
                batch.setText(context)
            name = self.table.item(row,self.name_column)
            if name:
                font = QFont(self.table.font())
                font.setWeight(QFont.Weight.DemiBold)
                name.setFont(font)
            controls = QWidget()
            controls.setStyleSheet('background: transparent;')
            layout = QHBoxLayout(controls)
            layout.setContentsMargins(4,0,4,0)
            layout.setSpacing(4)
            key = self.table.item(row,0).text()
            layout.addWidget(icon_button('edit',f'Edit {self.kind.lower()}',lambda _=False,k=key:self.edit_id(k)))
            layout.addWidget(icon_button('more',f'More {self.kind.lower()} actions',lambda _=False,k=key:self.menu(k)))
            self.table.setCellWidget(row,self._data_columns,controls)
        self.select_id(selection)
        self.apply_filter()
        self.fit_columns()
        if hasattr(self, '_reload_selection'):
            self.table.verticalScrollBar().setValue(self._reload_scroll)
            del self._reload_selection

    def capture_state(self):
        self._reload_selection = self.selected_id()
        self._reload_scroll = self.table.verticalScrollBar().value()

    def edit_id(self, key):
        self.select_id(key)
        self.edit_selected()

    def menu(self, key):
        self.select_id(key)
        menu = QMenu(self.table)
        menu.addAction(outline_icon('edit'),'Edit',self.edit_selected)
        menu.addAction(outline_icon('trash'),'Delete',self.delete)
        from PySide6.QtGui import QCursor
        menu.exec(QCursor.pos())
        menu.deleteLater()

    def apply_filter(self, *_):
        query = self.search.text().strip().casefold()
        department = self.filter.currentData()
        visible = 0
        for row in range(self.table.rowCount()):
            values = [self.table.item(row,col).text() if self.table.item(row,col) else '' for col in range(self._data_columns)]
            match = (not query or query in ' '.join(values).casefold()) and (department is None or values[1] == department)
            self.table.setRowHidden(row,not match)
            visible += int(match)
        total = self.table.rowCount()
        self.count.setText(f'{visible} of {total} {self.kind.lower()}{"s" if total != 1 else ""}')
        self.empty.setText(f'No {self.kind.lower()}s yet. Use + {self.kind} to add the first record.' if total==0 else 'No records match this search. Try another search or department.')
        self.empty.setVisible(visible==0)
        self._actions()

    def _actions(self):
        row = self.table.currentRow()
        enabled = self.selected_id() is not None and row>=0 and not self.table.isRowHidden(row)
        self.page.edit_button.setEnabled(enabled)
        self.page.delete_button.setEnabled(enabled)

    def fit_columns(self):
        if not self._configured:
            return
        other = sum(self.table.columnWidth(c) for c in range(self.table.columnCount()) if c!=self.name_column and not self.table.isColumnHidden(c))
        self.table.setColumnWidth(self.name_column,max(round(230*font_scale()),self.table.viewport().width()-other))

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.Resize:
            self.fit_columns()
        return False
