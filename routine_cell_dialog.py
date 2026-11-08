from PySide6.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QFormLayout,
    QLabel,
    QComboBox,
    QDialogButtonBox,
)

from course_offering_service import get_course_offerings
from course_service import get_courses
from teacher_service import get_teachers
from room_service import get_rooms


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
        self.setMinimumWidth(520)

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
        layout.setSpacing(14)

        heading = QLabel(slot_label)
        heading.setWordWrap(True)
        layout.addWidget(heading)

        form = QFormLayout()
        form.setSpacing(12)
        layout.addLayout(form)

        self.course_input = QComboBox()
        self.course_input.setMinimumContentsLength(30)
        self.course_input.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        form.addRow("Course:", self.course_input)

        self.teacher_label = QLabel()
        self.teacher_label.setWordWrap(True)
        form.addRow("Assigned Teacher:", self.teacher_label)

        self.requirement_label = QLabel()
        self.requirement_label.setWordWrap(True)
        form.addRow("Requirement:", self.requirement_label)

        self.room_input = QComboBox()
        form.addRow("Room:", self.room_input)

        self.message_label = QLabel()
        self.message_label.setWordWrap(True)
        layout.addWidget(self.message_label)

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
            f"{offering.weekly_sessions} session(s) per week\n"
            f"{offering.consecutive_slots} slot(s) per session"
        )

        self.room_input.addItem("Assign room later", None)

        for room in self.rooms:
            if (
                course.course_category == "Lab"
                and room.room_type != "Lab"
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