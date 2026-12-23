from __future__ import annotations

import sqlite3

from PySide6.QtCore import QEasingCurve, QParallelAnimationGroup, QPropertyAnimation, Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QVBoxLayout,
    QWidget,
)
from ui_components import AppButton as QPushButton

from responsive_ui import (
    MEDIUM,
    ResponsiveRow,
    ContentStack,
    ElidedLabel,
    WrappingLabel,
    prepare_page,
    scroll_page,
)

from config import ASSETS_DIR, DATABASE_PATH, REMEMBER_TOKEN_PATH
from profile_images import ImageValidationError, load_profile_image
from profile_photo_widgets import (
    CircularAvatar, ProfilePhotoCropDialog, account_initials, avatar_image,
)
from database import backup_database, restore_database
from styles import (
    ACCENT,
    BG_CARD,
    DANGER_BUTTON_STYLE,
    PRIMARY_BUTTON_STYLE,
    SECONDARY,
    SECONDARY_BUTTON_STYLE,
    TITLE_STYLE,
)
from teacher_auth import (
    AuthError,
    AuthSession,
    AuthorizationError,
    ROLE_ADMIN,
    RegistrationError,
    TeacherAccount,
    TeacherAuthManager,
    clear_remembered_token,
    load_remembered_token,
    save_remembered_token,
    set_active_account,
)

DEMO_TEACHER = {
    "teacher_code": "DEMO",
    "name": "Dr. Demo Teacher",
    "email": "demo@sstu.ac.bd",
    "department_code": "CSE",
    "designation": "Assistant Professor",
    "password": "Demo1234",
}

DEMO_ADMIN = {
    "teacher_code": "ADMIN",
    "name": "Demo Admin",
    "email": "admin@sstu.ac.bd",
    "department_code": "CSE",
    "designation": "System Administrator",
    "password": "Admin1234",
}

MODE_PILL_ACTIVE = """
    QPushButton {
        background-color: #4f46e5;
        color: #ffffff;
        border: 1px solid #6366f1;
        border-radius: 9px;
        padding: 10px 20px;
        font-size: 13px;
        font-weight: bold;
    }
    QPushButton:hover {
        background-color: #4338ca;
        border-color: #818cf8;
    }
"""

MODE_PILL_INACTIVE = """
    QPushButton {
        background-color: #0f172a;
        color: #94a3b8;
        border: 1px solid #334155;
        border-radius: 9px;
        padding: 10px 20px;
        font-size: 13px;
        font-weight: 500;
    }
    QPushButton:hover {
        background-color: #1e1b4b;
        color: #e0e7ff;
        border: 1px solid #6366f1;
    }
"""

CARD_FRAME_STYLE = """
    QFrame#authCard {
        background: qlineargradient(
            x1:0, y1:0, x2:1, y2:1,
            stop:0 #1e293b,
            stop:1 #162032
        );
        border: 1px solid #334155;
        border-radius: 18px;
    }
"""

SEGMENT_TRACK_STYLE = """
    QFrame#segmentTrack {
        background-color: #090e1d;
        border: 1px solid #273549;
        border-radius: 12px;
    }
"""

BANNER_ERROR_STYLE = """
    QLabel {
        color: #fca5a5;
        background-color: #3b1820;
        border: 1px solid #7f1d2d;
        border-radius: 8px;
        padding: 10px 14px;
        font-size: 12px;
    }
"""

BANNER_SUCCESS_STYLE = """
    QLabel {
        color: #6ee7b7;
        background-color: #0b3227;
        border: 1px solid #065f46;
        border-radius: 8px;
        padding: 10px 14px;
        font-size: 12px;
    }
"""


def _field_label(text: str) -> QLabel:
    lbl = QLabel(text)
    lbl.setStyleSheet(
        "color: #94a3b8; font-size: 12px; font-weight: 600;"
        " background: transparent; border: none;"
    )
    return lbl


def _password_row(placeholder: str) -> tuple[QWidget, QLineEdit]:
    container = QWidget()
    container.setObjectName("passwordRow")
    container.setStyleSheet("QWidget#passwordRow { background: transparent; border: none; }")
    row = QHBoxLayout(container)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(6)

    line_edit = QLineEdit()
    line_edit.setPlaceholderText(placeholder)
    line_edit.setEchoMode(QLineEdit.EchoMode.Password)
    row.addWidget(line_edit, 1)

    toggle = QPushButton("Show")
    toggle.setCheckable(True)
    toggle.setMinimumWidth(64)
    toggle.setStyleSheet(SECONDARY_BUTTON_STYLE)
    toggle.setCursor(Qt.CursorShape.PointingHandCursor)

    def _on_toggle(checked: bool) -> None:
        line_edit.setEchoMode(
            QLineEdit.EchoMode.Normal if checked else QLineEdit.EchoMode.Password
        )
        toggle.setText("Hide" if checked else "Show")

    toggle.toggled.connect(_on_toggle)
    row.addWidget(toggle)
    return container, line_edit


class TeacherAuthPage(QWidget):
    """Full-stack Teacher Login, Registration, and Account Management page."""

    auth_changed = Signal(object)  # Emits TeacherAccount or None
    profile_image_changed = Signal(object)  # QImage or None; no profile/form reload.
    database_restored = Signal()

    def __init__(
        self,
        db_path=DATABASE_PATH,
        parent=None,
        auto_login_demo: bool = True,
        session_token_path=REMEMBER_TOKEN_PATH,
    ):
        super().__init__(parent)
        self.auth = TeacherAuthManager(db_path)
        self.session_token_path = session_token_path
        self.current_session: AuthSession | None = None
        self.profile_image = None
        self._has_profile_image = False
        self._switch_anim: QParallelAnimationGroup | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 24, 24, 24)
        root.setSpacing(20)

        # Clean page header (no extra badge button)
        header = QVBoxLayout()
        header.setSpacing(4)

        title = QLabel("Teacher Portal")
        title.setStyleSheet(TITLE_STYLE)
        header.addWidget(title)

        subtitle = QLabel(
            "Sign in with your teacher account or register a new profile."
        )
        subtitle.setStyleSheet(
            "color: #94a3b8; font-size: 13px; background: transparent;"
        )
        header.addWidget(subtitle)
        root.addLayout(header)

        # Main stacked view: 0 = Unified Auth Wrapper, 1 = Signed-in Dashboard
        self.view_stack = ContentStack()
        self.view_stack.addWidget(self._build_auth_view())
        self.view_stack.addWidget(self._build_dashboard_view())
        root.addWidget(self.view_stack, 1)

        prepare_page(self)
        restored = self.restore_remembered_session()
        if not restored and auto_login_demo:
            self.login_demo_admin()

    # ── Unified Login + Registration Wrapper ──────────────────────────────
    def _build_auth_view(self) -> QWidget:
        wrapper = QWidget()
        outer = QVBoxLayout(wrapper)
        outer.setContentsMargins(0, 8, 0, 0)
        outer.addStretch(1)

        center_row = QHBoxLayout()
        center_row.addStretch(1)

        self.auth_card = QFrame()
        self.auth_card.setObjectName("authCard")
        self.auth_card.setStyleSheet(CARD_FRAME_STYLE)
        self.auth_card.setMaximumWidth(560)

        card_layout = QVBoxLayout(self.auth_card)
        card_layout.setContentsMargins(30, 26, 30, 26)
        card_layout.setSpacing(16)

        # Segmented hover-and-click switcher inside the unified wrapper
        track = QFrame()
        track.setObjectName("segmentTrack")
        track.setStyleSheet(SEGMENT_TRACK_STYLE)
        pill_row = ResponsiveRow(track, breakpoint=0)
        pill_row.setContentsMargins(5, 5, 5, 5)
        pill_row.setSpacing(6)

        self.btn_tab_login = QPushButton("🔑  Login")
        self.btn_tab_register = QPushButton("📝  Registration")
        self.btn_tab_first_admin = QPushButton("🛡️  First Admin")
        self.btn_tab_login.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_tab_register.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_tab_first_admin.setCursor(Qt.CursorShape.PointingHandCursor)

        pill_row.addWidget(self.btn_tab_login, 1)
        pill_row.addWidget(self.btn_tab_register, 1)
        pill_row.addWidget(self.btn_tab_first_admin, 1)
        card_layout.addWidget(track)

        # Inline feedback banner
        self.auth_banner = QLabel()
        self.auth_banner.setWordWrap(True)
        self.auth_banner.hide()
        card_layout.addWidget(self.auth_banner)

        # Stacked forms inside the single wrapper
        self.form_stack = ContentStack()
        self.form_stack.addWidget(self._build_login_form())
        self.form_stack.addWidget(self._build_register_form())
        self.form_stack.addWidget(self._build_first_admin_form())
        card_layout.addWidget(self.form_stack)

        self.btn_tab_login.clicked.connect(lambda: self._switch_auth_tab(0))
        self.btn_tab_register.clicked.connect(lambda: self._switch_auth_tab(1))
        self.btn_tab_first_admin.clicked.connect(lambda: self._switch_auth_tab(2))
        self._refresh_first_admin_visibility()
        self._apply_tab_styles(0)

        center_row.addWidget(self.auth_card)
        center_row.addStretch(1)
        outer.addLayout(center_row)
        outer.addStretch(2)
        return scroll_page(wrapper)

    def _build_login_form(self) -> QWidget:
        widget = QWidget()
        widget.setObjectName("authForm")
        widget.setStyleSheet("QWidget#authForm { background: transparent; }")
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(0, 6, 0, 0)
        layout.setSpacing(14)

        form = QFormLayout()
        form.setSpacing(12)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)

        self.login_identifier = QLineEdit()
        self.login_identifier.setPlaceholderText("Teacher Code (e.g. RA) or Email")
        form.addRow(_field_label("Code / Email:"), self.login_identifier)

        pw_widget, self.login_password = _password_row("Enter your password")
        form.addRow(_field_label("Password:"), pw_widget)

        layout.addLayout(form)

        self.remember_me_checkbox = QCheckBox("Remember me on this device")
        check_path = (ASSETS_DIR / "checkmark-white.svg").as_posix().replace('"', '\\"')
        self.remember_me_checkbox.setStyleSheet(
            f'''
            QCheckBox {{ color: {SECONDARY}; font-size: 12px; background: transparent;
                spacing: 8px; padding: 3px; border: 1px solid transparent; border-radius: 4px; }}
            QCheckBox:focus {{ border-color: {ACCENT}; }}
            QCheckBox::indicator {{ width: 18px; height: 18px; border: 1px solid {SECONDARY};
                border-radius: 4px; background: {BG_CARD}; }}
            QCheckBox::indicator:hover {{ border-color: {ACCENT}; }}
            QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT};
                image: url("{check_path}"); }}
            '''
        )
        self.remember_me_checkbox.setCursor(Qt.CursorShape.PointingHandCursor)
        layout.addWidget(self.remember_me_checkbox)

        self.login_btn = QPushButton("Sign In →")
        self.login_btn.setStyleSheet(PRIMARY_BUTTON_STYLE)
        self.login_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.login_btn.clicked.connect(self._handle_login)
        self.login_password.returnPressed.connect(self._handle_login)
        layout.addWidget(self.login_btn)

        demo_row = ResponsiveRow(breakpoint=0)
        demo_row.setSpacing(8)

        self.demo_admin_login_btn = QPushButton("🛡️  Demo Admin (ADMIN)")
        self.demo_admin_login_btn.setStyleSheet(SECONDARY_BUTTON_STYLE)
        self.demo_admin_login_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.demo_admin_login_btn.clicked.connect(self.login_demo_admin)
        demo_row.addWidget(self.demo_admin_login_btn, 1)

        self.demo_login_btn = QPushButton("⚡  Demo Teacher (DEMO)")
        self.demo_login_btn.setStyleSheet(SECONDARY_BUTTON_STYLE)
        self.demo_login_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.demo_login_btn.clicked.connect(self.login_demo_teacher)
        demo_row.addWidget(self.demo_login_btn, 1)

        layout.addLayout(demo_row)
        layout.addStretch()

        return widget

    def _build_register_form(self) -> QWidget:
        widget = QWidget()
        widget.setObjectName("authForm")
        widget.setStyleSheet("QWidget#authForm { background: transparent; }")
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(0, 6, 0, 0)
        layout.setSpacing(14)

        form = QFormLayout()
        form.setSpacing(10)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)

        self.reg_code = QLineEdit()
        self.reg_code.setPlaceholderText("Example: RA or CSE-01")
        self.reg_code.setMaxLength(20)
        form.addRow(_field_label("Teacher Code:"), self.reg_code)

        self.reg_name = QLineEdit()
        self.reg_name.setPlaceholderText("Example: Dr. Rahim Ahmed")
        form.addRow(_field_label("Full Name:"), self.reg_name)

        self.reg_email = QLineEdit()
        self.reg_email.setPlaceholderText("Example: rahim@sstu.ac.bd")
        form.addRow(_field_label("Email:"), self.reg_email)

        self.reg_dept = QLineEdit()
        self.reg_dept.setPlaceholderText("Example: CSE (optional)")
        self.reg_dept.setMaxLength(20)
        form.addRow(_field_label("Department:"), self.reg_dept)

        self.reg_designation = QLineEdit()
        self.reg_designation.setPlaceholderText("Example: Assistant Professor (optional)")
        form.addRow(_field_label("Designation:"), self.reg_designation)

        pw_widget, self.reg_password = _password_row("Min 8 chars, letters + digits")
        form.addRow(_field_label("Password:"), pw_widget)

        cpw_widget, self.reg_confirm_password = _password_row("Re-enter password")
        form.addRow(_field_label("Confirm:"), cpw_widget)

        layout.addLayout(form)

        self.register_btn = QPushButton("Create Teacher Account")
        self.register_btn.setStyleSheet(PRIMARY_BUTTON_STYLE)
        self.register_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.register_btn.clicked.connect(self._handle_register)
        self.reg_confirm_password.returnPressed.connect(self._handle_register)
        layout.addWidget(self.register_btn)

        return widget

    def _build_first_admin_form(self) -> QWidget:
        widget = QWidget()
        widget.setObjectName("authForm")
        widget.setStyleSheet("QWidget#authForm { background: transparent; }")
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(0, 6, 0, 0)
        layout.setSpacing(12)

        notice = QLabel(
            "One-time setup: No administrator exists yet. Create the first Admin account."
        )
        notice.setWordWrap(True)
        notice.setStyleSheet(
            "color: #a5b4fc; font-size: 11px; background: #1e1b4b;"
            " border: 1px solid #4338ca; border-radius: 8px; padding: 8px 12px;"
        )
        layout.addWidget(notice)

        form = QFormLayout()
        form.setSpacing(10)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)

        self.admin_code = QLineEdit()
        self.admin_code.setPlaceholderText("Example: ADMIN")
        self.admin_code.setMaxLength(20)
        form.addRow(_field_label("Admin Code:"), self.admin_code)

        self.admin_name = QLineEdit()
        self.admin_name.setPlaceholderText("Full Name")
        form.addRow(_field_label("Full Name:"), self.admin_name)

        self.admin_email = QLineEdit()
        self.admin_email.setPlaceholderText("admin@sstu.ac.bd")
        form.addRow(_field_label("Email:"), self.admin_email)

        pw_widget, self.admin_password = _password_row("Min 8 chars, letters + digits")
        form.addRow(_field_label("Password:"), pw_widget)

        cpw_widget, self.admin_confirm_password = _password_row("Re-enter password")
        form.addRow(_field_label("Confirm:"), cpw_widget)

        layout.addLayout(form)

        self.setup_admin_btn = QPushButton("Create First Admin Account")
        self.setup_admin_btn.setStyleSheet(PRIMARY_BUTTON_STYLE)
        self.setup_admin_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setup_admin_btn.clicked.connect(self._handle_setup_first_admin)
        self.admin_confirm_password.returnPressed.connect(self._handle_setup_first_admin)
        layout.addWidget(self.setup_admin_btn)

        return widget

    def _refresh_first_admin_visibility(self) -> None:
        show_setup = not self.auth.has_admin()
        self.btn_tab_first_admin.setVisible(show_setup)
        if not show_setup and self.form_stack.currentIndex() == 2:
            self._switch_auth_tab(0)

    def _apply_tab_styles(self, index: int) -> None:
        self.btn_tab_login.setStyleSheet(
            MODE_PILL_ACTIVE if index == 0 else MODE_PILL_INACTIVE
        )
        self.btn_tab_register.setStyleSheet(
            MODE_PILL_ACTIVE if index == 1 else MODE_PILL_INACTIVE
        )
        self.btn_tab_first_admin.setStyleSheet(
            MODE_PILL_ACTIVE if index == 2 else MODE_PILL_INACTIVE
        )

    def _switch_auth_tab(self, index: int) -> None:
        self.auth_banner.hide()
        self._apply_tab_styles(index)

        prev_index = self.form_stack.currentIndex()
        if prev_index == index:
            return

        target = self.form_stack.widget(index)
        if target is None:
            return

        # Stop any in-flight transition cleanly
        if self._switch_anim is not None:
            self._switch_anim.stop()

        # Prepare smooth opacity fade + directional horizontal slide
        effect = QGraphicsOpacityEffect(target)
        target.setGraphicsEffect(effect)
        effect.setOpacity(0.0)

        self.form_stack.setCurrentIndex(index)

        fade_anim = QPropertyAnimation(effect, b"opacity", self)
        fade_anim.setDuration(240)
        fade_anim.setStartValue(0.0)
        fade_anim.setEndValue(1.0)
        fade_anim.setEasingCurve(QEasingCurve.Type.OutCubic)

        group = QParallelAnimationGroup(self)
        group.addAnimation(fade_anim)
        group.finished.connect(lambda: target.setGraphicsEffect(None))
        self._switch_anim = group
        group.start()

    def _show_auth_banner(self, message: str, is_error: bool = True) -> None:
        self.auth_banner.setText(message)
        self.auth_banner.setStyleSheet(
            BANNER_ERROR_STYLE if is_error else BANNER_SUCCESS_STYLE
        )
        self.auth_banner.show()

    # ── Authenticated Dashboard View ──────────────────────────────────────
    def _build_dashboard_view(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.setSpacing(16)

        # Profile hero card
        profile_card = QFrame()
        profile_card.setObjectName("authCard")
        profile_card.setStyleSheet(CARD_FRAME_STYLE)
        p_layout = ResponsiveRow(profile_card)
        p_layout.setContentsMargins(20, 20, 20, 20)
        p_layout.setSpacing(18)

        self.avatar_badge = CircularAvatar(60)
        p_layout.addWidget(self.avatar_badge)

        info_col = QVBoxLayout()
        info_col.setSpacing(4)

        self.profile_name_lbl = WrappingLabel("Teacher Name")
        self.profile_name_lbl.setStyleSheet(
            "color: #f1f5f9; font-size: 20px; font-weight: bold;"
            " background: transparent; border: none;"
        )
        info_col.addWidget(self.profile_name_lbl)

        self.profile_meta_lbl = ElidedLabel("Code · Department · Designation")
        self.profile_meta_lbl.setStyleSheet(
            "color: #a5b4fc; font-size: 13px; background: transparent; border: none;"
        )
        info_col.addWidget(self.profile_meta_lbl)

        self.profile_email_lbl = ElidedLabel("email@sstu.ac.bd")
        self.profile_email_lbl.setStyleSheet(
            "color: #94a3b8; font-size: 12px; background: transparent; border: none;"
        )
        info_col.addWidget(self.profile_email_lbl)

        p_layout.addLayout(info_col, 1)

        self.logout_btn = QPushButton("Sign Out")
        self.logout_btn.setStyleSheet(DANGER_BUTTON_STYLE)
        self.logout_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.logout_btn.clicked.connect(self._handle_logout)
        p_layout.addWidget(self.logout_btn)

        layout.addWidget(profile_card)
        layout.addWidget(self._build_profile_photo_section())

        # Lower 2-column cards: Edit Profile on Left, Change Password + Session Info on Right
        lower = ResponsiveRow(breakpoint=MEDIUM)
        lower.setSpacing(16)

        # Edit Profile card
        edit_card = QFrame()
        edit_card.setObjectName("authCard")
        edit_card.setStyleSheet(CARD_FRAME_STYLE)
        edit_layout = QVBoxLayout(edit_card)
        edit_layout.setContentsMargins(20, 20, 20, 20)
        edit_layout.setSpacing(12)

        edit_title = QLabel('Edit Profile')
        edit_title.setStyleSheet(
            "color: #f1f5f9; font-size: 15px; font-weight: bold;"
            " background: transparent; border: none;"
        )
        edit_layout.addWidget(edit_title)

        self.profile_banner = QLabel()
        self.profile_banner.setWordWrap(True)
        self.profile_banner.hide()
        edit_layout.addWidget(self.profile_banner)

        edit_form = QFormLayout()
        edit_form.setSpacing(10)
        edit_form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)

        self.edit_code = QLineEdit()
        self.edit_code.setPlaceholderText("Example: RA or CSE-01")
        self.edit_code.setMaxLength(20)
        edit_form.addRow(_field_label("Teacher Code:"), self.edit_code)

        self.edit_name = QLineEdit()
        self.edit_name.setPlaceholderText("Full Name")
        edit_form.addRow(_field_label("Full Name:"), self.edit_name)

        self.edit_email = QLineEdit()
        self.edit_email.setPlaceholderText("Email address")
        edit_form.addRow(_field_label("Email:"), self.edit_email)

        self.edit_dept = QLineEdit()
        self.edit_dept.setPlaceholderText("Department (e.g. CSE)")
        self.edit_dept.setMaxLength(20)
        edit_form.addRow(_field_label("Department:"), self.edit_dept)

        self.edit_designation = QLineEdit()
        self.edit_designation.setPlaceholderText("Designation (e.g. Professor)")
        edit_form.addRow(_field_label("Designation:"), self.edit_designation)

        edit_layout.addLayout(edit_form)

        edit_btn_row = ResponsiveRow()
        edit_btn_row.setSpacing(10)

        self.save_profile_btn = QPushButton("Save Profile Changes")
        self.save_profile_btn.setStyleSheet(PRIMARY_BUTTON_STYLE)
        self.save_profile_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.save_profile_btn.clicked.connect(self._handle_save_profile)
        edit_btn_row.addWidget(self.save_profile_btn)

        self.reset_profile_btn = QPushButton("Reset")
        self.reset_profile_btn.setStyleSheet(SECONDARY_BUTTON_STYLE)
        self.reset_profile_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.reset_profile_btn.clicked.connect(self._populate_profile_fields)
        edit_btn_row.addWidget(self.reset_profile_btn)
        edit_btn_row.addStretch()

        edit_layout.addLayout(edit_btn_row)

        # Admin-only Database Backup & Restore section
        self.db_tools_frame = QFrame()
        self.db_tools_frame.setStyleSheet(
            "QFrame { background-color: #0f172a; border: 1px solid #334155;"
            " border-radius: 10px; }"
        )
        db_t_layout = QVBoxLayout(self.db_tools_frame)
        db_t_layout.setContentsMargins(14, 12, 14, 12)
        db_t_layout.setSpacing(8)

        db_title = QLabel('Database Backup & Restore (Admin)')
        db_title.setStyleSheet(
            "color: #f1f5f9; font-size: 13px; font-weight: bold;"
            " background: transparent; border: none;"
        )
        db_t_layout.addWidget(db_title)

        self.db_tools_banner = QLabel()
        self.db_tools_banner.setWordWrap(True)
        self.db_tools_banner.hide()
        db_t_layout.addWidget(self.db_tools_banner)

        db_btn_row = ResponsiveRow()
        db_btn_row.setSpacing(10)

        self.backup_db_btn = QPushButton("💾 Backup Database...")
        self.backup_db_btn.setStyleSheet(SECONDARY_BUTTON_STYLE)
        self.backup_db_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.backup_db_btn.clicked.connect(self._handle_backup_database)
        db_btn_row.addWidget(self.backup_db_btn)

        self.restore_db_btn = QPushButton("♻️ Restore Database...")
        self.restore_db_btn.setStyleSheet(DANGER_BUTTON_STYLE)
        self.restore_db_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.restore_db_btn.clicked.connect(self._handle_restore_database)
        db_btn_row.addWidget(self.restore_db_btn)
        db_btn_row.addStretch()

        db_t_layout.addLayout(db_btn_row)
        self.db_tools_frame.hide()
        edit_layout.addWidget(self.db_tools_frame)

        edit_layout.addStretch()
        lower.addWidget(edit_card, 3)

        # Right column: Change Password + Active Session stacked vertically
        right_col = QVBoxLayout()
        right_col.setSpacing(16)

        # Change Password card
        pw_card = QFrame()
        pw_card.setObjectName("authCard")
        pw_card.setStyleSheet(CARD_FRAME_STYLE)
        pw_layout = QVBoxLayout(pw_card)
        pw_layout.setContentsMargins(20, 20, 20, 20)
        pw_layout.setSpacing(12)

        pw_title = QLabel('Change Password')
        pw_title.setStyleSheet(
            "color: #f1f5f9; font-size: 15px; font-weight: bold;"
            " background: transparent; border: none;"
        )
        pw_layout.addWidget(pw_title)

        self.pw_banner = QLabel()
        self.pw_banner.setWordWrap(True)
        self.pw_banner.hide()
        pw_layout.addWidget(self.pw_banner)

        pw_form = QFormLayout()
        pw_form.setSpacing(10)
        pw_form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)

        old_w, self.old_pw_input = _password_row("Current password")
        pw_form.addRow(_field_label("Current:"), old_w)

        new_w, self.new_pw_input = _password_row("New password (8+ chars)")
        pw_form.addRow(_field_label("New:"), new_w)

        conf_w, self.confirm_new_pw_input = _password_row("Confirm new password")
        pw_form.addRow(_field_label("Confirm:"), conf_w)

        pw_layout.addLayout(pw_form)

        self.change_pw_btn = QPushButton("Update Password")
        self.change_pw_btn.setStyleSheet(PRIMARY_BUTTON_STYLE)
        self.change_pw_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.change_pw_btn.clicked.connect(self._handle_change_password)
        pw_layout.addWidget(self.change_pw_btn)

        right_col.addWidget(pw_card)

        # Session Status card
        sess_card = QFrame()
        sess_card.setObjectName("authCard")
        sess_card.setStyleSheet(CARD_FRAME_STYLE)
        sess_layout = QVBoxLayout(sess_card)
        sess_layout.setContentsMargins(20, 20, 20, 20)
        sess_layout.setSpacing(10)

        sess_title = QLabel('Active Session')
        sess_title.setStyleSheet(
            "color: #f1f5f9; font-size: 15px; font-weight: bold;"
            " background: transparent; border: none;"
        )
        sess_layout.addWidget(sess_title)

        self.sess_status_badge = QLabel('Authenticated')
        self.sess_status_badge.setStyleSheet(BANNER_SUCCESS_STYLE)
        sess_layout.addWidget(self.sess_status_badge)

        self.sess_details_lbl = QLabel()
        self.sess_details_lbl.setWordWrap(True)
        self.sess_details_lbl.setStyleSheet(
            "color: #94a3b8; font-size: 12px; background: transparent; border: none;"
        )
        sess_layout.addWidget(self.sess_details_lbl)
        sess_layout.addStretch()

        right_col.addWidget(sess_card)
        lower.addLayout(right_col, 2)

        layout.addLayout(lower)
        layout.addStretch()

        return scroll_page(page)

    def _build_profile_photo_section(self):
        card = QFrame()
        card.setObjectName("authCard")
        card.setStyleSheet(CARD_FRAME_STYLE)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(20, 20, 20, 20)
        title = QLabel("Profile Photo")
        title.setStyleSheet("font-size: 15px; font-weight: bold; background: transparent;")
        layout.addWidget(title)
        row = ResponsiveRow()
        self.photo_avatar = CircularAvatar(96)
        row.addWidget(self.photo_avatar)
        details = QVBoxLayout()
        hint = QLabel("JPEG or PNG, up to 5 MB. Choose a square crop before saving your photo.")
        hint.setWordWrap(True)
        hint.setStyleSheet("color: #94a3b8; font-size: 12px; background: transparent;")
        details.addWidget(hint)
        actions = ResponsiveRow(breakpoint=0)
        self.upload_photo_btn = QPushButton("Upload Photo")
        self.upload_photo_btn.setStyleSheet(PRIMARY_BUTTON_STYLE)
        self.upload_photo_btn.clicked.connect(self._handle_upload_photo)
        self.remove_photo_btn = QPushButton("Remove Photo")
        self.remove_photo_btn.setStyleSheet(DANGER_BUTTON_STYLE)
        self.remove_photo_btn.setEnabled(False)
        self.remove_photo_btn.clicked.connect(self._handle_remove_photo)
        actions.addWidget(self.upload_photo_btn)
        actions.addWidget(self.remove_photo_btn)
        details.addLayout(actions)
        row.addLayout(details, 1)
        layout.addLayout(row)
        self.photo_banner = QLabel()
        self.photo_banner.setWordWrap(True)
        self.photo_banner.hide()
        layout.addWidget(self.photo_banner)
        return card

    def _show_photo_message(self, text, *, is_error=False):
        self.photo_banner.setText(text)
        self.photo_banner.setStyleSheet(BANNER_ERROR_STYLE if is_error else BANNER_SUCCESS_STYLE)
        self.photo_banner.setVisible(bool(text))

    def _refresh_profile_photo(self):
        data = None
        error_message = ""
        if self.current_session is not None:
            try:
                data = self.auth.get_profile_image(self.current_session.token)
            except (AuthError, sqlite3.Error) as error:
                error_message = f"Photo unavailable: {error}"
        self._has_profile_image = data is not None
        self.profile_image = avatar_image(data)
        if data is not None and self.profile_image is None:
            error_message = "The stored photo cannot be displayed. Upload a new photo or remove it."
        for avatar in (self.avatar_badge, self.photo_avatar):
            avatar.set_image(self.profile_image)
        self.upload_photo_btn.setText("Change Photo" if self._has_profile_image else "Upload Photo")
        self.remove_photo_btn.setEnabled(self._has_profile_image)
        self._show_photo_message(error_message, is_error=bool(error_message))
        self.profile_image_changed.emit(self.profile_image)

    def _handle_upload_photo(self):
        if self.current_session is None:
            return
        token = self.current_session.token
        path, _ = QFileDialog.getOpenFileName(
            self, "Choose Profile Photo", "", "Images (*.jpg *.jpeg *.png)")
        if not path:
            return
        try:
            image = load_profile_image(path)
            dialog = ProfilePhotoCropDialog(image, self)
            try:
                if dialog.exec() != ProfilePhotoCropDialog.DialogCode.Accepted:
                    return
                cropped_png = dialog.result_png
            finally:
                dialog.deleteLater()
            if self.current_session is None or self.current_session.token != token:
                raise AuthError("Your session changed. Choose the photo again after signing in.")
            self.auth.update_profile_image(token, cropped_png)
        except (ImageValidationError, AuthError, sqlite3.Error) as error:
            self._show_photo_message(str(error), is_error=True)
            return
        self._refresh_profile_photo()
        if self.profile_image is not None:
            self._show_photo_message("Profile photo saved.")

    def _handle_remove_photo(self):
        if self.current_session is None:
            return
        try:
            self.auth.remove_profile_image(self.current_session.token)
        except (AuthError, sqlite3.Error) as error:
            self._show_photo_message(str(error), is_error=True)
            return
        self._refresh_profile_photo()
        if not self._has_profile_image:
            self._show_photo_message("Profile photo removed.")

    def login_demo_teacher(self) -> None:
        """Ensure the dummy teacher exists and sign in to it for dashboard work."""
        try:
            self.auth.register(
                teacher_code=DEMO_TEACHER["teacher_code"],
                name=DEMO_TEACHER["name"],
                email=DEMO_TEACHER["email"],
                password=DEMO_TEACHER["password"],
                department_code=DEMO_TEACHER["department_code"],
                designation=DEMO_TEACHER["designation"],
            )
        except RegistrationError:
            pass

        session = self.auth.login(
            DEMO_TEACHER["teacher_code"],
            DEMO_TEACHER["password"],
        )
        self.auth_banner.hide()
        self._set_active_session(session)

    def login_demo_admin(self) -> None:
        """Ensure the demo Admin exists (via one-time first-admin setup) and sign in."""
        if not self.auth.has_admin():
            try:
                self.auth.setup_first_admin(
                    teacher_code=DEMO_ADMIN["teacher_code"],
                    name=DEMO_ADMIN["name"],
                    email=DEMO_ADMIN["email"],
                    password=DEMO_ADMIN["password"],
                    department_code=DEMO_ADMIN["department_code"],
                    designation=DEMO_ADMIN["designation"],
                )
            except (RegistrationError, AuthorizationError):
                pass

        try:
            session = self.auth.login(
                DEMO_ADMIN["teacher_code"],
                DEMO_ADMIN["password"],
            )
        except AuthError as err:
            self._show_auth_banner(str(err), is_error=True)
            return

        self.auth_banner.hide()
        self._set_active_session(session)

    def restore_remembered_session(self) -> bool:
        """Validate any persisted opaque token on startup and restore session if valid."""
        token = load_remembered_token(self.session_token_path)
        if token is None:
            clear_remembered_token(self.session_token_path)
            return False
        session = self.auth.get_session(token)
        if session is None:
            clear_remembered_token(self.session_token_path)
            return False
        self._set_active_session(session)
        return True

    # ── Handlers ──────────────────────────────────────────────────────────
    def _handle_login(self) -> None:
        identifier = self.login_identifier.text()
        password = self.login_password.text()
        try:
            session = self.auth.login(identifier, password)
        except AuthError as err:
            self._show_auth_banner(str(err), is_error=True)
            return

        if self.remember_me_checkbox.isChecked():
            save_remembered_token(session.token, self.session_token_path)
        else:
            clear_remembered_token(self.session_token_path)

        self.login_password.clear()
        self.auth_banner.hide()
        self._set_active_session(session)

    def _handle_register(self) -> None:
        password = self.reg_password.text()
        confirm = self.reg_confirm_password.text()
        if password != confirm:
            self._show_auth_banner("Passwords do not match.", is_error=True)
            return

        try:
            self.auth.register(
                teacher_code=self.reg_code.text(),
                name=self.reg_name.text(),
                email=self.reg_email.text(),
                password=password,
                department_code=self.reg_dept.text(),
                designation=self.reg_designation.text(),
            )
            session = self.auth.login(self.reg_email.text(), password)
        except AuthError as err:
            self._show_auth_banner(str(err), is_error=True)
            return

        for field in (
            self.reg_code,
            self.reg_name,
            self.reg_email,
            self.reg_dept,
            self.reg_designation,
            self.reg_password,
            self.reg_confirm_password,
        ):
            field.clear()
        self.auth_banner.hide()
        self._set_active_session(session)

    def _handle_setup_first_admin(self) -> None:
        password = self.admin_password.text()
        confirm = self.admin_confirm_password.text()
        if password != confirm:
            self._show_auth_banner("Passwords do not match.", is_error=True)
            return

        try:
            self.auth.setup_first_admin(
                teacher_code=self.admin_code.text(),
                name=self.admin_name.text(),
                email=self.admin_email.text(),
                password=password,
            )
            session = self.auth.login(self.admin_email.text(), password)
        except AuthError as err:
            self._show_auth_banner(str(err), is_error=True)
            self._refresh_first_admin_visibility()
            return

        for field in (
            self.admin_code,
            self.admin_name,
            self.admin_email,
            self.admin_password,
            self.admin_confirm_password,
        ):
            field.clear()
        self.auth_banner.hide()
        self._refresh_first_admin_visibility()
        self._set_active_session(session)

    def _populate_profile_fields(self) -> None:
        if self.current_session is None:
            return
        teacher = self.current_session.teacher
        self.edit_code.setText(teacher.teacher_code)
        self.edit_name.setText(teacher.name)
        self.edit_email.setText(teacher.email)
        self.edit_dept.setText(teacher.department_code)
        self.edit_designation.setText(teacher.designation)
        self.profile_banner.hide()

    def _handle_save_profile(self) -> None:
        if self.current_session is None:
            return
        try:
            updated = self.auth.update_profile(
                teacher_id=self.current_session.teacher.id,
                teacher_code=self.edit_code.text(),
                name=self.edit_name.text(),
                email=self.edit_email.text(),
                department_code=self.edit_dept.text(),
                designation=self.edit_designation.text(),
            )
        except AuthError as err:
            self.profile_banner.setText(str(err))
            self.profile_banner.setStyleSheet(BANNER_ERROR_STYLE)
            self.profile_banner.show()
            return

        refreshed_session = AuthSession(
            token=self.current_session.token,
            teacher=updated,
            created_at=self.current_session.created_at,
            expires_at=self.current_session.expires_at,
        )
        self._set_active_session(refreshed_session)
        self.profile_banner.setText("Profile updated successfully.")
        self.profile_banner.setStyleSheet(BANNER_SUCCESS_STYLE)
        self.profile_banner.show()

    def _handle_logout(self) -> None:
        if self.current_session is not None:
            self.auth.logout(self.current_session.token)
        clear_remembered_token(self.session_token_path)
        self.current_session = None
        self._refresh_profile_photo()
        set_active_account(None)
        self.pw_banner.hide()
        self.profile_banner.hide()
        self._refresh_first_admin_visibility()
        self.view_stack.setCurrentIndex(0)
        self._switch_auth_tab(0)
        self.auth_changed.emit(None)

    def _handle_change_password(self) -> None:
        if self.current_session is None:
            return
        old_pw = self.old_pw_input.text()
        new_pw = self.new_pw_input.text()
        confirm_pw = self.confirm_new_pw_input.text()

        if new_pw != confirm_pw:
            self.pw_banner.setText("New passwords do not match.")
            self.pw_banner.setStyleSheet(BANNER_ERROR_STYLE)
            self.pw_banner.show()
            return

        try:
            self.auth.change_password(
                self.current_session.teacher.id, old_pw, new_pw
            )
            session = self.auth.login(
                self.current_session.teacher.email, new_pw
            )
        except AuthError as err:
            self.pw_banner.setText(str(err))
            self.pw_banner.setStyleSheet(BANNER_ERROR_STYLE)
            self.pw_banner.show()
            return

        self.old_pw_input.clear()
        self.new_pw_input.clear()
        self.confirm_new_pw_input.clear()
        if load_remembered_token(self.session_token_path) is not None:
            save_remembered_token(session.token, self.session_token_path)
        self.pw_banner.setText("Password updated and session refreshed.")
        self.pw_banner.setStyleSheet(BANNER_SUCCESS_STYLE)
        self.pw_banner.show()
        self._set_active_session(session)

    def _set_active_session(self, session: AuthSession) -> None:
        self.current_session = session
        teacher: TeacherAccount = session.teacher
        set_active_account(teacher)
        self._refresh_first_admin_visibility()

        self.avatar_badge.setText(account_initials(teacher))
        self.photo_avatar.setText(account_initials(teacher))
        self._refresh_profile_photo()
        self.profile_name_lbl.setText(teacher.name)

        meta_parts = [f"Role: {teacher.role}", f"Code: {teacher.teacher_code}"]
        if teacher.department_code:
            meta_parts.append(f"Dept: {teacher.department_code}")
        if teacher.designation:
            meta_parts.append(teacher.designation)
        self.profile_meta_lbl.setText("  ·  ".join(meta_parts))
        self.profile_email_lbl.setText(teacher.email)

        link_status = (
            f"Teacher ID #{teacher.teacher_id}"
            if teacher.teacher_id is not None
            else "Unlinked (no unique academic match)"
        )
        masked_token = f"{session.token[:8]}••••{session.token[-4:]}"
        self.sess_details_lbl.setText(
            f"Role: {teacher.role}\n"
            f"Token: {masked_token}\n"
            f"Academic Link: {link_status}\n"
            f"Created: {session.created_at[:19].replace('T', ' ')} UTC\n"
            f"Expires: {session.expires_at[:19].replace('T', ' ')} UTC\n"
            f"Registered: {teacher.created_at[:10]}"
        )

        self.view_stack.setCurrentIndex(1)
        self._populate_profile_fields()
        self.db_tools_frame.setVisible(teacher.role == ROLE_ADMIN)
        self.db_tools_banner.hide()
        self.auth_changed.emit(teacher)

    def _handle_backup_database(self) -> None:
        if self.current_session is None or self.current_session.teacher.role != ROLE_ADMIN:
            return
        file_path, _ = QFileDialog.getSaveFileName(
            self,
            "Save Database Backup",
            "sstu_prohor_backup.db",
            "SQLite Database (*.db);;All Files (*)",
        )
        if not file_path:
            return
        try:
            saved_path = backup_database(file_path, source_path=self.auth.db_path)
        except Exception as err:
            self.db_tools_banner.setText(str(err))
            self.db_tools_banner.setStyleSheet(BANNER_ERROR_STYLE)
            self.db_tools_banner.show()
            return

        self.db_tools_banner.setText(f"Backup saved to: {saved_path}")
        self.db_tools_banner.setStyleSheet(BANNER_SUCCESS_STYLE)
        self.db_tools_banner.show()

    def _handle_restore_database(self) -> None:
        if self.current_session is None or self.current_session.teacher.role != ROLE_ADMIN:
            return
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Restore Database from Backup",
            "",
            "SQLite Database (*.db);;All Files (*)",
        )
        if not file_path:
            return

        confirm = QMessageBox.question(
            self,
            "Restore Database",
            "Restoring will replace the current database after creating a recovery backup "
            "and will sign out all active sessions.\n\nContinue?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if confirm != QMessageBox.StandardButton.Yes:
            return

        try:
            recovery_path = restore_database(
                file_path,
                target_path=self.auth.db_path,
                auth_manager=self.auth,
            )
        except Exception as err:
            self.db_tools_banner.setText(f"Restore failed (original preserved): {err}")
            self.db_tools_banner.setStyleSheet(BANNER_ERROR_STYLE)
            self.db_tools_banner.show()
            return

        clear_remembered_token(self.session_token_path)
        self.current_session = None
        self._refresh_profile_photo()
        set_active_account(None)
        self._refresh_first_admin_visibility()
        self.view_stack.setCurrentIndex(0)
        self._switch_auth_tab(0)
        self._show_auth_banner(
            f"Database restored successfully (recovery backup: {recovery_path.name}). Please sign in again.",
            is_error=False,
        )
        self.auth_changed.emit(None)
        self.database_restored.emit()


def create_teacher_auth_page(
    auto_login_demo: bool = True,
    session_token_path=REMEMBER_TOKEN_PATH,
) -> TeacherAuthPage:
    return TeacherAuthPage(
        auto_login_demo=auto_login_demo,
        session_token_path=session_token_path,
    )
