from datetime import date

from PySide6.QtWidgets import (
    QWidget,
    QLabel,
    QVBoxLayout,
    QFormLayout,
    QGroupBox,
    QComboBox,
    QLineEdit,
    QSpinBox,
    QMessageBox,
    QTableWidget,
    QTableWidgetItem,
    QHeaderView,
    QAbstractItemView,
)
from ui_components import AppButton as QPushButton

from responsive_ui import ResponsiveRow, prepare_page

from batch_service import (
    create_batch,
    delete_batch,
    get_batches,
    update_batch,
)
from department_service import get_departments
from styles import (
    CANCEL_BUTTON_STYLE,
    CARD_STYLE,
    DANGER_BUTTON_STYLE,
    PRIMARY_BUTTON_STYLE,
    TABLE_STYLE,
    TITLE_STYLE,
)


class BatchDataPage(QWidget):
    def __init__(self):
        super().__init__()

        self.selected_batch_id = None
        self.department_codes = {}
        self.batch_records = {}

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(20)

        title = QLabel("Batches")
        title.setWordWrap(True)
        title.setStyleSheet(TITLE_STYLE)
        layout.addWidget(title)

        batch_group = QGroupBox("Batch")
        batch_group.setStyleSheet(CARD_STYLE)
        batch_form = QFormLayout(batch_group)
        batch_form.setSpacing(12)

        self.department_input = QComboBox()
        batch_form.addRow(
            "Department:",
            self.department_input,
        )

        self.batch_name_input = QLineEdit()
        self.batch_name_input.setPlaceholderText(
            "Example: 18th Batch"
        )
        batch_form.addRow(
            "Batch Name:",
            self.batch_name_input,
        )

        self.admission_year_input = QSpinBox()
        self.admission_year_input.setRange(
            1900,
            date.today().year + 1,
        )
        self.admission_year_input.setValue(
            date.today().year
        )
        batch_form.addRow(
            "Admission Year:",
            self.admission_year_input,
        )

        self.session_year_input = QSpinBox()
        self.session_year_input.setRange(
            1900,
            date.today().year + 1,
        )
        self.session_year_input.setValue(
            date.today().year
        )
        self.session_year_input.valueChanged.connect(
            self.update_session_preview
        )
        batch_form.addRow(
            "Session Start Year:",
            self.session_year_input,
        )

        self.session_preview_label = QLabel()
        self.session_preview_label.setStyleSheet(
            "color: #a5b4fc; font-size: 14px; font-weight: bold;"
            " background: transparent;"
        )
        batch_form.addRow(
            "Session Preview:",
            self.session_preview_label,
        )
        self.update_session_preview()

        self.save_batch_button = QPushButton("Save Batch")
        self.save_batch_button.setStyleSheet(PRIMARY_BUTTON_STYLE)
        self.save_batch_button.clicked.connect(
            self.save_batch
        )

        self.cancel_button = QPushButton("Cancel Edit")
        self.cancel_button.setStyleSheet(CANCEL_BUTTON_STYLE)
        self.cancel_button.setVisible(False)
        self.cancel_button.clicked.connect(
            self.reset_batch_form
        )

        button_row = ResponsiveRow()
        button_row.addWidget(self.save_batch_button)
        button_row.addWidget(self.cancel_button)
        batch_form.addRow("", button_row)

        layout.addWidget(batch_group)

        self.batch_table = QTableWidget()
        self.batch_table.setStyleSheet(TABLE_STYLE)
        self.batch_table.setAlternatingRowColors(True)
        self.batch_table.setColumnCount(5)
        self.batch_table.setHorizontalHeaderLabels(
            [
                "ID",
                "Department",
                "Batch Name",
                "Admission Year",
                "Session",
            ]
        )
        self.batch_table.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers
        )
        self.batch_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        self.batch_table.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
        )
        self.batch_table.doubleClicked.connect(
            self.edit_selected_batch
        )


        table_header = self.batch_table.horizontalHeader()
        table_header.setSectionResizeMode(
            0,
            QHeaderView.ResizeMode.ResizeToContents,
        )
        table_header.setSectionResizeMode(
            1,
            QHeaderView.ResizeMode.ResizeToContents,
        )
        table_header.setSectionResizeMode(
            2,
            QHeaderView.ResizeMode.Stretch,
        )
        table_header.setSectionResizeMode(
            3,
            QHeaderView.ResizeMode.ResizeToContents,
        )
        table_header.setSectionResizeMode(
            4,
            QHeaderView.ResizeMode.ResizeToContents,
        )

        layout.addWidget(self.batch_table)

        table_button_layout = ResponsiveRow()

        self.edit_batch_button = QPushButton("Edit Selected")
        self.edit_batch_button.setStyleSheet(CANCEL_BUTTON_STYLE)
        self.edit_batch_button.clicked.connect(
            self.edit_selected_batch
        )
        table_button_layout.addWidget(
            self.edit_batch_button
        )

        self.delete_batch_button = QPushButton("Delete Selected")
        self.delete_batch_button.setStyleSheet(DANGER_BUTTON_STYLE)
        self.delete_batch_button.clicked.connect(
            self.delete_selected_batch
        )
        table_button_layout.addWidget(
            self.delete_batch_button
        )

        table_button_layout.addStretch()
        layout.addLayout(table_button_layout)


        self.load_departments()
        self.load_batches()
        prepare_page(self)

    def showEvent(self, event):
        super().showEvent(event)
        self.load_departments()
        self.load_batches()

    def update_session_preview(self):
        start_year = self.session_year_input.value()
        self.session_preview_label.setText(
            f"{start_year}-{start_year + 1}"
        )

    def load_departments(self):
        self.department_input.clear()
        self.department_codes.clear()

        departments = get_departments()

        if not departments:
            self.department_input.addItem(
                "No departments available",
                None,
            )
            self.save_batch_button.setEnabled(False)
            return

        for department in departments:
            self.department_codes[department.id] = department.code

            display_text = (
                f"{department.code} - {department.name}"
            )
            self.department_input.addItem(
                display_text,
                department.id,
            )

        self.save_batch_button.setEnabled(True)

    def load_batches(self):
        batches = get_batches()

        self.batch_records.clear()
        self.batch_table.setRowCount(len(batches))

        for row, batch in enumerate(batches):
            self.batch_records[batch.id] = batch

            department_code = self.department_codes.get(
                batch.department_id,
                f"ID {batch.department_id}",
            )

            if batch.session_start_year is None:
                session_text = "Not set"
            else:
                session_text = (
                    f"{batch.session_start_year}-"
                    f"{batch.session_start_year + 1}"
                )

            self.batch_table.setItem(
                row,
                0,
                QTableWidgetItem(str(batch.id)),
            )
            self.batch_table.setItem(
                row,
                1,
                QTableWidgetItem(department_code),
            )
            self.batch_table.setItem(
                row,
                2,
                QTableWidgetItem(batch.name),
            )
            self.batch_table.setItem(
                row,
                3,
                QTableWidgetItem(str(batch.admission_year)),
            )
            self.batch_table.setItem(
                row,
                4,
                QTableWidgetItem(session_text),
            )

    def edit_selected_batch(self):
        selected_rows = (
            self.batch_table.selectionModel().selectedRows()
        )

        if not selected_rows:
            QMessageBox.warning(
                self,
                "No Batch Selected",
                "Select a batch from the table first.",
            )
            return

        row = selected_rows[0].row()
        batch_id = int(
            self.batch_table.item(row, 0).text()
        )
        batch = self.batch_records.get(batch_id)

        if batch is None:
            QMessageBox.warning(
                self,
                "Batch Not Found",
                "The selected batch could not be loaded.",
            )
            return

        department_index = self.department_input.findData(
            batch.department_id
        )

        if department_index >= 0:
            self.department_input.setCurrentIndex(
                department_index
            )

        self.selected_batch_id = batch.id
        self.batch_name_input.setText(batch.name)
        self.admission_year_input.setValue(
            batch.admission_year
        )

        if batch.session_start_year is None:
            self.session_year_input.setValue(
                batch.admission_year
            )
        else:
            self.session_year_input.setValue(
                batch.session_start_year
            )

        self.save_batch_button.setText("Update Batch")
        self.cancel_button.setVisible(True)
        self.batch_name_input.setFocus()

    def delete_selected_batch(self):
        selected_rows = (
            self.batch_table.selectionModel().selectedRows()
        )

        if not selected_rows:
            QMessageBox.warning(
                self,
                "No Batch Selected",
                "Select a batch from the table first.",
            )
            return

        row = selected_rows[0].row()
        batch_id = int(
            self.batch_table.item(row, 0).text()
        )
        batch_name = self.batch_table.item(row, 2).text()

        answer = QMessageBox.question(
            self,
            "Confirm Delete",
            f"Are you sure you want to delete batch '{batch_name}'?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )

        if answer != QMessageBox.StandardButton.Yes:
            return

        try:
            delete_batch(batch_id)
        except ValueError as error:
            QMessageBox.warning(
                self,
                "Cannot Delete Batch",
                str(error),
            )
            return

        if self.selected_batch_id == batch_id:
            self.reset_batch_form()

        self.load_batches()

        QMessageBox.information(
            self,
            "Batch Deleted",
            f"Batch '{batch_name}' was deleted successfully.",
        )

    def save_batch(self):
        department_id = self.department_input.currentData()

        if department_id is None:
            QMessageBox.warning(
                self,
                "Cannot Save Batch",
                "Please select a valid department.",
            )
            return

        batch_name = self.batch_name_input.text()
        admission_year = self.admission_year_input.value()
        session_start_year = self.session_year_input.value()

        try:
            if self.selected_batch_id is None:
                batch_id = create_batch(
                    department_id=department_id,
                    name=batch_name,
                    admission_year=admission_year,
                    session_start_year=session_start_year,
                )
                message = (
                    "Batch saved successfully.\n"
                    f"ID: {batch_id}"
                )
            else:
                update_batch(
                    batch_id=self.selected_batch_id,
                    department_id=department_id,
                    name=batch_name,
                    admission_year=admission_year,
                    session_start_year=session_start_year,
                )
                message = "Batch updated successfully."

        except ValueError as error:
            QMessageBox.warning(
                self,
                "Cannot Save Batch",
                str(error),
            )
            return

        QMessageBox.information(
            self,
            "Success",
            message,
        )

        self.reset_batch_form()
        self.load_batches()

    def reset_batch_form(self):
        self.selected_batch_id = None
        self.batch_name_input.clear()

        self.admission_year_input.setValue(
            date.today().year
        )
        self.session_year_input.setValue(
            date.today().year
        )

        self.batch_table.clearSelection()
        self.save_batch_button.setText("Save Batch")
        self.cancel_button.setVisible(False)
        self.batch_name_input.setFocus()



def create_batch_data_page() -> QWidget:
    return BatchDataPage()