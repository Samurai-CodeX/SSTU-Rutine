from PySide6.QtWidgets import (
    QWidget,
    QLabel,
    QVBoxLayout,
    QFormLayout,
    QGroupBox,
    QComboBox,
    QMessageBox,
    QTableWidget,
    QTableWidgetItem,
    QHeaderView,
    QAbstractItemView,
)
from ui_components import AppButton as QPushButton

from responsive_ui import ResponsiveRow, prepare_page

from batch_service import get_batches
from department_service import get_departments
from semester_service import (
    create_semester,
    delete_semester,
    get_semesters,
    update_semester,
)
from styles import (
    CARD_STYLE,
    PRIMARY_BUTTON_STYLE,
    TABLE_STYLE,
    TITLE_STYLE,
)


YEAR_NAMES = {
    1: "1st Year",
    2: "2nd Year",
    3: "3rd Year",
    4: "4th Year",
}

SEMESTER_NAMES = {
    1: "1st Semester",
    2: "2nd Semester",
}


class SemesterDataPage(QWidget):
    def __init__(self):
        super().__init__()

        self.selected_semester_id = None
        self.department_codes = {}
        self.batch_records = {}
        self.semester_records = {}

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(20)

        title = QLabel("Semesters")
        title.setWordWrap(True)
        title.setStyleSheet(TITLE_STYLE)
        layout.addWidget(title)

        semester_group = QGroupBox("Semester")
        semester_group.setStyleSheet(CARD_STYLE)

        semester_form = QFormLayout(semester_group)
        semester_form.setSpacing(12)

        self.batch_input = QComboBox()
        semester_form.addRow(
            "Batch:",
            self.batch_input,
        )

        self.year_input = QComboBox()

        for year_number, year_name in YEAR_NAMES.items():
            self.year_input.addItem(
                year_name,
                year_number,
            )

        self.year_input.currentIndexChanged.connect(
            self.update_code_preview
        )
        semester_form.addRow(
            "Year:",
            self.year_input,
        )

        self.semester_in_year_input = QComboBox()

        for semester_number, semester_name in (
            SEMESTER_NAMES.items()
        ):
            self.semester_in_year_input.addItem(
                semester_name,
                semester_number,
            )

        self.semester_in_year_input.currentIndexChanged.connect(
            self.update_code_preview
        )
        semester_form.addRow(
            "Semester:",
            self.semester_in_year_input,
        )

        self.code_preview_label = QLabel()
        self.code_preview_label.setStyleSheet(
            "color: #a5b4fc;"
            " font-size: 16px;"
            " font-weight: bold;"
            " background: transparent;"
        )
        semester_form.addRow(
            "Code Preview:",
            self.code_preview_label,
        )

        self.save_button = QPushButton("Save Semester")
        self.save_button.setStyleSheet(
            PRIMARY_BUTTON_STYLE
        )
        self.save_button.clicked.connect(
            self.save_semester
        )
        semester_form.addRow("", self.save_button)

        layout.addWidget(semester_group)

        self.semester_table = QTableWidget()
        self.semester_table.setStyleSheet(TABLE_STYLE)
        self.semester_table.setAlternatingRowColors(True)
        self.semester_table.setColumnCount(7)
        self.semester_table.setHorizontalHeaderLabels(
            [
                "ID",
                "Department",
                "Batch",
                "Year",
                "Semester",
                "Code",
                "Full Name",
            ]
        )
        self.semester_table.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers
        )
        self.semester_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        self.semester_table.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
        )

        table_header = self.semester_table.horizontalHeader()

        for column in range(6):
            table_header.setSectionResizeMode(
                column,
                QHeaderView.ResizeMode.ResizeToContents,
            )

        table_header.setSectionResizeMode(
            6,
            QHeaderView.ResizeMode.Stretch,
        )

        layout.addWidget(self.semester_table)

        button_layout = ResponsiveRow()

        self.edit_button = QPushButton("Edit Selected")
        self.edit_button.clicked.connect(
            self.edit_selected_semester
        )
        button_layout.addWidget(self.edit_button)

        self.delete_button = QPushButton("Delete Selected")
        self.delete_button.clicked.connect(
            self.delete_selected_semester
        )
        button_layout.addWidget(self.delete_button)

        button_layout.addStretch()
        layout.addLayout(button_layout)

        self.update_code_preview()
        self.load_batches()
        self.load_semesters()
        prepare_page(self)

    def showEvent(self, event):
        super().showEvent(event)
        self.load_batches()
        self.load_semesters()

    def update_code_preview(self):
        year_number = self.year_input.currentData() or 1
        semester_number = (
            self.semester_in_year_input.currentData()
            or 1
        )

        self.code_preview_label.setText(
            f"{year_number}-{semester_number}"
        )

    def load_batches(self):
        selected_batch_id = (
            self.batch_input.currentData()
        )

        self.batch_input.clear()
        self.department_codes.clear()
        self.batch_records.clear()

        departments = get_departments()

        for department in departments:
            self.department_codes[
                department.id
            ] = department.code

        batches = get_batches()

        if not batches:
            self.batch_input.addItem(
                "No batches available",
                None,
            )
            self.save_button.setEnabled(False)
            return

        for batch in batches:
            self.batch_records[batch.id] = batch

            department_code = self.department_codes.get(
                batch.department_id,
                f"ID {batch.department_id}",
            )

            self.batch_input.addItem(
                f"{department_code} - {batch.name}",
                batch.id,
            )

        self.save_button.setEnabled(True)

        previous_index = self.batch_input.findData(
            selected_batch_id
        )

        if previous_index >= 0:
            self.batch_input.setCurrentIndex(
                previous_index
            )

    def load_semesters(self):
        semesters = get_semesters()

        self.semester_records.clear()
        self.semester_table.setRowCount(
            len(semesters)
        )

        for row, semester in enumerate(semesters):
            self.semester_records[
                semester.id
            ] = semester

            batch = self.batch_records.get(
                semester.batch_id
            )

            if batch is None:
                department_code = "Unknown"
                batch_name = (
                    f"ID {semester.batch_id}"
                )
            else:
                department_code = (
                    self.department_codes.get(
                        batch.department_id,
                        f"ID {batch.department_id}",
                    )
                )
                batch_name = batch.name

            year_number = semester.year_number
            semester_number = (
                semester.semester_in_year
            )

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

            year_text = YEAR_NAMES.get(
                year_number,
                f"{year_number}th Year",
            )
            semester_text = SEMESTER_NAMES.get(
                semester_number,
                f"{semester_number}th Semester",
            )
            code_text = (
                f"{year_number}-{semester_number}"
            )
            full_name_text = (
                f"{year_text} {semester_text}"
            )

            values = [
                str(semester.id),
                department_code,
                batch_name,
                year_text,
                semester_text,
                code_text,
                full_name_text,
            ]

            for column, value in enumerate(values):
                self.semester_table.setItem(
                    row,
                    column,
                    QTableWidgetItem(value),
                )

    def get_selected_semester(self):
        selected_rows = (
            self.semester_table
            .selectionModel()
            .selectedRows()
        )

        if not selected_rows:
            QMessageBox.warning(
                self,
                "No Semester Selected",
                "Select a semester from the table first.",
            )
            return None

        row = selected_rows[0].row()
        semester_id = int(
            self.semester_table.item(row, 0).text()
        )

        semester = self.semester_records.get(
            semester_id
        )

        if semester is None:
            QMessageBox.warning(
                self,
                "Semester Not Found",
                "The selected semester could not be loaded.",
            )
            return None

        return semester

    def edit_selected_semester(self):
        semester = self.get_selected_semester()

        if semester is None:
            return

        batch_index = self.batch_input.findData(
            semester.batch_id
        )
        year_index = self.year_input.findData(
            semester.year_number
        )
        semester_index = (
            self.semester_in_year_input.findData(
                semester.semester_in_year
            )
        )

        if batch_index >= 0:
            self.batch_input.setCurrentIndex(
                batch_index
            )

        if year_index >= 0:
            self.year_input.setCurrentIndex(
                year_index
            )

        if semester_index >= 0:
            self.semester_in_year_input.setCurrentIndex(
                semester_index
            )

        self.selected_semester_id = semester.id
        self.save_button.setText("Update Semester")

    def delete_selected_semester(self):
        semester = self.get_selected_semester()

        if semester is None:
            return

        year_number = semester.year_number
        semester_number = (
            semester.semester_in_year
        )
        semester_code = (
            f"{year_number}-{semester_number}"
        )

        answer = QMessageBox.question(
            self,
            "Delete Semester",
            f"Delete semester '{semester_code}'?",
            QMessageBox.StandardButton.Yes
            | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )

        if answer != QMessageBox.StandardButton.Yes:
            return

        try:
            delete_semester(semester.id)

        except ValueError as error:
            QMessageBox.warning(
                self,
                "Cannot Delete Semester",
                str(error),
            )
            return

        if (
            self.selected_semester_id
            == semester.id
        ):
            self.reset_form()

        self.load_semesters()

        QMessageBox.information(
            self,
            "Semester Deleted",
            "Semester deleted successfully.",
        )

    def save_semester(self):
        batch_id = self.batch_input.currentData()

        if batch_id is None:
            QMessageBox.warning(
                self,
                "Cannot Save Semester",
                "Please select a valid batch.",
            )
            return

        year_number = self.year_input.currentData()
        semester_number = (
            self.semester_in_year_input.currentData()
        )

        try:
            if self.selected_semester_id is None:
                semester_id = create_semester(
                    batch_id=batch_id,
                    year_number=year_number,
                    semester_in_year=semester_number,
                )

                message = (
                    "Semester saved successfully.\n"
                    f"ID: {semester_id}"
                )
            else:
                update_semester(
                    semester_id=(
                        self.selected_semester_id
                    ),
                    batch_id=batch_id,
                    year_number=year_number,
                    semester_in_year=semester_number,
                )

                message = (
                    "Semester updated successfully."
                )

        except ValueError as error:
            QMessageBox.warning(
                self,
                "Cannot Save Semester",
                str(error),
            )
            return

        QMessageBox.information(
            self,
            "Success",
            message,
        )

        self.reset_form()
        self.load_semesters()

    def reset_form(self):
        self.selected_semester_id = None
        self.year_input.setCurrentIndex(0)
        self.semester_in_year_input.setCurrentIndex(0)
        self.semester_table.clearSelection()
        self.save_button.setText("Save Semester")
        self.update_code_preview()


def create_semester_data_page() -> QWidget:
    return SemesterDataPage()