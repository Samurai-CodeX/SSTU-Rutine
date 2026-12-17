import sys

from PySide6.QtCore import (
    QEasingCurve,
    QParallelAnimationGroup,
    QPropertyAnimation,
    Qt,
)
from PySide6.QtGui import QFontMetrics, QIcon, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QFrame,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from responsive_ui import (
    ContentStack,
    ElidedLabel,
    fit_dialog,
    install_responsive_ui,
    prepare_page,
    scroll_page,
)

from config import APP_NAME, AUTO_LOGIN_DEMO, get_data_dir, get_logo_path
from profile_photo_widgets import CircularAvatar, account_initials
from dependency_probe import run_all_probes
from styles import APP_STYLE, SIDEBAR_STYLE
from database import init_db
from overview_page import create_overview_page
from academic_data_page import create_academic_data_page
from generate_page import create_generate_page
from routines_page import create_routines_page
from teacher_auth import ROLE_ADMIN
from teacher_auth_page import create_teacher_auth_page


class MainWindow(QWidget):
    def __init__(self):
        super().__init__()
        install_responsive_ui()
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
        logo_path = get_logo_path("dark")
        if logo_path.exists():
            self.setWindowIcon(QIcon(str(logo_path)))
        self.resize(1120, 720)
        self.setMinimumSize(720, 480)
        # Animation references — keep animations alive during transitions
        self._page_anim = None
        self._sidebar_anim = None
        self._sidebar_collapsed = False
        self._current_teacher = None
        self._setup_ui()
        prepare_page(self)
        QApplication.instance()._responsive_ui.fonts_changed.connect(self._sync_sidebar_width)
        self._sync_sidebar_width()
        fit_dialog(self)

    def _setup_ui(self):
        # Stacked content area
        self.pages = ContentStack()
        self.teacher_auth_page = create_teacher_auth_page(
            auto_login_demo=AUTO_LOGIN_DEMO
        )
        self.overview_page = create_overview_page(
            self._confirm_close,
            on_navigate_callback=self._navigate_to,
            on_sign_out_callback=self.teacher_auth_page._handle_logout,
        )
        self.pages.addWidget(self.overview_page)
        self.academic_data_page = create_academic_data_page()
        self.pages.addWidget(self.academic_data_page)
        self.generate_page = create_generate_page()
        self.pages.addWidget(self.generate_page)
        self.routines_page = create_routines_page()
        self.pages.addWidget(self.routines_page)
        self.pages.addWidget(self.teacher_auth_page)

        self.teacher_auth_page.auth_changed.connect(self.overview_page.set_teacher)
        self.teacher_auth_page.auth_changed.connect(self.routines_page.set_account)
        self.teacher_auth_page.database_restored.connect(self._reload_after_restore)
        if self.teacher_auth_page.current_session is not None:
            self.overview_page.set_teacher(
                self.teacher_auth_page.current_session.teacher
            )
            self.routines_page.set_account(
                self.teacher_auth_page.current_session.teacher
            )

        sidebar = self._create_sidebar()
        self.teacher_auth_page.profile_image_changed.connect(self._sync_profile_image)
        self._sync_profile_image(self.teacher_auth_page.profile_image)

        main_layout = QHBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)
        main_layout.addWidget(sidebar)
        main_layout.addWidget(self.pages, 1)

    def _create_sidebar(self) -> QWidget:
        self.sidebar = QWidget()
        self.sidebar.setStyleSheet(SIDEBAR_STYLE)

        layout = QVBoxLayout(self.sidebar)
        layout.setContentsMargins(12, 16, 12, 20)
        layout.setSpacing(4)
        self._sidebar_layout = layout

        # Toggle button row (always above logo so it never overlaps when collapsed)
        toggle_row = QHBoxLayout()
        toggle_row.setContentsMargins(0, 0, 0, 4)
        toggle_row.addStretch()

        self._sidebar_toggle_btn = QPushButton("◀")
        self._sidebar_toggle_btn.setFixedSize(28, 28)
        self._sidebar_toggle_btn.setToolTip("Collapse sidebar")
        self._sidebar_toggle_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._sidebar_toggle_btn.setStyleSheet("""
            QPushButton {
                background-color: #131c2e;
                color: #94a3b8;
                border: 1px solid #1e293b;
                border-radius: 6px;
                padding: 0;
                text-align: center;
                font-size: 11px;
                font-weight: bold;
            }
            QPushButton:hover {
                background-color: #1e293b;
                color: #e2e8f0;
                border-color: #334155;
            }
        """)
        self._sidebar_toggle_btn.clicked.connect(self.toggle_sidebar)
        toggle_row.addWidget(self._sidebar_toggle_btn)
        self._sidebar_toggle_row = toggle_row
        layout.addLayout(toggle_row)

        # App icon / logo (dark theme) — own row below toggle button
        self._sidebar_icon = QLabel()
        self._sidebar_icon.setStyleSheet("background: transparent; padding: 0;")
        self._sidebar_icon.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        logo_path = get_logo_path("dark")
        if logo_path.exists():
            self._logo_pixmap_full = QPixmap(str(logo_path)).scaled(
                48,
                48,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            self._logo_pixmap_mini = QPixmap(str(logo_path)).scaled(
                36,
                36,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            self._sidebar_icon.setPixmap(self._logo_pixmap_full)
        else:
            self._logo_pixmap_full = None
            self._logo_pixmap_mini = None
            self._sidebar_icon.setText("📅")
            self._sidebar_icon.setStyleSheet(
                "font-size: 28px; background: transparent; padding: 0;"
            )
        layout.addWidget(self._sidebar_icon)

        # App name — override SIDEBAR_STYLE QLabel defaults
        self._sidebar_name = QLabel(APP_NAME)
        self._sidebar_name.setWordWrap(True)
        self._sidebar_name.setStyleSheet(
            "color: #e0e7ff; font-size: 15px; font-weight: bold;"
            " background: transparent; padding: 4px 0 0 0;"
        )
        layout.addWidget(self._sidebar_name)

        self._sidebar_tagline = QLabel("Routine Manager")
        self._sidebar_tagline.setStyleSheet(
            "color: #64748b; font-size: 11px; background: transparent;"
            " padding: 0 0 6px 0;"
        )
        layout.addWidget(self._sidebar_tagline)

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
        self._sidebar_nav_section = QLabel("NAVIGATION")
        self._sidebar_nav_section.setStyleSheet(
            "color: #475569; font-size: 10px; font-weight: bold;"
            " background: transparent; padding: 0 4px 6px 4px;"
        )
        layout.addWidget(self._sidebar_nav_section)

        # Nav buttons
        self.nav_group = QButtonGroup(self)
        self.nav_group.setExclusive(True)

        nav_items = [
            ("🏠", "Overview", 0),
            ("🏫", "Academic Data", 1),
            ("🗓️", "Generate", 2),
            ("📄", "Routines", 3),
            ("🔐", "Teacher Portal", 4),
        ]
        self._nav_items_meta: list[tuple[QPushButton, str, str]] = []

        for icon, text, page_id in nav_items:
            btn = QPushButton(f"{icon}  {text}")
            btn.setCheckable(True)
            btn.setToolTip(text)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self.nav_group.addButton(btn, page_id)
            layout.addWidget(btn)
            self._nav_items_meta.append((btn, icon, text))
            if page_id == 0:
                btn.setChecked(True)

        self.nav_group.idClicked.connect(self._switch_page)
        layout.addStretch()

        # Live teacher sign-in indicator
        auth_indicator = QWidget()
        auth_row = QHBoxLayout(auth_indicator)
        auth_row.setContentsMargins(0, 0, 0, 0)
        auth_row.setSpacing(6)
        self.sidebar_avatar = CircularAvatar(32)
        self.sidebar_avatar.hide()
        auth_row.addWidget(self.sidebar_avatar, 0, Qt.AlignmentFlag.AlignCenter)
        self.auth_status_label = ElidedLabel("👤  Not signed in")
        self.auth_status_label.setStyleSheet(
            "color: #64748b; font-size: 11px; background-color: #0f172a;"
            " border: 1px solid #1e293b; border-radius: 6px; padding: 6px 10px;"
        )
        auth_row.addWidget(self.auth_status_label, 1)
        layout.addWidget(auth_indicator)
        self.teacher_auth_page.auth_changed.connect(self._update_auth_status)
        self._update_auth_status(
            self.teacher_auth_page.current_session.teacher
            if self.teacher_auth_page.current_session is not None
            else None
        )

        # Version badge
        self._sidebar_version = QLabel("Phase 1  ·  v0.1")
        self._sidebar_version.setStyleSheet(
            "color: #475569; font-size: 10px; background: transparent;"
            " padding: 4px;"
        )
        layout.addWidget(self._sidebar_version)

        # Navigation remains reachable with large system fonts or short screens.
        self.sidebar = scroll_page(self.sidebar)
        self.sidebar.setStyleSheet(SIDEBAR_STYLE)
        self.sidebar.setFixedWidth(self._expanded_sidebar_width())
        return self.sidebar

    def _expanded_sidebar_width(self):
        metrics = QFontMetrics(QApplication.font())
        return max(204, max(metrics.horizontalAdvance(f"{icon}  {text}")
                            for _, icon, text in self._nav_items_meta) + 56)

    def _sync_sidebar_width(self):
        if self._sidebar_anim is not None:
            self._sidebar_anim.stop()
        self.sidebar.setFixedWidth(68 if self._sidebar_collapsed else self._expanded_sidebar_width())

    def toggle_sidebar(self) -> None:
        """Smoothly collapse or expand the navigation sidebar."""
        self._sidebar_collapsed = not self._sidebar_collapsed
        target_width = 68 if self._sidebar_collapsed else self._expanded_sidebar_width()
        current_width = self.sidebar.width()

        if self._sidebar_anim is not None:
            self._sidebar_anim.stop()

        anim_min = QPropertyAnimation(self.sidebar, b"minimumWidth", self)
        anim_min.setDuration(220)
        anim_min.setStartValue(current_width)
        anim_min.setEndValue(target_width)
        anim_min.setEasingCurve(QEasingCurve.Type.OutCubic)

        anim_max = QPropertyAnimation(self.sidebar, b"maximumWidth", self)
        anim_max.setDuration(220)
        anim_max.setStartValue(current_width)
        anim_max.setEndValue(target_width)
        anim_max.setEasingCurve(QEasingCurve.Type.OutCubic)

        group = QParallelAnimationGroup(self)
        group.addAnimation(anim_min)
        group.addAnimation(anim_max)
        self._sidebar_anim = group
        group.start()

        # Update sidebar contents for collapsed/expanded state
        collapsed = self._sidebar_collapsed
        self._sidebar_name.setVisible(not collapsed)
        self._sidebar_tagline.setVisible(not collapsed)
        self._sidebar_nav_section.setVisible(not collapsed)
        self._sidebar_version.setVisible(not collapsed)

        if self._logo_pixmap_full is not None and self._logo_pixmap_mini is not None:
            self._sidebar_icon.setPixmap(
                self._logo_pixmap_mini if collapsed else self._logo_pixmap_full
            )
        self._sidebar_icon.setAlignment(
            (Qt.AlignmentFlag.AlignCenter if collapsed else Qt.AlignmentFlag.AlignLeft)
            | Qt.AlignmentFlag.AlignVCenter
        )
        self._sidebar_layout.setContentsMargins(
            8 if collapsed else 12,
            16,
            8 if collapsed else 12,
            20,
        )

        self._sidebar_toggle_btn.setText("▶" if collapsed else "◀")
        self._sidebar_toggle_btn.setToolTip(
            "Expand sidebar" if collapsed else "Collapse sidebar"
        )

        collapsed_btn_style = """
            QPushButton {
                background-color: transparent;
                color: #94a3b8;
                border: none;
                border-radius: 8px;
                padding: 11px 0;
                text-align: center;
                font-size: 16px;
            }
            QPushButton:hover {
                background-color: #131c2e;
                color: #e2e8f0;
            }
            QPushButton:checked {
                background-color: #1e1b4b;
                color: #c7d2fe;
                font-weight: bold;
                border-left: 3px solid #6366f1;
            }
        """

        for btn, icon, text in self._nav_items_meta:
            if collapsed:
                btn.setText(icon)
                btn.setStyleSheet(collapsed_btn_style)
            else:
                btn.setText(f"{icon}  {text}")
                btn.setStyleSheet("")

        self._update_auth_status(self._current_teacher)

    def _reload_after_restore(self) -> None:
        """Reload page data safely after a database restore and session invalidation."""
        self.generate_page.selected_plan_id = None
        self.generate_page.refresh_plans()
        self.routines_page.refresh_routines()
        self._navigate_to(4)

    def _can_access_page(self, page_id: int) -> bool:
        """Enforce role-based page access at navigation level."""
        if page_id in (0, 4):
            return True
        if self._current_teacher is None or not self._current_teacher.is_active:
            return False
        if page_id == 3:
            return True
        if page_id in (1, 2):
            return self._current_teacher.role == ROLE_ADMIN
        return False

    def _update_auth_status(self, teacher) -> None:
        self._current_teacher = teacher
        self.sidebar_avatar.setVisible(teacher is not None)
        self.auth_status_label.setVisible(not self._sidebar_collapsed or teacher is None)
        if teacher is not None:
            self.sidebar_avatar.setText(account_initials(teacher))
            self.sidebar_avatar.setToolTip(f"{teacher.name} ({teacher.teacher_code}) — {teacher.role}")
        if teacher is None:
            self.auth_status_label.setText(
                "👤" if self._sidebar_collapsed else "👤  Not signed in"
            )
            self.auth_status_label.setToolTip("Not signed in")
            self.auth_status_label.setAlignment(
                Qt.AlignmentFlag.AlignCenter
                if self._sidebar_collapsed
                else Qt.AlignmentFlag.AlignLeft
            )
            self.auth_status_label.setStyleSheet(
                "color: #64748b; font-size: 11px; background-color: #0f172a;"
                " border: 1px solid #1e293b; border-radius: 6px; padding: 6px 10px;"
            )
        else:
            is_admin = teacher.role == ROLE_ADMIN
            badge_icon = "🛡️" if is_admin else "🟢"
            self.auth_status_label.setText(
                badge_icon
                if self._sidebar_collapsed
                else f"{badge_icon}  {teacher.teacher_code} · {teacher.role}"
            )
            self.auth_status_label.setToolTip(
                f"{teacher.name} ({teacher.teacher_code}) — {teacher.role}"
            )
            self.auth_status_label.setAlignment(
                Qt.AlignmentFlag.AlignCenter
                if self._sidebar_collapsed
                else Qt.AlignmentFlag.AlignLeft
            )
            self.auth_status_label.setStyleSheet(
                "color: #6ee7b7; font-size: 11px; font-weight: bold;"
                " background-color: #0b3227; border: 1px solid #065f46;"
                " border-radius: 6px; padding: 6px 10px;"
            )

        for btn, _icon, _text in self._nav_items_meta:
            page_id = self.nav_group.id(btn)
            allowed = self._can_access_page(page_id)
            btn.setVisible(allowed)
            btn.setEnabled(allowed)

        if not self._can_access_page(self.pages.currentIndex()):
            self._navigate_to(0)

    def _sync_profile_image(self, image):
        self.overview_page.dash_avatar.set_image(image)
        self.sidebar_avatar.set_image(image)

    def _navigate_to(self, page_id: int) -> None:
        """Programmatically select a sidebar button and switch to that page."""
        if not self._can_access_page(page_id):
            current_btn = self.nav_group.button(self.pages.currentIndex())
            if current_btn is not None:
                current_btn.setChecked(True)
            return
        btn = self.nav_group.button(page_id)
        if btn is not None:
            btn.setChecked(True)
        self._switch_page(page_id)

    def _switch_page(self, page_id: int) -> None:
        """Switch stacked page with a smooth fade-in animation."""
        if not self._can_access_page(page_id):
            current_btn = self.nav_group.button(self.pages.currentIndex())
            if current_btn is not None:
                current_btn.setChecked(True)
            return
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

        # Fade-in animation (parent=self keeps reference alive); remove effect on finish
        self._page_anim = QPropertyAnimation(effect, b"opacity", self)
        self._page_anim.setDuration(200)
        self._page_anim.setStartValue(0.0)
        self._page_anim.setEndValue(1.0)
        self._page_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._page_anim.finished.connect(lambda: target.setGraphicsEffect(None))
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
    logo_path = get_logo_path("dark")
    if logo_path.exists():
        app.setWindowIcon(QIcon(str(logo_path)))
    app.setStyleSheet(APP_STYLE)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())
