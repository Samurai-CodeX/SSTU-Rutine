from directory_ui import DirectoryController
from PySide6.QtCore import Signal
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
from room_service import (
    create_room,
    delete_room,
    get_rooms,
    update_room,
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


class RoomDataPage(QWidget):
    rooms_changed = Signal()

    def __init__(self):
        super().__init__()

        self.selected_room_id = None
        self.department_codes = {}
        self.room_records = {}

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(20)

        title = QLabel("Rooms")
        title.setWordWrap(True)
        title.setStyleSheet(TITLE_STYLE)
        layout.addWidget(title)

        room_group = QGroupBox("Room")
        room_group.setStyleSheet(CARD_STYLE)

        room_form = QFormLayout(room_group)
        room_form.setSpacing(12)

        self.department_input = QComboBox()
        room_form.addRow(
            "Ownership:",
            self.department_input,
        )

        self.building_name_input = QLineEdit()
        self.building_name_input.setPlaceholderText(
            "Example: Academic Building"
        )
        room_form.addRow(
            "Building Name:",
            self.building_name_input,
        )

        self.room_name_input = QLineEdit()
        self.room_name_input.setPlaceholderText(
            "Example: Room 301"
        )
        room_form.addRow(
            "Room Name:",
            self.room_name_input,
        )

        self.room_type_input = QComboBox()
        self.room_type_input.addItems(
            [
                "Classroom",
                "Lab",
                "Seminar Room",
            ]
        )
        room_form.addRow(
            "Room Type:",
            self.room_type_input,
        )

        self.save_button = QPushButton("Save Room")
        self.save_button.setStyleSheet(
            PRIMARY_BUTTON_STYLE
        )
        self.save_button.clicked.connect(
            self.save_room
        )
        room_form.addRow("", self.save_button)

        layout.addWidget(room_group)

        self.room_table = QTableWidget()
        self.room_table.setStyleSheet(TABLE_STYLE)
        self.room_table.setAlternatingRowColors(True)
        self.room_table.setColumnCount(5)
        self.room_table.setHorizontalHeaderLabels(
            [
                "ID",
                "Ownership",
                "Building",
                "Room",
                "Type",
            ]
        )
        self.room_table.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers
        )
        self.room_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        self.room_table.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
        )

        header = self.room_table.horizontalHeader()

        header.setSectionResizeMode(
            0,
            QHeaderView.ResizeMode.ResizeToContents,
        )
        header.setSectionResizeMode(
            1,
            QHeaderView.ResizeMode.ResizeToContents,
        )
        header.setSectionResizeMode(
            2,
            QHeaderView.ResizeMode.Stretch,
        )
        header.setSectionResizeMode(
            3,
            QHeaderView.ResizeMode.Stretch,
        )
        header.setSectionResizeMode(
            4,
            QHeaderView.ResizeMode.ResizeToContents,
        )

        layout.addWidget(self.room_table)

        button_layout = ResponsiveRow()
        button_layout.setSpacing(10)

        self.edit_button = QPushButton("✏️ Edit Selected")
        self.edit_button.setStyleSheet(SECONDARY_BUTTON_STYLE)
        self.edit_button.clicked.connect(
            self.edit_selected_room
        )
        button_layout.addWidget(self.edit_button)

        self.delete_button = QPushButton("🗑 Delete Selected")
        self.delete_button.setStyleSheet(DANGER_BUTTON_STYLE)
        self.delete_button.clicked.connect(
            self.delete_selected_room
        )
        button_layout.addWidget(self.delete_button)

        button_layout.addStretch()
        layout.addLayout(button_layout)

        self.load_departments()
        self.load_rooms()
        DirectoryController(self, kind='Room', table=self.room_table, form=room_group,
                            reset=self.reset_form, edit=self.edit_selected_room, delete=self.delete_selected_room,
                            name_column=3, category_column=4, description='Manage departmental and shared classrooms, buildings and room types.')
        prepare_page(self)

    def showEvent(self, event):
        super().showEvent(event)
        self.load_departments()
        self.load_rooms()

    def load_departments(self):
        selected_department_id = (
            self.department_input.currentData()
        )

        self.department_input.clear()
        self.department_codes.clear()

        self.department_input.addItem(
            "Shared / University",
            None,
        )

        for department in get_departments():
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

        previous_index = self.department_input.findData(
            selected_department_id
        )

        if previous_index >= 0:
            self.department_input.setCurrentIndex(
                previous_index
            )

    def load_rooms(self):
        if hasattr(self, "directory"):
            self.directory.capture_state()
        rooms = get_rooms()

        self.room_records.clear()
        self.room_table.setRowCount(len(rooms))

        for row, room in enumerate(rooms):
            self.room_records[room.id] = room

            if room.department_id is None:
                ownership = "Shared / University"
            else:
                ownership = self.department_codes.get(
                    room.department_id,
                    f"ID {room.department_id}",
                )

            values = [
                str(room.id),
                ownership,
                room.building_name,
                room.room_name,
                room.room_type,
            ]

            for column, value in enumerate(values):
                self.room_table.setItem(
                    row,
                    column,
                    QTableWidgetItem(value),
                )
        if hasattr(self, "directory"):
            self.directory.refresh()

    def get_selected_room(self):
        rows = (
            self.room_table
            .selectionModel()
            .selectedRows()
        )

        if not rows:
            QMessageBox.warning(
                self,
                "No Room Selected",
                "Select a room from the table first.",
            )
            return None

        row = rows[0].row()
        room_id = int(
            self.room_table.item(row, 0).text()
        )

        return self.room_records.get(room_id)

    def edit_selected_room(self):
        room = self.get_selected_room()

        if room is None:
            return

        department_index = (
            self.department_input.findData(
                room.department_id
            )
        )
        room_type_index = (
            self.room_type_input.findText(
                room.room_type
            )
        )

        if department_index >= 0:
            self.department_input.setCurrentIndex(
                department_index
            )

        if room_type_index >= 0:
            self.room_type_input.setCurrentIndex(
                room_type_index
            )

        self.selected_room_id = room.id
        self.building_name_input.setText(
            room.building_name
        )
        self.room_name_input.setText(
            room.room_name
        )
        self.save_button.setText("Update Room")
        self.building_name_input.setFocus()

    def delete_selected_room(self):
        room = self.get_selected_room()

        if room is None:
            return

        answer = QMessageBox.question(
            self,
            "Delete Room",
            (
                f"Delete '{room.building_name} - "
                f"{room.room_name}'?"
            ),
            QMessageBox.StandardButton.Yes
            | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )

        if answer != QMessageBox.StandardButton.Yes:
            return

        try:
            delete_room(room.id)

        except ValueError as error:
            QMessageBox.warning(
                self,
                "Cannot Delete Room",
                str(error),
            )
            return

        if self.selected_room_id == room.id:
            self.reset_form()

        self.load_rooms()

        QMessageBox.information(
            self,
            "Room Deleted",
            "Room deleted successfully.",
        )
        self.rooms_changed.emit()

    def save_room(self):
        department_id = (
            self.department_input.currentData()
        )
        building_name = (
            self.building_name_input.text()
        )
        room_name = self.room_name_input.text()
        room_type = (
            self.room_type_input.currentText()
        )

        try:
            if self.selected_room_id is None:
                room_id = create_room(
                    department_id=department_id,
                    building_name=building_name,
                    room_name=room_name,
                    room_type=room_type,
                )

                message = (
                    "Room saved successfully.\n"
                    f"ID: {room_id}"
                )
            else:
                update_room(
                    room_id=self.selected_room_id,
                    department_id=department_id,
                    building_name=building_name,
                    room_name=room_name,
                    room_type=room_type,
                )

                message = "Room updated successfully."

        except ValueError as error:
            QMessageBox.warning(
                self,
                "Cannot Save Room",
                str(error),
            )
            return

        QMessageBox.information(
            self,
            "Success",
            message,
        )

        self.reset_form()
        self.load_rooms()
        self.rooms_changed.emit()

    def reset_form(self):
        self.selected_room_id = None
        self.department_input.setCurrentIndex(0)
        self.building_name_input.clear()
        self.room_name_input.clear()
        self.room_type_input.setCurrentIndex(0)
        self.room_table.clearSelection()
        self.save_button.setText("Save Room")
        self.building_name_input.setFocus()
        if hasattr(self, "directory"):
            self.directory.finish_save()


def create_room_data_page() -> QWidget:
    return RoomDataPage()
