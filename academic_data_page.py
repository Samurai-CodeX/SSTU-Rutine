from styles import themed_color
from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QWidget,
    QLabel,
    QVBoxLayout,
    QTabWidget,
    QTabBar,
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
from styles import ACCENT, BG_BASE, BORDER, SECONDARY, TEXT
from ui_components import outline_icon


ACADEMIC_TABS_STYLE = f'''
QTabWidget::pane {{ border: none; border-top: 1px solid {BORDER}; background: transparent; }}
QTabWidget::tab-bar {{ alignment: left; left: 0; }}
QTabBar {{ background: transparent; }}
QTabBar::tab {{ background: transparent; color: {SECONDARY}; border: 1px solid transparent;
    border-radius: 8px; padding: 10px 22px; margin: 0 12px 8px 0; font-size: 17px; }}
QTabBar::tab:selected {{ background: {ACCENT}; color: {TEXT}; font-weight: 600; }}
QTabBar::tab:hover:!selected {{ background: #172A40; color: {TEXT}; }}
QTabBar::tab:focus {{ border-color: {TEXT}; }}
QTabBar QToolButton {{ background: {BG_BASE}; border: 1px solid {BORDER}; padding: 0; min-height: 0; min-width: 0; }}
'''


class AcademicTabBar(QTabBar):
    """Native tabs with the reference's short dividers between destinations."""
    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setPen(QPen(themed_color(BORDER,"border"), 1))
        for index in range(self.count() - 1):
            rect = self.tabRect(index)
            x = rect.right() - 5
            painter.drawLine(x, rect.top() + 10, x, rect.bottom() - 17)


class AcademicDataPage(QWidget):
    data_changed = Signal(str)

    def __init__(self):
        super().__init__()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(12)

        title = QLabel("Academic Data")
        title.setWordWrap(True)
        title.setProperty('themeMaximumFontSize', 36)
        title.setStyleSheet(f'font-size: 34px; font-weight: 600; color: {TEXT}; background: transparent;')
        layout.addWidget(title)
        description = QLabel('Manage departments, batches and semesters for your academic structure.')
        description.setWordWrap(True)
        description.setStyleSheet(f'font-size: 16px; color: {SECONDARY}; background: transparent;')
        layout.addWidget(description)

        self.tabs = QTabWidget()
        self.tabs.setTabBar(AcademicTabBar())
        self.tabs.tabBar().setDrawBase(False)
        self.tabs.setStyleSheet(ACADEMIC_TABS_STYLE)
        self.tabs.setUsesScrollButtons(True)
        self.tabs.tabBar().setExpanding(False)
        self.tabs.setElideMode(Qt.TextElideMode.ElideNone)
        self.tabs.setIconSize(QSize(24,24))

        self.schedule_settings_page = create_schedule_settings_page()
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
                self.schedule_settings_page,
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

        for index, signal_name, kind in (
            (0, 'structure_changed', 'structure'), (1, 'teachers_changed', 'teachers'),
            (2, 'courses_changed', 'courses'), (3, 'offerings_changed', 'offerings'),
            (4, 'rooms_changed', 'rooms'), (5, 'settings_saved', 'schedule'),
        ):
            getattr(pages[index][0], signal_name).connect(lambda k=kind: self.data_changed.emit(k))

        layout.addWidget(self.tabs, 1)
        prepare_page(self)


def create_academic_data_page() -> QWidget:
    return AcademicDataPage()
