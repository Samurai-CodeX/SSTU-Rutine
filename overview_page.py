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
    outer.setSpacing(0)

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
    hero_layout.addSpacing(18)

    # Subtitle
    subtitle = QLabel(
        "Create, manage, and generate university class routines with ease.\n"
        "Built for SSTU academic administration."
    )
    subtitle.setWordWrap(True)
    subtitle.setStyleSheet("""
        QLabel {
            color: #64748b;
            font-size: 14px;
            background-color: transparent;
        }
    """)
    hero_layout.addWidget(subtitle)
    hero_layout.addSpacing(36)

    # Buttons
    btn_row = QHBoxLayout()
    btn_row.setSpacing(12)

    start_btn = QPushButton("Get Started")
    start_btn.setStyleSheet(PRIMARY_BUTTON_STYLE)
    start_btn.setFixedHeight(42)
    start_btn.setFixedWidth(140)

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
    outer.addStretch()

    return page
