import sys

from PySide6.QtCore import QEasingCurve, QPropertyAnimation
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QFrame,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from config import APP_NAME, get_data_dir
from dependency_probe import run_all_probes
from styles import APP_STYLE, SIDEBAR_STYLE
from database import init_db
from overview_page import create_overview_page
from academic_data_page import create_academic_data_page
from generate_page import create_generate_page
from routines_page import create_routines_page


class MainWindow(QWidget):
    def __init__(self):
        super().__init__()
        # Ensure per-user data directory exists
        self.data_dir = get_data_dir()
        # Initialize and migrate database schema if needed
        try:
            init_db()
        except Exception as error:
            print(f"Warning: Database init error: {error}")
        # Run dependency probes (OR-Tools, SQLAlchemy, ReportLab, Storage)
        self.probe_results = run_all_probes()
        self.setWindowTitle(APP_NAME)
        self.resize(1120, 720)
        self.setMinimumSize(960, 580)
        # Animation reference — keeps animation alive during transition
        self._page_anim = None
        self._setup_ui()

    def _setup_ui(self):
        # Stacked content area
        self.pages = QStackedWidget()
        self.pages.addWidget(create_overview_page(self._confirm_close))
        self.pages.addWidget(create_academic_data_page())
        self.pages.addWidget(create_generate_page())
        self.pages.addWidget(create_routines_page())

        sidebar = self._create_sidebar()

        main_layout = QHBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)
        main_layout.addWidget(sidebar)
        main_layout.addWidget(self.pages, 1)

    def _create_sidebar(self) -> QWidget:
        sidebar = QWidget()
        sidebar.setFixedWidth(204)
        sidebar.setStyleSheet(SIDEBAR_STYLE)

        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(12, 24, 12, 20)
        layout.setSpacing(4)

        # App icon
        icon_label = QLabel("📅")
        icon_label.setStyleSheet(
            "font-size: 30px; background: transparent; padding: 0;"
        )
        layout.addWidget(icon_label)

        # App name — override SIDEBAR_STYLE QLabel defaults
        name_label = QLabel(APP_NAME)
        name_label.setWordWrap(True)
        name_label.setStyleSheet(
            "color: #e0e7ff; font-size: 15px; font-weight: bold;"
            " background: transparent; padding: 4px 0 0 0;"
        )
        layout.addWidget(name_label)

        tagline = QLabel("Routine Manager")
        tagline.setStyleSheet(
            "color: #1e293b; font-size: 11px; background: transparent;"
            " padding: 0 0 6px 0;"
        )
        layout.addWidget(tagline)

        # Thin divider
        divider = QFrame()
        divider.setFrameShape(QFrame.Shape.HLine)
        divider.setFrameShadow(QFrame.Shadow.Plain)
        divider.setFixedHeight(1)
        divider.setStyleSheet(
            "background-color: #1a2540; border: none; margin: 6px 0 10px 0;"
        )
        layout.addWidget(divider)

        # Section label
        nav_section = QLabel("NAVIGATION")
        nav_section.setStyleSheet(
            "color: #1e293b; font-size: 10px; font-weight: bold;"
            " background: transparent; padding: 0 4px 6px 4px;"
        )
        layout.addWidget(nav_section)

        # Nav buttons
        self.nav_group = QButtonGroup(self)
        self.nav_group.setExclusive(True)

        nav_items = [
            ("Overview", 0),
            ("Academic Data", 1),
            ("Generate", 2),
            ("Routines", 3),
        ]

        for text, page_id in nav_items:
            btn = QPushButton(text)
            btn.setCheckable(True)
            self.nav_group.addButton(btn, page_id)
            layout.addWidget(btn)
            if page_id == 0:
                btn.setChecked(True)

        self.nav_group.idClicked.connect(self._switch_page)
        layout.addStretch()

        # Version badge
        version = QLabel("Phase 1  ·  v0.1")
        version.setStyleSheet(
            "color: #1a2540; font-size: 10px; background: transparent;"
            " padding: 4px;"
        )
        layout.addWidget(version)

        return sidebar

    def _switch_page(self, page_id: int) -> None:
        """Switch stacked page with a smooth fade-in animation."""
        if self.pages.currentIndex() == page_id:
            return

        target = self.pages.widget(page_id)
        if target is None:
            return

        # Prepare opacity effect on target before switching
        effect = QGraphicsOpacityEffect(target)
        target.setGraphicsEffect(effect)
        effect.setOpacity(0.0)

        self.pages.setCurrentIndex(page_id)

        # Fade-in animation (parent=self keeps reference alive)
        self._page_anim = QPropertyAnimation(effect, b"opacity", self)
        self._page_anim.setDuration(200)
        self._page_anim.setStartValue(0.0)
        self._page_anim.setEndValue(1.0)
        self._page_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._page_anim.start()

    def _confirm_close(self):
        answer = QMessageBox.question(
            self,
            "Close App",
            "Tumi ki app bondho korte chao?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer == QMessageBox.StandardButton.Yes:
            self.close()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setStyleSheet(APP_STYLE)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())