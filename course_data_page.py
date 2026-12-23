from directory_ui import DirectoryController
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QWidget,
    QLabel,
    QVBoxLayout,
    QFormLayout,
    QGroupBox,
    QComboBox,
    QLineEdit,
    QDoubleSpinBox,
    QMessageBox,
    QTableWidget,
    QTableWidgetItem,
    QHeaderView,
    QAbstractItemView,
)
from ui_components import AppButton as QPushButton

from course_service import (
    create_course,
    delete_course,
    get_courses,
    update_course,
    get_course_short_name,
)
from department_service import get_departments
from responsive_ui import ResponsiveRow, prepare_page

from styles import (
    CARD_STYLE,
    DANGER_BUTTON_STYLE,
    PRIMARY_BUTTON_STYLE,
    SECONDARY_BUTTON_STYLE,
    TABLE_STYLE,
    TITLE_STYLE,
)


class CourseDataPage(QWidget):
    courses_changed = Signal()

    def __init__(self):
        super().__init__()

        self.selected_course_id = None
        self.department_codes = {}
        self.course_records = {}

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(20)

        title = QLabel("Courses")
        title.setWordWrap(True)
        title.setStyleSheet(TITLE_STYLE)
        layout.addWidget(title)

        course_group = QGroupBox("Course")
        course_group.setStyleSheet(CARD_STYLE)

        course_form = QFormLayout(course_group)
        course_form.setSpacing(12)

        self.department_input = QComboBox()
        course_form.addRow(
            "Department:",
            self.department_input,
        )

        self.full_code_input = QLineEdit()
        self.full_code_input.setPlaceholderText(
            "Example: CSE-2201"
        )
        self.full_code_input.setMaxLength(50)
        course_form.addRow(
            "Full Course Code:",
            self.full_code_input,
        )

        self.display_code_input = QLineEdit()
        self.display_code_input.setPlaceholderText(
            "Example: CSE 2201"
        )
        self.display_code_input.setMaxLength(20)
        course_form.addRow(
            "Display Code:",
            self.display_code_input,
        )

        self.title_input = QLineEdit()
        self.title_input.setPlaceholderText(
            "Example: Data Structures"
        )
        course_form.addRow(
            "Course Title:",
            self.title_input,
        )

        self.short_name_input = QLineEdit()
        self.short_name_input.setPlaceholderText(
            "Acronym e.g. ToC, DLD, DE, SAD (auto-generated if empty)"
        )
        self.short_name_input.setMaxLength(20)
        course_form.addRow(
            "Short Name (Acronym):",
            self.short_name_input,
        )

        self.credits_input = QDoubleSpinBox()
        self.credits_input.setRange(0.25, 3.00)
        self.credits_input.setSingleStep(0.25)
        self.credits_input.setDecimals(2)
        self.credits_input.setValue(3.00)
        course_form.addRow(
            "Credits:",
            self.credits_input,
        )

        self.course_type_input = QComboBox()
        self.course_type_input.addItems(
            [
                "Core Course",
                "Elective",
                "GED",
            ]
        )
        course_form.addRow(
            "Course Type:",
            self.course_type_input,
        )

        self.course_category_input = QComboBox()
        self.course_category_input.addItems(
            [
                "Theory",
                "Lab",
            ]
        )
        course_form.addRow(
            "Course Category:",
            self.course_category_input,
        )

        self.save_button = QPushButton("Save Course")
        self.save_button.setStyleSheet(
            PRIMARY_BUTTON_STYLE
        )
        self.save_button.clicked.connect(
            self.save_course
        )
        course_form.addRow("", self.save_button)

        layout.addWidget(course_group)

        self.course_table = QTableWidget()
        self.course_table.setStyleSheet(TABLE_STYLE)
        self.course_table.setAlternatingRowColors(True)
        self.course_table.setWordWrap(False)
        self.course_table.setColumnCount(9)
        self.course_table.setHorizontalHeaderLabels(
            [
                "ID",
                "Department",
                "Course Code",
                "Course Name",
                "Short Name",
                "Display Code",
                "Credits",
                "Course Type",
                "Category",
            ]
        )
        self.course_table.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers
        )
        self.course_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        self.course_table.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
        )
        self.course_table.setMinimumHeight(220)
        self.course_table.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded
        )
        self.course_table.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded
        )
        self.course_table.setVerticalScrollMode(
            QAbstractItemView.ScrollMode.ScrollPerPixel
        )
        self.course_table.setHorizontalScrollMode(
            QAbstractItemView.ScrollMode.ScrollPerPixel
        )

        table_header = self.course_table.horizontalHeader()
        table_header.setMinimumSectionSize(55)
        for column in (0, 1, 2, 4, 5, 6, 7, 8):
            table_header.setSectionResizeMode(
                column,
                QHeaderView.ResizeMode.ResizeToContents,
            )

        table_header.setSectionResizeMode(
            3,
            QHeaderView.ResizeMode.Stretch,
        )

        layout.addWidget(self.course_table)

        button_layout = ResponsiveRow()
        button_layout.setSpacing(10)

        self.edit_button = QPushButton("✏️ Edit Selected")
        self.edit_button.setStyleSheet(SECONDARY_BUTTON_STYLE)
        self.edit_button.clicked.connect(
            self.edit_selected_course
        )
        button_layout.addWidget(self.edit_button)

        self.delete_button = QPushButton("🗑 Delete Selected")
        self.delete_button.setStyleSheet(DANGER_BUTTON_STYLE)
        self.delete_button.clicked.connect(
            self.delete_selected_course
        )
        button_layout.addWidget(self.delete_button)

        button_layout.addStretch()
        layout.addLayout(button_layout)

        self.load_departments()
        self.load_courses()
        DirectoryController(self, kind='Course', table=self.course_table, form=course_group,
                            reset=self.reset_form, edit=self.edit_selected_course, delete=self.delete_selected_course,
                            name_column=3, category_column=8, description='Course titles, credits and teaching categories in one directory.')
        prepare_page(self)

    def showEvent(self, event):
        super().showEvent(event)
        self.load_departments()
        self.load_courses()

    def load_departments(self):
        selected_department_id = (
            self.department_input.currentData()
        )

        self.department_input.clear()
        self.department_codes.clear()

        departments = get_departments()

        if not departments:
            self.department_input.addItem(
                "No departments available",
                None,
            )
            self.save_button.setEnabled(False)
            return

        for department in departments:
            self.department_codes[
                department.id
            ] = department.code

            self.department_input.addItem(
                (
                    f"{department.code} - "
                    f"{department.name}"
                ),
                department.id,
            )

        self.save_button.setEnabled(True)

        previous_index = self.department_input.findData(
            selected_department_id
        )

        if previous_index >= 0:
            self.department_input.setCurrentIndex(
                previous_index
            )

    def load_courses(self):
        if hasattr(self, "directory"):
            self.directory.capture_state()
        courses = get_courses()

        self.course_records.clear()
        self.course_table.setRowCount(len(courses))
        self.course_table.setWordWrap(False)

        for row, course in enumerate(courses):
            self.course_records[course.id] = course
            department_code = self.department_codes.get(
                course.department_id,
                f"ID {course.department_id}",
            )

            short_name = getattr(course, "short_name", None) or get_course_short_name(course, course.title)
            values = [
                str(course.id),
                department_code,
                course.full_code,
                course.title,
                short_name or "",
                course.display_code or "",
                f"{course.credits:.2f}",
                course.course_type,
                course.course_category,
            ]

            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                if column == 2:
                    item.setToolTip(f"Full Code: {course.full_code}")
                elif column == 3:
                    item.setToolTip(f"Course Title: {course.title}")
                elif column == 4:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    item.setToolTip(f"Short Name: {value}")
                    font = item.font()
                    font.setBold(True)
                    item.setFont(font)
                    item.setForeground(QColor("#818cf8"))
                elif column in (0, 6):
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.course_table.setItem(row, column, item)

        self.course_table.resizeColumnsToContents()
        self.course_table.horizontalHeader().setSectionResizeMode(
            3,
            QHeaderView.ResizeMode.Stretch,
        )
        for row in range(self.course_table.rowCount()):
            self.course_table.setRowHeight(row, 44)
        if hasattr(self, "directory"):
            self.directory.refresh()

    def get_selected_course(self):
        selected_rows = (
            self.course_table
            .selectionModel()
            .selectedRows()
        )

        if not selected_rows:
            QMessageBox.warning(
                self,
                "No Course Selected",
                "Select a course from the table first.",
            )
            return None

        row = selected_rows[0].row()
        course_id = int(
            self.course_table.item(row, 0).text()
        )

        course = self.course_records.get(
            course_id
        )

        if course is None:
            QMessageBox.warning(
                self,
                "Course Not Found",
                "The selected course could not be loaded.",
            )
            return None

        return course

    def edit_selected_course(self):
        course = self.get_selected_course()

        if course is None:
            return

        department_index = (
            self.department_input.findData(
                course.department_id
            )
        )
        type_index = (
            self.course_type_input.findText(
                course.course_type
            )
        )
        category_index = (
            self.course_category_input.findText(
                course.course_category
            )
        )

        if department_index >= 0:
            self.department_input.setCurrentIndex(
                department_index
            )

        if type_index >= 0:
            self.course_type_input.setCurrentIndex(
                type_index
            )

        if category_index >= 0:
            self.course_category_input.setCurrentIndex(
                category_index
            )

        self.selected_course_id = course.id
        self.full_code_input.setText(
            course.full_code
        )
        self.display_code_input.setText(
            course.display_code or ""
        )
        self.title_input.setText(
            course.title
        )
        self.short_name_input.setText(
            getattr(course, "short_name", "") or ""
        )
        self.credits_input.setValue(
            float(course.credits)
        )

        self.save_button.setText("Update Course")
        self.full_code_input.setFocus()

    def delete_selected_course(self):
        course = self.get_selected_course()

        if course is None:
            return

        answer = QMessageBox.question(
            self,
            "Delete Course",
            (
                f"Delete course "
                f"'{course.full_code} - {course.title}'?"
            ),
            QMessageBox.StandardButton.Yes
            | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )

        if answer != QMessageBox.StandardButton.Yes:
            return

        try:
            delete_course(course.id)

        except ValueError as error:
            QMessageBox.warning(
                self,
                "Cannot Delete Course",
                str(error),
            )
            return

        if self.selected_course_id == course.id:
            self.reset_form()

        self.load_courses()

        QMessageBox.information(
            self,
            "Course Deleted",
            "Course deleted successfully.",
        )
        self.courses_changed.emit()

    def save_course(self):
        department_id = (
            self.department_input.currentData()
        )

        if department_id is None:
            QMessageBox.warning(
                self,
                "Cannot Save Course",
                "Please select a valid department.",
            )
            return

        full_code = self.full_code_input.text()
        display_code = self.display_code_input.text()
        title = self.title_input.text()
        short_name = self.short_name_input.text()
        credits = self.credits_input.value()
        course_type = (
            self.course_type_input.currentText()
        )
        course_category = (
            self.course_category_input.currentText()
        )

        try:
            if self.selected_course_id is None:
                course_id = create_course(
                    department_id=department_id,
                    full_code=full_code,
                    display_code=display_code,
                    title=title,
                    credits=credits,
                    course_type=course_type,
                    course_category=course_category,
                    short_name=short_name,
                )

                message = (
                    "Course saved successfully.\n"
                    f"ID: {course_id}"
                )
            else:
                update_course(
                    course_id=self.selected_course_id,
                    department_id=department_id,
                    full_code=full_code,
                    display_code=display_code,
                    title=title,
                    credits=credits,
                    course_type=course_type,
                    course_category=course_category,
                    short_name=short_name,
                )

                message = "Course updated successfully."

        except ValueError as error:
            QMessageBox.warning(
                self,
                "Cannot Save Course",
                str(error),
            )
            return

        QMessageBox.information(
            self,
            "Success",
            message,
        )

        self.reset_form()
        self.load_courses()
        self.courses_changed.emit()

    def reset_form(self):
        self.selected_course_id = None

        self.full_code_input.clear()
        self.display_code_input.clear()
        self.title_input.clear()
        self.short_name_input.clear()
        self.credits_input.setValue(3.00)
        self.course_type_input.setCurrentIndex(0)
        self.course_category_input.setCurrentIndex(0)

        self.course_table.clearSelection()
        self.save_button.setText("Save Course")
        self.full_code_input.setFocus()
        if hasattr(self, "directory"):
            self.directory.finish_save()


def create_course_data_page() -> QWidget:
    return CourseDataPage()
