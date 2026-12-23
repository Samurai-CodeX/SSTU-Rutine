import sys
from sqlalchemy.exc import SQLAlchemyError
from data_sync import AcademicDataWatcher, capture_view_state

from PySide6.QtCore import (
    QEasingCurve,
    QParallelAnimationGroup,
    QPropertyAnimation,
    QSize,
    QTimer,
    Qt,
)
from PySide6.QtGui import QFontMetrics, QIcon
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QFrame,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QToolButton,
    QVBoxLayout,
    QWidget,
)
from ui_components import AppButton as QPushButton, outline_icon
import app_metadata
from about_page import AboutPage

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
from styles import APP_STYLE, SIDEBAR_STYLE, SECONDARY, MUTED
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
        from theme_manager import install_theme
        self.theme_manager = install_theme()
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
        QApplication.instance().setApplicationName(APP_NAME)
        QApplication.instance().setApplicationVersion(app_metadata.APP_VERSION)
        logo_path = get_logo_path()
        if logo_path.exists():
            self.setWindowIcon(QIcon(str(logo_path)))
        self.resize(1120, 720)
        self.setMinimumSize(720, 480)
        # Animation references — keep animations alive during transitions
        self._page_anim = None
        self._sidebar_anim = None
        self._sidebar_collapsed = True
        self._current_teacher = None
        self._navigation_account_id = None
        self._setup_ui()
        self._database_watcher = AcademicDataWatcher(self)
        self._database_watcher.changed.connect(self._on_database_changed)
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
        self.overview_page.auth_requested.connect(self._open_teacher_auth)
        self.pages.addWidget(self.overview_page)
        self.academic_data_page = create_academic_data_page()
        self.pages.addWidget(self.academic_data_page)
        self.generate_page = create_generate_page()
        self.pages.addWidget(self.generate_page)
        self.routines_page = create_routines_page()
        self.pages.addWidget(self.routines_page)
        self.pages.addWidget(self.teacher_auth_page)
        self.about_page = AboutPage()
        self.about_page_id = self.pages.addWidget(scroll_page(self.about_page))

        self._syncing_academic_data = False
        self._academic_sync_epoch = 0
        self._academic_sync_timer = QTimer(self)
        self._academic_sync_timer.setSingleShot(True)
        self._academic_sync_timer.timeout.connect(lambda: self._sync_academic_data('all'))
        self.academic_data_page.data_changed.connect(self._sync_academic_data)
        self.generate_page.assignments_changed.connect(self._refresh_offering_assignments)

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
        self._navigation_account_id = getattr(self._current_teacher, 'id', None)
        self.teacher_auth_page.auth_changed.connect(self._navigate_after_login)

    def _create_sidebar(self) -> QWidget:
        self.sidebar = QWidget()
        self.sidebar.setStyleSheet(SIDEBAR_STYLE)

        layout = QVBoxLayout(self.sidebar)
        layout.setContentsMargins(12, 16, 12, 20)
        layout.setSpacing(4)
        self._sidebar_layout = layout

        # The logo expands the compact sidebar; the adjacent arrow collapses it.
        toggle_row = QHBoxLayout()
        toggle_row.setContentsMargins(0, 0, 0, 4)
        toggle_row.setSpacing(20)

        self._sidebar_toggle_btn = QPushButton("◀")
        self._sidebar_toggle_btn.setFixedSize(28, 28)
        self._sidebar_toggle_btn.setToolTip("Collapse sidebar")
        self._sidebar_toggle_btn.setAccessibleName("Collapse sidebar")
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
        self._sidebar_toggle_row = toggle_row
        layout.addLayout(toggle_row)

        self._sidebar_icon = QToolButton()
        self._sidebar_icon.setFixedSize(52, 52)
        self._sidebar_icon.setStyleSheet("""
            QToolButton { background: transparent; border: 1px solid transparent;
                border-radius: 8px; padding: 1px; min-height: 0; min-width: 0; }
            QToolButton:hover { background: #111D30; }
            QToolButton:focus { border-color: #6860F5; }
        """)
        logo_path = get_logo_path()
        self._sidebar_icon.setIcon(QIcon(str(logo_path)) if logo_path.exists() else outline_icon('calendar'))
        self._sidebar_icon.clicked.connect(self._expand_sidebar_from_logo)
        toggle_row.addWidget(self._sidebar_icon)
        toggle_row.addStretch()
        toggle_row.addWidget(self._sidebar_toggle_btn, 0, Qt.AlignmentFlag.AlignVCenter)

        # App name — override SIDEBAR_STYLE QLabel defaults
        self._sidebar_name = QLabel(APP_NAME)
        self._sidebar_name.setWordWrap(True)
        self._sidebar_name.setStyleSheet(
            "color: #F1F5F9; font-size: 18px; font-weight: 600;"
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
            ("🏠", "Dashboard", 0),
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
            btn.setAccessibleName(text)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self.nav_group.addButton(btn, page_id)
            layout.addWidget(btn)
            self._nav_items_meta.append((btn, icon, text))
            if page_id == 0:
                btn.setChecked(True)

        self.nav_group.idClicked.connect(self._switch_page)
        layout.addStretch()

        # Keep the account and credit anchored while long navigation can scroll.
        footer = QWidget()
        footer_layout = QVBoxLayout(footer)
        footer_layout.setContentsMargins(12, 0, 12, 16)
        footer_layout.setSpacing(6)
        self._sidebar_footer = footer
        self.theme_button = QPushButton()
        self.theme_button.setObjectName('themeToggle')
        self.theme_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.theme_button.clicked.connect(self.theme_manager.toggle)
        footer_layout.addWidget(self.theme_button)
        about_button = QPushButton("About")
        about_button.setIcon(outline_icon("info"))
        about_button.setCheckable(True)
        about_button.setToolTip(f"About {APP_NAME}")
        about_button.setAccessibleName("About")
        about_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.nav_group.addButton(about_button, self.about_page_id)
        self._nav_items_meta.append((about_button, "", "About"))
        footer_layout.addWidget(about_button)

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
        footer_layout.addWidget(auth_indicator)
        self.teacher_auth_page.auth_changed.connect(self._update_auth_status)
        self._update_auth_status(
            self.teacher_auth_page.current_session.teacher
            if self.teacher_auth_page.current_session is not None
            else None
        )

        self._sidebar_credit = QLabel(app_metadata.DEVELOPER_CREDIT)
        self._sidebar_credit.setWordWrap(True)
        self._sidebar_credit.setMinimumWidth(0)
        self._sidebar_credit.setStyleSheet(
            f"color: {MUTED}; font-size: 12px; background: transparent; padding: 2px 4px 0;"
        )
        footer_layout.addWidget(self._sidebar_credit)
        self._sidebar_version = QLabel(f"© {app_metadata.current_year()} · v{app_metadata.APP_VERSION}")
        self._sidebar_version.setStyleSheet(
            f"color: {MUTED}; font-size: 12px; background: transparent; padding: 0 4px;"
        )
        footer_layout.addWidget(self._sidebar_version)
        footer.setToolTip(app_metadata.footer_text())
        self._sidebar_compact_footer = QLabel("©")
        self._sidebar_compact_footer.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._sidebar_compact_footer.setToolTip(app_metadata.footer_text())
        self._sidebar_compact_footer.setAccessibleName(app_metadata.footer_text())
        self._sidebar_compact_footer.setStyleSheet(f"color: {MUTED}; font-size: 12px; background: transparent;")
        self._sidebar_compact_footer.hide()
        footer_layout.addWidget(self._sidebar_compact_footer)

        # Navigation remains reachable with large system fonts or short screens.
        navigation = scroll_page(self.sidebar)
        self.sidebar = QWidget()
        sidebar_layout = QVBoxLayout(self.sidebar)
        sidebar_layout.setContentsMargins(0, 0, 0, 0)
        sidebar_layout.setSpacing(0)
        sidebar_layout.addWidget(navigation, 1)
        sidebar_layout.addWidget(footer)
        self.sidebar.setStyleSheet(SIDEBAR_STYLE)
        self._apply_sidebar_state()
        self._sync_sidebar_width()
        return self.sidebar

    def _expanded_sidebar_width(self):
        metrics = QFontMetrics(QApplication.font())
        return max(220, max(metrics.horizontalAdvance(f"{icon}  {text}")
                            for _, icon, text in self._nav_items_meta) + 56)

    def _sync_sidebar_width(self):
        if self._sidebar_anim is not None:
            self._sidebar_anim.stop()
        self.sidebar.setFixedWidth(68 if self._sidebar_collapsed else self._expanded_sidebar_width())

    def toggle_sidebar(self) -> None:
        """Smoothly collapse or expand the navigation sidebar."""
        focus_arrow = self._sidebar_toggle_btn.hasFocus()
        self._sidebar_collapsed = not self._sidebar_collapsed
        target_width = 68 if self._sidebar_collapsed else self._expanded_sidebar_width()
        current_width = self.sidebar.width()

        if self._sidebar_anim is not None:
            self._sidebar_anim.stop()
            self._sidebar_anim.deleteLater()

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
        self._apply_sidebar_state()
        if self._sidebar_collapsed and focus_arrow:
            self._sidebar_icon.setFocus(Qt.FocusReason.OtherFocusReason)

    def _expand_sidebar_from_logo(self):
        if self._sidebar_collapsed:
            self.toggle_sidebar()
            self._sidebar_toggle_btn.setFocus(Qt.FocusReason.OtherFocusReason)

    def _apply_sidebar_state(self):
        collapsed = self._sidebar_collapsed
        self._sidebar_name.setVisible(not collapsed)
        self._sidebar_tagline.setVisible(not collapsed)
        self._sidebar_nav_section.setVisible(not collapsed)
        self._sidebar_credit.setVisible(not collapsed)
        self._sidebar_version.setVisible(not collapsed)
        self._sidebar_compact_footer.setVisible(collapsed)
        self._sidebar_footer.layout().setContentsMargins(8 if collapsed else 12, 0, 8 if collapsed else 12, 16)

        self._sidebar_icon.setIconSize(QSize(36,36) if collapsed else QSize(48,48))
        self._sidebar_icon.setToolTip('Expand sidebar' if collapsed else APP_NAME)
        self._sidebar_icon.setAccessibleName('Expand sidebar' if collapsed else f'{APP_NAME} logo')
        self._sidebar_icon.setFocusPolicy(Qt.FocusPolicy.StrongFocus if collapsed else Qt.FocusPolicy.NoFocus)
        self._sidebar_icon.setCursor(Qt.CursorShape.PointingHandCursor if collapsed else Qt.CursorShape.ArrowCursor)
        self._sidebar_layout.setContentsMargins(
            8 if collapsed else 12,
            16,
            8 if collapsed else 12,
            20,
        )

        self._sidebar_toggle_btn.setVisible(not collapsed)
        self._refresh_theme_button()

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
                btn.setText(f"{icon}  {text}".strip())
                btn.setStyleSheet("")

        self._update_auth_status(self._current_teacher)

    def _refresh_theme_button(self):
        light = self.theme_manager.name == 'light'
        caption = 'Dark mode' if light else 'Light mode'
        self.theme_button.setText('' if self._sidebar_collapsed else caption)
        self.theme_button.setToolTip(f'Switch to {caption.lower()}')
        self.theme_button.setAccessibleName(f'Switch to {caption.lower()}')
        # Clear cached icon metadata because the action itself changes.
        self.theme_button.setProperty('outlineName', 'moon' if light else 'sun')
        self.theme_button.setProperty('outlineColor', SECONDARY)
        self.theme_manager.refresh_button_icon(self.theme_button)

    def refresh_theme(self):
        if not hasattr(self, 'theme_button'):
            return
        self._refresh_theme_button()
        path = get_logo_path()
        if path.exists():
            icon = QIcon(str(path))
            self.setWindowIcon(icon)
            self._sidebar_icon.setIcon(icon)

    def _navigate_after_login(self, teacher):
        account_id = getattr(teacher, 'id', None)
        previous_id = self._navigation_account_id
        self._navigation_account_id = account_id
        if account_id is not None and account_id != previous_id:
            self._navigate_to(0)

    def _refresh_offering_assignments(self):
        self._sync_academic_data('offerings')

    def _on_database_changed(self):
        if self._can_access_page(1):
            self._sync_academic_data('all')
        else:
            self.overview_page.refresh_dashboard_data()
            self.routines_page.refresh_routines()

    def _sync_academic_data(self, kind='all'):
        """Reload dependent caches after a successful academic-data commit."""
        if not self._can_access_page(1):
            return
        table = self.generate_page.grid.table
        if (self._syncing_academic_data or table.drag_running
                or any(card.drag_running for card in self.generate_page.shelf.cards_by_id.values())):
            self._academic_sync_timer.start(50)
            return
        self._academic_sync_timer.stop()
        self._syncing_academic_data = True
        self._academic_sync_epoch += 1
        epoch = self._academic_sync_epoch
        watcher = getattr(self, '_database_watcher', None)
        token = watcher.capture_token() if watcher else None
        restore = capture_view_state(self)
        try:
            if kind in ('structure', 'all'):
                for index, loader in ((1, 'load_teachers'), (2, 'load_courses'), (4, 'load_rooms')):
                    page = self.academic_data_page.tabs.widget(index).widget()
                    page.load_departments()
                    getattr(page, loader)()
            if kind == 'all':
                self.academic_data_page.tabs.widget(0).widget().load_all_data()
            offering_page = self.academic_data_page.tabs.widget(3).widget()
            offering_page.load_reference_data()
            offering_page.load_semester_options()
            offering_page.load_offerings()
            if self.generate_page.refresh_plans():
                if self.generate_page.selected_plan_id is not None:
                    self.generate_page.load_selected_grid()
                elif kind in ('schedule', 'all'):
                    self.generate_page.grid.reload_slots()
            self.routines_page.refresh_routines()
            self.overview_page.refresh_dashboard_data()
        except (ValueError, SQLAlchemyError) as error:
            QMessageBox.warning(self, 'Refresh incomplete',
                                f'Changes were saved, but some views could not refresh: {error}')
        finally:
            self._syncing_academic_data = False
            if watcher:
                watcher.acknowledge(token)
            restore()
            QTimer.singleShot(0, self, lambda: restore() if self._academic_sync_epoch == epoch else None)

    def _schedule_settings_changed(self) -> None:
        self._sync_academic_data('schedule')

    def _reload_after_restore(self) -> None:
        """Reload page data safely after a database restore and session invalidation."""
        self.generate_page.selected_plan_id = None
        self.generate_page.refresh_plans()
        self.routines_page.refresh_routines()
        self._navigate_to(4)

    def _can_access_page(self, page_id: int) -> bool:
        """Enforce role-based page access at navigation level."""
        if page_id in (0, 4, self.about_page_id):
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
        if teacher is None or teacher.role != ROLE_ADMIN:
            # Discard admin-only browse snapshots before another role can see
            # any retained filter options. Login/Profile/About have no filters.
            for index in (1,2,3,4):
                page = self.academic_data_page.tabs.widget(index).widget()
                if hasattr(page,'directory'):
                    page.directory.filters.set_records([])
                    page.directory.filters.clear()
            hierarchy = self.academic_data_page.tabs.widget(0).widget().hierarchy
            for toolbar in (hierarchy.filters,self.generate_page.plan_filters,
                            self.generate_page.grid.filters,self.generate_page.shelf.filters):
                toolbar.set_records([])
                toolbar.clear()
        self.sidebar_avatar.setVisible(teacher is not None)
        self.auth_status_label.setVisible(not self._sidebar_collapsed or teacher is None)
        if teacher is not None:
            self.sidebar_avatar.setText(account_initials(teacher))
            self.sidebar_avatar.setToolTip(f"{teacher.name} ({teacher.teacher_code}) — {teacher.role}")
        if teacher is None:
            self.auth_status_label.setText(
                "—" if self._sidebar_collapsed else "Not signed in"
            )
            self.auth_status_label.setToolTip("Not signed in")
            self.auth_status_label.setAlignment(
                Qt.AlignmentFlag.AlignCenter
                if self._sidebar_collapsed
                else Qt.AlignmentFlag.AlignLeft
            )
            self.auth_status_label.setStyleSheet(
                f"color: {MUTED}; font-size: 12px; background: transparent;"
                " border: none; padding: 6px 0;"
            )
        else:
            self.auth_status_label.setText(
                teacher.teacher_code
                if self._sidebar_collapsed
                else f"{teacher.teacher_code} · {teacher.role}"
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
                f"color: {SECONDARY}; font-size: 12px; font-weight: 600;"
                " background: transparent; border: none; padding: 6px 0;"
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

    def _open_teacher_auth(self, index: int) -> None:
        if index not in (0, 1):
            return
        if self.teacher_auth_page.current_session is None:
            self.teacher_auth_page.view_stack.setCurrentIndex(0)
            self.teacher_auth_page._switch_auth_tab(index)
        self._navigate_to(4)
        if self.teacher_auth_page.current_session is None:
            field = self.teacher_auth_page.login_identifier if index == 0 else self.teacher_auth_page.reg_code
            field.setFocus()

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

        if self._page_anim is not None:
            self._page_anim.stop()
            previous_effect = self._page_anim.targetObject()
            if previous_effect is not None:
                previous_page = previous_effect.parent()
                if previous_page is not None and previous_page.graphicsEffect() is previous_effect:
                    previous_page.setGraphicsEffect(None)
            self._page_anim.deleteLater()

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

    def closeEvent(self, event):
        timer = getattr(self, '_academic_sync_timer', None)
        if timer:
            timer.stop()
        watcher = getattr(self, '_database_watcher', None)
        if watcher:
            watcher.close()
        super().closeEvent(event)


if __name__ == "__main__":
    app = QApplication(sys.argv)
    logo_path = get_logo_path()
    if logo_path.exists():
        app.setWindowIcon(QIcon(str(logo_path)))
    app.setStyleSheet(APP_STYLE)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())
