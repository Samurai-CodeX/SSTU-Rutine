from PySide6.QtCore import Signal
from sqlalchemy.exc import SQLAlchemyError
from directory_ui import DirectoryController
from PySide6.QtWidgets import (
    QWidget,
    QLabel,
    QVBoxLayout,
    QFormLayout,
    QGroupBox,
    QComboBox,
    QSpinBox,
    QMessageBox,
    QTableWidget,
    QTableWidgetItem,
    QHeaderView,
    QAbstractItemView,
)
from ui_components import AppButton as QPushButton

from responsive_ui import ResponsiveRow, prepare_page

from batch_service import get_batches
from course_offering_service import (
    create_course_offering,
    delete_course_offering,
    get_course_offerings,
    update_course_offering,
)
from course_service import get_courses
from department_service import get_departments
from semester_service import get_semesters
from teacher_service import get_teachers
from styles import (
    CARD_STYLE,
    DANGER_BUTTON_STYLE,
    PRIMARY_BUTTON_STYLE,
    SECONDARY_BUTTON_STYLE,
    TABLE_STYLE,
    TITLE_STYLE,
)


INFO_STYLE = """
    QLabel {
        color: #94a3b8;
        background: transparent;
        font-size: 13px;
    }
"""


class CourseOfferingDataPage(QWidget):
    offerings_changed = Signal()

    def __init__(self):
        super().__init__()

        self.selected_offering_id = None

        self.department_records = {}
        self.batch_records = {}
        self.semester_records = {}
        self.course_records = {}
        self.teacher_records = {}
        self.offering_records = {}

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(20)

        title = QLabel("Course Offerings")
        title.setWordWrap(True)
        title.setStyleSheet(TITLE_STYLE)
        layout.addWidget(title)

        description = QLabel(
            "Assign a Course and Teacher to a specific "
            "Batch Semester before building the routine."
        )
        description.setWordWrap(True)
        description.setStyleSheet(INFO_STYLE)
        layout.addWidget(description)

        offering_group = QGroupBox("Course Offering")
        offering_group.setStyleSheet(CARD_STYLE)

        offering_form = QFormLayout(offering_group)
        offering_form.setSpacing(12)

        self.semester_input = QComboBox()
        self.semester_input.currentIndexChanged.connect(
            self.refresh_course_teacher_options
        )
        offering_form.addRow(
            "Batch / Semester:",
            self.semester_input,
        )

        self.course_input = QComboBox()
        self.course_input.currentIndexChanged.connect(
            self.handle_course_change
        )
        offering_form.addRow(
            "Course:",
            self.course_input,
        )

        self.teacher_input = QComboBox()
        self.teacher_input.currentIndexChanged.connect(self.update_requirement_summary)
        offering_form.addRow(
            "Teacher:",
            self.teacher_input,
        )

        self.weekly_sessions_input = QSpinBox()
        self.weekly_sessions_input.setRange(1, 3)
        self.weekly_sessions_input.setValue(3)
        self.weekly_sessions_input.valueChanged.connect(
            self.update_requirement_summary
        )
        offering_form.addRow(
            "Sessions Per Week:",
            self.weekly_sessions_input,
        )

        self.consecutive_slots_input = QSpinBox()
        self.consecutive_slots_input.setRange(1, 4)
        self.consecutive_slots_input.setValue(1)
        self.consecutive_slots_input.valueChanged.connect(
            self.update_requirement_summary
        )
        offering_form.addRow(
            "Consecutive Slots:",
            self.consecutive_slots_input,
        )

        self.requirement_summary = QLabel()
        self.requirement_summary.setWordWrap(True)
        self.requirement_summary.setStyleSheet(
            INFO_STYLE
        )
        offering_form.addRow(
            "Weekly Requirement:",
            self.requirement_summary,
        )

        self.save_button = QPushButton(
            "Save Course Offering"
        )
        self.save_button.setStyleSheet(
            PRIMARY_BUTTON_STYLE
        )
        self.save_button.clicked.connect(
            self.save_offering
        )
        offering_form.addRow("", self.save_button)

        layout.addWidget(offering_group)

        self.offering_table = QTableWidget()
        self.offering_table.setStyleSheet(TABLE_STYLE)
        self.offering_table.setAlternatingRowColors(True)
        self.offering_table.setColumnCount(9)
        self.offering_table.setHorizontalHeaderLabels(
            [
                "ID",
                "Department",
                "Batch",
                "Semester",
                "Course",
                "Teacher",
                "Sessions/Week",
                "Consecutive",
                "Total Slots",
            ]
        )
        self.offering_table.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers
        )
        self.offering_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        self.offering_table.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
        )

        header = self.offering_table.horizontalHeader()

        for column in (0, 1, 3, 6, 7, 8):
            header.setSectionResizeMode(
                column,
                QHeaderView.ResizeMode.ResizeToContents,
            )

        for column in (2, 4, 5):
            header.setSectionResizeMode(
                column,
                QHeaderView.ResizeMode.Stretch,
            )

        layout.addWidget(self.offering_table)

        button_layout = ResponsiveRow()
        button_layout.setSpacing(10)

        self.edit_button = QPushButton("✏️ Edit Selected")
        self.edit_button.setStyleSheet(SECONDARY_BUTTON_STYLE)
        self.edit_button.clicked.connect(
            self.edit_selected_offering
        )
        button_layout.addWidget(self.edit_button)

        self.delete_button = QPushButton(
            "🗑 Delete Selected"
        )
        self.delete_button.setStyleSheet(DANGER_BUTTON_STYLE)
        self.delete_button.clicked.connect(
            self.delete_selected_offering
        )
        button_layout.addWidget(self.delete_button)

        button_layout.addStretch()
        layout.addLayout(button_layout)

        self.load_reference_data()
        self.load_semester_options()
        self.load_offerings()
        self.update_requirement_summary()
        DirectoryController(self, kind='Offering', table=self.offering_table, form=offering_group,
                            reset=self.reset_form, edit=self.edit_selected_offering, delete=self.delete_selected_offering,
                            name_column=4, category_column=-1, description='Connect courses and teachers to a batch semester, with their weekly slot requirements.')
        prepare_page(self)

    def showEvent(self, event):
        super().showEvent(event)

        self.load_reference_data()
        self.load_semester_options()
        self.load_offerings()

    def semester_code(self, semester) -> str:
        year_number = semester.year_number
        semester_number = semester.semester_in_year

        if (
            year_number is None
            or semester_number is None
        ):
            flat_number = semester.number
            year_number = (
                ((flat_number - 1) // 2) + 1
            )
            semester_number = (
                ((flat_number - 1) % 2) + 1
            )

        return (
            f"{year_number}-{semester_number}"
        )

    def load_reference_data(self):
        self.department_records = {
            department.id: department
            for department in get_departments()
        }

        self.batch_records = {
            batch.id: batch
            for batch in get_batches()
        }

        self.semester_records = {
            semester.id: semester
            for semester in get_semesters()
        }

        self.course_records = {
            course.id: course
            for course in get_courses()
        }

        self.teacher_records = {
            teacher.id: teacher
            for teacher in get_teachers()
        }

    def load_semester_options(self):
        selected_semester_id = (
            self.semester_input.currentData()
        )

        self.semester_input.blockSignals(True)
        self.semester_input.clear()

        semesters = sorted(
            self.semester_records.values(),
            key=lambda semester: (
                semester.batch_id,
                semester.number,
            ),
        )

        for semester in semesters:
            batch = self.batch_records.get(
                semester.batch_id
            )

            if batch is None:
                continue

            department = (
                self.department_records.get(
                    batch.department_id
                )
            )

            if department is None:
                department_code = (
                    f"ID {batch.department_id}"
                )
            else:
                department_code = department.code

            display_text = (
                f"{department_code} • "
                f"{batch.name} • "
                f"{self.semester_code(semester)}"
            )

            self.semester_input.addItem(
                display_text,
                semester.id,
            )

        previous_index = self.semester_input.findData(
            selected_semester_id
        )

        if selected_semester_id is not None:
            self.semester_input.setCurrentIndex(
                previous_index
            )

        self.semester_input.blockSignals(False)

        has_semesters = (
            self.semester_input.count() > 0
        )
        self.save_button.setEnabled(has_semesters)

        self.refresh_course_teacher_options()

    def selected_department_id(self):
        semester_id = (
            self.semester_input.currentData()
        )
        semester = self.semester_records.get(
            semester_id
        )

        if semester is None:
            return None

        batch = self.batch_records.get(
            semester.batch_id
        )

        if batch is None:
            return None

        return batch.department_id

    def refresh_course_teacher_options(self):
        department_id = (
            self.selected_department_id()
        )

        selected_course_id = (
            self.course_input.currentData()
        )
        selected_teacher_id = (
            self.teacher_input.currentData()
        )

        self.course_input.blockSignals(True)
        self.course_input.clear()
        self.teacher_input.clear()

        courses = [
            course
            for course in self.course_records.values()
            if course.department_id == department_id
        ]

        courses.sort(
            key=lambda course: course.full_code
        )

        for course in courses:
            display_text = (
                f"{course.full_code} • "
                f"{course.title} • "
                f"{course.course_category}"
            )

            self.course_input.addItem(
                display_text,
                course.id,
            )

        teachers = [
            teacher
            for teacher in self.teacher_records.values()
        ]

        teachers.sort(
            key=lambda teacher: (
                teacher.department_id != department_id,
                self.department_records[teacher.department_id].code
                if teacher.department_id in self.department_records else "",
                teacher.code,
                teacher.name,
            )
        )

        for teacher in teachers:
            teacher_department = self.department_records.get(teacher.department_id)
            department_label = (
                teacher_department.code if teacher_department
                else f"Department ID {teacher.department_id}"
            )
            teacher_type = (
                "Guest"
                if teacher.is_guest
                else "Regular"
            )

            display_text = (
                f"{department_label} • "
                f"{teacher.code} • "
                f"{teacher.name} • "
                f"{teacher_type}"
            )

            self.teacher_input.addItem(
                display_text,
                teacher.id,
            )

        course_index = self.course_input.findData(
            selected_course_id
        )

        if selected_course_id is not None:
            self.course_input.setCurrentIndex(
                course_index
            )

        teacher_index = self.teacher_input.findData(
            selected_teacher_id
        )

        if selected_teacher_id is not None:
            self.teacher_input.setCurrentIndex(
                teacher_index
            )

        self.course_input.blockSignals(False)

        has_valid_options = (
            department_id is not None
            and self.course_input.currentData() is not None
            and self.teacher_input.currentData() is not None
        )

        self.save_button.setEnabled(
            has_valid_options
        )

        self.update_requirement_summary()

    def handle_course_change(self):
        if self.selected_offering_id is None:
            course = self.course_records.get(
                self.course_input.currentData()
            )

            if course is not None:
                cr = float(course.credits)
                if course.course_category == "Lab":
                    self.consecutive_slots_input.setValue(2)
                    self.weekly_sessions_input.setValue(
                        max(1, int(round(cr / 1.5)))
                    )
                else:
                    self.consecutive_slots_input.setValue(1)
                    # Theory: 3 credit -> 3 slots/week, 2 credit -> 2 slots/week
                    if cr >= 3.0:
                        self.weekly_sessions_input.setValue(3)
                    elif cr >= 2.0:
                        self.weekly_sessions_input.setValue(2)
                    else:
                        self.weekly_sessions_input.setValue(1)

        self.update_requirement_summary()

    def update_requirement_summary(self):
        if hasattr(self, 'save_button'):
            self.save_button.setEnabled(all(combo.currentData() is not None for combo in
                                            (self.semester_input,self.course_input,self.teacher_input)))
        course = self.course_records.get(
            self.course_input.currentData()
        )
        weekly_sessions = (
            self.weekly_sessions_input.value()
        )
        consecutive_slots = (
            self.consecutive_slots_input.value()
        )
        total_slots = (
            weekly_sessions
            * consecutive_slots
        )

        info_parts = []
        if course is not None:
            info_parts.append(f"{course.credits} Cr {course.course_category}")
        if consecutive_slots == 2:
            info_parts.append("2 slots side-by-side in 1 day")
        elif consecutive_slots > 2:
            info_parts.append(f"{consecutive_slots} consecutive slots")

        extra_info = f" • ({', '.join(info_parts)})" if info_parts else ""

        self.requirement_summary.setText(
            f"{weekly_sessions} session(s) per week"
            f" × {consecutive_slots} slot(s)"
            f" = {total_slots} occupied slot(s){extra_info}"
        )

    def load_offerings(self):
        if hasattr(self, "directory"):
            self.directory.capture_state()
        offerings = get_course_offerings()

        self.offering_records.clear()
        self.offering_table.setRowCount(
            len(offerings)
        )

        for row, offering in enumerate(offerings):
            self.offering_records[
                offering.id
            ] = offering

            semester = self.semester_records.get(
                offering.semester_id
            )
            course = self.course_records.get(
                offering.course_id
            )
            teacher = self.teacher_records.get(
                offering.teacher_id
            )

            batch = None
            department = None

            if semester is not None:
                batch = self.batch_records.get(
                    semester.batch_id
                )

            if batch is not None:
                department = (
                    self.department_records.get(
                        batch.department_id
                    )
                )

            values = [
                str(offering.id),
                department.code if department else "Unknown",
                batch.name if batch else "Unknown",
                (
                    self.semester_code(semester)
                    if semester
                    else "Unknown"
                ),
                (
                    f"{course.full_code}\n"
                    f"{course.title}"
                    if course
                    else "Unknown"
                ),
                (
                    f"{teacher.code} • "
                    f"{teacher.name}"
                    if teacher
                    else "Unknown"
                ),
                str(offering.weekly_sessions),
                str(offering.consecutive_slots),
                str(
                    offering.weekly_sessions
                    * offering.consecutive_slots
                ),
            ]

            for column, value in enumerate(values):
                self.offering_table.setItem(
                    row,
                    column,
                    QTableWidgetItem(value),
                )

        self.offering_table.setWordWrap(True)
        self.offering_table.resizeRowsToContents()
        for row in range(self.offering_table.rowCount()):
            self.offering_table.setRowHeight(
                row,
                max(60, self.offering_table.rowHeight(row)),
            )
        if hasattr(self, "directory"):
            self.directory.refresh()

    def get_selected_offering(self):
        rows = (
            self.offering_table
            .selectionModel()
            .selectedRows()
        )

        if not rows:
            QMessageBox.warning(
                self,
                "No Offering Selected",
                "Select a Course Offering first.",
            )
            return None

        row = rows[0].row()
        offering_id = int(
            self.offering_table.item(
                row,
                0,
            ).text()
        )

        return self.offering_records.get(
            offering_id
        )

    def edit_selected_offering(self):
        offering = self.get_selected_offering()

        if offering is None:
            return

        self.selected_offering_id = offering.id

        semester_index = (
            self.semester_input.findData(
                offering.semester_id
            )
        )

        if semester_index >= 0:
            self.semester_input.setCurrentIndex(
                semester_index
            )

        self.refresh_course_teacher_options()

        course_index = self.course_input.findData(
            offering.course_id
        )
        teacher_index = self.teacher_input.findData(
            offering.teacher_id
        )

        if course_index >= 0:
            self.course_input.setCurrentIndex(
                course_index
            )

        if teacher_index >= 0:
            self.teacher_input.setCurrentIndex(
                teacher_index
            )

        self.weekly_sessions_input.setValue(
            offering.weekly_sessions
        )
        self.consecutive_slots_input.setValue(
            offering.consecutive_slots
        )

        self.save_button.setText(
            "Update Course Offering"
        )

    def delete_selected_offering(self):
        offering = self.get_selected_offering()

        if offering is None:
            return

        course = self.course_records.get(
            offering.course_id
        )

        course_name = (
            course.full_code
            if course
            else f"ID {offering.course_id}"
        )

        answer = QMessageBox.question(
            self,
            "Delete Course Offering",
            f"Delete offering '{course_name}'?",
            QMessageBox.StandardButton.Yes
            | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )

        if answer != QMessageBox.StandardButton.Yes:
            return

        try:
            delete_course_offering(
                offering.id
            )

        except (ValueError,SQLAlchemyError) as error:
            QMessageBox.warning(
                self,
                "Cannot Delete Offering",
                str(error),
            )
            return

        if (
            self.selected_offering_id
            == offering.id
        ):
            self.reset_form()

        self.load_offerings()
        self.offerings_changed.emit()

        QMessageBox.information(
            self,
            "Offering Deleted",
            "Course Offering deleted successfully.",
        )

    def save_offering(self):
        semester_id = (
            self.semester_input.currentData()
        )
        course_id = self.course_input.currentData()
        teacher_id = (
            self.teacher_input.currentData()
        )

        if (
            semester_id is None
            or course_id is None
            or teacher_id is None
        ):
            QMessageBox.warning(
                self,
                "Cannot Save Offering",
                "Select a valid Semester, Course, "
                "and Teacher.",
            )
            return

        weekly_sessions = (
            self.weekly_sessions_input.value()
        )
        consecutive_slots = (
            self.consecutive_slots_input.value()
        )

        try:
            if self.selected_offering_id is None:
                offering_id = (
                    create_course_offering(
                        semester_id=semester_id,
                        course_id=course_id,
                        teacher_id=teacher_id,
                        weekly_sessions=weekly_sessions,
                        consecutive_slots=(
                            consecutive_slots
                        ),
                    )
                )

                message = (
                    "Course Offering saved.\n"
                    f"ID: {offering_id}"
                )
            else:
                result = update_course_offering(
                    offering_id=(
                        self.selected_offering_id
                    ),
                    semester_id=semester_id,
                    course_id=course_id,
                    teacher_id=teacher_id,
                    weekly_sessions=weekly_sessions,
                    consecutive_slots=(
                        consecutive_slots
                    ),
                )

                message = (
                    "Course Offering updated."
                )
                if result['adjusted_sessions']:
                    message += f"\n{result['adjusted_sessions']} scheduled session(s) adjusted to the saved requirements."
                if result['removed_sessions']:
                    message += f"\n{result['removed_sessions']} old placement(s) removed to match the edited requirements."
                if result['pending_sessions']:
                    message += f"\n{result['pending_sessions']} session(s) are pending; other courses were preserved."
                if result['notes']:
                    message += '\n\n' + '\n'.join(result['notes'])

        except (ValueError,SQLAlchemyError) as error:
            QMessageBox.warning(
                self,
                "Cannot Save Offering",
                str(error),
            )
            return

        QMessageBox.information(
            self,
            "Success",
            message,
        )

        self.reset_form()
        self.load_offerings()
        self.offerings_changed.emit()

    def reset_form(self):
        self.selected_offering_id = None
        self.offering_table.clearSelection()
        self.save_button.setText(
            "Save Course Offering"
        )
        self.handle_course_change()
        if hasattr(self, "directory"):
            self.directory.finish_save()


def create_course_offering_data_page() -> QWidget:
    return CourseOfferingDataPage()
