import json
from typing import Optional

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QCursor,
    QDrag,
    QFont,
    QPainter,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QHeaderView,
    QLabel,
    QMenu,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from routine_entry_service import WORKING_DAYS, get_current_slots
from responsive_ui import prepare_page

from styles import TABLE_STYLE

MIME_TYPE = "application/x-routine-session"


class DragDropTableWidget(QTableWidget):
    session_moved = Signal(str, int, str, int)  # src_day, src_slot, dst_day, dst_slot
    offering_dropped = Signal(int, str, int)  # offering_id, dst_day, dst_slot
    cell_right_clicked = Signal(str, int, bool)  # day, slot, is_occupied
    unschedule_requested = Signal(str, int)  # day, slot
    edit_requested = Signal(str, int)  # day, slot

    def __init__(self, parent_grid, parent=None):
        super().__init__(parent)
        self.parent_grid = parent_grid
        self.drag_start_pos: Optional[QPoint] = None
        self.drag_cell_data: Optional[dict] = None

        self.setAcceptDrops(True)
        self.viewport().setAcceptDrops(True)
        self.setDragEnabled(True)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.drag_start_pos = event.position().toPoint()
            row = self.rowAt(self.drag_start_pos.y())
            col = self.columnAt(self.drag_start_pos.x())
            if 0 <= row < len(WORKING_DAYS) and 0 <= col < len(self.parent_grid.slots):
                item = self.item(row, col)
                if item:
                    data = item.data(Qt.ItemDataRole.UserRole)
                    if data and isinstance(data, dict) and data.get("is_occupied"):
                        self.drag_cell_data = data
                    else:
                        self.drag_cell_data = None
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if not (event.buttons() & Qt.MouseButton.LeftButton):
            super().mouseMoveEvent(event)
            return

        if not self.drag_start_pos or not self.drag_cell_data:
            super().mouseMoveEvent(event)
            return

        if (
            event.position().toPoint() - self.drag_start_pos
        ).manhattanLength() < QApplication.startDragDistance():
            super().mouseMoveEvent(event)
            return

        # Initiate drag
        drag = QDrag(self)
        mime = self.createMimeDataFromCell(self.drag_cell_data)
        drag.setMimeData(mime)

        pixmap = self.renderDragCard(self.drag_cell_data)
        drag.setPixmap(pixmap)
        logical_size = pixmap.deviceIndependentSize()
        drag.setHotSpot(QPoint(round(logical_size.width() / 2), round(logical_size.height() / 2)))

        drag.exec(Qt.DropAction.MoveAction)
        self.drag_cell_data = None
        self.drag_start_pos = None

    def createMimeDataFromCell(self, cell_data: dict):
        from PySide6.QtCore import QMimeData

        mime = QMimeData()
        payload = json.dumps({
            "source": "grid",
            "day": cell_data.get("day"),
            "slot_number": cell_data.get("slot_number"),
            "course_code": cell_data.get("course_code"),
            "short_name": cell_data.get("short_name", ""),
            "consecutive": cell_data.get("consecutive", 1),
        }).encode("utf-8")
        mime.setData(MIME_TYPE, payload)
        return mime

    def renderDragCard(self, cell_data: dict) -> QPixmap:
        width = 170
        height = 65
        ratio = self.devicePixelRatioF()
        pixmap = QPixmap(round(width * ratio), round(height * ratio))
        pixmap.setDevicePixelRatio(ratio)
        pixmap.fill(Qt.GlobalColor.transparent)

        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        is_lab = cell_data.get("category") == "Lab"
        bg_color = QColor("#0e3a47" if is_lab else "#1e1b4b")
        border_color = QColor("#06b6d4" if is_lab else "#6366f1")

        painter.setBrush(bg_color)
        painter.setPen(QPen(border_color, 2))
        painter.drawRoundedRect(1, 1, width - 2, height - 2, 8, 8)

        # Texts
        bold_font = QFont()
        bold_font.setPointSize(10)
        bold_font.setBold(True)
        painter.setFont(bold_font)
        short = cell_data.get("short_name", "")
        card_title = (
            f"✋ {cell_data.get('course_code', 'Class')} ({short})"
            if short
            else f"✋ {cell_data.get('course_code', 'Class')}"
        )
        painter.drawText(12, 22, card_title)

        small_font = QFont()
        small_font.setPointSize(8)
        painter.setFont(small_font)
        painter.setPen(QColor("#94a3b8"))
        teacher_str = cell_data.get("teacher_code", "")
        room_str = cell_data.get("room_name", "")
        painter.drawText(12, 40, f"Teacher: {teacher_str}")
        painter.drawText(12, 54, f"Room: {room_str}")

        painter.end()
        return pixmap

    def dragEnterEvent(self, event):
        if event.mimeData().hasFormat(MIME_TYPE):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        if event.mimeData().hasFormat(MIME_TYPE):
            row = self.rowAt(event.position().toPoint().y())
            col = self.columnAt(event.position().toPoint().x())
            if 0 <= row < len(WORKING_DAYS) and 0 <= col < len(self.parent_grid.slots):
                self.setCurrentCell(row, col)
                event.acceptProposedAction()
                return
        event.ignore()

    def dropEvent(self, event):
        if not event.mimeData().hasFormat(MIME_TYPE):
            event.ignore()
            return

        raw_data = event.mimeData().data(MIME_TYPE).data().decode("utf-8")
        try:
            payload = json.loads(raw_data)
        except Exception:
            event.ignore()
            return

        row = self.rowAt(event.position().toPoint().y())
        col = self.columnAt(event.position().toPoint().x())

        if 0 <= row < len(WORKING_DAYS) and 0 <= col < len(self.parent_grid.slots):
            target_day = WORKING_DAYS[row]
            target_slot = self.parent_grid.slots[col].number

            source_type = payload.get("source")
            if source_type == "grid":
                src_day = payload.get("day")
                src_slot = payload.get("slot_number")
                self.session_moved.emit(src_day, src_slot, target_day, target_slot)
            elif source_type == "shelf":
                offering_id = payload.get("offering_id")
                self.offering_dropped.emit(offering_id, target_day, target_slot)

            event.acceptProposedAction()
        else:
            event.ignore()

    def contextMenuEvent(self, event):
        pos = event.pos()
        row = self.rowAt(pos.y())
        col = self.columnAt(pos.x())
        if not (0 <= row < len(WORKING_DAYS) and 0 <= col < len(self.parent_grid.slots)):
            return

        day = WORKING_DAYS[row]
        slot = self.parent_grid.slots[col].number
        item = self.item(row, col)
        data = item.data(Qt.ItemDataRole.UserRole) if item else None
        is_occupied = data is not None and isinstance(data, dict) and data.get("is_occupied")

        menu = QMenu(self)
        menu.setStyleSheet("""
            QMenu {
                background-color: #1e293b;
                color: #f1f5f9;
                border: 1px solid #334155;
                border-radius: 8px;
                padding: 6px;
            }
            QMenu::item {
                padding: 8px 18px;
                border-radius: 4px;
            }
            QMenu::item:selected {
                background-color: #4f46e5;
                color: #ffffff;
            }
        """)

        if is_occupied:
            course_code = data.get("course_code", "Class")
            short = data.get("short_name", "")
            header_title = f"{course_code} ({short})" if short else course_code
            header_action = menu.addAction(f"📌 {header_title} ({day} Slot {slot})")
            header_action.setEnabled(False)
            menu.addSeparator()

            edit_act = menu.addAction("✏️ Edit Teacher / Room...")
            edit_act.triggered.connect(lambda: self.edit_requested.emit(day, slot))

            unschedule_act = menu.addAction("🗑️ Unschedule This Class")
            unschedule_act.triggered.connect(lambda: self.unschedule_requested.emit(day, slot))
        else:
            header_action = menu.addAction(f"Free Slot ({day} Slot {slot})")
            header_action.setEnabled(False)
            menu.addSeparator()

            add_act = menu.addAction("➕ Assign Class Here...")
            add_act.triggered.connect(lambda: self.edit_requested.emit(day, slot))

        menu.exec(QCursor.pos())


class RoutineGrid(QWidget):
    slot_clicked = Signal(str, int)
    session_moved = Signal(str, int, str, int)  # src_day, src_slot, dst_day, dst_slot
    offering_dropped = Signal(int, str, int)  # offering_id, dst_day, dst_slot
    unschedule_requested = Signal(str, int)  # day, slot

    def __init__(self, parent=None):
        super().__init__(parent)
        self.slots = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        self.summary_label = QLabel()
        self.summary_label.setWordWrap(True)
        self.summary_label.setStyleSheet(
            "color: #64748b; font-size: 12px; background: transparent;"
            " padding: 2px 0;"
        )
        layout.addWidget(self.summary_label)

        self.table = DragDropTableWidget(self, self)
        self.table.setStyleSheet(TABLE_STYLE)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectItems)
        self.table.setWordWrap(True)
        self.table.setMinimumHeight(340)
        self.table.setProperty("timetable", True)

        self.table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Stretch
        )
        self.table.horizontalHeader().setMinimumSectionSize(140)
        self.table.verticalHeader().setDefaultSectionSize(78)

        self.table.cellClicked.connect(self.handle_cell_clicked)
        self.table.session_moved.connect(self.session_moved.emit)
        self.table.offering_dropped.connect(self.offering_dropped.emit)
        self.table.unschedule_requested.connect(self.unschedule_requested.emit)
        self.table.edit_requested.connect(self.slot_clicked.emit)

        layout.addWidget(self.table)
        self.reload_slots()
        prepare_page(self)

    def reload_slots(self):
        try:
            self.slots, _ = get_current_slots()
        except ValueError as error:
            self.slots = []
            self.table.setRowCount(0)
            self.table.setColumnCount(0)
            self.summary_label.setText(str(error))
            return

        self.table.clear()
        self.table.setRowCount(len(WORKING_DAYS))
        self.table.setColumnCount(len(self.slots))

        self.table.setVerticalHeaderLabels(WORKING_DAYS)
        self.table.setHorizontalHeaderLabels(
            [f"Slot {slot.number}\n{slot.label}" for slot in self.slots]
        )

        for row in range(len(WORKING_DAYS)):
            for column in range(len(self.slots)):
                item = QTableWidgetItem("+ Free")
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                item.setForeground(QColor("#334155"))
                item.setData(
                    Qt.ItemDataRole.UserRole,
                    {
                        "is_occupied": False,
                        "day": WORKING_DAYS[row],
                        "slot_number": self.slots[column].number,
                    },
                )
                self.table.setItem(row, column, item)

        self.summary_label.setText(
            f"{len(self.slots)} slots/day • Drag & Drop any class card to move or swap • Right-click for options"
        )

    def handle_cell_clicked(self, row, column):
        if 0 <= row < len(WORKING_DAYS) and 0 <= column < len(self.slots):
            day = WORKING_DAYS[row]
            slot = self.slots[column]
            self.slot_clicked.emit(day, slot.number)


def create_routine_grid() -> RoutineGrid:
    return RoutineGrid()
