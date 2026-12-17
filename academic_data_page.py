from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QWidget,
    QLabel,
    QVBoxLayout,
    QTabWidget,
)

from responsive_ui import prepare_page, scroll_page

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
from styles import DESCRIPTION_STYLE, TAB_STYLE, TITLE_STYLE
from ui_components import outline_icon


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
        description = QLabel('Manage departments, batches and semesters for your academic structure.')
        description.setWordWrap(True)
        description.setStyleSheet(DESCRIPTION_STYLE)
        layout.addWidget(description)

        self.tabs = QTabWidget()
        self.tabs.setStyleSheet(TAB_STYLE)
        self.tabs.setUsesScrollButtons(True)
        self.tabs.tabBar().setExpanding(False)
        self.tabs.setElideMode(Qt.TextElideMode.ElideNone)
        self.tabs.setIconSize(QSize(20,20))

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
            scroll = scroll_page(page)
            index = self.tabs.addTab(scroll, label)
            self.tabs.setTabToolTip(index, label.replace("&&", "&"))
            self.tabs.setTabIcon(index,outline_icon(['layers','users','course','layers','room','calendar'][index]))
            if index == 0:
                self.tabs.setTabText(index,'Setup')

        layout.addWidget(self.tabs, 1)
        prepare_page(self)


def create_academic_data_page() -> QWidget:
    return AcademicDataPage()
