from PySide6.QtCore import Signal
from directory_ui import DirectoryController
from PySide6.QtWidgets import (
    QWidget,
    QLabel,
    QVBoxLayout,
    QFormLayout,
    QGroupBox,
    QComboBox,
    QLineEdit,
    QMessageBox,
    QTableWidget,
    QTableWidgetItem,
    QHeaderView,
    QAbstractItemView,
)
from ui_components import AppButton as QPushButton

from department_service import get_departments
from teacher_service import (
    create_teacher,
    delete_teacher,
    get_teachers,
    update_teacher,
)
from responsive_ui import ResponsiveRow, prepare_page

from styles import (
    CARD_STYLE,
    DANGER_BUTTON_STYLE,
    PRIMARY_BUTTON_STYLE,
    SECONDARY_BUTTON_STYLE,
    TABLE_STYLE,
    TITLE_STYLE,
)


class TeacherDataPage(QWidget):
    teachers_changed = Signal()

    def __init__(self):
        super().__init__()

        self.selected_teacher_id = None
        self.department_codes = {}
        self.teacher_records = {}

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(20)

        title = QLabel("Teachers")
        title.setWordWrap(True)
        title.setStyleSheet(TITLE_STYLE)
        layout.addWidget(title)

        teacher_group = QGroupBox("Teacher")
        teacher_group.setStyleSheet(CARD_STYLE)

        teacher_form = QFormLayout(teacher_group)
        teacher_form.setSpacing(12)
        self.teacher_form = teacher_form

        self.department_input = QComboBox()
        teacher_form.addRow(
            "Department:",
            self.department_input,
        )

        self.teacher_name_input = QLineEdit()
        self.teacher_name_input.setPlaceholderText(
            "Example: Md. Anwar Hossein Wadud"
        )
        teacher_form.addRow(
            "Teacher Name:",
            self.teacher_name_input,
        )

        self.teacher_code_input = QLineEdit()
        self.teacher_code_input.setPlaceholderText(
            "Example: AHW"
        )
        self.teacher_code_input.setMaxLength(20)
        teacher_form.addRow(
            "Teacher Code:",
            self.teacher_code_input,
        )

        self.teacher_type_input = QComboBox()
        self.teacher_type_input.addItem(
            "Regular Teacher",
            False,
        )
        self.teacher_type_input.addItem(
            "Guest Lecturer",
            True,
        )
        self.teacher_type_input.currentIndexChanged.connect(
            self.update_guest_fields
        )
        teacher_form.addRow(
            "Teacher Type:",
            self.teacher_type_input,
        )

        self.designation_input = QLineEdit()
        self.designation_input.setPlaceholderText(
            "Example: Assistant Professor"
        )
        teacher_form.addRow(
            "Designation:",
            self.designation_input,
        )

        self.affiliation_input = QLineEdit()
        self.affiliation_input.setPlaceholderText(
            "Example: Another university or organization"
        )
        teacher_form.addRow(
            "External Affiliation:",
            self.affiliation_input,
        )

        self.email_input = QLineEdit()
        self.email_input.setPlaceholderText(
            "Example: teacher@sstu.ac.bd"
        )
        teacher_form.addRow(
            "Email:",
            self.email_input,
        )

        self.save_button = QPushButton("Save Teacher")
        self.save_button.setStyleSheet(
            PRIMARY_BUTTON_STYLE
        )
        self.save_button.clicked.connect(
            self.save_teacher
        )
        teacher_form.addRow("", self.save_button)

        layout.addWidget(teacher_group)

        self.teacher_table = QTableWidget()
        self.teacher_table.setStyleSheet(TABLE_STYLE)
        self.teacher_table.setAlternatingRowColors(True)
        self.teacher_table.setColumnCount(8)
        self.teacher_table.setHorizontalHeaderLabels(
            [
                "ID",
                "Department",
                "Code",
                "Teacher Name",
                "Type",
                "Designation",
                "Affiliation",
                "Email",
            ]
        )
        self.teacher_table.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers
        )
        self.teacher_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        self.teacher_table.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
        )

        table_header = self.teacher_table.horizontalHeader()

        for column in (0, 1, 2, 4):
            table_header.setSectionResizeMode(
                column,
                QHeaderView.ResizeMode.ResizeToContents,
            )

        for column in (3, 5, 6, 7):
            table_header.setSectionResizeMode(
                column,
                QHeaderView.ResizeMode.Stretch,
            )

        layout.addWidget(self.teacher_table)

        button_layout = ResponsiveRow()
        button_layout.setSpacing(10)

        self.edit_button = QPushButton("✏️ Edit Selected")
        self.edit_button.setStyleSheet(SECONDARY_BUTTON_STYLE)
        self.edit_button.clicked.connect(
            self.edit_selected_teacher
        )
        button_layout.addWidget(self.edit_button)

        self.delete_button = QPushButton("🗑 Delete Selected")
        self.delete_button.setStyleSheet(DANGER_BUTTON_STYLE)
        self.delete_button.clicked.connect(
            self.delete_selected_teacher
        )
        button_layout.addWidget(self.delete_button)

        button_layout.addStretch()
        layout.addLayout(button_layout)

        self.update_guest_fields()
        self.load_departments()
        self.load_teachers()
        DirectoryController(self, kind='Teacher', table=self.teacher_table, form=teacher_group,
                            reset=self.reset_form, edit=self.edit_selected_teacher, delete=self.delete_selected_teacher,
                            name_column=3, category_column=-1, description='Find teachers by name, code, department, designation or affiliation.')
        prepare_page(self)

    def showEvent(self, event):
        super().showEvent(event)
        self.load_departments()
        self.load_teachers()

    def update_guest_fields(self):
        is_guest = bool(
            self.teacher_type_input.currentData()
        )

        self.teacher_form.setRowVisible(self.affiliation_input, is_guest)
        self.affiliation_input.setEnabled(is_guest)

        if not is_guest:
            self.affiliation_input.clear()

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

    def load_teachers(self):
        if hasattr(self, "directory"):
            self.directory.capture_state()
        teachers = get_teachers()

        self.teacher_records.clear()
        self.teacher_table.setRowCount(
            len(teachers)
        )

        for row, teacher in enumerate(teachers):
            self.teacher_records[
                teacher.id
            ] = teacher

            department_code = (
                self.department_codes.get(
                    teacher.department_id,
                    f"ID {teacher.department_id}",
                )
            )

            if teacher.is_guest:
                teacher_type = "Guest Lecturer"
            else:
                teacher_type = "Regular Teacher"

            values = [
                str(teacher.id),
                department_code,
                teacher.code,
                teacher.name,
                teacher_type,
                teacher.designation or "",
                teacher.affiliation or "",
                teacher.email or "",
            ]

            for column, value in enumerate(values):
                self.teacher_table.setItem(
                    row,
                    column,
                    QTableWidgetItem(value),
                )
        if hasattr(self, "directory"):
            self.directory.refresh()

    def get_selected_teacher(self):
        selected_rows = (
            self.teacher_table
            .selectionModel()
            .selectedRows()
        )

        if not selected_rows:
            QMessageBox.warning(
                self,
                "No Teacher Selected",
                "Select a teacher from the table first.",
            )
            return None

        row = selected_rows[0].row()
        teacher_id = int(
            self.teacher_table.item(row, 0).text()
        )

        teacher = self.teacher_records.get(
            teacher_id
        )

        if teacher is None:
            QMessageBox.warning(
                self,
                "Teacher Not Found",
                "The selected teacher could not be loaded.",
            )
            return None

        return teacher

    def edit_selected_teacher(self):
        teacher = self.get_selected_teacher()

        if teacher is None:
            return

        department_index = (
            self.department_input.findData(
                teacher.department_id
            )
        )

        teacher_type_index = (
            self.teacher_type_input.findData(
                bool(teacher.is_guest)
            )
        )

        if department_index >= 0:
            self.department_input.setCurrentIndex(
                department_index
            )

        if teacher_type_index >= 0:
            self.teacher_type_input.setCurrentIndex(
                teacher_type_index
            )

        self.selected_teacher_id = teacher.id
        self.teacher_name_input.setText(
            teacher.name
        )
        self.teacher_code_input.setText(
            teacher.code
        )
        self.designation_input.setText(
            teacher.designation or ""
        )
        self.affiliation_input.setText(
            teacher.affiliation or ""
        )
        self.email_input.setText(
            teacher.email or ""
        )

        self.save_button.setText("Update Teacher")
        self.teacher_name_input.setFocus()

    def delete_selected_teacher(self):
        teacher = self.get_selected_teacher()

        if teacher is None:
            return

        answer = QMessageBox.question(
            self,
            "Delete Teacher",
            (
                f"Delete teacher "
                f"'{teacher.code} - {teacher.name}'?"
            ),
            QMessageBox.StandardButton.Yes
            | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )

        if answer != QMessageBox.StandardButton.Yes:
            return

        try:
            delete_teacher(teacher.id)

        except ValueError as error:
            QMessageBox.warning(
                self,
                "Cannot Delete Teacher",
                str(error),
            )
            return

        if self.selected_teacher_id == teacher.id:
            self.reset_form()

        self.load_teachers()
        self.teachers_changed.emit()

        QMessageBox.information(
            self,
            "Teacher Deleted",
            "Teacher deleted successfully.",
        )

    def save_teacher(self):
        department_id = (
            self.department_input.currentData()
        )

        if department_id is None:
            QMessageBox.warning(
                self,
                "Cannot Save Teacher",
                "Please select a valid department.",
            )
            return

        name = self.teacher_name_input.text()
        code = self.teacher_code_input.text()
        designation = self.designation_input.text()
        email = self.email_input.text()
        is_guest = bool(
            self.teacher_type_input.currentData()
        )
        affiliation = self.affiliation_input.text()

        try:
            if self.selected_teacher_id is None:
                teacher_id = create_teacher(
                    department_id=department_id,
                    name=name,
                    code=code,
                    designation=designation,
                    email=email,
                    is_guest=is_guest,
                    affiliation=affiliation,
                )

                message = (
                    "Teacher saved successfully.\n"
                    f"ID: {teacher_id}"
                )
            else:
                update_teacher(
                    teacher_id=self.selected_teacher_id,
                    department_id=department_id,
                    name=name,
                    code=code,
                    designation=designation,
                    email=email,
                    is_guest=is_guest,
                    affiliation=affiliation,
                )

                message = (
                    "Teacher updated successfully."
                )

        except ValueError as error:
            QMessageBox.warning(
                self,
                "Cannot Save Teacher",
                str(error),
            )
            return

        QMessageBox.information(
            self,
            "Success",
            message,
        )

        self.reset_form()
        self.load_teachers()
        self.teachers_changed.emit()

    def reset_form(self):
        self.selected_teacher_id = None

        self.teacher_name_input.clear()
        self.teacher_code_input.clear()
        self.designation_input.clear()
        self.email_input.clear()
        self.affiliation_input.clear()

        self.teacher_type_input.setCurrentIndex(0)
        self.teacher_table.clearSelection()
        self.save_button.setText("Save Teacher")
        self.teacher_name_input.setFocus()
        if hasattr(self, "directory"):
            self.directory.finish_save()


def create_teacher_data_page() -> QWidget:
    return TeacherDataPage()
