"""Logged-out Bento Welcome. Illustrations and sample data never access storage."""
from PySide6.QtCore import QEvent, QPoint, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView, QFrame, QGridLayout, QHBoxLayout, QHeaderView, QLabel,
    QSizePolicy, QStyledItemDelegate, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from config import APP_NAME, get_logo_path
from responsive_ui import COMPACT, WIDE, ResponsiveRow, WrappingLabel, font_scale, prepare_page
from styles import ACCENT, PRIMARY_BUTTON_STYLE, SECONDARY_BUTTON_STYLE, SECONDARY, TEXT
from ui_components import AppButton, outline_icon


CARD = "#14283D"
INSET = "#112438"
EDGE = "#36536B"
GAP = 16


def label(text, size=17, *, heading=False):
    widget = WrappingLabel(text)
    widget.setProperty("themeMaximumFontSize", 54)
    widget.setStyleSheet(
        f"font-size: {size}px; font-weight: {'600' if heading else '400'}; "
        f"color: {TEXT if heading else SECONDARY}; background: transparent;"
    )
    return widget


class WelcomeCard(QFrame):
    def __init__(self):
        super().__init__()
        self.setObjectName("welcomeCard")
        self.setProperty("themeMaximumRadius", 14)
        self.setStyleSheet(f"QFrame#welcomeCard {{ background: {CARD}; border: 1px solid {EDGE}; border-radius: 14px; }}")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(22, 22, 22, 22)
        self.body.setSpacing(12)

    def add_heading(self, text, icon, description=None):
        row = QHBoxLayout()
        row.setSpacing(16)
        image = QLabel()
        image.setPixmap(outline_icon(icon, "#C4D8F3").pixmap(30, 30))
        image.setFixedSize(32, 32)
        row.addWidget(image, 0, Qt.AlignmentFlag.AlignTop)
        words = QVBoxLayout()
        words.setSpacing(8)
        words.addWidget(label(text, 26, heading=True))
        if description:
            words.addWidget(label(description, 17))
        row.addLayout(words, 1)
        self.body.addLayout(row)


class WelcomeSketch(QWidget):
    """Small non-interactive Qt-painted illustrations, with no timers or data."""
    def __init__(self, kind, parent=None):
        super().__init__(parent)
        self.kind = kind
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setStyleSheet("background: transparent;")
        self._update_metrics()
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)

    def sizeHint(self):
        return QSize(176, self.minimumHeight() + 4) if self.kind != "pdf" else QSize(round(150 * font_scale()), self.minimumHeight() + 12)

    def _update_metrics(self):
        if self.kind == "pdf":
            self.setMinimumSize(round(132 * font_scale()), round(172 * font_scale()))
        else:
            self.setMinimumHeight(116)

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.Type.FontChange:
            self._update_metrics()
            self.updateGeometry()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setFont(self.font())
        painter.setPen(QPen(QColor(EDGE), 1))
        if self.kind == "schedule":
            width = min(self.width() - 4, 176)
            left, top = (self.width() - width) / 2, (self.height() - 114) / 2
            for index, color in enumerate((ACCENT, "#62A2EC", "#39C89C")):
                box = QRectF(left, top + index * 39, width, 32)
                gradient = QLinearGradient(box.topLeft(), box.topRight())
                gradient.setColorAt(0, QColor("#383B70" if index == 0 else "#263F59"))
                gradient.setColorAt(1, QColor("#2B3654"))
                painter.setBrush(gradient)
                painter.setPen(QPen(QColor("#8998C5"), 1))
                painter.drawRoundedRect(box, 7, 7)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(color))
                painter.drawRoundedRect(box.adjusted(9, 6, -width + 17, -6), 3, 3)
                painter.setBrush(QColor("#6F84A4"))
                painter.drawRoundedRect(QRectF(left + 28, box.y() + 11, width * (.54 if index != 1 else .45), 9), 3, 3)
        elif self.kind == "drag":
            width = min(self.width() - 2, 180)
            left, top = (self.width() - width) / 2, (self.height() - 110) / 2
            stack_width = (width - 20) / 2
            for column in range(2):
                x = left + column * (stack_width + 20)
                painter.setPen(QPen(QColor(EDGE), 1.2))
                painter.setBrush(QColor(INSET))
                painter.drawRoundedRect(QRectF(x, top, stack_width, 110), 9, 9)
                for row in range(3):
                    accent = row == (1 if column == 0 else 2)
                    painter.setBrush(QColor("#48419B" if accent else "#3B516C"))
                    painter.setPen(QPen(QColor("#BE9AFF"), 1.5) if accent else QPen(Qt.PenStyle.NoPen))
                    painter.drawRoundedRect(QRectF(x + 8, top + 9 + row * 32, stack_width - 16, 25), 5, 5)
        else:
            self._paint_document(painter)
        painter.end()

    @staticmethod
    def _point(x, y):
        return QPoint(round(x), round(y))

    def _paint_document(self, painter):
        scale = font_scale()
        painter.scale(scale, scale)
        font = self.font()
        font.setPixelSize(12)
        painter.setFont(font)
        width, height = 126, 162
        left, top = (self.width() / scale - width) / 2, (self.height() / scale - height) / 2
        page = QPainterPath()
        page.moveTo(left, top)
        page.lineTo(left + width - 20, top)
        page.lineTo(left + width, top + 20)
        page.lineTo(left + width, top + height)
        page.lineTo(left, top + height)
        page.closeSubpath()
        painter.setBrush(QColor("#ECF1FA"))
        painter.setPen(QPen(QColor("#D5E0F0"), 1))
        painter.drawPath(page)
        painter.drawLine(self._point(left + width - 20, top), self._point(left + width - 20, top + 20))
        painter.drawLine(self._point(left + width - 20, top + 20), self._point(left + width, top + 20))
        painter.setBrush(QColor(ACCENT))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRoundedRect(QRectF(left + 12, top + 12, 40, 23), 5, 5)
        painter.setPen(QColor(TEXT))
        painter.drawText(QRectF(left + 12, top + 12, 40, 23), Qt.AlignmentFlag.AlignCenter, "PDF")
        painter.setPen(QPen(QColor("#B2C2D8"), 4))
        for index, length in enumerate((100, 100, 82)):
            painter.drawLine(self._point(left + 12, top + 47 + index * 10), self._point(left + 12 + length, top + 47 + index * 10))
        painter.setPen(QPen(QColor("#91A6BF"), 1))
        for row in range(4):
            for column in range(4):
                painter.setBrush(QColor("#C4D0DF" if row == 0 else "#F2F5FA"))
                painter.drawRect(QRectF(left + 12 + column * 25, top + 80 + row * 10, 25, 10))
        painter.setPen(QColor("#405776"))
        painter.drawText(QRectF(left + 74, top + 135, 40, 18), Qt.AlignmentFlag.AlignRight, "A4")


class FeatureCard(WelcomeCard):
    def __init__(self, title, description, icon, sketch):
        super().__init__()
        row = QHBoxLayout()
        row.setSpacing(14)
        words = QVBoxLayout()
        words.setSpacing(8)
        image = QLabel()
        image.setPixmap(outline_icon(icon, "#C4D8F3").pixmap(30, 30))
        image.setFixedSize(32, 32)
        row.addWidget(image, 0, Qt.AlignmentFlag.AlignTop)
        words.addWidget(label(title, 25, heading=True))
        words.addWidget(label(description, 19))
        words.addStretch()
        row.addLayout(words, 1)
        self.illustration = WelcomeSketch(sketch)
        self.illustration.setMinimumWidth(0)
        self.illustration.setMaximumWidth(180)
        row.addWidget(self.illustration)
        self.body.addLayout(row)


class SampleBlockDelegate(QStyledItemDelegate):
    """Rounded class blocks inside the native, read-only sample table."""
    def paint(self, painter, option, index):
        color = index.data(Qt.ItemDataRole.UserRole)
        if not color:
            return super().paint(painter, option, index)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(option.rect, QColor(INSET))
        painter.setPen(QPen(QColor(EDGE), 1))
        painter.drawLine(option.rect.bottomLeft(), option.rect.bottomRight())
        painter.drawLine(option.rect.topRight(), option.rect.bottomRight())
        rect = QRectF(option.rect).adjusted(9, 11, -9, -11)
        painter.setBrush(QColor(color))
        painter.setPen(Qt.PenStyle.NoPen)
        text = index.data()
        if text.startswith("Lab"):
            gap = 8
            height = (rect.height() - gap) / 2
            first_slot = QRectF(rect.x(), rect.y(), rect.width(), height)
            second_slot = QRectF(rect.x(), rect.y() + height + gap, rect.width(), height)
            painter.drawRoundedRect(first_slot, 5, 5)
            painter.drawRoundedRect(second_slot, 5, 5)
            painter.setPen(QPen(QColor(color), 2))
            painter.drawLine(QPointF(first_slot.center().x(), first_slot.bottom()),
                             QPointF(second_slot.center().x(), second_slot.top()))
            rect = first_slot
            text = "Lab"
        else:
            painter.drawRoundedRect(rect, 5, 5)
            text = text.replace(" ", "")
        font = option.font
        font.setPointSizeF(max(8, font.pointSizeF() - 2))
        painter.setFont(font)
        if painter.fontMetrics().horizontalAdvance(text) <= rect.width() - 4:
            painter.setPen(QColor(TEXT))
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)
        painter.restore()

class SampleTimetable(QTableWidget):
    """Fixed illustrative cells only. No scheduling services or database reads."""
    TIMES = ("09:00–10:00", "10:00–11:00", "11:00–12:00")
    CELLS = ((0, 1, "CSE 2201"), (0, 3, "MATH 2201"), (0, 5, "CSE 2201"),
             (1, 1, "CSE 2201"), (1, 4, "MATH 2201"),
             (2, 2, "CSE 2201"), (2, 3, "MATH 2201"), (2, 4, "CSE 2201"))

    def __init__(self):
        super().__init__(3, 6)
        self.setProperty("welcomeSample", True)
        self.setProperty("directory", True)  # Preserve wrapping and our per-column sizes.
        self.setHorizontalHeaderLabels(("Time", "Sun", "Mon", "Tue", "Wed", "Thu"))
        self.verticalHeader().hide()
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.setDragEnabled(False)
        self.setAcceptDrops(False)
        self.setWordWrap(True)
        self.setShowGrid(False)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setStyleSheet(f"""
            QTableWidget {{ background: {INSET}; border: 1px solid {EDGE}; border-radius: 8px; color: {SECONDARY}; font-size: 14px; }}
            QHeaderView::section {{ background: {INSET}; border: none; border-bottom: 1px solid {EDGE}; border-right: 1px solid {EDGE}; color: {TEXT}; padding: 9px 2px; font-size: 14px; font-weight: 600; }}
            QTableWidget::item {{ border-right: 1px solid {EDGE}; border-bottom: 1px solid {EDGE}; padding: 5px 2px; }}
        """)
        for row, time in enumerate(self.TIMES):
            for column in range(6):
                item = QTableWidgetItem(time if column == 0 else "—")
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.setItem(row, column, item)
        for row, column, text in self.CELLS:
            self.item(row, column).setText(text)
            self.item(row, column).setToolTip(text)
            self.item(row, column).setData(Qt.ItemDataRole.UserRole,
                "#55B994" if (row, column) in ((0, 5), (2, 4)) else "#7780CF" if column in (1, 4) else "#547BCB")
        self.setSpan(0, 2, 2, 1)
        self.item(0, 2).setText("Lab\n2 slots")
        self.item(0, 2).setToolTip("Lab · 2 consecutive slots")
        self.item(0, 2).setData(Qt.ItemDataRole.UserRole, "#547BCB")
        self.setItemDelegate(SampleBlockDelegate(self))
        self.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)

    def update_metrics(self):
        metrics = self.fontMetrics()
        self.setTextElideMode(Qt.TextElideMode.ElideNone)
        self.horizontalHeader().setMinimumSectionSize(max(56, metrics.horizontalAdvance("MATH") + 20))
        self.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        self.setColumnWidth(0, max(metrics.horizontalAdvance(time) for time in self.TIMES) + 14)
        row_height = max(52, metrics.lineSpacing() * 2 + 14)
        self.verticalHeader().setDefaultSectionSize(row_height)
        self.setMinimumHeight(self.horizontalHeader().sizeHint().height() + row_height * 3 + 18)
        self.setMaximumHeight(self.minimumHeight())

    def showEvent(self, event):
        super().showEvent(event)
        self.update_metrics()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.Type.FontChange:
            self.update_metrics()


class BentoWelcomePage(QWidget):
    auth_requested = Signal(int)  # Existing Teacher Portal login (0) / registration (1).

    def __init__(self):
        super().__init__()
        self.mode = None
        self._reflow_timer = QTimer(self)
        self._reflow_timer.setSingleShot(True)
        self._reflow_timer.timeout.connect(self._reflow)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(GAP)
        header = QVBoxLayout()
        header.setSpacing(6)
        header.addWidget(label(f"Welcome to {APP_NAME}", 44, heading=True))
        header.addWidget(label("Your university routine manager for a conflict-free teaching week.", 19))
        root.addLayout(header)
        root.addSpacing(12)
        self.hero = self._hero()
        self.smart = FeatureCard("Smart scheduling", "Automatically generate conflict-free routines for your department.", "calendar", "schedule")
        self.drag = FeatureCard("Drag, drop, done.", "Easily adjust your routine with an intuitive drag-and-drop editor.", "drag", "drag")
        self.sample = WelcomeCard()
        self.sample.add_heading("Sample timetable", "calendar", "A simple preview of a generated routine (Sample only).")
        self.sample_table = SampleTimetable()
        self.sample.body.addWidget(self.sample_table)
        self.labs = self._labs()
        self.pdf = WelcomeCard()
        self.pdf.add_heading("Ready to share", "file", "Export a clean, print-ready routine as an A4 PDF.")
        self.pdf.body.addWidget(WelcomeSketch("pdf"), 1)
        top_section = QWidget()
        bottom_section = QWidget()
        self.top = QGridLayout(top_section)
        self.bottom = QGridLayout(bottom_section)
        self.feature_column = QWidget()
        self.feature_column.setStyleSheet("background: transparent;")
        self.features = QVBoxLayout(self.feature_column)
        self.features.setContentsMargins(0, 0, 0, 0)
        self.features.setSpacing(GAP)
        for grid in (self.top, self.bottom):
            grid.setSpacing(GAP)
            grid.setContentsMargins(0, 0, 0, 0)
        root.addWidget(top_section)
        root.addWidget(bottom_section)
        divider = QFrame()
        divider.setFixedHeight(1)
        divider.setStyleSheet(f"background: {EDGE}; border: none;")
        root.addWidget(divider)
        supporting = QHBoxLayout()
        icon = QLabel()
        icon.setFixedSize(28, 28)
        icon.setPixmap(outline_icon("user", "#C4D8F3").pixmap(26, 26))
        supporting.addWidget(icon)
        supporting.addWidget(label("Sign in to view your personal teaching dashboard.", 17), 1)
        root.addLayout(supporting)
        root.addStretch()
        self._reflow()
        prepare_page(self)
        self.sample_table.update_metrics()
        QWidget.setTabOrder(self.sign_in_button, self.create_account_button)

    def _hero(self):
        card = WelcomeCard()
        card.body.setContentsMargins(32, 28, 32, 28)
        card.body.setSpacing(18)
        brand = QHBoxLayout()
        brand.setSpacing(22)
        self.logo = QLabel()
        self.logo.setFixedSize(86, 86)
        self.logo.setAccessibleName(f"{APP_NAME} logo")
        path = get_logo_path("dark")
        if path.exists():
            ratio = self.devicePixelRatioF()
            pixmap = QPixmap(str(path)).scaled(round(86 * ratio), round(86 * ratio),
                Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            pixmap.setDevicePixelRatio(ratio)
            self.logo.setPixmap(pixmap)
        else:
            self.logo.setText(APP_NAME)
            self.logo.setWordWrap(True)
        brand.addWidget(self.logo)
        category = label("University Routine &\nSchedule Manager", 17)
        category.setProperty("badge", True)
        category.setStyleSheet(f"color: #D6DBFF; background: #20233F; border: 1px solid {ACCENT}; border-radius: 14px; padding: 8px 18px; font-size: 17px;")
        brand.addWidget(category, 0, Qt.AlignmentFlag.AlignVCenter)
        brand.addStretch(1)
        card.body.addLayout(brand)
        card.body.addWidget(label("A clearer week starts here.", 52, heading=True))
        card.body.addWidget(label("SSTU Prohor helps university departments organize batches, courses, "
                                  "teachers, and classrooms and automatically generates conflict-free "
                                  "class routines with flexible editing and export options.", 18))
        self.hero_actions = QWidget()
        self.hero_actions.setObjectName('welcomeActions')
        self.hero_actions.setStyleSheet('QWidget#welcomeActions { background: transparent; border: none; }')
        self.hero_actions.setMaximumWidth(500)
        actions = ResponsiveRow(self.hero_actions, breakpoint=500)
        actions.setSpacing(20)
        self.sign_in_button = AppButton("Sign in →")
        self.sign_in_button.setIcon(outline_icon("lock", TEXT))
        self.sign_in_button.setIconSize(QSize(23, 23))
        self.sign_in_button.setStyleSheet(PRIMARY_BUTTON_STYLE.replace("font-size: 13px", "font-size: 18px").replace("padding: 9px 16px", "padding: 12px 20px"))
        self.sign_in_button.setMinimumHeight(50)
        self.sign_in_button.setAccessibleName("Sign in")
        self.sign_in_button.clicked.connect(lambda: self.auth_requested.emit(0))
        self.create_account_button = AppButton("Create account")
        self.create_account_button.setIcon(outline_icon("user-plus", "#C4D8F3"))
        self.create_account_button.setIconSize(QSize(23, 23))
        self.create_account_button.setStyleSheet(SECONDARY_BUTTON_STYLE.replace(SECONDARY, TEXT).replace("font-size: 13px", "font-size: 18px").replace("padding: 9px 16px", "padding: 12px 20px"))
        self.create_account_button.setMinimumHeight(50)
        self.create_account_button.setAccessibleName("Create account")
        self.create_account_button.clicked.connect(lambda: self.auth_requested.emit(1))
        actions.addWidget(self.sign_in_button, 1)
        actions.addWidget(self.create_account_button, 1)
        card.body.addWidget(self.hero_actions)
        card.body.addStretch()
        return card

    def _labs(self):
        card = WelcomeCard()
        card.add_heading("Theory & labs", "layers", "Keep class types consistent with simple, flexible rules (e.g., consecutive lab slots).")
        pair = QWidget()
        pair.setStyleSheet("background: transparent;")
        pair_layout = QVBoxLayout(pair)
        pair_layout.setContentsMargins(0, 0, 0, 0)
        pair_layout.setContentsMargins(28, 12, 20, 0)
        pair_layout.setSpacing(8)
        for index, text in enumerate(("Lab · Slot 1", "Lab · Slot 2")):
            block = label(text, 16)
            block.setProperty("badge", True)
            block.setStyleSheet(f"color: {TEXT}; background: #30355E; border: 1px solid #9294D8; border-left: 7px solid #BD90F4; border-radius: 8px; padding: 11px 14px; font-size: 16px;")
            pair_layout.addWidget(block)
            if index == 0:
                connector = QFrame()
                connector.setFixedSize(2, 2)
                connector.setStyleSheet("background: #BD90F4; border: none;")
                pair_layout.addWidget(connector, 0, Qt.AlignmentFlag.AlignHCenter)
        card.body.addWidget(pair)
        card.body.addStretch()
        return card

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._reflow_timer.start(0)

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.Type.FontChange and hasattr(self, "top"):
            self._reflow_timer.start(0)

    def _reflow(self):
        width = self.width()
        mode = "wide" if width >= WIDE * font_scale() else "medium" if width >= COMPACT * font_scale() else "narrow"
        feature_width = (width - GAP) * .44 if mode == "wide" else (width - GAP) / 2 if mode == "medium" else width
        for card in (self.smart, self.drag):
            card.illustration.setMaximumWidth(180 if feature_width >= 460 * font_scale() else 0)
        self.hero_actions.setMaximumWidth(round(500 * font_scale()))
        if mode == self.mode:
            self._invalidate_sections()
            return
        self.mode = mode
        while self.features.count():
            self.features.takeAt(0)
        for grid in (self.top, self.bottom):
            while grid.count():
                grid.takeAt(0)
            for index in range(3):
                grid.setColumnStretch(index, 0)
                grid.setRowStretch(index, 0)
        if mode == "wide":
            self.top.addWidget(self.hero, 0, 0)
            self.features.addWidget(self.smart, 1)
            self.features.addWidget(self.drag, 1)
            self.top.addWidget(self.feature_column, 0, 1)
            self.feature_column.show()
            self.top.setColumnStretch(0, 56)
            self.top.setColumnStretch(1, 44)
            for column, (card, stretch) in enumerate(((self.sample, 48), (self.labs, 26), (self.pdf, 26))):
                self.bottom.addWidget(card, 0, column)
                self.bottom.setColumnStretch(column, stretch)
        elif mode == "medium":
            self.feature_column.hide()
            self.top.addWidget(self.hero, 0, 0, 1, 2)
            self.top.addWidget(self.smart, 1, 0)
            self.top.addWidget(self.drag, 1, 1)
            self.bottom.addWidget(self.sample, 0, 0, 1, 2)
            self.bottom.addWidget(self.labs, 1, 0)
            self.bottom.addWidget(self.pdf, 1, 1)
            for grid in (self.top, self.bottom):
                grid.setColumnStretch(0, 1)
                grid.setColumnStretch(1, 1)
        else:
            self.feature_column.hide()
            for row, card in enumerate((self.hero, self.smart, self.drag)):
                self.top.addWidget(card, row, 0)
            for row, card in enumerate((self.sample, self.labs, self.pdf)):
                self.bottom.addWidget(card, row, 0)
            self.top.setColumnStretch(0, 1)
            self.bottom.setColumnStretch(0, 1)
        self._invalidate_sections()

    def _invalidate_sections(self):
        # Inform the scroll area of height-for-width changes after reflow.
        self.features.invalidate()
        self.feature_column.updateGeometry()
        for grid in (self.top, self.bottom):
            grid.invalidate()
            grid.parentWidget().updateGeometry()
        self.layout().invalidate()
        self.updateGeometry()
