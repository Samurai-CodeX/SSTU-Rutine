from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from config import APP_NAME
from styles import CANCEL_BUTTON_STYLE, PRIMARY_BUTTON_STYLE


def create_overview_page(on_close_callback) -> QWidget:
    page = QWidget()
    outer = QVBoxLayout(page)
    outer.setContentsMargins(40, 40, 40, 40)
    outer.setSpacing(20)

    # ── Hero card ──────────────────────────────────────────────────────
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
    hero_layout.setContentsMargins(52, 52, 52, 52)
    hero_layout.setSpacing(0)

    # Badge
    badge_row = QHBoxLayout()
    badge = QLabel("✨  University Routine Manager")
    badge.setFixedHeight(30)
    badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
    badge.setStyleSheet("""
        QLabel {
            background-color: #312e81;
            color: #a5b4fc;
            border: 1px solid #4338ca;
            border-radius: 15px;
            padding: 4px 18px;
            font-size: 12px;
            font-weight: bold;
        }
    """)
    badge_row.addWidget(badge)
    badge_row.addStretch()
    hero_layout.addLayout(badge_row)
    hero_layout.addSpacing(26)

    # Title
    title = QLabel(f"Welcome to\n{APP_NAME}")
    title.setWordWrap(True)
    title.setStyleSheet("""
        QLabel {
            font-size: 38px;
            font-weight: bold;
            color: #f1f5f9;
            background-color: transparent;
        }
    """)
    hero_layout.addWidget(title)
    hero_layout.addSpacing(14)

    # Subtitle
    subtitle = QLabel(
        "Create, manage, and generate university class routines with ease.\n"
        "Built for SSTU academic administration."
    )
    subtitle.setWordWrap(True)
    subtitle.setStyleSheet("""
        QLabel {
            color: #94a3b8;
            font-size: 15px;
            background-color: transparent;
        }
    """)
    hero_layout.addWidget(subtitle)
    hero_layout.addSpacing(28)

    # Feature pills row
    pills_row = QHBoxLayout()
    pills_row.setSpacing(10)
    for icon, text in [
        ("🤖", "OR-Tools Solver"),
        ("📅", "Drag & Drop Grid"),
        ("🧪", "Lab & Theory Support"),
        ("📄", "PDF Export"),
    ]:
        pill = QLabel(f"{icon}  {text}")
        pill.setStyleSheet("""
            QLabel {
                background-color: #0f172a;
                color: #94a3b8;
                border: 1px solid #334155;
                border-radius: 20px;
                padding: 5px 14px;
                font-size: 11px;
            }
        """)
        pills_row.addWidget(pill)
    pills_row.addStretch()
    hero_layout.addLayout(pills_row)
    hero_layout.addSpacing(30)

    # Buttons
    btn_row = QHBoxLayout()
    btn_row.setSpacing(12)

    start_btn = QPushButton("Get Started →")
    start_btn.setStyleSheet(PRIMARY_BUTTON_STYLE)
    start_btn.setFixedHeight(42)
    start_btn.setFixedWidth(150)

    close_btn = QPushButton("Close App")
    close_btn.setStyleSheet(CANCEL_BUTTON_STYLE)
    close_btn.setFixedHeight(42)
    close_btn.setFixedWidth(120)

    def on_start():
        title.setText("Let's build the routine! 🎶")
        subtitle.setText(
            "Head to Academic Data to add departments, batches, and semesters.\n"
            "Then use Generate to create your routine."
        )
        badge.setText("✅  Ready to go")

    start_btn.clicked.connect(on_start)
    close_btn.clicked.connect(on_close_callback)

    btn_row.addWidget(start_btn)
    btn_row.addWidget(close_btn)
    btn_row.addStretch()
    hero_layout.addLayout(btn_row)

    outer.addWidget(hero)

    # ── Quick Info row ─────────────────────────────────────────────────
    info_row = QHBoxLayout()
    info_row.setSpacing(16)

    for icon, label, description in [
        ("🏫", "Departments & Batches", "Setup in Academic Data"),
        ("📚", "Courses & Offerings", "Add in Academic Data"),
        ("🗓️", "Generate Routine", "Auto-schedule with OR-Tools"),
        ("📄", "Export PDF", "Preview & save your routine"),
    ]:
        info_card = QFrame()
        info_card.setStyleSheet("""
            QFrame {
                background-color: #1e293b;
                border: 1px solid #273549;
                border-radius: 12px;
            }
        """)
        sc_layout = QVBoxLayout(info_card)
        sc_layout.setContentsMargins(18, 16, 18, 16)
        sc_layout.setSpacing(5)

        icon_lbl = QLabel(icon)
        icon_lbl.setStyleSheet(
            "font-size: 22px; background: transparent; border: none;"
        )
        sc_layout.addWidget(icon_lbl)

        name_lbl = QLabel(label)
        name_lbl.setStyleSheet(
            "color: #e2e8f0; font-size: 12px; font-weight: bold;"
            " background: transparent; border: none;"
        )
        sc_layout.addWidget(name_lbl)

        desc_lbl = QLabel(description)
        desc_lbl.setWordWrap(True)
        desc_lbl.setStyleSheet(
            "color: #64748b; font-size: 11px; background: transparent; border: none;"
        )
        sc_layout.addWidget(desc_lbl)

        info_row.addWidget(info_card, 1)

    outer.addLayout(info_row)
    outer.addStretch()

    return page
