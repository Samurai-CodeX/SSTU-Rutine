import json
from datetime import date

from styles import themed_color
from PySide6.QtCore import QEvent, QMimeData, QPoint, Qt, Signal, QTimer
from PySide6.QtGui import QColor, QDrag, QFont, QFontMetrics, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QComboBox,
    QDialogButtonBox,
    QFrame,
    QFormLayout,
    QGroupBox,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QScrollArea,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)
from ui_components import AppButton as QPushButton, outline_icon
from sqlalchemy.exc import SQLAlchemyError

from responsive_ui import (
    WIDE,
    ResponsiveDialog as QDialog,
    ResponsiveRow,
    CardLayout,
    ContentStack,
    ElidedLabel,
    WrappingLabel,
    prepare_page,
    scroll_page,
)

from auto_schedule_service import auto_schedule_routine_plan
from batch_service import get_batches
from course_offering_service import get_course_offerings
from course_service import get_courses, get_course_short_name
from department_service import get_departments
from room_service import get_rooms
from semester_service import get_semesters
from teacher_service import get_teachers
from teacher_auth import AuthError
from filter_toolbar import FilterToolbar
from filter_records import TYPE, PLAN_FILTERS, admin_browsing, plan_records as plan_filter_records

from routine_plan_service import (
    bind_routine_plan,
    create_routine_plan,
    delete_routine_plan,
    get_routine_plans,
    publish_routine_plan,
    return_routine_plan_to_draft,
    update_routine_plan,
    get_plan_teacher_ids,
)
from routine_entry_service import (
    get_routine_entries,
    get_semester_offering_stats,
    get_offering_drop_options,
    drop_course_offering,
    move_routine_session,
    place_course_offering,
    replace_routine_entry,
    swap_routine_sessions,
    unschedule_slot_session,
)
from routine_cell_dialog import RoutineCellDialog, ScheduledSessionPicker
from routine_grid import MIME_TYPE, RoutineGrid
from routines_page import (
    RoutinePdfPreview,
    build_routine_pdf,
    routine_pdf_snapshot,
)

from styles import (
    CARD_STYLE,
    CANCEL_BUTTON_STYLE,
    DANGER_BUTTON_STYLE,
    PRIMARY_BUTTON_STYLE,
    SECONDARY_BUTTON_STYLE,
    SUCCESS_BUTTON_STYLE,
    TABLE_STYLE,
    TITLE_STYLE,
    ACCENT, BG_INSET, SECONDARY, TEXT,
)

INFO_STYLE = "color: #94a3b8; font-size: 13px; background: transparent;"


def semester_name(semester):
    year = semester.year_number or (semester.number + 1) // 2
    term = semester.semester_in_year or (semester.number - 1) % 2 + 1
    ordinal = {1: "1st", 2: "2nd", 3: "3rd", 4: "4th"}
    return f"{ordinal[year]} Year {ordinal[term]} Semester ({year}-{term})"


class DraggableOfferingCard(QFrame):
    drag_finished = Signal()

    def __init__(self, offering_data, parent=None):
        super().__init__(parent)
        self.offering_data = offering_data
        self.drag_start_pos = None
        self.drag_running = False

        self.setObjectName("offeringCard")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        self.setMinimumWidth(0)
        is_lab = offering_data["course_category"] == "Lab"
        is_done = offering_data["remaining_sessions"] == 0

        left_accent = (
            "border-left: 3px solid #10b981;" if is_done else ""
        )
        self.setStyleSheet(f"""
            QFrame#offeringCard {{
                background-color: #111C2E;
                border: 1px solid #263449;
                {left_accent}
                border-radius: 14px;
            }}
            QFrame#offeringCard:hover {{
                border-color: {"#10b981" if is_done else "#4f46e5"};
            }}
        """)
        self.setCursor(Qt.CursorShape.OpenHandCursor)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(8)

        # Top row: course code left, compact Theory/Lab badge right (stacks when narrow)
        self.top_row = ResponsiveRow(breakpoint=0)
        self.top_row.setContentsMargins(0, 0, 0, 0)
        self.top_row.setSpacing(8)

        short = offering_data.get("short_name", "")
        code_text = (
            f"{offering_data['course_code']} ({short})"
            if short
            else offering_data["course_code"]
        )
        self.code_lbl = WrappingLabel(code_text)
        self.code_lbl.setWordWrap(True)
        self.code_lbl.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
        )
        self.code_lbl.setStyleSheet(
            "font-weight: 600; font-size: 11px; color: #94a3b8;"
            " background-color: transparent; border: none;"
        )
        self.top_row.addWidget(self.code_lbl, 1)

        self.cat_badge = QLabel(offering_data["course_category"])
        self.cat_badge.setSizePolicy(
            QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed
        )
        if is_lab:
            self.cat_badge.setStyleSheet(
                "background-color: #1e1b4b; color: #67e8f9;"
                " border: 1px solid #312e81; border-radius: 6px;"
                " font-size: 10px; font-weight: 600; padding: 2px 8px;"
            )
        else:
            self.cat_badge.setStyleSheet(
                "background-color: #1e1b4b; color: #a5b4fc;"
                " border: 1px solid #312e81; border-radius: 6px;"
                " font-size: 10px; font-weight: 600; padding: 2px 8px;"
            )
        self.top_row.addWidget(self.cat_badge, 0, Qt.AlignmentFlag.AlignLeft)
        layout.addLayout(self.top_row)

        # Prominent semibold course title (wraps naturally)
        self.title_lbl = WrappingLabel(offering_data["course_title"])
        self.title_lbl.setWordWrap(True)
        self.title_lbl.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum
        )
        self.title_lbl.setStyleSheet(
            "color: #f1f5f9; font-size: 13px; font-weight: 600;"
            " background-color: transparent; border: none;"
        )
        layout.addWidget(self.title_lbl)

        # Muted credits line
        cr = offering_data.get("credits", "")
        cr_text = f"{cr} Credits" if cr else "Credits N/A"
        self.credits_lbl = QLabel(cr_text)
        self.credits_lbl.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
        )
        self.credits_lbl.setStyleSheet(
            "color: #64748b; font-size: 11px;"
            " background-color: transparent; border: none;"
        )
        layout.addWidget(self.credits_lbl)

        # Teacher icon/name with elision and full-name tooltip
        full_teacher = (
            f"👤 {offering_data['teacher_code']} — {offering_data['teacher_name']}"
        )
        self.t_lbl = ElidedLabel(full_teacher)
        self.t_lbl.setStyleSheet(
            "color: #cbd5e1; font-size: 11px;"
            " background-color: transparent; border: none;"
        )
        layout.addWidget(self.t_lbl)

        # Footer: placement-status pill + optional drag hint (stacks when narrow)
        self.bottom_row = ResponsiveRow(breakpoint=0)
        self.bottom_row.setContentsMargins(0, 0, 0, 0)
        self.bottom_row.setSpacing(8)

        scheduled = offering_data["scheduled_sessions"]
        weekly = offering_data["weekly_sessions"]
        consec_str = (
            f"({offering_data['consecutive_slots']} slots/session)"
            if offering_data["consecutive_slots"] > 1
            else ""
        )
        if is_done:
            self.status_lbl = QLabel(f"✓ Fully scheduled · {scheduled}/{weekly}")
            self.status_lbl.setStyleSheet(
                "background-color: #064e3b; color: #6ee7b7;"
                " border: 1px solid #065f46; border-radius: 10px;"
                " font-weight: 600; font-size: 11px; padding: 3px 10px;"
            )
        else:
            self.status_lbl = QLabel(
                f"⏳ {scheduled}/{weekly} scheduled {consec_str}".strip()
            )
            self.status_lbl.setStyleSheet(
                "background-color: #292012; color: #fbbf24;"
                " border: 1px solid #78350f; border-radius: 10px;"
                " font-weight: 600; font-size: 11px; padding: 3px 10px;"
            )
        self.status_lbl.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred
        )
        self.bottom_row.addWidget(self.status_lbl, 0, Qt.AlignmentFlag.AlignLeft)

        self.bottom_row.addStretch(1)
        self.drag_hint = QLabel('Drag to move' if is_done else 'Drag to slot')
        self.drag_hint.setStyleSheet("color: #A7B4C8; font-size: 12px; background: transparent; border: none;")
        self.bottom_row.addWidget(self.drag_hint, 0, Qt.AlignmentFlag.AlignLeft)

        layout.addLayout(self.bottom_row)
        for label in self.findChildren(QLabel):
            label.installEventFilter(self)

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
            self.drag_start_pos = self.mapFromGlobal(event.globalPosition().toPoint())
        elif event.type() == QEvent.Type.MouseMove:
            if self._maybe_drag(self.mapFromGlobal(event.globalPosition().toPoint()), event.buttons()):
                return True
        elif event.type() == QEvent.Type.MouseButtonRelease:
            self.drag_start_pos = None
        return super().eventFilter(watched, event)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.drag_start_pos = event.position().toPoint()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if not self._maybe_drag(event.position().toPoint(), event.buttons()):
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        self.drag_start_pos = None
        super().mouseReleaseEvent(event)

    def _maybe_drag(self, position, buttons):
        if (not self.isEnabled() or self.drag_running or self.drag_start_pos is None
                or not (buttons & Qt.MouseButton.LeftButton)
                or (position - self.drag_start_pos).manhattanLength() < QApplication.startDragDistance()):
            return False
        if type(self.offering_data.get("plan_id")) is not int:
            return False
        self.drag_start_pos = None
        self.drag_running = True
        drag = QDrag(self)
        mime = QMimeData()
        payload = json.dumps({
            "source": "shelf",
            "offering_id": self.offering_data["offering_id"],
            "plan_id": self.offering_data["plan_id"],
        }).encode("utf-8")
        mime.setData(MIME_TYPE, payload)
        drag.setMimeData(mime)
        drag.setPixmap(self.drag_preview())
        drag.setHotSpot(QPoint(16, 16))
        try:
            drag.exec(Qt.DropAction.CopyAction | Qt.DropAction.MoveAction, Qt.DropAction.CopyAction)
        finally:
            self.drag_running = False
            self.drag_start_pos = None
            self.drag_finished.emit()
        return True

    def drag_preview(self):
        font = QApplication.font()
        metrics = QFontMetrics(font)
        width, height = 260, metrics.height() * 3 + 24
        ratio = self.devicePixelRatioF()
        pixmap = QPixmap(round(width * ratio), round(height * ratio))
        pixmap.setDevicePixelRatio(ratio)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setBrush(themed_color(BG_INSET,"surface"))
        painter.setPen(QPen(themed_color(ACCENT,"border"), 1))
        painter.drawRoundedRect(1, 1, width - 2, height - 2, 8, 8)
        painter.setFont(font)
        for index, value in enumerate((self.offering_data["course_code"],
                                       f"{self.offering_data['teacher_code']} · {self.offering_data['teacher_name']}",
                                       self.offering_data["course_category"])):
            painter.setPen(themed_color(TEXT if index == 0 else SECONDARY))
            painter.drawText(12, 12 + metrics.ascent() + index * metrics.height(),
                             metrics.elidedText(value, Qt.TextElideMode.ElideRight, width - 24))
        painter.end()
        return pixmap


class OfferingShelfWidget(QWidget):
    drag_finished = Signal()
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)

        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(8)

        # Header card
        header_card = QFrame()
        header_card.setStyleSheet("""
            QFrame {
                background-color: #1e293b;
                border: 1px solid #334155;
                border-radius: 8px;
                padding: 8px;
            }
        """)
        h_layout = QVBoxLayout(header_card)
        h_layout.setContentsMargins(8, 6, 8, 6)
        h_layout.setSpacing(2)

        title = QLabel('Course Offerings')
        title.setWordWrap(True)
        title.setStyleSheet(
            "font-size: 13px; font-weight: bold; color: #f1f5f9;"
            " background-color: transparent; border: none;"
        )
        h_layout.addWidget(title)

        self.context_label = WrappingLabel()
        self.context_label.setStyleSheet(
            'color: #94a3b8; font-size: 11px; background: transparent; border: none;'
        )
        h_layout.addWidget(self.context_label)

        self.counter_label = QLabel("0 offerings")
        self.counter_label.setWordWrap(True)
        self.counter_label.setStyleSheet(
            "color: #94a3b8; font-size: 11px;"
            " background-color: transparent; border: none;"
        )
        h_layout.addWidget(self.counter_label)

        hint = QLabel("Drag a course onto empty slots to place a session or move a scheduled one.")
        hint.setWordWrap(True)
        hint.setStyleSheet(
            "color: #64748b; font-size: 10px; font-style: italic;"
            " background-color: transparent; border: none;"
        )
        h_layout.addWidget(hint)
        main_layout.addWidget(header_card)
        self.editable = True
        self.cards_by_id = {}
        self.filters = FilterToolbar((('teacher','Teacher','All teachers'), TYPE,
            ('placement','Placement status','All placements')), placeholder='Search course code or title…')
        self.filters.changed.connect(self.apply_filters)
        main_layout.addWidget(self.filters)

        # Scroll area for cards — no unnecessary horizontal scrolling
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self.scroll.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded
        )
        self.scroll.setStyleSheet("""
            QScrollArea {
                background-color: transparent;
                border: none;
            }
        """)

        self.cards_container = QWidget()
        self.cards_container.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        self.cards_container.setStyleSheet("background-color: transparent;")
        self.cards_layout = CardLayout(self.cards_container, card_width=240, max_columns=3)
        self.cards_layout.setContentsMargins(0, 0, 2, 0)
        self.cards_layout.setSpacing(8)

        self.scroll.setWidget(self.cards_container)
        self.scroll.setMinimumHeight(280)
        main_layout.addWidget(self.scroll, 1)

    def update_offerings(self, stats: list):
        self.cards_by_id = {}
        # Clear existing cards
        while self.cards_layout.count():
            child = self.cards_layout.takeAt(0)
            if child.widget():
                old = child.widget()
                old.hide()
                if isinstance(old, DraggableOfferingCard) and old.drag_running:
                    old.drag_finished.connect(old.deleteLater)
                else:
                    old.deleteLater()

        total_req = sum(item["weekly_sessions"] for item in stats)
        total_sched = sum(item["scheduled_sessions"] for item in stats)
        remaining = total_req - total_sched

        if remaining == 0 and total_req > 0:
            self.counter_label.setText(
                f"All {total_sched}/{total_req} sessions scheduled! ✔"
            )
            self.counter_label.setStyleSheet(
                "color: #34d399; font-weight: bold; font-size: 11px;"
            )
        else:
            self.counter_label.setText(
                f"{total_sched}/{total_req} scheduled • {remaining} unassigned"
            )
            self.counter_label.setStyleSheet(
                "color: #fbbf24; font-size: 11px;"
            )

        for item in stats:
            card = DraggableOfferingCard(item, self.cards_container)
            card.setEnabled(self.editable)
            card.drag_finished.connect(self.drag_finished.emit)
            prepare_page(card)
            self.cards_layout.addWidget(card)
            self.cards_by_id[item['offering_id']] = card
        records = [{'id': item['offering_id'], 'teacher': item['teacher_id'], 'type': item['course_category'],
                    'placement': 'Pending' if item['scheduled_sessions']==0 else
                        'Fully scheduled' if item['remaining_sessions']==0 else 'Partially scheduled',
                    'search': [item['course_code'],item['course_full_code'],item['course_title'],item['short_name']]}
                   for item in stats] if admin_browsing() else []
        self.filters.set_records(records, {'teacher': {item['teacher_id']: f"{item['teacher_code']} — {item['teacher_name']}" for item in stats}})

    def apply_filters(self):
        matching = self.filters.matching_ids()
        for key, card in self.cards_by_id.items():
            card.setVisible(key in matching)
        self.filters.set_result_count(len(matching),len(self.filters.records),'offerings')
        self.cards_layout.invalidate()


class GeneratePage(QWidget):
    assignments_changed = Signal()

    def __init__(self):
        super().__init__()

        self.selected_plan_id = None
        self._department_plan_ids = []
        self.plan_records = {}
        self.department_records = {}
        self.batch_records = {}
        self.semester_records = {}

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(20)

        title = QLabel("Routine Generator & Organizer")
        title.setStyleSheet(TITLE_STYLE)
        layout.addWidget(title)

        self.pages = ContentStack()
        self.pages.addWidget(self.create_plan_page())
        self.pages.addWidget(self.create_builder_page())

        layout.addWidget(self.pages)
        self.refresh_plans()
        prepare_page(self)

    def create_plan_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(20)

        description = QLabel(
            "Create a routine for your Batch and Semester. Once created, you can automatically "
            "place all slots with 1-click OR-Tools solver, organize them smoothly with drag & drop, "
            "and preview & export the final PDF."
        )
        description.setWordWrap(True)
        description.setStyleSheet(INFO_STYLE)
        layout.addWidget(description)

        self.department_auto_button = QPushButton('Department Auto-Schedule…')
        self.department_auto_button.setStyleSheet(SECONDARY_BUTTON_STYLE)
        self.department_auto_button.setToolTip('Schedule all selected running batches together, with shared teacher and room checks.')
        self.department_auto_button.clicked.connect(self.open_department_scheduler)
        layout.addWidget(self.department_auto_button)

        group = QGroupBox("Create Batch Routine")
        group.setStyleSheet(CARD_STYLE)

        form = QFormLayout(group)
        form.setSpacing(12)
        form.setFieldGrowthPolicy(
            QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow
        )

        self.department_input = QComboBox()
        self.batch_input = QComboBox()
        self.semester_input = QComboBox()

        self.plan_name_input = QLineEdit()
        self.plan_name_input.setMaxLength(150)
        self.plan_name_input.setPlaceholderText(
            "Example: CSE 18th Batch — 2-2"
        )

        self.session_input = QLineEdit()
        self.session_input.setMaxLength(9)
        self.session_input.setPlaceholderText("Example: 2025-2026")
        self.session_input.setText(
            f"{date.today().year}-{date.today().year + 1}"
        )

        form.addRow("Department:", self.department_input)
        form.addRow("Batch:", self.batch_input)
        form.addRow("Semester:", self.semester_input)
        form.addRow("Routine Name:", self.plan_name_input)
        form.addRow("Academic Session:", self.session_input)

        self.create_button = QPushButton("Create & Open Routine")
        self.create_button.setStyleSheet(PRIMARY_BUTTON_STYLE)
        self.create_button.clicked.connect(self.create_plan)

        form.addRow("", self.create_button)
        layout.addWidget(group)
        self.plan_filters = FilterToolbar(PLAN_FILTERS, placeholder='Search routine title…')
        self.plan_filters.changed.connect(self.apply_plan_filters)
        layout.addWidget(self.plan_filters)

        self.plans_table = QTableWidget(0, 7)
        self.plans_table.setHorizontalHeaderLabels([
            "ID",
            "Department",
            "Batch",
            "Semester",
            "Routine Name",
            "Session",
            "Status",
        ])
        self.plans_table.setStyleSheet(TABLE_STYLE)
        self.plans_table.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers
        )
        self.plans_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        self.plans_table.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
        )

        header = self.plans_table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)

        self.plans_table.cellDoubleClicked.connect(
            lambda _row, _column: self.open_selected_plan()
        )

        layout.addWidget(self.plans_table, 1)

        self.open_button = QPushButton("Open Selected Routine")
        self.open_button.setStyleSheet(PRIMARY_BUTTON_STYLE)
        self.open_button.clicked.connect(self.open_selected_plan)

        self.edit_button = QPushButton("Edit Routine")
        self.edit_button.setStyleSheet(SECONDARY_BUTTON_STYLE)
        self.edit_button.clicked.connect(self.edit_selected_plan)

        self.delete_button = QPushButton("Delete Routine")
        self.delete_button.setStyleSheet(DANGER_BUTTON_STYLE)
        self.delete_button.clicked.connect(self.delete_selected_plan)

        self.publish_button = QPushButton("📢 Publish Routine")
        self.publish_button.setStyleSheet(SUCCESS_BUTTON_STYLE)
        self.publish_button.clicked.connect(self.publish_selected_plan)

        self.return_draft_button = QPushButton("↩ Return to Draft")
        self.return_draft_button.setStyleSheet(SECONDARY_BUTTON_STYLE)
        self.return_draft_button.clicked.connect(self.return_selected_plan_to_draft)

        actions = CardLayout(card_width=200)
        actions.addWidget(self.open_button)
        actions.addWidget(self.edit_button)
        actions.addWidget(self.publish_button)
        actions.addWidget(self.return_draft_button)
        actions.addWidget(self.delete_button)
        actions.addStretch()
        layout.addLayout(actions)

        self.plans_table.itemSelectionChanged.connect(self.update_plan_actions)
        self.update_plan_actions()

        self.department_input.currentIndexChanged.connect(
            self.load_batch_options
        )
        self.batch_input.currentIndexChanged.connect(
            self.load_semester_options
        )
        self.semester_input.currentIndexChanged.connect(
            self.update_create_button
        )

        self.plan_filters.bind_layout(layout)
        return scroll_page(page)

    def create_builder_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)

        # Top action toolbar
        top_bar = CardLayout(card_width=200)
        back_button = QPushButton("← Back to Routines")
        back_button.setStyleSheet(SECONDARY_BUTTON_STYLE)
        back_button.clicked.connect(self.back_to_plans)
        top_bar.addWidget(back_button)
        top_bar.addStretch()

        # Re-Schedule Button (Optional reset)
        self.auto_btn = QPushButton("🔄 Re-Schedule All")
        self.auto_btn.setStyleSheet("""
            QPushButton {
                background: #1e293b;
                color: #a5b4fc;
                font-weight: bold;
                border: 1px solid #4f46e5;
                border-radius: 8px;
                padding: 10px 16px;
                font-size: 13px;
            }
            QPushButton:hover {
                background: #312e81;
                color: #ffffff;
                border-color: #6366f1;
            }
            QPushButton:pressed {
                background: #1e1b4b;
            }
            QPushButton:disabled {
                background: #131c2e;
                color: #475569;
                border-color: #1e293b;
            }
        """)
        self.auto_btn.setToolTip(
            "Re-run auto-scheduler to re-optimize all course slots automatically"
        )
        self.auto_btn.clicked.connect(self.handle_auto_schedule)
        top_bar.addWidget(self.auto_btn)

        # Clear Slots Button
        self.clear_btn = QPushButton("🗑 Clear Grid")
        self.clear_btn.setStyleSheet("""
            QPushButton {
                background: #1e293b;
                color: #fca5a5;
                border: 1px solid #450a0a;
                padding: 10px 16px;
                border-radius: 8px;
                font-size: 13px;
            }
            QPushButton:hover {
                background: #450a0a;
                color: #fecaca;
                border-color: #ef4444;
            }
            QPushButton:pressed {
                background: #7f1d1d;
            }
            QPushButton:disabled {
                background: #131c2e;
                color: #475569;
                border-color: #1e293b;
            }
        """)
        self.clear_btn.clicked.connect(self.handle_clear_slots)
        top_bar.addWidget(self.clear_btn)

        self.builder_publish_btn = QPushButton("📢 Publish")
        self.builder_publish_btn.setStyleSheet(PRIMARY_BUTTON_STYLE)
        self.builder_publish_btn.clicked.connect(self.handle_publish_current)
        top_bar.addWidget(self.builder_publish_btn)

        self.builder_draft_btn = QPushButton("↩ Return to Draft")
        self.builder_draft_btn.setStyleSheet(SECONDARY_BUTTON_STYLE)
        self.builder_draft_btn.clicked.connect(self.handle_return_current_to_draft)
        top_bar.addWidget(self.builder_draft_btn)

        # Preview & Generate PDF Button (Primary Action)
        self.preview_btn = QPushButton("📄 Preview & Generate PDF")
        self.preview_btn.setStyleSheet(SUCCESS_BUTTON_STYLE)
        self.preview_btn.setToolTip(
            "Preview complete A4 routine and export/save as PDF"
        )
        self.preview_btn.clicked.connect(self.handle_preview_pdf)
        top_bar.addWidget(self.preview_btn)

        layout.addLayout(top_bar)

        # Routine info banner
        self.plan_heading = WrappingLabel()
        self.plan_heading.setTextFormat(Qt.TextFormat.PlainText)
        self.plan_heading.setWordWrap(True)
        self.plan_heading.setStyleSheet("""
            color: #6ee7b7;
            background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                stop:0 #0b3227, stop:1 #0d2b22);
            padding: 14px 18px;
            border: 1px solid #065f46;
            border-left: 4px solid #10b981;
            border-radius: 10px;
            font-weight: bold;
            font-size: 13px;
        """)
        layout.addWidget(self.plan_heading)
        self.department_results = QWidget()
        result_row = ResponsiveRow(self.department_results)
        result_label = QLabel('Generated routine:')
        self.department_routine_input = QComboBox()
        self.department_routine_input.setAccessibleName('Open generated batch routine')
        result_label.setBuddy(self.department_routine_input)
        result_row.addWidget(result_label)
        result_row.addWidget(self.department_routine_input, 1)
        self.department_routine_input.currentIndexChanged.connect(self._open_department_routine)
        self.department_results.hide()
        layout.addWidget(self.department_results)
        self.assignment_notice = QWidget()
        notice_row = ResponsiveRow(self.assignment_notice)
        self.assignment_message = WrappingLabel()
        notice_row.addWidget(self.assignment_message,1)
        self.sync_teachers_button = QPushButton('Sync teachers')
        self.sync_teachers_button.setIcon(outline_icon('refresh'))
        self.sync_teachers_button.setStyleSheet(SECONDARY_BUTTON_STYLE)
        self.sync_teachers_button.clicked.connect(self.handle_sync_teachers)
        notice_row.addWidget(self.sync_teachers_button)
        self.assignment_notice.hide()
        layout.addWidget(self.assignment_notice)

        # Horizontal Workspace: Grid on Left, Offerings Shelf on Right
        workspace = ResponsiveRow(breakpoint=WIDE)
        workspace.setSpacing(14)

        # Left column: Grid + Feedback label
        grid_col = QVBoxLayout()
        grid_col.setSpacing(8)

        self.grid = RoutineGrid()
        self.grid.session_moved.connect(self.handle_session_moved)
        self.grid.drop_handler = self.handle_offering_dropped
        self.grid.drop_validator = self.preview_offering_drop
        self.grid.drop_rejected.connect(lambda reason: self.selection_label.setText(f"Cannot drop: {reason}"))
        self.grid.unschedule_requested.connect(self.handle_unschedule_slot)
        self.grid.slot_clicked.connect(self.handle_slot_clicked)
        grid_col.addWidget(self.grid, 1)

        self.selection_label = QLabel()
        self.selection_label.setWordWrap(True)
        self.selection_label.setTextFormat(Qt.TextFormat.PlainText)
        self.selection_label.setStyleSheet("""
            color: #93c5fd;
            background: #0c1829;
            border: 1px solid #1e3a5f;
            border-left: 3px solid #3b82f6;
            padding: 10px 14px;
            border-radius: 8px;
            font-size: 12px;
        """)
        grid_col.addWidget(self.selection_label)
        workspace.addLayout(grid_col, 3)

        # Right column: Course Offerings Shelf
        self.shelf = OfferingShelfWidget()
        self.shelf.drag_finished.connect(self.grid.table.clear_drop_feedback)
        workspace.addWidget(self.shelf, 1)

        layout.addLayout(workspace, 1)
        return scroll_page(page, drag_scroll=True)

    def showEvent(self, event):
        super().showEvent(event)
        if not self.refresh_plans():
            return
        if self.pages.currentIndex() == 1:
            self.load_selected_grid()

    def refresh_plans(self):
        try:
            departments = {item.id: item for item in get_departments()}
            batches = {item.id: item for item in get_batches()}
            semesters = {item.id: item for item in get_semesters()}
            plans = {item.id: item for item in get_routine_plans()}
            teachers = get_teachers() if admin_browsing() else []
            relations = get_plan_teacher_ids(plans) if admin_browsing() else {}
        except SQLAlchemyError as error:
            self.create_button.setEnabled(False)
            self.open_button.setEnabled(False)
            self.edit_button.setEnabled(False)
            self.delete_button.setEnabled(False)
            self.grid.setEnabled(False)

            QMessageBox.warning(
                self,
                "Could Not Load Database",
                f"The routine data could not be loaded: {error}",
            )
            return False

        self.department_records = departments
        self.batch_records = batches
        self.semester_records = semesters
        self.plan_records = plans
        filter_rows, filter_labels = plan_filter_records(list(plans.values()),list(departments.values()),
            list(batches.values()),list(semesters.values()),teachers,relations)
        self.plan_filters.set_records(filter_rows,filter_labels)

        previous_department = self.department_input.currentData()
        self.department_input.blockSignals(True)
        self.department_input.clear()

        for department in self.department_records.values():
            self.department_input.addItem(
                f"{department.code} — {department.name}", department.id
            )

        index = self.department_input.findData(previous_department)
        if index >= 0:
            self.department_input.setCurrentIndex(index)

        self.department_input.blockSignals(False)
        self.load_batch_options()

        self.plans_table.clearContents()
        self.plans_table.setRowCount(len(self.plan_records))

        for row, plan in enumerate(self.plan_records.values()):
            department = self.department_records.get(plan.department_id)
            semester = self.semester_records.get(plan.semester_id)
            batch = (
                self.batch_records.get(semester.batch_id) if semester else None
            )

            values = [
                str(plan.id),
                department.code if department else "Unknown",
                batch.name if batch else "Not assigned",
                semester_name(semester) if semester else "Not assigned",
                plan.name,
                plan.academic_session,
                plan.status,
            ]

            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                if column == 0:
                    item.setData(Qt.ItemDataRole.UserRole, plan.id)
                elif column == 6:
                    item.setIcon(outline_icon('check' if value == 'Published' else 'edit'))
                    if value == "Published":
                        item.setBackground(QColor("#064e3b"))
                        item.setForeground(QColor("#6ee7b7"))
                    else:
                        item.setBackground(QColor("#292012"))
                        item.setForeground(QColor("#fbbf24"))
                self.plans_table.setItem(row, column, item)

            if plan.id == self.selected_plan_id:
                self.plans_table.selectRow(row)

        self.apply_plan_filters()
        return True

    def apply_plan_filters(self):
        matching = self.plan_filters.matching_ids()
        for row in range(self.plans_table.rowCount()):
            item = self.plans_table.item(row,0)
            self.plans_table.setRowHidden(row,item is None or item.data(Qt.ItemDataRole.UserRole) not in matching)
        if self.plans_table.currentRow()>=0 and self.plans_table.isRowHidden(self.plans_table.currentRow()):
            self.plans_table.clearSelection()
            self.plans_table.setCurrentCell(-1,-1)
        self.update_plan_actions()

    def update_plan_actions(self):
        row = self.plans_table.currentRow()
        item = self.plans_table.item(row, 0) if row >= 0 else None
        plan_id = item.data(Qt.ItemDataRole.UserRole) if item else None
        plan = self.plan_records.get(plan_id)
        self.open_button.setEnabled(plan is not None)
        is_draft = plan is not None and plan.status == "Draft"
        is_published = plan is not None and plan.status == "Published"
        self.edit_button.setEnabled(is_draft)
        self.delete_button.setEnabled(is_draft)
        self.publish_button.setEnabled(is_draft)
        self.return_draft_button.setEnabled(is_published)

    def publish_selected_plan(self):
        plan = self.selected_plan_for_action()
        if plan is None:
            return
        try:
            publish_routine_plan(plan.id)
        except Exception as error:
            QMessageBox.warning(self, "Cannot Publish Routine", str(error))
            return
        self.selected_plan_id = plan.id
        self.refresh_plans()
        QMessageBox.information(
            self,
            "Routine Published",
            f'"{plan.name}" is now Published and locked against edits.',
        )

    def return_selected_plan_to_draft(self):
        plan = self.selected_plan_for_action()
        if plan is None:
            return
        answer = QMessageBox.question(
            self,
            "Return to Draft",
            f'Return "{plan.name}" to Draft?\nTeachers will no longer see it until re-published.',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            return_routine_plan_to_draft(plan.id)
        except Exception as error:
            QMessageBox.warning(self, "Cannot Return to Draft", str(error))
            return
        self.selected_plan_id = plan.id
        self.refresh_plans()

    def handle_publish_current(self):
        plan = self.plan_records.get(self.selected_plan_id)
        if plan is None:
            return
        try:
            publish_routine_plan(plan.id)
        except Exception as error:
            QMessageBox.warning(self, "Cannot Publish Routine", str(error))
            return
        self.refresh_plans()
        self.load_selected_grid()
        QMessageBox.information(
            self,
            "Routine Published",
            f'"{plan.name}" is now Published and locked.',
        )

    def handle_return_current_to_draft(self):
        plan = self.plan_records.get(self.selected_plan_id)
        if plan is None:
            return
        try:
            return_routine_plan_to_draft(plan.id)
        except Exception as error:
            QMessageBox.warning(self, "Cannot Return to Draft", str(error))
            return
        self.refresh_plans()
        self.load_selected_grid()

    def selected_plan_for_action(self):
        row = self.plans_table.currentRow()
        item = self.plans_table.item(row, 0) if row >= 0 else None
        if item is None:
            QMessageBox.information(
                self, "Select Routine", "Select a routine first."
            )
            return None
        plan_id = item.data(Qt.ItemDataRole.UserRole)
        if not self.refresh_plans():
            return None
        plan = self.plan_records.get(plan_id)
        if plan is None:
            QMessageBox.warning(
                self, "Routine Missing", "This routine no longer exists."
            )
            return None
        return plan

    def plan_scope_text(self, plan):
        department = self.department_records.get(plan.department_id)
        semester = self.semester_records.get(plan.semester_id)
        batch = self.batch_records.get(semester.batch_id) if semester else None
        return (
            f"{department.code if department else 'Unknown Department'} • "
            f"{batch.name if batch else 'Batch not assigned'}\n"
            f"{semester_name(semester) if semester else 'Semester not assigned'}"
        )

    def edit_selected_plan(self):
        plan = self.selected_plan_for_action()
        if plan is None:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("Edit Routine Details")
        dialog.resize(560, 420)
        layout = QVBoxLayout(dialog)
        scope = QLabel(self.plan_scope_text(plan))
        scope.setTextFormat(Qt.TextFormat.PlainText)
        scope.setWordWrap(True)
        layout.addWidget(scope)
        form = QFormLayout()
        name_input = QLineEdit(plan.name)
        name_input.setMaxLength(150)
        session_input = QLineEdit(plan.academic_session)
        session_input.setMaxLength(9)
        form.addRow("Routine Name:", name_input)
        form.addRow("Academic Session:", session_input)
        layout.addLayout(form)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        try:
            while dialog.exec() == QDialog.DialogCode.Accepted:
                try:
                    update_routine_plan(
                        plan_id=plan.id,
                        department_id=plan.department_id,
                        name=name_input.text(),
                        academic_session=session_input.text(),
                        semester_id=plan.semester_id,
                    )
                except (ValueError, SQLAlchemyError) as error:
                    QMessageBox.warning(self, "Cannot Edit Routine", str(error))
                    continue
                self.selected_plan_id = plan.id
                self.refresh_plans()
                break
        finally:
            dialog.deleteLater()

    def delete_selected_plan(self):
        plan = self.selected_plan_for_action()
        if plan is None:
            return
        confirmation = QMessageBox.question(
            self,
            "Delete Routine",
            f'Delete routine "{plan.name}" and all its occupied slots?\nThis cannot be undone.',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if confirmation != QMessageBox.StandardButton.Yes:
            return
        try:
            delete_routine_plan(plan.id)
        except (ValueError, SQLAlchemyError) as error:
            QMessageBox.warning(self, "Cannot Delete Routine", str(error))
            return
        self.selected_plan_id = None
        self.refresh_plans()

    def load_batch_options(self):
        previous_batch = self.batch_input.currentData()
        department_id = self.department_input.currentData()

        self.batch_input.blockSignals(True)
        self.batch_input.clear()

        for batch in self.batch_records.values():
            if batch.department_id == department_id:
                self.batch_input.addItem(batch.name, batch.id)

        index = self.batch_input.findData(previous_batch)
        if index >= 0:
            self.batch_input.setCurrentIndex(index)

        self.batch_input.blockSignals(False)
        self.load_semester_options()

    def load_semester_options(self):
        previous_semester = self.semester_input.currentData()
        batch_id = self.batch_input.currentData()

        self.semester_input.blockSignals(True)
        self.semester_input.clear()

        semesters = sorted(
            self.semester_records.values(), key=lambda item: item.number
        )

        for semester in semesters:
            if semester.batch_id == batch_id:
                self.semester_input.addItem(
                    semester_name(semester), semester.id
                )

        index = self.semester_input.findData(previous_semester)
        if index >= 0:
            self.semester_input.setCurrentIndex(index)

        self.semester_input.blockSignals(False)
        self.update_create_button()

    def update_create_button(self):
        self.department_auto_button.setEnabled(admin_browsing() and self.department_input.currentData() is not None)
        self.create_button.setEnabled(
            self.semester_input.currentData() is not None
        )

    def create_plan(self):
        try:
            plan_id = create_routine_plan(
                department_id=self.department_input.currentData(),
                name=self.plan_name_input.text(),
                academic_session=self.session_input.text(),
                semester_id=self.semester_input.currentData(),
            )
        except (ValueError, SQLAlchemyError) as error:
            QMessageBox.warning(self, "Cannot Create Routine", str(error))
            return

        self.selected_plan_id = plan_id
        self.plan_name_input.clear()

        # Automatically schedule all courses immediately upon creation!
        try:
            auto_schedule_routine_plan(plan_id, clear_existing=True)
        except Exception as error:
            print("Auto-schedule on create:", error)

        if not self.refresh_plans():
            return

        self.pages.setCurrentIndex(1)
        self.load_selected_grid()

    def open_selected_plan(self):
        row = self.plans_table.currentRow()
        if row < 0:
            QMessageBox.information(
                self, "Select Routine", "Select a routine from the list first."
            )
            return

        item = self.plans_table.item(row, 0)
        if item is None:
            return

        plan_id = item.data(Qt.ItemDataRole.UserRole)
        if not self.refresh_plans():
            return

        plan = self.plan_records.get(plan_id)
        if plan is None:
            QMessageBox.warning(
                self, "Routine Missing", "This routine no longer exists."
            )
            return

        if plan.semester_id is None:
            choices = []
            for semester in sorted(
                self.semester_records.values(),
                key=lambda item: (item.batch_id, item.number),
            ):
                batch = self.batch_records.get(semester.batch_id)
                if batch and batch.department_id == plan.department_id:
                    choices.append(
                        (
                            semester.id,
                            f"{batch.name} • {semester_name(semester)}",
                        )
                    )

            if not choices:
                QMessageBox.warning(
                    self,
                    "No Semester",
                    "Add a Batch/Semester in Academic Data first.",
                )
                return

            choice, accepted = QInputDialog.getItem(
                self,
                "Assign Routine",
                "Choose Batch & Semester for this routine:",
                [label for _, label in choices],
                0,
                False,
            )
            if not accepted:
                return

            semester_id = next(
                item_id for item_id, label in choices if label == choice
            )
            try:
                bind_routine_plan(plan_id, semester_id)
            except (ValueError, SQLAlchemyError) as error:
                QMessageBox.warning(
                    self, "Cannot Assign Routine", str(error)
                )
                return

        self.selected_plan_id = plan_id
        if not self.refresh_plans():
            return

        # If routine is Draft and currently empty, auto-schedule automatically right away!
        try:
            existing_entries = get_routine_entries(plan_id)
            if not existing_entries and plan.status == "Draft":
                auto_schedule_routine_plan(plan_id, clear_existing=False)
        except Exception as error:
            print("Auto-schedule on open:", error)

        self.pages.setCurrentIndex(1)
        self.load_selected_grid()

    def load_selected_grid(self):
        self.assignment_notice.hide()
        self._refresh_department_routine_choices()
        self.grid.plan_id = self.selected_plan_id
        self.grid.reload_slots()

        plan = self.plan_records.get(self.selected_plan_id)
        semester = (
            self.semester_records.get(plan.semester_id) if plan else None
        )
        batch = (
            self.batch_records.get(semester.batch_id) if semester else None
        )

        if plan is None or semester is None or batch is None:
            self.shelf.context_label.clear()
            self.grid.filters.set_records([])
            self.shelf.update_offerings([])
            self.plan_heading.setText("No valid Batch routine is open.")
            self.selection_label.setText(
                "Return to the list and open a routine."
            )
            return False

        department = self.department_records.get(plan.department_id)
        department_code = department.code if department else "Unknown"
        self.shelf.context_label.setText(
            f'{department_code} · {batch.name} · {semester_name(semester)}'
        )

        is_draft = plan.status == "Draft"
        status_badge = "Draft" if is_draft else "Published (Locked — Return to Draft to edit)"
        self.plan_heading.setText(
            f"Routine: {plan.name}  [{status_badge}]\n"
            f"Department: {department_code}  •  Batch: {batch.name}  •  "
            f"{semester_name(semester)}  •  Session: {plan.academic_session}"
        )

        self.grid.setEnabled(True)
        self.shelf.setEnabled(True)
        self.grid.set_editable(is_draft)
        self.shelf.editable = is_draft
        self.auto_btn.setEnabled(is_draft)
        self.clear_btn.setEnabled(is_draft)
        self.builder_publish_btn.setEnabled(is_draft)
        self.builder_draft_btn.setEnabled(not is_draft)

        try:
            entries = get_routine_entries(plan.id)
            offerings = {item.id: item for item in get_course_offerings()}
            courses = {item.id: item for item in get_courses()}
            teachers = {item.id: item for item in get_teachers()}
            rooms = {item.id: item for item in get_rooms()}
            stats = get_semester_offering_stats(plan.id, plan.semester_id)
            self.shelf.update_offerings(stats)
        except (ValueError,SQLAlchemyError) as error:
            self.selection_label.setText(f"Could not load routine classes: {error}")
            return False

        mismatches = sum(getattr(entry,'stored_teacher_id',entry.teacher_id)!=entry.teacher_id for entry in entries)
        self.assignment_notice.setVisible(bool(mismatches))
        self.sync_teachers_button.setEnabled(is_draft and bool(mismatches))
        self.assignment_message.setText(
            f'{mismatches} saved teacher assignment(s) differ from Course Offerings. '
            'The grid shows the offering teachers. '+
            ('Sync teachers to update saved assignments without moving classes.' if is_draft else
             'Return to Draft, then sync teachers to update the saved assignments.'))

        columns = {
            slot.number: column for column, slot in enumerate(self.grid.slots)
        }

        for entry in entries:
            if (
                entry.day_of_week not in self.grid.working_days
                or entry.slot_number not in columns
            ):
                continue

            offering = offerings.get(entry.course_offering_id)
            course = courses.get(offering.course_id) if offering else None
            teacher = teachers.get(entry.teacher_id)
            room = rooms.get(entry.room_id)

            room_text = (
                f"{room.room_name}"
                if room
                else "No Room"
            )
            course_code = (
                (course.display_code or course.full_code)
                if course
                else "Unknown"
            )
            short_name = get_course_short_name(course, course.title if course else "")
            teacher_code = teacher.code if teacher else "Unknown"
            is_lab = course and course.course_category == "Lab"

            icon = "🧪" if is_lab else "📘"
            display_header = (
                f"{icon} {course_code} ({short_name})"
                if short_name
                else f"{icon} {course_code}"
            )
            item = QTableWidgetItem(
                f"{display_header}\n👤 {teacher_code} • 📍 {room_text}"
            )
            item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

            bold_font = QFont()
            bold_font.setPointSize(10)
            bold_font.setBold(True)
            item.setFont(bold_font)

            if is_lab:
                item.setBackground(QColor("#082f49"))
                item.setForeground(QColor("#38bdf8"))
            else:
                item.setBackground(QColor("#1e1b4b"))
                item.setForeground(QColor("#e0e7ff"))

            course_title = course.title if course else "Unknown"
            teacher_name = teacher.name if teacher else "Unknown"
            full_room_text = (
                f"{room.building_name} - {room.room_name}"
                if room
                else "Not assigned"
            )
            tooltip = (
                f"Course: {course_title} ({course_code})"
                + (f" [{short_name}]" if short_name else "")
                + f"\nType: {'Lab' if is_lab else 'Theory'}\n"
                f"Teacher: {teacher_name} ({teacher_code})\n"
                f"Room: {full_room_text}\n\n"
                f"• Drag this card to another slot to move or swap\n"
                f"• Right-click for options (Edit or Unschedule)"
            )
            item.setToolTip(tooltip)
            item.setData(
                Qt.ItemDataRole.UserRole,
                {
                    "is_occupied": True,
                    "entry_id": entry.id,
                    "offering_id": entry.course_offering_id,
                    "day": entry.day_of_week,
                    "slot_number": entry.slot_number,
                    "course_code": course_code,
                    "short_name": short_name,
                    "teacher_code": teacher_code,
                    "teacher_id": entry.teacher_id,
                    "room_id": entry.room_id,
                    "room_name": room_text,
                    "category": "Lab" if is_lab else "Theory",
                    "consecutive": (
                        offering.consecutive_slots if offering else 1
                    ),
                },
            )

            row_idx = self.grid.working_days.index(entry.day_of_week)
            col_idx = columns[entry.slot_number]
            self.grid.table.setItem(row_idx, col_idx, item)

        self.grid.filters.set_records([
            {'id': e.id, 'teacher': e.teacher_id, 'room': e.room_id,
             'type': courses[offerings[e.course_offering_id].course_id].course_category,
             'search': [courses[offerings[e.course_offering_id].course_id].full_code,
                        courses[offerings[e.course_offering_id].course_id].display_code,
                        courses[offerings[e.course_offering_id].course_id].short_name,
                        courses[offerings[e.course_offering_id].course_id].title,
                        teachers[e.teacher_id].name if e.teacher_id in teachers else '',
                        teachers[e.teacher_id].code if e.teacher_id in teachers else '',
                        rooms[e.room_id].room_name if e.room_id in rooms else '',
                        rooms[e.room_id].building_name if e.room_id in rooms else '']}
            for e in entries if e.course_offering_id in offerings and offerings[e.course_offering_id].course_id in courses],
            {'teacher': {t.id:f'{t.code} — {t.name}' for t in teachers.values()},
             'room': {r.id:f'{r.building_name} — {r.room_name}' for r in rooms.values()}})

        total_sessions = sum(s["weekly_sessions"] for s in stats)
        placed_sessions = sum(s["scheduled_sessions"] for s in stats)

        if placed_sessions == total_sessions and total_sessions > 0:
            self.selection_label.setText(
                f"🎉 All {total_sessions} required sessions are automatically scheduled! "
                "Drag cards on the grid to organize/swap, then click 'Preview & Generate PDF'."
            )
        else:
            self.selection_label.setText(
                f"Status: {placed_sessions}/{total_sessions} sessions scheduled. "
                "Drag cards on the grid to organize or swap slots, or drag from the shelf. Click 'Preview & Generate PDF' when ready."
            )

        return True

    def handle_sync_teachers(self):
        from offering_assignment_service import sync_plan_teachers
        if self.selected_plan_id is None:
            return
        try:
            count = sync_plan_teachers(self.selected_plan_id)
        except (ValueError,SQLAlchemyError) as error:
            QMessageBox.warning(self,'Cannot Sync Teachers',str(error))
            return
        self.load_selected_grid()
        self.selection_label.setText(f'Synced {count} teacher assignment(s) from Course Offerings. Class times and rooms were preserved.')
        self.assignments_changed.emit()

    def open_department_scheduler(self):
        from department_schedule_dialog import DepartmentScheduleDialog
        try:
            dialog = DepartmentScheduleDialog(self.department_input.currentData(),self.session_input.text(),self)
            dialog.scheduled.connect(self._department_scheduled)
            dialog.exec()
        except (ValueError,AuthError,SQLAlchemyError) as error:
            QMessageBox.warning(self,'Department Auto-Schedule',str(error))

    def _department_scheduled(self,result):
        if not result.get('success'):
            return
        self._department_plan_ids = list(result.get('plan_ids', []))
        if self.selected_plan_id not in self._department_plan_ids:
            self.selected_plan_id = next(iter(self._department_plan_ids), None)
        if self.refresh_plans() and self.selected_plan_id in self.plan_records:
            self.pages.setCurrentIndex(1)
            self.load_selected_grid()
            self.selection_label.setText(result['message'])
        self.assignments_changed.emit()

    def _refresh_department_routine_choices(self):
        self._department_plan_ids = [plan_id for plan_id in self._department_plan_ids
                                     if plan_id in self.plan_records]
        picker = self.department_routine_input
        picker.blockSignals(True)
        picker.clear()
        for plan_id in self._department_plan_ids:
            plan = self.plan_records[plan_id]
            semester = self.semester_records.get(plan.semester_id)
            batch = self.batch_records.get(semester.batch_id) if semester else None
            label = f'{batch.name} · {semester_name(semester)}' if batch and semester else plan.name
            picker.addItem(label, plan_id)
        picker.setCurrentIndex(picker.findData(self.selected_plan_id))
        picker.blockSignals(False)
        self.department_results.setVisible(len(self._department_plan_ids) > 1
                                           and self.selected_plan_id in self._department_plan_ids)

    def _open_department_routine(self):
        plan_id = self.department_routine_input.currentData()
        if plan_id is not None and plan_id != self.selected_plan_id:
            self.selected_plan_id = plan_id
            self.load_selected_grid()

    def handle_auto_schedule(self):
        plan = self.plan_records.get(self.selected_plan_id)
        if plan is None or plan.status != "Draft":
            return

        answer = QMessageBox.question(
            self,
            "Auto-Schedule Routine",
            "Automatically allocate slots for all course offerings?\n\n"
            "• Respects teacher, room and batch conflict rules.\n"
            "• Keeps consecutive teaching slots together, pausing across lunch when needed.\n"
            "• Existing slots in this draft routine will be re-optimized.\n\n"
            "Continue?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return

        try:
            result = auto_schedule_routine_plan(plan.id, clear_existing=True)
            self.load_selected_grid()

            if result["success"]:
                QMessageBox.information(
                    self,
                    "Auto-Schedule Complete" if result['placed_sessions'] == result['total_sessions'] else "Some Sessions Still Pending",
                    f"{result['message']}\n\n"
                    "You can now drag and drop any class card on the grid to fine-tune the routine!",
                )
            else:
                QMessageBox.warning(
                    self, "Auto-Schedule Notice", result["message"]
                )
        except Exception as error:
            QMessageBox.warning(
                self, "Auto-Schedule Failed", f"An error occurred: {error}"
            )

    def handle_clear_slots(self):
        plan = self.plan_records.get(self.selected_plan_id)
        if plan is None or plan.status != "Draft":
            return

        answer = QMessageBox.question(
            self,
            "Clear Grid",
            "Clear all classes from this draft routine grid?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return

        try:
            entries = get_routine_entries(plan.id)
            for e in entries:
                delete_routine_entry(e.id)
            self.load_selected_grid()
            self.selection_label.setText("Grid cleared. All slots are now free.")
        except Exception as error:
            QMessageBox.warning(self, "Cannot Clear Slots", str(error))

    def handle_session_moved(
        self, src_day: str, src_slot: int, dst_day: str, dst_slot: int
    ):
        plan = self.plan_records.get(self.selected_plan_id)
        if plan is None or plan.status != "Draft":
            return

        try:
            move_routine_session(
                plan_id=plan.id,
                source_day=src_day,
                source_slot=src_slot,
                target_day=dst_day,
                target_slot=dst_slot,
            )
            self._refresh_after_drop()
            self.selection_label.setText(
                f"✅ Moved/swapped sessions. Following classes were shifted later on the same day where needed."
            )
        except Exception as error:
            self.selection_label.setText(f"⚠️ Cannot move: {error}")
            QMessageBox.warning(
                self, "Cannot Move Class", f"Invalid move:\n\n{error}"
            )

    def preview_offering_drop(self, plan_id, offering_id, day, slot):
        try:
            if plan_id != self.selected_plan_id:
                raise ValueError("Use the current routine's Course Offerings shelf.")
            return get_offering_drop_options(plan_id, offering_id, day, slot)
        except (ValueError, AuthError, SQLAlchemyError) as error:
            return {"valid": False, "reason": str(error), "mode": "place", "consecutive_slots": 1}

    def handle_offering_dropped(self, plan_id, offering_id, dst_day, dst_slot):
        try:
            if plan_id != self.selected_plan_id:
                raise ValueError("This drag belongs to a different routine.")
            options = get_offering_drop_options(plan_id, offering_id, dst_day, dst_slot)
            if not options["valid"]:
                raise ValueError(options["reason"])
            source_entry = None
            if options["mode"] == "move":
                if len(options["sessions"]) == 1:
                    source_entry = options["sessions"][0]["entry_id"]
                else:
                    picker = ScheduledSessionPicker(options["sessions"], f"{dst_day}, Slot {dst_slot}", self)
                    try:
                        if picker.exec() != QDialog.DialogCode.Accepted:
                            self.selection_label.setText("Move cancelled.")
                            return False
                        source_entry = picker.selected_entry_id()
                        if source_entry is None:
                            raise ValueError("Choose a scheduled session to move.")
                    finally:
                        picker.deleteLater()
            if plan_id != self.selected_plan_id:
                raise ValueError("The open routine changed. Drag from its current shelf.")
            drop_course_offering(plan_id, offering_id, dst_day, dst_slot, source_entry)
            self._refresh_after_drop()
            action = "Moved" if options["mode"] == "move" else "Placed"
            self.selection_label.setText(
                f"{action} one session on {dst_day}; following classes adjusted where needed.\n{self.shelf.counter_label.text()}"
            )
            return True
        except (ValueError, AuthError, SQLAlchemyError) as error:
            self.selection_label.setText(f"Cannot drop offering: {error}")
            return False

    def _refresh_after_drop(self):
        table = self.grid.table
        bars = (table.horizontalScrollBar(), table.verticalScrollBar(),
                self.shelf.scroll.verticalScrollBar(), self.pages.currentWidget().verticalScrollBar())
        positions = [bar.value() for bar in bars]
        item = table.currentItem()
        selected = item.data(Qt.ItemDataRole.UserRole) if item else None
        self.load_selected_grid()

        def restore():
            if selected and selected.get("day") in self.grid.working_days:
                column = next((i for i, slot in enumerate(self.grid.slots)
                               if slot.number == selected.get("slot_number")), -1)
                if column >= 0:
                    table.setCurrentCell(self.grid.working_days.index(selected["day"]), column)
            for bar, value in zip(bars, positions):
                bar.setValue(value)
        QTimer.singleShot(0, self, restore)

    def handle_unschedule_slot(self, day: str, slot: int):
        plan = self.plan_records.get(self.selected_plan_id)
        if plan is None or plan.status != "Draft":
            return

        try:
            unschedule_slot_session(plan.id, day, slot)
            self.load_selected_grid()
            self.selection_label.setText(
                f"🗑️ Class on {day} Slot {slot} unscheduled and returned to offerings shelf."
            )
        except Exception as error:
            QMessageBox.warning(self, "Cannot Unschedule", str(error))

    def handle_preview_pdf(self):
        plan = self.plan_records.get(self.selected_plan_id)
        if plan is None:
            return

        try:
            entries = get_routine_entries(plan.id)
            if not entries:
                QMessageBox.information(
                    self,
                    "Empty Routine",
                    "This routine currently has no scheduled classes.\n"
                    "Use '⚡ Auto-Schedule Slots' or drag courses onto the grid before generating PDF.",
                )
                return

            stats = get_semester_offering_stats(plan.id, plan.semester_id)
            unassigned_count = sum(s["remaining_sessions"] for s in stats)

            if unassigned_count > 0:
                answer = QMessageBox.question(
                    self,
                    "Pending Offerings",
                    f"Notice: {unassigned_count} session(s) are not yet scheduled on the grid.\n\n"
                    "Do you want to proceed with previewing and generating the PDF anyway?",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.Yes,
                )
                if answer != QMessageBox.StandardButton.Yes:
                    return

            snapshot = routine_pdf_snapshot(plan.id)
            pdf_bytes = build_routine_pdf(snapshot)
            dialog = RoutinePdfPreview(pdf_bytes, snapshot["name"], self)
            dialog.exec()
            dialog.deleteLater()
        except Exception as error:
            QMessageBox.warning(
                self, "Cannot Preview / Generate PDF", str(error)
            )

    def handle_slot_clicked(self, day, slot_number):
        plan = self.plan_records.get(self.selected_plan_id)
        if (
            plan is None
            or plan.semester_id is None
            or plan.status != "Draft"
        ):
            return

        slot = next(
            (item for item in self.grid.slots if item.number == slot_number),
            None,
        )
        if slot is None:
            return

        try:
            entries = get_routine_entries(plan.id, plan.semester_id)
            existing = next(
                (
                    item
                    for item in entries
                    if item.day_of_week == day
                    and item.slot_number == slot_number
                ),
                None,
            )

            dialog = RoutineCellDialog(
                semester_id=plan.semester_id,
                department_id=plan.department_id,
                slot_label=f"{self.plan_heading.text()}\n{day} • {slot.label}",
                parent=self,
                current_offering_id=(
                    existing.course_offering_id if existing else None
                ),
                current_room_id=existing.room_id if existing else None,
            )
        except (ValueError, SQLAlchemyError) as error:
            QMessageBox.warning(self, "Cannot Open Class", str(error))
            return

        try:
            while dialog.exec() == QDialog.DialogCode.Accepted:
                offering_id, room_id = dialog.selected_values()
                try:
                    if existing is None:
                        place_course_offering(
                            plan_id=plan.id,
                            semester_id=plan.semester_id,
                            offering_id=offering_id,
                            room_id=room_id,
                            day_of_week=day,
                            starting_slot_number=slot_number,
                        )
                    else:
                        replace_routine_entry(
                            entry_id=existing.id,
                            offering_id=offering_id,
                            room_id=room_id,
                        )
                except (ValueError, SQLAlchemyError) as error:
                    QMessageBox.warning(self, "Cannot Save Class", str(error))
                    continue

                self.load_selected_grid()
                self.selection_label.setText(
                    f"Class saved • {day} • {slot.label}"
                )
                break
        finally:
            dialog.deleteLater()

    def back_to_plans(self):
        self.pages.setCurrentIndex(0)
        self.refresh_plans()


def create_generate_page() -> QWidget:
    return GeneratePage()
