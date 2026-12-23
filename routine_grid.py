import json
from typing import Optional

from styles import themed_color
from PySide6.QtCore import QPoint, Qt, Signal, QTimer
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
    QStyledItemDelegate,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from routine_entry_service import get_current_slots
from schedule_service import get_working_days
from responsive_ui import prepare_page
from filter_toolbar import FilterToolbar
from filter_records import TYPE

from styles import ACCENT, ACCENT_DIM, DANGER, SECONDARY, TABLE_STYLE, TEXT

MIME_TYPE = "application/x-routine-session"


class DropTargetDelegate(QStyledItemDelegate):
    def paint(self, painter, option, index):
        table = self.parent()
        data = index.data(Qt.ItemDataRole.UserRole)
        matches = table.parent_grid.filtered_entry_ids
        painter.save()
        if matches is not None and isinstance(data,dict) and data.get('is_occupied') and data.get('entry_id') not in matches:
            painter.setOpacity(.22)
        super().paint(painter, option, index)
        painter.restore()
        if (index.row(), index.column()) in table.drop_cells:
            painter.save()
            color = themed_color(ACCENT if table.drop_valid else DANGER)
            color.setAlpha(45)
            painter.fillRect(option.rect, color)
            painter.setPen(QPen(themed_color(ACCENT if table.drop_valid else DANGER), 1))
            painter.drawRect(option.rect.adjusted(1, 1, -1, -1))
            painter.restore()


class DragDropTableWidget(QTableWidget):
    session_moved = Signal(str, int, str, int)  # src_day, src_slot, dst_day, dst_slot
    offering_dropped = Signal(int, int, str, int)  # plan_id, offering_id, day, slot
    drop_rejected = Signal(str)
    cell_right_clicked = Signal(str, int, bool)  # day, slot, is_occupied
    unschedule_requested = Signal(str, int)  # day, slot
    edit_requested = Signal(str, int)  # day, slot

    def __init__(self, parent_grid, parent=None):
        super().__init__(parent)
        self.parent_grid = parent_grid
        self.drag_start_pos: Optional[QPoint] = None
        self.drag_cell_data: Optional[dict] = None
        self.drag_running = False
        self.drop_cells = set()
        self.drop_valid = False
        self._feedback_key = None
        self._feedback = None
        self._active_payload = None
        self._drag_position = QPoint()
        self._scroll_timer = QTimer(self)
        self._scroll_timer.setInterval(50)
        self._scroll_timer.timeout.connect(self._scroll_drag)
        self.setItemDelegate(DropTargetDelegate(self))
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)

        self.setAcceptDrops(True)
        self.viewport().setAcceptDrops(True)
        self.setDragEnabled(True)

    def mousePressEvent(self, event):
        if not self.parent_grid.editable:
            self.drag_cell_data = None
            self.drag_start_pos = None
            return super().mousePressEvent(event)
        if event.button() == Qt.MouseButton.LeftButton:
            self.drag_start_pos = event.position().toPoint()
            row = self.rowAt(self.drag_start_pos.y())
            col = self.columnAt(self.drag_start_pos.x())
            if 0 <= row < len(self.parent_grid.working_days) and 0 <= col < len(self.parent_grid.slots):
                item = self.item(row, col)
                if item:
                    data = item.data(Qt.ItemDataRole.UserRole)
                    if data and isinstance(data, dict) and data.get("is_occupied"):
                        self.drag_cell_data = data
                    else:
                        self.drag_cell_data = None
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if not self.parent_grid.editable:
            return super().mouseMoveEvent(event)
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

        self.drag_running = True
        try:
            drag.exec(Qt.DropAction.MoveAction)
        finally:
            self.drag_running = False
            self.drag_cell_data = None
            self.drag_start_pos = None
            self.clear_drop_feedback()

    def createMimeDataFromCell(self, cell_data: dict):
        from PySide6.QtCore import QMimeData

        mime = QMimeData()
        payload = json.dumps({
            "source": "grid",
            "plan_id": self.parent_grid.plan_id,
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
        bg_color = themed_color("#0e3a47" if is_lab else ACCENT_DIM, "surface")
        border_color = themed_color("#06b6d4" if is_lab else ACCENT, "border")

        painter.setBrush(bg_color)
        painter.setPen(QPen(border_color, 1))
        painter.drawRoundedRect(1, 1, width - 2, height - 2, 8, 8)

        # Texts
        bold_font = QFont()
        bold_font.setPointSize(10)
        bold_font.setBold(True)
        painter.setFont(bold_font)
        painter.setPen(themed_color(TEXT))
        short = cell_data.get("short_name", "")
        card_title = (
            f"{cell_data.get('course_code', 'Class')} ({short})"
            if short
            else f"{cell_data.get('course_code', 'Class')}"
        )
        painter.drawText(12, 22, card_title)

        small_font = QFont()
        small_font.setPointSize(8)
        painter.setFont(small_font)
        painter.setPen(themed_color(SECONDARY))
        teacher_str = cell_data.get("teacher_code", "")
        room_str = cell_data.get("room_name", "")
        painter.drawText(12, 40, f"Teacher: {teacher_str}")
        painter.drawText(12, 54, f"Room: {room_str}")

        painter.end()
        return pixmap

    def dragEnterEvent(self, event):
        self.clear_drop_feedback()
        try:
            self._active_payload = self._read_payload(event.mimeData())
        except ValueError:
            event.ignore()
            return
        event.acceptProposedAction()

    def dragMoveEvent(self, event):
        try:
            payload = self._read_payload(event.mimeData())
            self._active_payload = payload
            self._drag_position = event.position().toPoint()
            feedback = self._show_target(payload, self._drag_position)
        except ValueError as error:
            self.clear_drop_feedback()
            self.parent_grid.summary_label.setText(str(error))
            event.ignore()
            return
        self._scroll_timer.start()
        if feedback["valid"]:
            event.setDropAction(Qt.DropAction.MoveAction if feedback["mode"] == "move" else Qt.DropAction.CopyAction)
            event.accept()
        else:
            event.ignore()

    def dragLeaveEvent(self, event):
        self.clear_drop_feedback()
        event.accept()

    def dropEvent(self, event):
        try:
            payload = self._read_payload(event.mimeData())
            position = event.position().toPoint()
            row, col = self.rowAt(position.y()), self.columnAt(position.x())
            feedback = self._show_target(payload, position, fresh=True)
            if not feedback["valid"]:
                raise ValueError(feedback["reason"])
            day = self.parent_grid.working_days[row]
            slot = self.parent_grid.slots[col].number
            self.clear_drop_feedback()
            if payload["source"] == "grid":
                self.session_moved.emit(payload["day"], payload["slot_number"], day, slot)
            else:
                accepted = self.parent_grid.drop_handler(payload["plan_id"], payload["offering_id"], day, slot)
                if not accepted:
                    event.ignore()
                    return
                self.offering_dropped.emit(payload["plan_id"], payload["offering_id"], day, slot)
            event.setDropAction(Qt.DropAction.MoveAction if feedback["mode"] == "move" else Qt.DropAction.CopyAction)
            event.accept()
        except (ValueError, TypeError) as error:
            self.clear_drop_feedback()
            self.drop_rejected.emit(str(error))
            event.ignore()

    def _read_payload(self, mime):
        if not self.parent_grid.editable:
            raise ValueError('Published routines are locked. Return to Draft to edit.')
        if not mime.hasFormat(MIME_TYPE) or mime.data(MIME_TYPE).size() > 2048:
            raise ValueError("Drag a course from this routine's shelf or grid.")
        try:
            payload = json.loads(bytes(mime.data(MIME_TYPE)))
        except (ValueError, UnicodeError, RecursionError) as error:
            raise ValueError("The dragged session data is invalid.") from error
        if not isinstance(payload, dict) or payload.get("source") not in ("shelf", "grid"):
            raise ValueError("The dragged session data is invalid.")
        plan_id = payload.get("plan_id")
        if plan_id is not None and (type(plan_id) is not int or plan_id != self.parent_grid.plan_id):
            raise ValueError("This drag belongs to a different routine. Use the current routine's shelf.")
        if payload["source"] == "shelf":
            if (type(plan_id) is not int or type(payload.get("offering_id")) is not int
                    or payload["offering_id"] <= 0 or self.parent_grid.drop_handler is None
                    or self.parent_grid.drop_validator is None):
                raise ValueError("Drag a course offering from the current routine's shelf.")
            return {"source": "shelf", "plan_id": plan_id, "offering_id": payload["offering_id"]}
        elif (payload.get("day") not in self.parent_grid.working_days
              or type(payload.get("slot_number")) is not int):
            raise ValueError("The dragged grid session is invalid.")
        return {"source": "grid", "plan_id": plan_id,
                "day": payload["day"], "slot_number": payload["slot_number"]}

    def _show_target(self, payload, position, fresh=False):
        row, col = self.rowAt(position.y()), self.columnAt(position.x())
        if not (0 <= row < len(self.parent_grid.working_days) and 0 <= col < len(self.parent_grid.slots)):
            raise ValueError("Drop onto a teaching slot inside the grid.")
        key = (json.dumps(payload, sort_keys=True), row, col)
        if fresh or key != self._feedback_key:
            if payload["source"] == "shelf":
                feedback = self.parent_grid.drop_validator(
                    payload["plan_id"], payload["offering_id"], self.parent_grid.working_days[row],
                    self.parent_grid.slots[col].number)
            else:
                source_row = self.parent_grid.working_days.index(payload["day"])
                source_col = next((i for i, slot in enumerate(self.parent_grid.slots)
                                   if slot.number == payload["slot_number"]), -1)
                item = self.item(source_row, source_col) if source_col >= 0 else None
                data = item.data(Qt.ItemDataRole.UserRole) if item else {}
                feedback = {"valid": True, "mode": "move", "reason": "Move or swap this class",
                            "consecutive_slots": (data or {}).get("consecutive", 1)}
            self._feedback_key, self._feedback = key, feedback
            self.drop_valid = feedback["valid"]
            start_col = next((i for i,slot in enumerate(self.parent_grid.slots)
                              if slot.number == feedback.get('starting_slot_number')),col)
            self.drop_cells = {(row, column) for column in range(start_col, min(
                self.columnCount(), start_col + feedback.get("consecutive_slots", 1)))}
            self.parent_grid.summary_label.setText(feedback["reason"].split("\n")[0])
            if feedback["valid"]:
                QToolTip.hideText()
            else:
                QToolTip.showText(self.viewport().mapToGlobal(position),
                                  feedback["reason"].split("\n")[0], self.viewport())
            self.viewport().update()
        return self._feedback

    def clear_drop_feedback(self):
        self._scroll_timer.stop()
        self.drop_cells.clear()
        self._feedback_key = self._feedback = self._active_payload = None
        self.parent_grid.summary_label.setText(self.parent_grid.default_summary)
        self.viewport().update()
        QToolTip.hideText()

    def _scroll_drag(self):
        if self._active_payload is None:
            self._scroll_timer.stop()
            return
        for position, extent, bar in (
            (self._drag_position.x(), self.viewport().width(), self.horizontalScrollBar()),
            (self._drag_position.y(), self.viewport().height(), self.verticalScrollBar()),
        ):
            delta = -16 if position < 24 else 16 if position > extent - 24 else 0
            bar.setValue(bar.value() + delta)
        try:
            self._show_target(self._active_payload, self._drag_position)
        except ValueError:
            self.clear_drop_feedback()

    def contextMenuEvent(self, event):
        if not self.parent_grid.editable:
            return
        pos = event.pos()
        row = self.rowAt(pos.y())
        col = self.columnAt(pos.x())
        if not (0 <= row < len(self.parent_grid.working_days) and 0 <= col < len(self.parent_grid.slots)):
            return

        day = self.parent_grid.working_days[row]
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
    offering_dropped = Signal(int, int, str, int)
    drop_rejected = Signal(str)
    unschedule_requested = Signal(str, int)  # day, slot

    def __init__(self, parent=None):
        super().__init__(parent)
        self.slots = []
        self.plan_id = None
        self.drop_handler = None
        self.drop_validator = None
        self.default_summary = ""
        self.editable = True
        self.filtered_entry_ids = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        self.filters = FilterToolbar((('teacher','Teacher','All teachers'),TYPE,
                                       ('room','Room','All rooms')), placeholder='Search grid classes…')
        self.filters.changed.connect(self.apply_filters)
        layout.addWidget(self.filters)
        scope_note = QLabel('View filters only · Re-Schedule All and PDF export use the full routine.')
        scope_note.setWordWrap(True)
        scope_note.setStyleSheet('color: #A7B4C8; font-size: 12px; background: transparent;')
        layout.addWidget(scope_note)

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
        self.table.drop_rejected.connect(self.drop_rejected.emit)
        self.table.unschedule_requested.connect(self.unschedule_requested.emit)
        self.table.edit_requested.connect(self.slot_clicked.emit)

        layout.addWidget(self.table)
        self.reload_slots()
        prepare_page(self)

    def reload_slots(self):
        self.table.clear_drop_feedback()
        try:
            self.slots, _ = get_current_slots()
            self.working_days = get_working_days()
        except ValueError as error:
            self.slots = []
            self.working_days = []
            self.table.setRowCount(0)
            self.table.setColumnCount(0)
            self.summary_label.setText(str(error))
            return

        self.table.clear()
        self.table.setRowCount(len(self.working_days))
        self.table.setColumnCount(len(self.slots))

        self.table.setVerticalHeaderLabels(self.working_days)
        self.table.setHorizontalHeaderLabels(
            [f"Slot {slot.number}\n{slot.label}" for slot in self.slots]
        )

        for row in range(len(self.working_days)):
            for column in range(len(self.slots)):
                item = QTableWidgetItem("+ Free")
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                item.setForeground(QColor("#334155"))
                item.setData(
                    Qt.ItemDataRole.UserRole,
                    {
                        "is_occupied": False,
                        "day": self.working_days[row],
                        "slot_number": self.slots[column].number,
                    },
                )
                self.table.setItem(row, column, item)

        self.default_summary = f"{len(self.slots)} slots/day • Drag cards onto empty slots to place or move • Grid classes can swap"
        self.summary_label.setText(self.default_summary)

    def handle_cell_clicked(self, row, column):
        if not self.editable:
            return
        if 0 <= row < len(self.working_days) and 0 <= column < len(self.slots):
            day = self.working_days[row]
            slot = self.slots[column]
            self.slot_clicked.emit(day, slot.number)

    def set_editable(self, editable):
        self.editable = editable
        self.table.setDragEnabled(editable)
        self.table.setAcceptDrops(editable)
        self.table.viewport().setAcceptDrops(editable)

    def apply_filters(self):
        self.filtered_entry_ids = self.filters.matching_ids() if self.filters.is_active() else None
        self.filters.set_result_count(len(self.filters.matching_ids()),len(self.filters.records),'occupied slots')
        if hasattr(self,'table'):
            self.table.viewport().update()


def create_routine_grid() -> RoutineGrid:
    return RoutineGrid()
