from __future__ import annotations

from datetime import datetime, timedelta

from PySide6.QtCharts import QChart, QChartView, QPieSeries, QPieSlice
from PySide6.QtCore import (
    QEasingCurve,
    QMargins,
    QPropertyAnimation,
    Qt,
    QTimer,
)
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QGraphicsDropShadowEffect,
    QGraphicsOpacityEffect,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)
from ui_components import AppButton as QPushButton, outline_icon
from sqlalchemy.exc import SQLAlchemyError

from responsive_ui import (
    WIDE,
    ResponsiveRow,
    CardLayout,
    ContentStack,
    ElidedLabel,
    WrappingLabel,
    prepare_page,
    scroll_page,
)

from config import APP_NAME, get_logo_path
from profile_photo_widgets import CircularAvatar, account_initials
from course_offering_service import get_course_offerings
from course_service import get_courses
from department_service import get_departments
from room_service import get_rooms
from routine_entry_service import (
    WORKING_DAYS,
    get_current_slots,
    get_routine_entries,
)
from routine_plan_service import get_routine_plans
from schedule_service import (
    DEFAULT_CLASS_DURATION,
    format_time,
    get_schedule_settings,
)
from styles import (
    CANCEL_BUTTON_STYLE,
    DANGER_BUTTON_STYLE,
    PRIMARY_BUTTON_STYLE,
    SECONDARY_BUTTON_STYLE,
    TITLE_STYLE,
)
from teacher_auth import ROLE_ADMIN
from teacher_service import get_teachers


CARD_STYLE_DARK = """
    QFrame#dashCard {
        background-color: #1e293b;
        border: 1px solid #334155;
        border-radius: 14px;
    }
"""


DEPT_HIGHLIGHT_STYLE = """
    QLabel {
        background-color: #312e81;
        color: #e0e7ff;
        border: 1px solid #6366f1;
        border-radius: 6px;
        padding: 3px 9px;
        font-size: 11px;
        font-weight: bold;
    }
"""

ROOM_HIGHLIGHT_STYLE = """
    QLabel {
        background-color: #064e3b;
        color: #6ee7b7;
        border: 1px solid #10b981;
        border-radius: 6px;
        padding: 3px 9px;
        font-size: 11px;
        font-weight: bold;
    }
"""


def _apply_glow(widget: QWidget, color: QColor, blur: int = 18) -> None:
    # Flat surfaces retain the live status animation without decorative shadows.
    return


def _format_room_label(room) -> str:
    """Format room number and building/location clearly."""
    if room is None:
        return "Room TBD"
    room_num = (
        room.room_name
        if room.room_name.strip().lower().startswith("room")
        else f"Room {room.room_name}"
    )
    if room.building_name:
        return f"{room_num} ({room.building_name})"
    return room_num

DEPT_PALETTE = [
    "#6366f1",  # Indigo
    "#06b6d4",  # Cyan
    "#10b981",  # Emerald
    "#f59e0b",  # Amber
    "#ec4899",  # Pink
    "#8b5cf6",  # Violet
    "#3b82f6",  # Blue
    "#f97316",  # Orange
]


class OverviewPage(QWidget):
    """Dual-mode Overview page:
    - Index 0 (Logged-out): App branding, logo, purpose, and bottom Teacher Login prompt.
    - Index 1 (Logged-in): Personalized Teacher Dashboard with live academic stats & shortcuts.
    """

    def __init__(
        self,
        on_close_callback,
        on_navigate_callback=None,
        on_sign_out_callback=None,
        parent=None,
    ):
        super().__init__(parent)
        self.on_close_callback = on_close_callback
        self.on_navigate_callback = on_navigate_callback
        self.on_sign_out_callback = on_sign_out_callback
        self.current_teacher = None
        self._scheduled_items: list[dict] = []
        self._last_slot_signature: tuple | None = None
        self._countdown_timer = QTimer(self)
        self._countdown_timer.setInterval(1000)
        self._countdown_timer.timeout.connect(self._tick_next_class_timer)
        self._pulse_anim: QPropertyAnimation | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 24, 24, 24)
        root.setSpacing(0)

        self.stack = ContentStack()
        self.stack.addWidget(self._build_logged_out_view())
        self.stack.addWidget(self._build_dashboard_view())
        root.addWidget(self.stack)
        prepare_page(self)

    # ── Logged-Out Landing View ───────────────────────────────────────────
    def _build_logged_out_view(self) -> QWidget:
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(20)

        # Hero Card: Logo + App Name + Purpose
        hero = QFrame()
        hero.setObjectName("hero_card")
        hero.setStyleSheet("""
            QFrame#hero_card {
                background: qlineargradient(
                    x1:0, y1:0, x2:1, y2:1,
                    stop:0 #1e1b4b,
                    stop:0.55 #1a2540,
                    stop:1 #0f172a
                );
                border: 1px solid #334155;
                border-radius: 20px;
            }
        """)

        hero_layout = QVBoxLayout(hero)
        hero_layout.setContentsMargins(24, 24, 24, 24)
        hero_layout.setSpacing(0)

        # Top row: Logo + Badge
        brand_row = ResponsiveRow()
        brand_row.setSpacing(18)

        logo_lbl = QLabel()
        logo_lbl.setStyleSheet("background: transparent; border: none;")
        logo_path = get_logo_path("dark")
        if logo_path.exists():
            pixmap = QPixmap(str(logo_path)).scaled(
                72,
                72,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            logo_lbl.setPixmap(pixmap)
        else:
            logo_lbl.setText("📅")
            logo_lbl.setStyleSheet(
                "font-size: 46px; background: transparent; border: none;"
            )
        brand_row.addWidget(logo_lbl)

        badge_col = QVBoxLayout()
        badge_col.setSpacing(6)
        badge = QLabel('University Routine & Schedule Manager')
        badge.setMinimumHeight(28)
        badge.setStyleSheet("""
            QLabel {
                background-color: #312e81;
                color: #a5b4fc;
                border: 1px solid #4338ca;
                border-radius: 14px;
                padding: 4px 16px;
                font-size: 12px;
                font-weight: bold;
            }
        """)
        badge_row = QHBoxLayout()
        badge_row.addWidget(badge)
        badge_row.addStretch()
        badge_col.addLayout(badge_row)

        app_title = QLabel(APP_NAME)
        app_title.setStyleSheet(
            "font-size: 38px; font-weight: bold; color: #f1f5f9;"
            " background: transparent; border: none;"
        )
        badge_col.addWidget(app_title)
        brand_row.addLayout(badge_col, 1)

        hero_layout.addLayout(brand_row)
        hero_layout.addSpacing(22)

        # Purpose of the app
        purpose_title = QLabel("About this Application")
        purpose_title.setStyleSheet(
            "color: #c7d2fe; font-size: 14px; font-weight: bold;"
            " background: transparent; border: none;"
        )
        hero_layout.addWidget(purpose_title)
        hero_layout.addSpacing(6)

        subtitle = QLabel(
            f"{APP_NAME} helps university departments organize batches, courses, "
            "teachers, and classrooms, automatically generate conflict-free weekly "
            "class routines with OR-Tools, fine-tune schedules via drag-and-drop, "
            "and export print-ready A4 PDFs."
        )
        subtitle.setWordWrap(True)
        subtitle.setStyleSheet(
            "color: #94a3b8; font-size: 14px; background: transparent; border: none;"
        )
        hero_layout.addWidget(subtitle)
        hero_layout.addSpacing(24)

        # Feature pills
        pills_row = CardLayout(card_width=220)
        pills_row.setSpacing(10)
        for icon, text in [
            ("🤖", "OR-Tools Auto-Scheduler"),
            ("📅", "Drag & Drop Grid"),
            ("🧪", "Lab & Theory Rules"),
            ("📄", "A4 PDF Export"),
        ]:
            pill = QLabel(f"{icon}  {text}")
            pill.setStyleSheet("""
                QLabel {
                    background-color: #0f172a;
                    color: #94a3b8;
                    border: 1px solid #334155;
                    border-radius: 20px;
                    padding: 6px 14px;
                    font-size: 11px;
                }
            """)
            pills_row.addWidget(pill)
        pills_row.addStretch()
        hero_layout.addLayout(pills_row)

        outer.addWidget(hero)
        outer.addStretch(1)

        # Bottom Teacher Login Request Card
        login_prompt_card = QFrame()
        login_prompt_card.setObjectName("dashCard")
        login_prompt_card.setStyleSheet("""
            QFrame#dashCard {
                background-color: #1e293b;
                border: 1px solid #334155;
                border-left: 4px solid #6366f1;
                border-radius: 14px;
            }
        """)
        lp_layout = ResponsiveRow(login_prompt_card)
        lp_layout.setContentsMargins(28, 22, 28, 22)
        lp_layout.setSpacing(16)

        lp_text_col = QVBoxLayout()
        lp_text_col.setSpacing(4)
        lp_heading = QLabel('Sign in to access your Teacher Dashboard')
        lp_heading.setStyleSheet(
            "color: #f1f5f9; font-size: 15px; font-weight: bold;"
            " background: transparent; border: none;"
        )
        lp_text_col.addWidget(lp_heading)

        lp_desc = QLabel(
            "Log in with your teacher account or register a new profile in Teacher Portal."
        )
        lp_desc.setWordWrap(True)
        lp_desc.setStyleSheet(
            "color: #94a3b8; font-size: 12px; background: transparent; border: none;"
        )
        lp_text_col.addWidget(lp_desc)
        lp_layout.addLayout(lp_text_col, 1)

        login_cta_btn = QPushButton("🔑  Login as Teacher →")
        login_cta_btn.setStyleSheet(PRIMARY_BUTTON_STYLE)
        login_cta_btn.setMinimumHeight(42)
        login_cta_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        login_cta_btn.clicked.connect(lambda: self._go_to(4))
        lp_layout.addWidget(login_cta_btn)

        close_btn = QPushButton("Close App")
        close_btn.setStyleSheet(CANCEL_BUTTON_STYLE)
        close_btn.setMinimumHeight(42)
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.clicked.connect(self.on_close_callback)
        lp_layout.addWidget(close_btn)

        outer.addWidget(login_prompt_card)
        return scroll_page(page)

    # ── Logged-In Teacher Dashboard View ──────────────────────────────────
    def _build_dashboard_view(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 10, 16)
        layout.setSpacing(18)

        # Welcome Header Banner
        welcome_card = QFrame()
        welcome_card.setObjectName("hero_card")
        welcome_card.setStyleSheet("""
            QFrame#hero_card {
                background: qlineargradient(
                    x1:0, y1:0, x2:1, y2:1,
                    stop:0 #1e1b4b,
                    stop:0.6 #1e293b,
                    stop:1 #0f172a
                );
                border: 1px solid #334155;
                border-radius: 16px;
            }
        """)
        w_layout = ResponsiveRow(welcome_card)
        w_layout.setContentsMargins(26, 22, 26, 22)
        w_layout.setSpacing(18)

        self.dash_avatar = CircularAvatar(62)
        w_layout.addWidget(self.dash_avatar)

        w_text = QVBoxLayout()
        w_text.setSpacing(4)

        self.dash_welcome_lbl = WrappingLabel("Welcome back, Teacher")
        self.dash_welcome_lbl.setStyleSheet(TITLE_STYLE)
        w_text.addWidget(self.dash_welcome_lbl)

        self.dash_meta_lbl = ElidedLabel("Code · Department · Designation")
        self.dash_meta_lbl.setStyleSheet(
            "color: #a5b4fc; font-size: 13px; background: transparent; border: none;"
        )
        w_text.addWidget(self.dash_meta_lbl)
        w_layout.addLayout(w_text, 1)

        account_btn = QPushButton("👤  Account")
        account_btn.setStyleSheet(SECONDARY_BUTTON_STYLE)
        account_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        account_btn.clicked.connect(lambda: self._go_to(4))
        w_layout.addWidget(account_btn)

        sign_out_btn = QPushButton("Sign Out")
        sign_out_btn.setStyleSheet(DANGER_BUTTON_STYLE)
        sign_out_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        sign_out_btn.clicked.connect(self._handle_sign_out)
        w_layout.addWidget(sign_out_btn)

        layout.addWidget(welcome_card)

        # Live Stat Cards Row
        stats_row = CardLayout(card_width=180)
        stats_row.setSpacing(14)
        self.stat_labels: dict[str, QLabel] = {}

        for key, icon, label in [
            ("departments", "🏫", "Departments"),
            ("teachers", "👩‍🏫", "Teachers"),
            ("courses", "📚", "Courses"),
            ("routines", "🗓️", "Routine Plans"),
        ]:
            card = QFrame()
            card.setObjectName("dashCard")
            card.setStyleSheet(CARD_STYLE_DARK)
            c_layout = QVBoxLayout(card)
            c_layout.setContentsMargins(20, 16, 20, 16)
            c_layout.setSpacing(4)

            top = QHBoxLayout()
            ic = QLabel()
            ic.setPixmap(outline_icon({"departments":"department","teachers":"users","courses":"course","routines":"calendar"}[key]).pixmap(20,20))
            ic.setStyleSheet("font-size: 20px; background: transparent; border: none;")
            top.addWidget(ic)
            top.addStretch()
            c_layout.addLayout(top)

            val = QLabel("0")
            val.setStyleSheet(
                "color: #f1f5f9; font-size: 26px; font-weight: bold;"
                " background: transparent; border: none;"
            )
            c_layout.addWidget(val)
            self.stat_labels[key] = val

            lbl = QLabel(label)
            lbl.setStyleSheet(
                "color: #94a3b8; font-size: 12px; background: transparent; border: none;"
            )
            c_layout.addWidget(lbl)
            stats_row.addWidget(card, 1)

        layout.addLayout(stats_row)

        # Next Class Real-Time Animated Countdown Card
        next_card = QFrame()
        next_card.setObjectName("nextClassCard")
        next_card.setStyleSheet("""
            QFrame#nextClassCard {
                background: qlineargradient(
                    x1:0, y1:0, x2:1, y2:0,
                    stop:0 #172033,
                    stop:0.65 #1e293b,
                    stop:1 #1e1b4b
                );
                border: 1px solid #4f46e5;
                border-left: 4px solid #6366f1;
                border-radius: 14px;
            }
        """)
        _apply_glow(next_card, QColor(99, 102, 241, 100), blur=24)
        nc_layout = ResponsiveRow(next_card)
        nc_layout.setContentsMargins(22, 14, 22, 14)
        nc_layout.setSpacing(18)

        # Left side: pulsing status pill + class details
        nc_left = QVBoxLayout()
        nc_left.setSpacing(4)

        nc_badge_row = QHBoxLayout()
        nc_badge_row.setSpacing(8)

        self.next_pulse_dot = QLabel("●")
        self.next_pulse_dot.setStyleSheet(
            "color: #34d399; font-size: 12px; background: transparent; border: none;"
        )
        pulse_effect = QGraphicsOpacityEffect(self.next_pulse_dot)
        self.next_pulse_dot.setGraphicsEffect(pulse_effect)
        self._pulse_anim = QPropertyAnimation(pulse_effect, b"opacity", self)
        self._pulse_anim.setDuration(1200)
        self._pulse_anim.setStartValue(1.0)
        self._pulse_anim.setKeyValueAt(0.5, 0.25)
        self._pulse_anim.setEndValue(1.0)
        self._pulse_anim.setEasingCurve(QEasingCurve.Type.InOutSine)
        self._pulse_anim.setLoopCount(-1)
        self._pulse_anim.start()
        nc_badge_row.addWidget(self.next_pulse_dot)

        self.next_status_pill = QLabel("NEXT CLASS")
        self.next_status_pill.setStyleSheet(
            "color: #a5b4fc; font-size: 11px; font-weight: bold;"
            " letter-spacing: 0.8px; background: transparent; border: none;"
        )
        nc_badge_row.addWidget(self.next_status_pill)
        nc_badge_row.addStretch()
        nc_left.addLayout(nc_badge_row)

        self.next_course_lbl = WrappingLabel("No upcoming class scheduled")
        self.next_course_lbl.setStyleSheet(
            "color: #f1f5f9; font-size: 15px; font-weight: bold;"
            " background: transparent; border: none;"
        )
        nc_left.addWidget(self.next_course_lbl)

        # Highlighted Dept + Room & Location pills with glow
        nc_highlights = ResponsiveRow()
        nc_highlights.setSpacing(8)

        self.next_dept_badge = WrappingLabel()
        self.next_dept_badge.setStyleSheet(DEPT_HIGHLIGHT_STYLE)
        _apply_glow(self.next_dept_badge, QColor(99, 102, 241, 110), blur=14)
        self.next_dept_badge.hide()
        nc_highlights.addWidget(self.next_dept_badge)

        self.next_room_badge = WrappingLabel()
        self.next_room_badge.setStyleSheet(ROOM_HIGHLIGHT_STYLE)
        _apply_glow(self.next_room_badge, QColor(16, 185, 129, 110), blur=14)
        self.next_room_badge.hide()
        nc_highlights.addWidget(self.next_room_badge)

        self.next_meta_lbl = QLabel(
            "Assign classes in Generate to activate the live countdown."
        )
        self.next_meta_lbl.setStyleSheet(
            "color: #94a3b8; font-size: 12px; background: transparent; border: none;"
        )
        nc_highlights.addWidget(self.next_meta_lbl, 1)
        nc_left.addLayout(nc_highlights)
        nc_layout.addLayout(nc_left, 1)

        # Right side: Live clock + real-time monospace countdown + progress bar
        nc_right = QVBoxLayout()
        nc_right.setSpacing(4)
        nc_right.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        self.live_clock_lbl = QLabel("🕒 --:--:--")
        self.live_clock_lbl.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.live_clock_lbl.setStyleSheet(
            "color: #94a3b8; font-size: 11px; font-weight: 600;"
            " font-family: 'SF Mono', 'Menlo', 'Consolas', monospace;"
            " background: transparent; border: none;"
        )
        nc_right.addWidget(self.live_clock_lbl)

        self.next_timer_lbl = QLabel("--:--:--")
        self.next_timer_lbl.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.next_timer_lbl.setStyleSheet(
            "color: #e0e7ff; font-size: 26px; font-weight: bold;"
            " font-family: 'SF Mono', 'Menlo', 'Consolas', monospace;"
            " background: transparent; border: none;"
        )
        nc_right.addWidget(self.next_timer_lbl)

        self.next_progress = QProgressBar()
        self.next_progress.setMaximumWidth(240)
        self.next_progress.setFixedHeight(6)
        self.next_progress.setTextVisible(False)
        self.next_progress.setRange(0, 100)
        self.next_progress.setValue(0)
        self.next_progress.setStyleSheet("""
            QProgressBar {
                background-color: #0f172a;
                border: none;
                border-radius: 3px;
            }
            QProgressBar::chunk {
                background: qlineargradient(
                    x1:0, y1:0, x2:1, y2:0,
                    stop:0 #6366f1, stop:1 #06b6d4
                );
                border-radius: 3px;
            }
        """)
        nc_right.addWidget(self.next_progress)
        nc_layout.addLayout(nc_right)

        layout.addWidget(next_card)

        # Today's Full-Day Visual Timeline Card
        timeline_card = QFrame()
        timeline_card.setObjectName("dashCard")
        timeline_card.setStyleSheet(CARD_STYLE_DARK)
        tl_outer = QVBoxLayout(timeline_card)
        tl_outer.setContentsMargins(20, 14, 20, 14)
        tl_outer.setSpacing(10)

        tl_header = ResponsiveRow()
        tl_title = QLabel("Today's Timeline")
        tl_title.setStyleSheet(
            "color: #f1f5f9; font-size: 14px; font-weight: bold;"
            " background: transparent; border: none;"
        )
        tl_header.addWidget(tl_title)
        tl_header.addStretch()

        self.timeline_legend_lbl = QLabel(
            "<span style='color:#475569;'>●</span> Free &nbsp;&nbsp;"
            "<span style='color:#6366f1;'>●</span> Theory &nbsp;&nbsp;"
            "<span style='color:#06b6d4;'>●</span> Lab &nbsp;&nbsp;"
            "<span style='color:#10b981;'>●</span> Live"
        )
        self.timeline_legend_lbl.setTextFormat(Qt.TextFormat.RichText)
        self.timeline_legend_lbl.setStyleSheet(
            "color: #94a3b8; font-size: 11px; background: transparent; border: none;"
        )
        tl_header.addWidget(self.timeline_legend_lbl)
        tl_outer.addLayout(tl_header)

        self.timeline_row = QHBoxLayout()
        self.timeline_row.setSpacing(8)
        timeline_content = QWidget()
        timeline_content.setLayout(self.timeline_row)
        self.timeline_scroll = QScrollArea()
        self.timeline_scroll.setWidgetResizable(True)
        self.timeline_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.timeline_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.timeline_scroll.setMinimumHeight(180)
        self.timeline_scroll.setWidget(timeline_content)
        tl_outer.addWidget(self.timeline_scroll)

        layout.addWidget(timeline_card)

        # Lower 3-Column Section: Weekly Classes Pie Chart + Today's Classes + Quick Actions
        lower = ResponsiveRow(breakpoint=WIDE)
        lower.setSpacing(16)

        # Left: Weekly Classes by Department Pie Chart
        chart_card = QFrame()
        chart_card.setObjectName("dashCard")
        chart_card.setStyleSheet(CARD_STYLE_DARK)
        ch_layout = QVBoxLayout(chart_card)
        ch_layout.setContentsMargins(16, 16, 16, 12)
        ch_layout.setSpacing(4)

        ch_title = QLabel('Weekly Classes by Department')
        ch_title.setStyleSheet(
            "color: #f1f5f9; font-size: 15px; font-weight: bold;"
            " background: transparent; border: none;"
        )
        ch_layout.addWidget(ch_title)

        self.chart_subtitle_lbl = QLabel("Classes per week")
        self.chart_subtitle_lbl.setStyleSheet(
            "color: #64748b; font-size: 11px; background: transparent; border: none;"
        )
        ch_layout.addWidget(self.chart_subtitle_lbl)

        # Overlay container so the total count sits cleanly in the donut center
        chart_stack = QGridLayout()
        chart_stack.setContentsMargins(0, 0, 0, 0)

        self.pie_series = QPieSeries()
        self.pie_series.setPieSize(0.88)
        self.pie_series.setHoleSize(0.50)

        self.pie_chart = QChart()
        self.pie_chart.addSeries(self.pie_series)
        self.pie_chart.setBackgroundVisible(False)
        self.pie_chart.setPlotAreaBackgroundVisible(False)
        self.pie_chart.setAnimationOptions(QChart.AnimationOption.SeriesAnimations)
        self.pie_chart.legend().setAlignment(Qt.AlignmentFlag.AlignBottom)
        self.pie_chart.legend().setLabelColor(QColor("#cbd5e1"))
        self.pie_chart.setMargins(QMargins(0, 0, 0, 0))
        if self.pie_chart.layout() is not None:
            self.pie_chart.layout().setContentsMargins(0, 0, 0, 0)

        self.pie_chart_view = QChartView(self.pie_chart)
        self.pie_chart_view.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.pie_chart_view.setStyleSheet("background: transparent; border: none;")
        self.pie_chart_view.setMinimumHeight(280)
        chart_stack.addWidget(self.pie_chart_view, 0, 0)

        self.pie_center_label = QLabel("0\nclasses")
        self.pie_center_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.pie_center_label.setAttribute(
            Qt.WidgetAttribute.WA_TransparentForMouseEvents
        )
        self.pie_center_label.setStyleSheet(
            "color: #f1f5f9; font-size: 20px; font-weight: bold;"
            " background: transparent; border: none; padding-bottom: 22px;"
        )
        chart_stack.addWidget(
            self.pie_center_label, 0, 0, Qt.AlignmentFlag.AlignCenter
        )

        ch_layout.addLayout(chart_stack, 1)
        lower.addWidget(chart_card, 3)

        # Middle: Today's Assigned Classes Status Card
        today_card = QFrame()
        today_card.setObjectName("dashCard")
        today_card.setStyleSheet(CARD_STYLE_DARK)
        t_layout = QVBoxLayout(today_card)
        t_layout.setContentsMargins(20, 18, 20, 16)
        t_layout.setSpacing(10)

        t_header = ResponsiveRow()
        t_header.setSpacing(8)
        t_title = QLabel("Today's Classes")
        t_title.setStyleSheet(
            "color: #f1f5f9; font-size: 15px; font-weight: bold;"
            " background: transparent; border: none;"
        )
        t_header.addWidget(t_title)
        t_header.addStretch()

        self.today_day_badge = QLabel("Today")
        self.today_day_badge.setStyleSheet(
            "background-color: #312e81; color: #c7d2fe;"
            " border: 1px solid #4338ca; border-radius: 10px;"
            " padding: 3px 10px; font-size: 11px; font-weight: bold;"
        )
        t_header.addWidget(self.today_day_badge)

        self.today_count_badge = QLabel("0 classes")
        self.today_count_badge.setStyleSheet(
            "background-color: #0f172a; color: #94a3b8;"
            " border: 1px solid #334155; border-radius: 10px;"
            " padding: 3px 10px; font-size: 11px; font-weight: bold;"
        )
        t_header.addWidget(self.today_count_badge)
        t_layout.addLayout(t_header)

        self.today_list_container = QWidget()
        self.today_list_container.setStyleSheet("background: transparent;")
        self.today_list_layout = QVBoxLayout(self.today_list_container)
        self.today_list_layout.setContentsMargins(0, 0, 2, 0)
        self.today_list_layout.setSpacing(8)
        self.today_list_layout.addStretch()
        t_layout.addWidget(self.today_list_container, 1)

        self.teaching_summary_lbl = QLabel()
        self.teaching_summary_lbl.setWordWrap(True)
        self.teaching_summary_lbl.setStyleSheet(
            "color: #64748b; font-size: 11px; background: transparent; border: none;"
        )
        t_layout.addWidget(self.teaching_summary_lbl)

        lower.addWidget(today_card, 4)

        # Right: Redesigned Quick Actions (2x2 Interactive Tile Grid)
        actions_card = QFrame()
        actions_card.setObjectName("dashCard")
        actions_card.setStyleSheet(CARD_STYLE_DARK)
        a_layout = QVBoxLayout(actions_card)
        a_layout.setContentsMargins(20, 18, 20, 18)
        a_layout.setSpacing(12)

        a_header = ResponsiveRow()
        a_title = QLabel('Quick Actions')
        a_title.setStyleSheet(
            "color: #f1f5f9; font-size: 15px; font-weight: bold;"
            " background: transparent; border: none;"
        )
        a_header.addWidget(a_title)
        a_header.addStretch()

        a_hint = QLabel("Jump to workspace")
        a_hint.setStyleSheet(
            "color: #64748b; font-size: 11px; background: transparent; border: none;"
        )
        a_header.addWidget(a_hint)
        a_layout.addLayout(a_header)

        tiles_grid = CardLayout(card_width=140, max_columns=2)
        tiles_grid.setSpacing(10)
        self._action_tiles: list[tuple[QPushButton, int]] = []

        action_specs = [
            ("🗓️", "Routine Generator", "Auto-schedule & drag-drop", "#6366f1", "#1e1b4b", 2),
            ("🏫", "Academic Data", "Depts, courses & rooms", "#06b6d4", "#082f49", 1),
            ("📄", "Saved Routines", "Preview & export A4 PDF", "#10b981", "#064e3b", 3),
            ("🔐", "Teacher Portal", "Profile, session & password", "#8b5cf6", "#2e1065", 4),
        ]

        for idx_tile, (icon, t_title, t_sub, accent, icon_bg, page_idx) in enumerate(action_specs):
            tile = QPushButton()
            tile.setCursor(Qt.CursorShape.PointingHandCursor)
            tile.setMinimumHeight(96)
            tile.setStyleSheet(f"""
                QPushButton {{
                    background-color: #0f172a;
                    border: 1px solid #273549;
                    border-radius: 12px;
                    text-align: left;
                }}
                QPushButton:hover {{
                    background-color: #172033;
                    border-color: {accent};
                }}
                QPushButton:pressed {{
                    background-color: #1e293b;
                }}
            """)

            t_inner = QVBoxLayout(tile)
            t_inner.setContentsMargins(14, 12, 14, 12)
            t_inner.setSpacing(6)

            top_r = QHBoxLayout()
            ic_pill = QLabel()
            ic_pill.setPixmap(outline_icon({1:"database",2:"calendar",3:"file",4:"user"}[page_idx]).pixmap(20,20))
            ic_pill.setFixedSize(32, 32)
            ic_pill.setAlignment(Qt.AlignmentFlag.AlignCenter)
            ic_pill.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            ic_pill.setStyleSheet(
                f"background-color: transparent; border: none;"
                " border-radius: 8px; font-size: 15px;"
            )
            top_r.addWidget(ic_pill)
            top_r.addStretch()

            arrow_lbl = QLabel("↗")
            arrow_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            arrow_lbl.setStyleSheet(
                f"color: {accent}; font-size: 14px; font-weight: bold;"
                " background: transparent; border: none;"
            )
            top_r.addWidget(arrow_lbl)
            t_inner.addLayout(top_r)

            title_lbl = QLabel(t_title)
            title_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            title_lbl.setStyleSheet(
                "color: #f1f5f9; font-size: 13px; font-weight: bold;"
                " background: transparent; border: none;"
            )
            t_inner.addWidget(title_lbl)

            sub_lbl = QLabel(t_sub)
            sub_lbl.setWordWrap(True)
            sub_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            sub_lbl.setStyleSheet(
                "color: #94a3b8; font-size: 11px;"
                " background: transparent; border: none;"
            )
            t_inner.addWidget(sub_lbl)

            tile.clicked.connect(lambda _=False, p=page_idx: self._go_to(p))
            tiles_grid.addWidget(tile)
            self._action_tiles.append((tile, page_idx))

        a_layout.addLayout(tiles_grid, 1)
        lower.addWidget(actions_card, 3)

        layout.addLayout(lower, 1)

        return scroll_page(page)

    # ── State & Refresh ───────────────────────────────────────────────────
    def set_teacher(self, teacher) -> None:
        """Switch Overview between Logged-Out landing (None) and Teacher Dashboard."""
        self.current_teacher = teacher
        if teacher is None:
            self.dash_avatar.set_image(None)
            self._countdown_timer.stop()
            self._scheduled_items = []
            self.stack.setCurrentIndex(0)
            return

        self.dash_avatar.setText(account_initials(teacher))
        self.dash_welcome_lbl.setText(f"Welcome back, {teacher.name}")
        meta_parts = [f"Code: {teacher.teacher_code}"]
        if teacher.department_code:
            meta_parts.append(f"Dept: {teacher.department_code}")
        if teacher.designation:
            meta_parts.append(teacher.designation)
        meta_parts.append(teacher.email)
        self.dash_meta_lbl.setText("  ·  ".join(meta_parts))

        self.refresh_dashboard_data()
        is_admin = teacher.role == ROLE_ADMIN
        for tile, page_idx in self._action_tiles:
            allowed = True if page_idx in (3, 4) else is_admin
            tile.setVisible(allowed)
            tile.setEnabled(allowed)
        self.stack.setCurrentIndex(1)

    def refresh_dashboard_data(self) -> None:
        if self.current_teacher is None:
            return
        try:
            departments = get_departments()
            teachers = get_teachers()
            courses = get_courses()
            plans = get_routine_plans()
            offerings = get_course_offerings()
            rooms = get_rooms()
        except SQLAlchemyError:
            return

        # Teacher dashboards must use Published plans only.
        visible_plans = (
            plans
            if self.current_teacher.role == ROLE_ADMIN
            else [p for p in plans if p.status == "Published"]
        )

        self.stat_labels["departments"].setText(str(len(departments)))
        self.stat_labels["teachers"].setText(str(len(teachers)))
        self.stat_labels["courses"].setText(str(len(courses)))
        self.stat_labels["routines"].setText(str(len(visible_plans)))

        # Match logged-in account to its academic Teacher record via stable teacher_id.
        # Unmatched or ambiguous accounts keep teacher_id=None and are never guessed.
        linked_teacher_id = getattr(self.current_teacher, "teacher_id", None)
        matched = (
            next((t for t in teachers if t.id == linked_teacher_id), None)
            if linked_teacher_id is not None
            else None
        )

        if matched is None:
            self._scheduled_items = []
            self._tick_next_class_timer()
            self._countdown_timer.start()
            self.teaching_summary_lbl.setText(
                f"Tip: Add teacher code '{self.current_teacher.teacher_code}' in "
                "Academic Data → Teachers to link your personal schedule."
            )
            self._update_today_classes(
                entries_today=[],
                courses=courses,
                offerings=offerings,
                rooms=rooms,
                plans=plans,
                empty_message="No academic teacher profile linked to this account yet.",
            )
            self._update_today_timeline(
                entries_today=[],
                courses=courses,
                offerings=offerings,
                rooms=rooms,
                departments=departments,
            )
            self._update_pie_chart(
                departments=departments,
                courses=courses,
                offerings=offerings,
                subtitle="Demo preview across all departments",
            )
            return

        course_map = {c.id: c for c in courses}
        offering_map = {o.id: o for o in offerings}
        room_map = {r.id: r for r in rooms}
        dept_map = {d.id: d for d in departments}

        my_offerings = [o for o in offerings if o.teacher_id == matched.id]
        total_weekly = sum(o.weekly_sessions for o in my_offerings)
        total_slots = sum(o.weekly_sessions * o.consecutive_slots for o in my_offerings)
        try:
            settings = get_schedule_settings()
            slot_mins = settings.class_duration_minutes if settings else DEFAULT_CLASS_DURATION
        except SQLAlchemyError:
            slot_mins = DEFAULT_CLASS_DURATION
        weekly_hours = (total_slots * slot_mins) / 60.0
        hrs_str = f"{weekly_hours:.1f}".rstrip("0").rstrip(".") or "0"
        today_name = datetime.now().strftime("%A")
        scheduled_count = 0
        entries_today = []
        scheduled_items: list[dict] = []
        for plan in visible_plans:
            try:
                entries = get_routine_entries(plan.id)
                for e in entries:
                    if e.teacher_id == matched.id:
                        scheduled_count += 1
                        off = offering_map.get(e.course_offering_id)
                        course = course_map.get(off.course_id) if off else None
                        room = room_map.get(e.room_id) if e.room_id else None
                        dept = dept_map.get(course.department_id) if course else None
                        dept_label = dept.code if dept else "Dept"
                        scheduled_items.append({
                            "day": e.day_of_week,
                            "slot_number": e.slot_number,
                            "start_time": e.start_time,
                            "end_time": e.end_time,
                            "course_code": (
                                (course.display_code or course.full_code)
                                if course
                                else "Class"
                            ),
                            "course_title": course.title if course else "Scheduled Session",
                            "is_lab": course is not None and course.course_category == "Lab",
                            "dept_label": dept_label,
                            "room_name": _format_room_label(room),
                            "plan_name": plan.name,
                        })
                        if e.day_of_week == today_name:
                            entries_today.append((plan, e))
            except SQLAlchemyError:
                pass

        self._scheduled_items = scheduled_items
        self._tick_next_class_timer()
        self._countdown_timer.start()

        self.teaching_summary_lbl.setText(
            f"Offerings: {len(my_offerings)}  •  Weekly workload: {total_weekly} classes ({hrs_str} hrs/wk)  •  "
            f"Scheduled: {scheduled_count}"
        )
        self._update_today_classes(
            entries_today=entries_today,
            courses=courses,
            offerings=offerings,
            rooms=rooms,
            plans=plans,
            departments=departments,
        )
        self._update_today_timeline(
            entries_today=entries_today,
            courses=courses,
            offerings=offerings,
            rooms=rooms,
            departments=departments,
        )
        self._update_pie_chart(
            departments=departments,
            courses=courses,
            offerings=my_offerings,
            subtitle=f"{matched.code}'s weekly classes by department",
        )

    def _update_today_classes(
        self,
        entries_today: list,
        courses: list,
        offerings: list,
        rooms: list,
        plans: list,
        departments: list | None = None,
        empty_message: str | None = None,
    ) -> None:
        today_name = datetime.now().strftime("%A")
        self.today_day_badge.setText(today_name)

        # Clear existing items (keep trailing stretch)
        while self.today_list_layout.count() > 1:
            child = self.today_list_layout.takeAt(0)
            if child.widget():
                child.widget().hide()
                child.widget().deleteLater()

        count = len(entries_today)
        self.today_count_badge.setText(
            f"{count} {'class' if count == 1 else 'classes'}"
        )
        if count > 0:
            self.today_count_badge.setStyleSheet(
                "background-color: #0b3227; color: #6ee7b7;"
                " border: 1px solid #065f46; border-radius: 10px;"
                " padding: 3px 10px; font-size: 11px; font-weight: bold;"
            )
        else:
            self.today_count_badge.setStyleSheet(
                "background-color: #0f172a; color: #94a3b8;"
                " border: 1px solid #334155; border-radius: 10px;"
                " padding: 3px 10px; font-size: 11px; font-weight: bold;"
            )

        if not entries_today:
            if empty_message is None:
                if today_name not in WORKING_DAYS:
                    empty_message = f"No classes today — {today_name} is a weekend."
                else:
                    empty_message = f"No classes assigned to you on {today_name}."
            empty_lbl = QLabel(empty_message)
            empty_lbl.setWordWrap(True)
            empty_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty_lbl.setStyleSheet(
                "color: #64748b; font-size: 12px; padding: 28px 12px;"
                " background-color: #0f172a; border: 1px dashed #334155;"
                " border-radius: 10px;"
            )
            self.today_list_layout.insertWidget(0, empty_lbl)
            return

        course_map = {c.id: c for c in courses}
        offering_map = {o.id: o for o in offerings}
        room_map = {r.id: r for r in rooms}
        dept_map = {d.id: d for d in (departments or [])}

        entries_today.sort(key=lambda pair: (pair[1].slot_number, pair[1].start_time))

        for plan, entry in entries_today:
            off = offering_map.get(entry.course_offering_id)
            course = course_map.get(off.course_id) if off else None
            room = room_map.get(entry.room_id) if entry.room_id else None
            dept = dept_map.get(course.department_id) if course else None

            is_lab = course is not None and course.course_category == "Lab"
            accent = "#06b6d4" if is_lab else "#6366f1"
            icon = "🧪" if is_lab else "📘"
            code = (course.display_code or course.full_code) if course else "Class"
            title = course.title if course else "Scheduled Session"
            dept_str = dept.code if dept else "Dept"
            room_str = _format_room_label(room)
            time_str = f"{format_time(entry.start_time)} – {format_time(entry.end_time)}"

            row_card = QFrame()
            row_card.setStyleSheet(f"""
                QFrame {{
                    background-color: #0f172a;
                    border: 1px solid #273549;
                    border-left: 3px solid {accent};
                    border-radius: 9px;
                }}
            """)
            _apply_glow(
                row_card,
                QColor(6, 182, 212, 55) if is_lab else QColor(99, 102, 241, 55),
                blur=14,
            )
            r_layout = QVBoxLayout(row_card)
            r_layout.setContentsMargins(12, 9, 12, 9)
            r_layout.setSpacing(6)

            top_line = ResponsiveRow()
            course_lbl = WrappingLabel(f"{icon}  {code} — {title}")
            course_lbl.setWordWrap(True)
            course_lbl.setStyleSheet(
                "color: #f1f5f9; font-size: 12px; font-weight: bold;"
                " background: transparent; border: none;"
            )
            top_line.addWidget(course_lbl, 1)

            slot_lbl = QLabel(f"Slot {entry.slot_number}")
            slot_lbl.setStyleSheet(
                "color: #a5b4fc; font-size: 11px; font-weight: bold;"
                " background: transparent; border: none;"
            )
            top_line.addWidget(slot_lbl)

            now_time = datetime.now().time()
            if entry.start_time <= now_time < entry.end_time:
                live_pill = QLabel('LIVE')
                live_pill.setStyleSheet(
                    "background-color: #064e3b; color: #34d399;"
                    " border: 1px solid #10b981; border-radius: 6px;"
                    " padding: 1px 7px; font-size: 10px; font-weight: bold;"
                )
            elif now_time >= entry.end_time:
                live_pill = QLabel('Done')
                live_pill.setStyleSheet(
                    "background-color: #1e293b; color: #64748b;"
                    " border: 1px solid #334155; border-radius: 6px;"
                    " padding: 1px 7px; font-size: 10px; font-weight: bold;"
                )
            else:
                live_pill = QLabel('Upcoming')
                live_pill.setStyleSheet(
                    "background-color: #1e1b4b; color: #a5b4fc;"
                    " border: 1px solid #4f46e5; border-radius: 6px;"
                    " padding: 1px 7px; font-size: 10px; font-weight: bold;"
                )
            top_line.addWidget(live_pill)
            r_layout.addLayout(top_line)

            # Highlighted Department & Room/Location badges
            badge_line = ResponsiveRow()
            badge_line.setSpacing(6)

            dept_badge = WrappingLabel(f"🏫 {dept_str}")
            dept_badge.setWordWrap(True)
            dept_badge.setStyleSheet(DEPT_HIGHLIGHT_STYLE)
            badge_line.addWidget(dept_badge)

            room_badge = WrappingLabel(f"📍 {room_str}")
            room_badge.setWordWrap(True)
            room_badge.setStyleSheet(ROOM_HIGHLIGHT_STYLE)
            badge_line.addWidget(room_badge)
            badge_line.addStretch()
            r_layout.addLayout(badge_line)

            meta_lbl = ElidedLabel(f"🕒 {time_str}   •   📋 {plan.name}")
            meta_lbl.setStyleSheet(
                "color: #94a3b8; font-size: 11px;"
                " background: transparent; border: none;"
            )
            r_layout.addWidget(meta_lbl)

            self.today_list_layout.insertWidget(
                self.today_list_layout.count() - 1, row_card
            )

    def _update_today_timeline(
        self,
        entries_today: list,
        courses: list,
        offerings: list,
        rooms: list,
        departments: list,
    ) -> None:
        """Render a horizontal slot-by-slot timeline for today's schedule."""
        while self.timeline_row.count() > 0:
            item = self.timeline_row.takeAt(0)
            if item.widget():
                item.widget().hide()
                item.widget().deleteLater()

        try:
            slots, short_break = get_current_slots()
        except ValueError:
            lbl = QLabel("Configure schedule settings to view today's timeline.")
            lbl.setStyleSheet("color: #64748b; font-size: 12px; background: transparent;")
            self.timeline_row.addWidget(lbl)
            return

        course_map = {c.id: c for c in courses}
        offering_map = {o.id: o for o in offerings}
        room_map = {r.id: r for r in rooms}
        dept_map = {d.id: d for d in departments}
        entry_by_slot = {entry.slot_number: entry for _plan, entry in entries_today}

        now_time = datetime.now().time()
        lunch_inserted = False
        prev_slot = None

        for slot in slots:
            # Insert a compact lunch divider when the gap between slots exceeds short_break
            gap_minutes = (
                (slot.start_time.hour * 60 + slot.start_time.minute)
                - (prev_slot.end_time.hour * 60 + prev_slot.end_time.minute)
                if prev_slot is not None
                else 0
            )
            if not lunch_inserted and prev_slot is not None and gap_minutes > short_break:
                lunch_inserted = True
                lunch_box = QFrame()
                lunch_box.setMinimumWidth(56)
                lunch_box.setStyleSheet("""
                    QFrame {
                        background-color: #292012;
                        border: 1px dashed #92400e;
                        border-radius: 8px;
                    }
                """)
                lb_layout = QVBoxLayout(lunch_box)
                lb_layout.setContentsMargins(4, 6, 4, 6)
                lb_layout.setSpacing(2)
                lb_icon = QLabel("🍽️")
                lb_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
                lb_icon.setStyleSheet("font-size: 13px; background: transparent; border: none;")
                lb_txt = QLabel("Lunch")
                lb_txt.setAlignment(Qt.AlignmentFlag.AlignCenter)
                lb_txt.setStyleSheet(
                    "color: #fbbf24; font-size: 10px; font-weight: bold;"
                    " background: transparent; border: none;"
                )
                lb_layout.addWidget(lb_icon)
                lb_layout.addWidget(lb_txt)
                self.timeline_row.addWidget(lunch_box)

            entry = entry_by_slot.get(slot.number)
            is_live = slot.start_time <= now_time < slot.end_time
            is_past = now_time >= slot.end_time

            block = QFrame()
            block.setMinimumWidth(130)
            b_layout = QVBoxLayout(block)
            b_layout.setContentsMargins(10, 8, 10, 8)
            b_layout.setSpacing(3)

            time_lbl = QLabel(f"S{slot.number} · {format_time(slot.start_time)}")
            time_lbl.setStyleSheet(
                "color: #94a3b8; font-size: 10px; font-weight: 600;"
                " background: transparent; border: none;"
            )
            b_layout.addWidget(time_lbl)

            if entry is not None:
                off = offering_map.get(entry.course_offering_id)
                course = course_map.get(off.course_id) if off else None
                room = room_map.get(entry.room_id) if entry.room_id else None
                dept = dept_map.get(course.department_id) if course else None

                is_lab = course is not None and course.course_category == "Lab"
                code = (course.display_code or course.full_code) if course else "Class"
                dept_code = dept.code if dept else "Dept"
                room_num = room.room_name if room else "TBD"

                if is_live:
                    bg, border = "#064e3b", "#10b981"
                    status_tag = "● LIVE"
                    tag_color = "#34d399"
                elif is_past:
                    bg, border = "#172033", "#334155"
                    status_tag = "✓ Done"
                    tag_color = "#64748b"
                elif is_lab:
                    bg, border = "#082f49", "#06b6d4"
                    status_tag = "🧪 Lab"
                    tag_color = "#38bdf8"
                else:
                    bg, border = "#1e1b4b", "#6366f1"
                    status_tag = "📘 Class"
                    tag_color = "#a5b4fc"

                block.setStyleSheet(f"""
                    QFrame {{
                        background-color: {bg};
                        border: 1px solid {border};
                        border-radius: 9px;
                    }}
                """)
                if not is_past:
                    _apply_glow(
                        block,
                        QColor(16, 185, 129, 90) if is_live else QColor(99, 102, 241, 75),
                        blur=14,
                    )

                c_lbl = ElidedLabel(code)
                c_lbl.setStyleSheet(
                    "color: #f1f5f9; font-size: 12px; font-weight: bold;"
                    " background: transparent; border: none;"
                )
                b_layout.addWidget(c_lbl)

                meta_lbl = ElidedLabel(f"{dept_code} • 📍 {room_num}")
                meta_lbl.setStyleSheet(
                    "color: #cbd5e1; font-size: 10px;"
                    " background: transparent; border: none;"
                )
                b_layout.addWidget(meta_lbl)

                st_lbl = QLabel(status_tag)
                st_lbl.setStyleSheet(
                    f"color: {tag_color}; font-size: 10px; font-weight: bold;"
                    " background: transparent; border: none;"
                )
                b_layout.addWidget(st_lbl)
            else:
                border_col = "#10b981" if is_live else "#273549"
                bg_col = "#062c22" if is_live else "#0f172a"
                block.setStyleSheet(f"""
                    QFrame {{
                        background-color: {bg_col};
                        border: 1px dashed {border_col};
                        border-radius: 9px;
                    }}
                """)
                if is_live:
                    _apply_glow(block, QColor(16, 185, 129, 80), blur=12)
                    free_lbl = QLabel('NOW\nFree')
                    free_lbl.setStyleSheet(
                        "color: #34d399; font-size: 11px; font-weight: bold;"
                        " background: transparent; border: none;"
                    )
                else:
                    free_lbl = QLabel("Free" if not is_past else "—")
                    free_lbl.setStyleSheet(
                        "color: #475569; font-size: 11px; font-weight: 600;"
                        " background: transparent; border: none;"
                    )
                b_layout.addWidget(free_lbl)
                b_layout.addStretch()

            self.timeline_row.addWidget(block, 1)
            prev_slot = slot

    def _update_pie_chart(
        self,
        departments: list,
        courses: list,
        offerings: list,
        subtitle: str,
    ) -> None:
        self.chart_subtitle_lbl.setText(subtitle)
        self.pie_series.clear()

        dept_map = {d.id: d.code for d in departments}
        course_map = {c.id: c for c in courses}

        try:
            settings = get_schedule_settings()
            slot_mins = settings.class_duration_minutes if settings else DEFAULT_CLASS_DURATION
        except SQLAlchemyError:
            slot_mins = DEFAULT_CLASS_DURATION

        counts_by_dept: dict[str, int] = {}
        slots_by_dept: dict[str, int] = {}
        for off in offerings:
            course = course_map.get(off.course_id)
            dept_code = dept_map.get(course.department_id, "Other") if course else "Other"
            counts_by_dept[dept_code] = counts_by_dept.get(dept_code, 0) + off.weekly_sessions
            slots_by_dept[dept_code] = (
                slots_by_dept.get(dept_code, 0) + (off.weekly_sessions * off.consecutive_slots)
            )

        total_classes = sum(counts_by_dept.values())
        total_hours = (sum(slots_by_dept.values()) * slot_mins) / 60.0
        total_hrs_str = f"{total_hours:.1f}".rstrip("0").rstrip(".") or "0"
        self.pie_center_label.setText(
            f"{total_classes} {'class' if total_classes == 1 else 'classes'}\n{total_hrs_str} hrs/wk"
        )

        if total_classes == 0:
            empty_slice = self.pie_series.append("No Classes (0)", 1)
            empty_slice.setColor(QColor("#334155"))
            empty_slice.setBorderColor(QColor("#1e293b"))
            empty_slice.setBorderWidth(2)
            return

        for idx, (dept_code, count) in enumerate(sorted(counts_by_dept.items())):
            dept_hrs = (slots_by_dept.get(dept_code, 0) * slot_mins) / 60.0
            dept_hrs_str = f"{dept_hrs:.1f}".rstrip("0").rstrip(".") or "0"
            color = QColor(DEPT_PALETTE[idx % len(DEPT_PALETTE)])
            slc = self.pie_series.append(
                f"{dept_code} ({count} · {dept_hrs_str}h)", count
            )
            slc.setColor(color)
            slc.setBorderColor(QColor("#1e293b"))
            slc.setBorderWidth(2)
            slc.hovered.connect(
                lambda hovered, s=slc: s.setExploded(hovered)
            )

    def _tick_next_class_timer(self) -> None:
        """Update the live clock, Next Class real-time countdown, and progress bar."""
        now = datetime.now()
        self.live_clock_lbl.setText(f"{now.strftime('%a %d %b · %I:%M:%S %p')}")

        # Auto-refresh timeline & today's classes whenever the active slot changes
        now_t = now.time()
        active_sig = (
            now.date(),
            tuple(
                (i["day"], i["slot_number"], i["start_time"] <= now_t < i["end_time"], now_t >= i["end_time"])
                for i in self._scheduled_items
                if i["day"] == now.strftime("%A")
            ),
        )
        if self._last_slot_signature is not None and active_sig != self._last_slot_signature:
            self._last_slot_signature = active_sig
            self.refresh_dashboard_data()
            return
        self._last_slot_signature = active_sig

        if not self._scheduled_items:
            self.next_pulse_dot.setStyleSheet(
                "color: #64748b; font-size: 12px; background: transparent; border: none;"
            )
            self.next_status_pill.setText("NEXT CLASS")
            self.next_course_lbl.setText("No upcoming class scheduled")
            self.next_dept_badge.hide()
            self.next_room_badge.hide()
            self.next_meta_lbl.setText(
                "Assign classes in Generate to activate the live countdown."
            )
            self.next_timer_lbl.setText("--:--:--")
            self.next_progress.setValue(0)
            return

        live_item = None
        next_dt = None
        next_item = None

        for offset in range(7):
            candidate_date = (now + timedelta(days=offset)).date()
            day_name = candidate_date.strftime("%A")
            for item in self._scheduled_items:
                if item["day"] != day_name:
                    continue
                start_dt = datetime.combine(candidate_date, item["start_time"])
                end_dt = datetime.combine(candidate_date, item["end_time"])

                if offset == 0 and start_dt <= now < end_dt:
                    live_item = (item, start_dt, end_dt)
                    break
                if start_dt > now:
                    if next_dt is None or start_dt < next_dt:
                        next_dt = start_dt
                        next_item = (item, start_dt, end_dt)
            if live_item is not None:
                break

        if live_item is not None:
            item, start_dt, end_dt = live_item
            remaining = max(0, int((end_dt - now).total_seconds()))
            total_dur = max(1, int((end_dt - start_dt).total_seconds()))
            elapsed_pct = min(100, int(((total_dur - remaining) / total_dur) * 100))

            mins, secs = divmod(remaining, 60)
            hrs, mins = divmod(mins, 60)
            icon = "🧪" if item["is_lab"] else "📘"

            self.next_pulse_dot.setStyleSheet(
                "color: #34d399; font-size: 12px; background: transparent; border: none;"
            )
            self.next_status_pill.setText("IN PROGRESS NOW")
            self.next_course_lbl.setText(
                f"{icon}  {item['course_code']} — {item['course_title']}"
            )
            self.next_dept_badge.setText(f"🏫 {item.get('dept_label', 'Department')}")
            self.next_dept_badge.show()
            self.next_room_badge.setText(f"📍 {item['room_name']}")
            self.next_room_badge.show()
            self.next_meta_lbl.setText(
                f"🕒 Ends at {format_time(item['end_time'])}   •   📋 {item['plan_name']}"
            )
            self.next_timer_lbl.setText(f"{hrs:02d}:{mins:02d}:{secs:02d}")
            self.next_progress.setValue(elapsed_pct)
            return

        if next_item is not None:
            item, start_dt, _end_dt = next_item
            remaining = max(0, int((start_dt - now).total_seconds()))
            days, rem = divmod(remaining, 86400)
            hrs, rem = divmod(rem, 3600)
            mins, secs = divmod(rem, 60)
            icon = "🧪" if item["is_lab"] else "📘"

            self.next_pulse_dot.setStyleSheet(
                "color: #818cf8; font-size: 12px; background: transparent; border: none;"
            )
            self.next_status_pill.setText(
                "NEXT CLASS TODAY" if days == 0 else f"NEXT CLASS · {item['day'].upper()}"
            )
            self.next_course_lbl.setText(
                f"{icon}  {item['course_code']} — {item['course_title']}"
            )
            self.next_dept_badge.setText(f"🏫 {item.get('dept_label', 'Department')}")
            self.next_dept_badge.show()
            self.next_room_badge.setText(f"📍 {item['room_name']}")
            self.next_room_badge.show()
            self.next_meta_lbl.setText(
                f"🕒 {item['day']} {format_time(item['start_time'])}   •   📋 {item['plan_name']}"
            )
            if days > 0:
                self.next_timer_lbl.setText(
                    f"{days}d {hrs:02d}:{mins:02d}:{secs:02d}"
                )
            else:
                self.next_timer_lbl.setText(f"{hrs:02d}:{mins:02d}:{secs:02d}")

            # Fill bar based on proximity within a 12-hour window
            window = 12 * 3600
            pct = max(5, min(100, int((1 - min(remaining, window) / window) * 100)))
            self.next_progress.setValue(pct)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if self.current_teacher is not None:
            self.refresh_dashboard_data()

    def _go_to(self, page_index: int) -> None:
        if self.on_navigate_callback is not None:
            self.on_navigate_callback(page_index)

    def _handle_sign_out(self) -> None:
        if self.on_sign_out_callback is not None:
            self.on_sign_out_callback()


def create_overview_page(
    on_close_callback,
    on_navigate_callback=None,
    on_sign_out_callback=None,
) -> OverviewPage:
    return OverviewPage(
        on_close_callback=on_close_callback,
        on_navigate_callback=on_navigate_callback,
        on_sign_out_callback=on_sign_out_callback,
    )
