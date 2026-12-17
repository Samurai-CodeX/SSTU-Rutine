from PySide6.QtWidgets import (
    QWidget,
    QLabel,
    QVBoxLayout,
    QFormLayout,
    QGroupBox,
    QLineEdit,
    QMessageBox,
    QTableWidget,
    QTableWidgetItem,
    QHeaderView,
    QAbstractItemView,
)
from ui_components import AppButton as QPushButton

from department_service import (
    create_department,
    delete_department,
    get_departments,
    update_department,
)
from responsive_ui import ResponsiveRow, prepare_page

from styles import (
    CANCEL_BUTTON_STYLE,
    CARD_STYLE,
    DANGER_BUTTON_STYLE,
    PRIMARY_BUTTON_STYLE,
    TABLE_STYLE,
    TITLE_STYLE,
)


class DepartmentDataPage(QWidget):
    def __init__(self):
        super().__init__()

        self.selected_department_id = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(20)

        title = QLabel("Departments")
        title.setWordWrap(True)
        title.setStyleSheet(TITLE_STYLE)
        layout.addWidget(title)

        department_group = QGroupBox("Department")
        department_group.setStyleSheet(CARD_STYLE)
        department_form = QFormLayout(department_group)
        department_form.setSpacing(12)

        self.department_name_input = QLineEdit()
        self.department_name_input.setPlaceholderText(
            "Example: Computer Science and Engineering"
        )
        department_form.addRow(
            "Department Name:",
            self.department_name_input,
        )

        self.department_code_input = QLineEdit()
        self.department_code_input.setPlaceholderText("Example: CSE")
        self.department_code_input.setMaxLength(20)
        department_form.addRow(
            "Department Code:",
            self.department_code_input,
        )

        self.save_department_button = QPushButton("Save Department")
        self.save_department_button.setStyleSheet(PRIMARY_BUTTON_STYLE)
        self.save_department_button.clicked.connect(
            self.save_department
        )

        self.cancel_button = QPushButton("Cancel Edit")
        self.cancel_button.setStyleSheet(CANCEL_BUTTON_STYLE)
        self.cancel_button.setVisible(False)
        self.cancel_button.clicked.connect(
            self.reset_department_form
        )

        button_row = ResponsiveRow()
        button_row.addWidget(self.save_department_button)
        button_row.addWidget(self.cancel_button)
        department_form.addRow("", button_row)

        layout.addWidget(department_group)

        self.department_table = QTableWidget()
        self.department_table.setStyleSheet(TABLE_STYLE)
        self.department_table.setAlternatingRowColors(True)
        self.department_table.setColumnCount(3)
        self.department_table.setHorizontalHeaderLabels(
            ["ID", "Code", "Department Name"]
        )
        self.department_table.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers
        )
        self.department_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        self.department_table.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
        )
        self.department_table.doubleClicked.connect(
            self.edit_selected_department
        )

        table_header = self.department_table.horizontalHeader()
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

        layout.addWidget(self.department_table)

        table_button_layout = ResponsiveRow()

        self.edit_department_button = QPushButton("Edit Selected")
        self.edit_department_button.setStyleSheet(CANCEL_BUTTON_STYLE)
        self.edit_department_button.clicked.connect(
            self.edit_selected_department
        )
        table_button_layout.addWidget(
            self.edit_department_button
        )

        self.delete_department_button = QPushButton(
            "Delete Selected"
        )
        self.delete_department_button.setStyleSheet(DANGER_BUTTON_STYLE)
        self.delete_department_button.clicked.connect(
            self.delete_selected_department
        )
        table_button_layout.addWidget(
            self.delete_department_button
        )

        table_button_layout.addStretch()
        layout.addLayout(table_button_layout)

        self.load_departments()
        prepare_page(self)

    def load_departments(self):
        departments = get_departments()
        self.department_table.setRowCount(len(departments))

        for row, department in enumerate(departments):
            self.department_table.setItem(
                row,
                0,
                QTableWidgetItem(str(department.id)),
            )
            self.department_table.setItem(
                row,
                1,
                QTableWidgetItem(department.code),
            )
            self.department_table.setItem(
                row,
                2,
                QTableWidgetItem(department.name),
            )

    def edit_selected_department(self):
        selected_rows = (
            self.department_table.selectionModel().selectedRows()
        )

        if not selected_rows:
            QMessageBox.warning(
                self,
                "No Department Selected",
                "Select a department from the table first.",
            )
            return

        row = selected_rows[0].row()

        self.selected_department_id = int(
            self.department_table.item(row, 0).text()
        )
        self.department_code_input.setText(
            self.department_table.item(row, 1).text()
        )
        self.department_name_input.setText(
            self.department_table.item(row, 2).text()
        )

        self.save_department_button.setText("Update Department")
        self.cancel_button.setVisible(True)
        self.department_name_input.setFocus()


    def delete_selected_department(self):
        selected_rows = (
            self.department_table.selectionModel().selectedRows()
        )

        if not selected_rows:
            QMessageBox.warning(
                self,
                "No Department Selected",
                "Select a department from the table first.",
            )
            return

        row = selected_rows[0].row()
        department_id = int(
            self.department_table.item(row, 0).text()
        )
        department_code = self.department_table.item(row, 1).text()

        answer = QMessageBox.question(
            self,
            "Delete Department",
            f"Delete department '{department_code}'?",
            QMessageBox.StandardButton.Yes
            | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )

        if answer != QMessageBox.StandardButton.Yes:
            return

        try:
            delete_department(department_id)

        except ValueError as error:
            QMessageBox.warning(
                self,
                "Cannot Delete Department",
                str(error),
            )
            return

        if self.selected_department_id == department_id:
            self.reset_department_form()

        self.load_departments()

        QMessageBox.information(
            self,
            "Department Deleted",
            "Department deleted successfully.",
        )

    def save_department(self):
        name = self.department_name_input.text()
        code = self.department_code_input.text()

        try:
            if self.selected_department_id is None:
                department_id = create_department(name, code)
                message = (
                    "Department saved successfully.\n"
                    f"ID: {department_id}"
                )
            else:
                update_department(
                    self.selected_department_id,
                    name,
                    code,
                )
                message = "Department updated successfully."

        except ValueError as error:
            QMessageBox.warning(
                self,
                "Cannot Save Department",
                str(error),
            )
            return

        QMessageBox.information(
            self,
            "Success",
            message,
        )

        self.reset_department_form()
        self.load_departments()

    def reset_department_form(self):
        self.selected_department_id = None
        self.department_name_input.clear()
        self.department_code_input.clear()
        self.department_table.clearSelection()
        self.save_department_button.setText("Save Department")
        self.cancel_button.setVisible(False)
        self.department_name_input.setFocus()



def create_department_data_page() -> QWidget:
    return DepartmentDataPage()