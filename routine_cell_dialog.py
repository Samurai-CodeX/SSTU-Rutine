from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QVBoxLayout,
    QHBoxLayout,
    QFormLayout,
    QLabel,
    QComboBox,
    QDialogButtonBox,
    QListWidget,
    QListWidgetItem,
)

from responsive_ui import ResponsiveDialog as QDialog

from course_offering_service import get_course_offerings
from course_service import get_courses
from teacher_service import get_teachers
from room_service import get_rooms, room_supports_course
from styles import PRIMARY_BUTTON_STYLE, CANCEL_BUTTON_STYLE, ACCENT_DIM, BG_INSET, BORDER, TEXT


class ScheduledSessionPicker(QDialog):
    """Choose a specific saved block after dropping a fully scheduled offering."""

    def __init__(self, sessions, destination, parent=None):
        super().__init__(parent)
        self.scroll_body = False
        self.setWindowTitle("Move scheduled session")
        self.resize(520, 330)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        heading = QLabel(f"Choose the session to move to {destination}.")
        heading.setWordWrap(True)
        layout.addWidget(heading)
        self.sessions = QListWidget()
        self.sessions.setWordWrap(True)
        self.sessions.setStyleSheet(f"""
            QListWidget {{ background: {BG_INSET}; color: {TEXT}; border: 1px solid {BORDER}; border-radius: 8px; }}
            QListWidget::item {{ padding: 10px; }}
            QListWidget::item:selected {{ background: {ACCENT_DIM}; }}
        """)
        for session in sessions:
            label = (f"{session['day']} · {session['start_time']:%I:%M %p}–"
                     f"{session['end_time']:%I:%M %p}\n{session['room']}")
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, session["entry_id"])
            item.setToolTip(session.get("reason") or label)
            if not session["valid"]:
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEnabled)
            self.sessions.addItem(item)
        layout.addWidget(self.sessions, 1)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel | QDialogButtonBox.StandardButton.Ok)
        self.move_button = self.buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.move_button.setText("Move session")
        self.move_button.setStyleSheet(PRIMARY_BUTTON_STYLE)
        self.move_button.setEnabled(False)
        self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setStyleSheet(CANCEL_BUTTON_STYLE)
        self.sessions.currentItemChanged.connect(
            lambda current, previous: self.move_button.setEnabled(
                current is not None and bool(current.flags() & Qt.ItemFlag.ItemIsEnabled)))
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)

    def selected_entry_id(self):
        item = self.sessions.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item is not None else None


class RoutineCellDialog(QDialog):
    def __init__(
        self,
        semester_id: int,
        department_id: int,
        slot_label: str,
        parent=None,
        current_offering_id=None,
        current_room_id=None,
    ):
        super().__init__(parent)

        self.editing = current_offering_id is not None

        self.setWindowTitle(
            "Edit Class" if self.editing else "Place Class"
        )
        self.resize(580, 520)
        self.setStyleSheet("""
            QDialog {
                background-color: #1e293b;
            }
        """)

        self.courses = {
            course.id: course
            for course in get_courses()
        }
        self.teachers = {
            teacher.id: teacher
            for teacher in get_teachers()
        }

        # Only this exact Batch/Semester's offerings.
        self.offerings = {
            offering.id: offering
            for offering in get_course_offerings()
            if offering.semester_id == semester_id
        }

        self.rooms = [
            room
            for room in get_rooms()
            if room.department_id in (None, department_id)
        ]

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(16)

        # ── Slot header banner ────────────────────────────────────────
        header_frame = QFrame()
        header_frame.setStyleSheet("""
            QFrame {
                background-color: #0f172a;
                border: 1px solid #334155;
                border-left: 4px solid #6366f1;
                border-radius: 8px;
            }
        """)
        header_layout = QVBoxLayout(header_frame)
        header_layout.setContentsMargins(14, 10, 14, 10)
        header_layout.setSpacing(2)

        title_lbl = QLabel("✏️ " + ("Edit Class" if self.editing else "Place Class"))
        title_lbl.setStyleSheet(
            "color: #a5b4fc; font-size: 13px; font-weight: bold;"
            " background: transparent; border: none;"
        )
        header_layout.addWidget(title_lbl)

        heading = QLabel(slot_label)
        heading.setWordWrap(True)
        heading.setStyleSheet(
            "color: #94a3b8; font-size: 11px; background: transparent; border: none;"
        )
        header_layout.addWidget(heading)
        layout.addWidget(header_frame)

        # ── Form ──────────────────────────────────────────────────────
        form_frame = QFrame()
        form_frame.setStyleSheet("""
            QFrame {
                background-color: #0f172a;
                border: 1px solid #273549;
                border-radius: 10px;
            }
        """)
        form_outer = QVBoxLayout(form_frame)
        form_outer.setContentsMargins(16, 14, 16, 14)

        form = QFormLayout()
        form.setSpacing(12)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
        form_outer.addLayout(form)

        # Style helper for form labels
        def make_field_label(text: str) -> QLabel:
            lbl = QLabel(text)
            lbl.setStyleSheet(
                "color: #64748b; font-size: 12px;"
                " background: transparent; border: none;"
            )
            return lbl

        self.course_input = QComboBox()
        self.course_input.setMinimumContentsLength(12)
        self.course_input.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        form.addRow(make_field_label("Course:"), self.course_input)

        self.teacher_label = QLabel()
        self.teacher_label.setWordWrap(True)
        self.teacher_label.setStyleSheet(
            "color: #e2e8f0; font-size: 12px;"
            " background: transparent; border: none;"
        )
        form.addRow(make_field_label("Teacher:"), self.teacher_label)

        self.requirement_label = QLabel()
        self.requirement_label.setWordWrap(True)
        self.requirement_label.setStyleSheet(
            "color: #a5b4fc; font-size: 12px;"
            " background: transparent; border: none;"
        )
        form.addRow(make_field_label("Requirement:"), self.requirement_label)

        self.room_input = QComboBox()
        form.addRow(make_field_label("Room:"), self.room_input)

        layout.addWidget(form_frame)

        # ── Info / warning message ────────────────────────────────────
        self.message_label = QLabel()
        self.message_label.setWordWrap(True)
        self.message_label.setStyleSheet(
            "color: #64748b; font-size: 11px; font-style: italic;"
            " background: transparent;"
        )
        layout.addWidget(self.message_label)

        # ── Buttons ───────────────────────────────────────────────────
        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)
        btn_row.addStretch()

        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel
        )
        self.save_button = self.buttons.button(
            QDialogButtonBox.StandardButton.Ok
        )
        self.save_button.setText(
            "Save Changes" if self.editing else "Place Class"
        )
        self.save_button.setStyleSheet(PRIMARY_BUTTON_STYLE)

        cancel_button = self.buttons.button(QDialogButtonBox.StandardButton.Cancel)
        cancel_button.setStyleSheet(CANCEL_BUTTON_STYLE)

        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)

        offerings = sorted(
            self.offerings.values(),
            key=lambda item: (
                self.courses[item.course_id].full_code
                if item.course_id in self.courses else ""
            ),
        )

        for offering in offerings:
            course = self.courses.get(offering.course_id)

            if course is None:
                continue

            self.course_input.addItem(
                f"{course.full_code} — {course.title}",
                offering.id,
            )

        if current_offering_id is not None:
            index = self.course_input.findData(
                current_offering_id
            )
            self.course_input.setCurrentIndex(index)

        self.course_input.currentIndexChanged.connect(
            self.update_course_details
        )
        self.update_course_details()

        room_index = self.room_input.findData(current_room_id)
        if room_index >= 0:
            self.room_input.setCurrentIndex(room_index)

    def update_course_details(self):
        previous_room = self.room_input.currentData()

        self.room_input.clear()
        self.teacher_label.setText("—")
        self.requirement_label.setText("—")

        offering = self.offerings.get(
            self.course_input.currentData()
        )

        if offering is None:
            self.save_button.setEnabled(False)
            self.message_label.setText(
                "Select an Offering for this exact Batch/Semester. "
                "Add missing Offerings in Academic Data."
            )
            return

        course = self.courses.get(offering.course_id)
        teacher = self.teachers.get(offering.teacher_id)

        if course is None or teacher is None:
            self.save_button.setEnabled(False)
            self.message_label.setText(
                "The assigned Course or Teacher could not be found."
            )
            return

        self.teacher_label.setText(
            f"{teacher.code} — {teacher.name}"
        )
        self.requirement_label.setText(
            f"{offering.weekly_sessions} session(s)/week  •  "
            f"{offering.consecutive_slots} slot(s)/session"
        )

        self.room_input.addItem("Assign room later", None)

        for room in self.rooms:
            if (
                course.course_category == "Lab"
                and not room_supports_course(room,'Lab')
            ):
                continue

            self.room_input.addItem(
                f"{room.building_name} — "
                f"{room.room_name} ({room.room_type})",
                room.id,
            )

        index = self.room_input.findData(previous_room)
        if index >= 0:
            self.room_input.setCurrentIndex(index)

        self.save_button.setEnabled(True)

        if self.editing:
            self.message_label.setText(
                "Changes are checked against other batches in this Plan. "
                "If there is a conflict, the original class stays. "
                "For a consecutive class, the whole session is replaced "
                "from its original starting slot."
            )
        else:
            self.message_label.setText(
                "Only this Batch/Semester's Offerings are shown. "
                "Teacher and assigned Room conflicts are checked "
                "within this Plan."
            )

    def selected_values(self):
        return (
            self.course_input.currentData(),
            self.room_input.currentData(),
        )
