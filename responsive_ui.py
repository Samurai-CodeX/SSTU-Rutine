"""Shared Qt layouts for content-width reflow without recreating widgets.

Breakpoints are logical pixels at the default font size and grow with the OS
font. Layout geometry is the only work done on resize; data and focus stay put.
"""

import re
from styles import theme_stylesheet

from PySide6.QtCore import QEvent, QObject, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QFrame,
    QLayout, QLabel, QScrollArea, QSizePolicy, QStackedLayout,
    QStyledItemDelegate, QTableWidget, QToolTip, QVBoxLayout, QWidget, QWidgetItem,
)

COMPACT = 600
MEDIUM = 840
WIDE = 1120
_base_font_points = None


def font_scale():
    global _base_font_points
    app = QApplication.instance()
    if not app:
        return 1.0
    if _base_font_points is None:
        _base_font_points = max(1.0, app.font().pointSizeF())
    return max(1.0, app.font().pointSizeF() / _base_font_points)


class ResponsiveRow(QLayout):
    """A native layout row that becomes a column when its contents need space."""

    def __init__(self, parent=None, *, breakpoint=COMPACT):
        super().__init__(parent)
        self.breakpoint = breakpoint
        self._items = []
        self._stretches = []
        self.setContentsMargins(0, 0, 0, 0)
        self.setSpacing(10)

    def addItem(self, item):
        self._items.append(item)
        self._stretches.append(0)
        self.invalidate()

    def addWidget(self, widget, stretch=0, alignment=Qt.AlignmentFlag(0)):
        self.addChildWidget(widget)
        item = QWidgetItem(widget)
        item.setAlignment(alignment)
        self.addItem(item)
        self._stretches[-1] = stretch

    def addLayout(self, layout, stretch=0):
        self.addChildLayout(layout)
        self.addItem(layout)
        self._stretches[-1] = stretch

    def addStretch(self, stretch=1):
        # Space is distributed among growing children. No empty rows on reflow.
        pass

    def addSpacing(self, spacing):
        self.setSpacing(max(self.spacing(), spacing))

    def setStretch(self, index, stretch):
        self._stretches[index] = stretch
        self.invalidate()

    def count(self):
        return len(self._items)

    def itemAt(self, index):
        return self._items[index] if 0 <= index < self.count() else None

    def takeAt(self, index):
        if 0 <= index < self.count():
            self._stretches.pop(index)
            item = self._items.pop(index)
            self.invalidate()
            return item
        return None

    def expandingDirections(self):
        directions = Qt.Orientation.Horizontal
        if any(item.expandingDirections() & Qt.Orientation.Vertical for item, _ in self._visible()):
            directions |= Qt.Orientation.Vertical
        return directions

    def hasHeightForWidth(self):
        return True

    def _visible(self):
        return [(item, self._stretches[i]) for i, item in enumerate(self._items)
                if not item.isEmpty()]

    def _stacked(self, width, items):
        needed = sum(item.minimumSize().width() for item, _ in items)
        needed += max(0, len(items) - 1) * self.spacing()
        return width < max(round(self.breakpoint * font_scale()), needed)

    def _widths(self, width, items):
        space = max(0, width - max(0, len(items) - 1) * self.spacing())
        widths = [item.minimumSize().width() for item, _ in items]
        # Explicit stretch factors determine the growing columns' proportions.
        # Using their changing size hints here feeds a chart's previous geometry
        # back into its next allocation and makes it crowd out adjacent cards.
        explicit = any(stretch for _, stretch in items)
        weights = [stretch if explicit else int(bool(item.expandingDirections() & Qt.Orientation.Horizontal))
                   for item, stretch in items]
        extra = max(0, space - sum(widths))
        wants = [0 if weight else max(0, item.sizeHint().width() - w)
                 for (item, _), w, weight in zip(items, widths, weights)]
        wanted = sum(wants)
        allocation = min(extra, wanted)
        if wanted:
            widths = [w + int(allocation * want / wanted) for w, want in zip(widths, wants)]
        pending = [i for i, weight in enumerate(weights) if weight]
        remaining = space - sum(w for i, w in enumerate(widths) if not weights[i])
        while pending:
            total = sum(weights[i] for i in pending)
            constrained = [i for i in pending if widths[i] > remaining * weights[i] / total]
            if not constrained:
                for i in pending:
                    widths[i] = int(remaining * weights[i] / total)
                break
            for i in constrained:
                remaining -= widths[i]
                pending.remove(i)
        return widths

    @staticmethod
    def _height(item, width):
        height = item.heightForWidth(width) if item.hasHeightForWidth() else item.sizeHint().height()
        return max(item.minimumSize().height(), height)

    def _measure(self, width):
        items = self._visible()
        margins = self.contentsMargins()
        inner = max(0, width - margins.left() - margins.right())
        if self._stacked(inner, items):
            height = sum(self._height(item, inner) for item, _ in items)
            height += max(0, len(items) - 1) * self.spacing()
        else:
            height = max((self._height(item, w) for (item, _), w in
                          zip(items, self._widths(inner, items))), default=0)
        return height + margins.top() + margins.bottom()

    def heightForWidth(self, width):
        return self._measure(width)

    def minimumSize(self):
        items = self._visible()
        margins = self.contentsMargins()
        return QSize(max((i.minimumSize().width() for i, _ in items), default=0)
                     + margins.left() + margins.right(),
                     max((i.minimumSize().height() for i, _ in items), default=0)
                     + margins.top() + margins.bottom())

    def sizeHint(self):
        width = sum(i.sizeHint().width() for i, _ in self._visible())
        width += max(0, len(self._visible()) - 1) * self.spacing()
        margins = self.contentsMargins()
        width += margins.left() + margins.right()
        return QSize(width, self._measure(width))

    def setGeometry(self, rect):
        super().setGeometry(rect)
        margins = self.contentsMargins()
        inner = rect.adjusted(margins.left(), margins.top(), -margins.right(), -margins.bottom())
        items = self._visible()
        stacked = self._stacked(inner.width(), items)
        widths = [inner.width()] * len(items) if stacked else self._widths(inner.width(), items)
        heights = [self._height(item, width) for (item, _), width in zip(items, widths)]
        extra = max(0, inner.height() - sum(heights) - max(0, len(items) - 1) * self.spacing())
        growers = [i for i, (item, _) in enumerate(items)
                   if item.expandingDirections() & Qt.Orientation.Vertical]
        if stacked and growers:
            for i in growers:
                heights[i] += extra // len(growers)
        x, y = inner.x(), inner.y()
        for (item, _), width, height in zip(items, widths, heights):
            if not stacked and item.expandingDirections() & Qt.Orientation.Vertical:
                height = max(height, inner.height())
            item.setGeometry(QRect(x, y, width, height))
            if stacked:
                y += height + self.spacing()
            else:
                x += width + self.spacing()


class CardLayout(ResponsiveRow):
    """Equal-width wrapping cards, with one to max_columns columns."""

    def __init__(self, parent=None, *, card_width=220, max_columns=4):
        super().__init__(parent)
        self.card_width = card_width
        self.max_columns = max_columns

    def insertWidget(self, index, widget):
        self.addWidget(widget)
        item = self._items.pop()
        self._stretches.pop()
        self._items.insert(index, item)
        self._stretches.insert(index, 1)
        self.invalidate()

    def _rows(self, width):
        items = self._visible()
        required = max(self.card_width * font_scale(),
                       max((item.minimumSize().width() for item, _ in items), default=0))
        columns = max(1, min(self.max_columns,
                            int((width + self.spacing()) / (required + self.spacing()))))
        cell_width = max(0, (width - (columns - 1) * self.spacing()) // columns)
        rows = [items[i:i + columns] for i in range(0, len(items), columns)]
        return cell_width, rows

    def _measure(self, width):
        margins = self.contentsMargins()
        cell_width, rows = self._rows(max(0, width - margins.left() - margins.right()))
        height = sum(max(self._height(item, cell_width) for item, _ in row) for row in rows)
        return height + max(0, len(rows) - 1) * self.spacing() + margins.top() + margins.bottom()

    def setGeometry(self, rect):
        QLayout.setGeometry(self, rect)
        margins = self.contentsMargins()
        width, rows = self._rows(max(0, rect.width() - margins.left() - margins.right()))
        y = rect.y() + margins.top()
        for row in rows:
            height = max(self._height(item, width) for item, _ in row)
            x = rect.x() + margins.left()
            for item, _ in row:
                item.setGeometry(QRect(x, y, width, height))
                x += width + self.spacing()
            y += height + self.spacing()


class _ContentStackLayout(QStackedLayout):
    """Measure the active page, including native layout height-for-width calls."""

    def minimumSize(self):
        return QSize(0, 0)

    def sizeHint(self):
        widget = self.currentWidget()
        return widget.sizeHint() if widget else QSize(0, 0)

    def hasHeightForWidth(self):
        widget = self.currentWidget()
        return bool(widget and widget.hasHeightForWidth())

    def heightForWidth(self, width):
        widget = self.currentWidget()
        if widget and widget.hasHeightForWidth():
            return widget.heightForWidth(width)
        return self.sizeHint().height()


class ContentStack(QWidget):
    """Native stacked pages whose hidden forms do not reserve visible space."""

    currentChanged = Signal(int)
    widgetRemoved = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._stack = _ContentStackLayout(self)
        self._stack.setContentsMargins(0, 0, 0, 0)
        self._stack.currentChanged.connect(self.currentChanged.emit)
        self._stack.widgetRemoved.connect(self.widgetRemoved.emit)

    def minimumSizeHint(self):
        return QSize(0, 0)

    def addWidget(self, widget):
        return self._stack.addWidget(widget)

    def insertWidget(self, index, widget):
        return self._stack.insertWidget(index, widget)

    def removeWidget(self, widget):
        self._stack.removeWidget(widget)

    def count(self):
        return self._stack.count()

    def currentIndex(self):
        return self._stack.currentIndex()

    def currentWidget(self):
        return self._stack.currentWidget()

    def indexOf(self, widget):
        return self._stack.indexOf(widget)

    def widget(self, index):
        return self._stack.widget(index)

    def setCurrentIndex(self, index):
        self._stack.setCurrentIndex(index)
        self.updateGeometry()

    def setCurrentWidget(self, widget):
        self.setCurrentIndex(self.indexOf(widget))


class DragScrollArea(QScrollArea):
    """Allow a shelf card to reach the grid above it in the stacked workspace."""

    def __init__(self):
        super().__init__()
        self.setAcceptDrops(True)
        self._drag_delta = 0
        self._drag_timer = QTimer(self)
        self._drag_timer.setInterval(45)
        self._drag_timer.timeout.connect(self._scroll_drag)

    def track_drag(self, position):
        edge = round(36 * font_scale())
        self._drag_delta = (-1 if position.y() < edge else
                            1 if position.y() > self.viewport().height() - edge else 0)
        if self._drag_delta:
            if not self._drag_timer.isActive():
                self._drag_timer.start()
        else:
            self._drag_timer.stop()

    def _scroll_drag(self):
        bar = self.verticalScrollBar()
        previous = bar.value()
        bar.setValue(previous + self._drag_delta * self.fontMetrics().height())
        if previous == bar.value():
            self._drag_timer.stop()

    def dragEnterEvent(self, event):
        if event.mimeData().hasFormat("application/x-routine-session"):
            event.acceptProposedAction()

    def dragMoveEvent(self, event):
        if event.mimeData().hasFormat("application/x-routine-session"):
            event.acceptProposedAction()

    def dragLeaveEvent(self, event):
        self._drag_timer.stop()
        super().dragLeaveEvent(event)

    def dropEvent(self, event):
        self._drag_timer.stop()
        # Only the timetable can commit a drop, using its existing validation.
        event.ignore()


def scroll_page(page, *, drag_scroll=False):
    scroll = DragScrollArea() if drag_scroll else QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QFrame.Shape.NoFrame)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
    page.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
    page.setMinimumWidth(0)
    if page.layout():
        page.layout().setSizeConstraint(QLayout.SizeConstraint.SetMinAndMaxSize)
    scroll.setWidget(page)
    return scroll


class ElidedLabel(QLabel):
    def __init__(self, text="", parent=None):
        super().__init__(parent)
        self._full_text = ""
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setText(text)

    def setText(self, text):
        self._full_text = text
        self.setToolTip(text)
        self._elide()

    def _elide(self):
        QLabel.setText(self, self.fontMetrics().elidedText(
            self._full_text, Qt.TextElideMode.ElideRight, max(0, self.contentsRect().width())))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._elide()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.Type.FontChange:
            self._elide()


class WrappingLabel(QLabel):
    """Plain text with break opportunities for long names and identifiers too."""

    def __init__(self, text="", parent=None):
        super().__init__(parent)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setWordWrap(True)
        self.setText(text)

    def setText(self, text):
        self._full_text = text
        self.setToolTip(text)
        # QLabel's WordWrap otherwise gives an unbroken identifier an enormous
        # minimum width. Zero-width spaces affect presentation, never stored data.
        display = re.sub(r"\S{17,}", lambda match: "\u200b".join(match[0]), text)
        super().setText(display)

    def text(self):
        return self._full_text


class _TableTooltipDelegate(QStyledItemDelegate):
    def helpEvent(self, event, view, option, index):
        if event.type() == QEvent.Type.ToolTip and index.isValid():
            text = index.data(Qt.ItemDataRole.ToolTipRole) or index.data(Qt.ItemDataRole.DisplayRole)
            if text:
                QToolTip.showText(event.globalPos(), str(text), view)
                return True
        return super().helpEvent(event, view, option, index)


def prepare_page(page):
    """Apply shared sizing rules once; never called from resize handlers."""
    scale_fonts(page)
    for form in page.findChildren(QFormLayout):
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    for box in page.findChildren(QDialogButtonBox):
        if box.orientation() != Qt.Orientation.Horizontal:
            continue
        cancel = box.button(QDialogButtonBox.StandardButton.Cancel)
        primary = box.button(QDialogButtonBox.StandardButton.Save) or box.button(QDialogButtonBox.StandardButton.Ok)
        if cancel is not None and primary is not None:
            footer = box.layout()
            while footer.count():
                footer.takeAt(0)
            footer.addStretch()
            for button in box.buttons():
                if button not in (cancel,primary):
                    footer.addWidget(button)
            footer.addWidget(cancel)
            footer.addWidget(primary)
    for label in page.findChildren(QLabel):
        if not isinstance(label, ElidedLabel) and label.minimumWidth() != label.maximumWidth():
            label.setWordWrap(True)
            label.setMinimumWidth(0)
    for combo in page.findChildren(QComboBox):
        combo.setMinimumWidth(0)
        combo.setMinimumContentsLength(12)
        combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        if not combo.property("responsiveTooltip"):
            combo.currentTextChanged.connect(combo.setToolTip)
            combo.setProperty("responsiveTooltip", True)
        combo.setToolTip(combo.currentText())
    for table in page.findChildren(QTableWidget):
        table.setMinimumWidth(0)
        table.setMinimumHeight(max(table.minimumHeight(), 180))
        table.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        table.setTextElideMode(Qt.TextElideMode.ElideRight)
        table.setHorizontalScrollMode(QTableWidget.ScrollMode.ScrollPerPixel)
        if not table.property("timetable") and not table.property("directory"):
            table.setWordWrap(False)
            table.setItemDelegate(_TableTooltipDelegate(table))
        update_table_metrics(table)


def update_table_metrics(table):
    if table.property("welcomeSample"):
        table.update_metrics()
        return
    header = table.horizontalHeader()
    header.setMinimumSectionSize(round((160 if table.property("timetable") else 96) * font_scale()))
    header.setMaximumSectionSize(round(480 * font_scale()))
    table.verticalHeader().setMinimumSectionSize(table.fontMetrics().height() + 16)
    original = table.property("responsiveRowHeight")
    if original is None:
        original = table.verticalHeader().defaultSectionSize()
        table.setProperty("responsiveRowHeight", original)
    table.verticalHeader().setDefaultSectionSize(max(
        round(original * font_scale()), table.fontMetrics().height() + 20))


def scale_fonts(root):
    """Retain the theme's type hierarchy relative to the system/application font."""
    for obj in [root, *root.findChildren(QWidget)]:
        _scale_style(obj)


def _scale_style(obj):
    base = QApplication.instance().font().pointSizeF()
    style = obj.styleSheet()
    previous = obj.property("responsiveScaledStyle")
    source = obj.property("responsiveSourceStyle") if style == previous else style
    if not source:
        return
    themed = theme_stylesheet(source,
                             max_font_size=obj.property("themeMaximumFontSize") or 28,
                             max_radius=obj.property("themeMaximumRadius") or 12)
    if isinstance(obj, QLabel) and not obj.property("badge") and "border-radius" not in themed:
        themed = re.sub(r"background(?:-color)?:[^;{}]+;", "background: transparent;", themed)
    scaled = re.sub(r"font-size:\s*(\d+(?:\.\d+)?)px", lambda m:
                    f"font-size: {base * float(m[1]) / 13:.2f}pt", themed)
    obj.setProperty("responsiveSourceStyle", source)
    obj.setProperty("responsiveScaledStyle", scaled)
    if style != scaled:
        obj.setStyleSheet(scaled)
    manager = getattr(QApplication.instance(), "_theme_manager", None)
    if manager and isinstance(obj, QAbstractButton):
        manager.refresh_button_icon(obj)


def fit_dialog(dialog):
    screen = dialog.screen() or QApplication.primaryScreen()
    available = screen.availableGeometry()
    if isinstance(dialog, QDialog):
        available = available.adjusted(12, 36, -12, -12)
        dialog.setMinimumSize(0, 0)
        dialog.setMaximumSize(available.size())
    dialog.resize(min(dialog.width(), available.width()), min(dialog.height(), available.height()))
    position = dialog.pos()
    dialog.move(max(available.left(), min(position.x(), available.right() - dialog.width())),
                max(available.top(), min(position.y(), available.bottom() - dialog.height())))


class ResponsiveDialog(QDialog):
    scroll_body = True

    def showEvent(self, event):
        if not getattr(self, "_responsive_ready", False):
            self._responsive_ready = True
            layout = self.layout()
            if self.scroll_body and layout is not None:
                body = QWidget()
                body_layout = QVBoxLayout(body)
                body_layout.setContentsMargins(0, 0, 0, 0)
                actions = []
                while layout.count():
                    item = layout.takeAt(0)
                    if isinstance(item.widget(), QDialogButtonBox):
                        actions.append(item.widget())
                    elif item.widget() is not None:
                        body_layout.addWidget(item.widget())
                    elif item.layout() is not None:
                        child_layout = item.layout()
                        child_layout.setParent(None)
                        body_layout.addLayout(child_layout)
                    else:
                        body_layout.addItem(item)
                layout.addWidget(scroll_page(body), 1)
                for action in actions:
                    layout.addWidget(action)
            prepare_page(self)
        fit_dialog(self)
        super().showEvent(event)


class _ResponsiveApplication(QObject):
    fonts_changed = Signal()

    def eventFilter(self, watched, event):
        kind = event.type()
        if kind in (QEvent.Type.DragEnter, QEvent.Type.DragMove) and isinstance(watched, QWidget):
            if event.mimeData().hasFormat("application/x-routine-session"):
                ancestor = watched
                while ancestor is not None:
                    if isinstance(ancestor, DragScrollArea):
                        ancestor.track_drag(watched.mapTo(ancestor.viewport(), event.position().toPoint()))
                    ancestor = ancestor.parentWidget()
        elif kind in (QEvent.Type.Drop, QEvent.Type.DragLeave):
            for window in QApplication.topLevelWidgets():
                for scroll in window.findChildren(DragScrollArea):
                    scroll._drag_timer.stop()
        elif kind == QEvent.Type.Show and isinstance(watched, QWidget):
            if isinstance(watched, QDialog) and not isinstance(watched, ResponsiveDialog):
                prepare_page(watched)
                fit_dialog(watched)
        elif kind == QEvent.Type.StyleChange and isinstance(watched, QWidget):
            # Include styles set by authentication/status updates after construction.
            _scale_style(watched)
        elif kind == QEvent.Type.ApplicationFontChange and watched is QApplication.instance():
            QTimer.singleShot(0, self.refresh_fonts)
        return False

    def refresh_fonts(self):
        app = QApplication.instance()
        scale_fonts(app)
        for window in app.topLevelWidgets():
            scale_fonts(window)
            for table in window.findChildren(QTableWidget):
                update_table_metrics(table)
            for layout in window.findChildren(QLayout):
                layout.invalidate()
        self.fonts_changed.emit()


def install_responsive_ui():
    app = QApplication.instance()
    if not hasattr(app, "_responsive_ui"):
        font_scale()
        app._responsive_ui = _ResponsiveApplication(app)
        app.installEventFilter(app._responsive_ui)
        scale_fonts(app)
