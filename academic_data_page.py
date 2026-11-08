from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QWidget,
    QLabel,
    QVBoxLayout,
    QTabWidget,
    QScrollArea,
    QFrame,
)

from course_data_page import create_course_data_page
from course_offering_data_page import (
    create_course_offering_data_page,
)
from department_batch_setup_page import (
    create_department_batch_setup_page,
)
from room_data_page import create_room_data_page
from schedule_settings_page import (
    create_schedule_settings_page,
)
from teacher_data_page import create_teacher_data_page
from styles import TAB_STYLE, TITLE_STYLE


class AcademicDataPage(QWidget):
    def __init__(self):
        super().__init__()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(12)

        title = QLabel("Academic Data")
        title.setWordWrap(True)
        title.setStyleSheet(TITLE_STYLE)
        layout.addWidget(title)

        self.tabs = QTabWidget()
        self.tabs.setStyleSheet(TAB_STYLE)

        pages = [
            (
                create_department_batch_setup_page(),
                "Department && Batch Setup",
            ),
            (
                create_teacher_data_page(),
                "Teachers",
            ),
            (
                create_course_data_page(),
                "Courses",
            ),
            (
                create_course_offering_data_page(),
                "Offerings",
            ),
            (
                create_room_data_page(),
                "Rooms",
            ),
            (
                create_schedule_settings_page(),
                "Schedule",
            ),
        ]

        for page, label in pages:
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QFrame.Shape.NoFrame)
            scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
            scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
            scroll.setStyleSheet(
                "QScrollArea { background-color: transparent; border: none; }"
            )
            scroll.setWidget(page)
            self.tabs.addTab(scroll, label)

        layout.addWidget(self.tabs)


def create_academic_data_page() -> QWidget:
    return AcademicDataPage()