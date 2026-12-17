"""Native, offline About page using shared app metadata and visual components."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QFrame, QLabel, QSizePolicy, QVBoxLayout, QWidget

import app_metadata
from config import APP_NAME, BASE_DIR, get_logo_path
from responsive_ui import CardLayout, ResponsiveRow, WrappingLabel, prepare_page
from styles import (
    ACCENT, BG_CARD, BORDER, DESCRIPTION_STYLE, SECONDARY, SECTION_TITLE_STYLE,
    SECONDARY_BUTTON_STYLE, TEXT, TITLE_STYLE,
)
from ui_components import action_button, badge, outline_icon


FEATURES = (
    ("Academic data", "Manage departments, batches, semesters, teachers, courses, offerings and rooms."),
    ("Routine planning", "Generate routines with OR-Tools and arrange complete sessions with drag and drop."),
    ("Scheduling rules", "Configure working days, teaching slots and breaks, with teacher, room and batch conflict checks."),
    ("Saved timetables", "Publish routines and preview, print or export batch, teacher and room timetables as PDFs."),
    ("Teacher accounts", "Sign in, edit profiles and profile photos, and access features permitted by your role."),
    ("Data management", "Store academic data locally in SQLite, with administrator database backup and restore."),
)

TECHNOLOGIES = (
    ("Python", "Application and scheduling services"),
    ("PySide6 / Qt", "Native desktop interface, charts, images and PDF preview"),
    ("SQLite / SQLAlchemy", "Local database and academic data models"),
    ("Google OR-Tools", "CP-SAT routine generation"),
    ("ReportLab", "PDF timetable export"),
    ("PyInstaller", "Desktop application packaging"),
)


def surface():
    card = QFrame()
    card.setObjectName("aboutSurface")
    card.setStyleSheet(f"QFrame#aboutSurface {{ background: {BG_CARD}; border: 1px solid {BORDER}; border-radius: 12px; }}")
    layout = QVBoxLayout(card)
    layout.setContentsMargins(20, 20, 20, 20)
    layout.setSpacing(10)
    return card, layout


def text_label(text, style=DESCRIPTION_STYLE):
    label = WrappingLabel(text)
    label.setStyleSheet(style)
    return label


class ReleaseCard(QFrame):
    def __init__(self, record, parent=None):
        super().__init__(parent)
        self.record = record
        self.is_current = record["version"] == app_metadata.APP_VERSION
        self.setObjectName("releaseCard")
        border = ACCENT if self.is_current else BORDER
        self.setStyleSheet(f"QFrame#releaseCard {{ background: {BG_CARD}; border: 1px solid {border}; border-radius: 12px; }}")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)
        header = ResponsiveRow(breakpoint=0)
        self.toggle = action_button(f"v{record['version']}")
        self.toggle.setCheckable(True)
        self.toggle.setChecked(self.is_current)
        self.toggle.setStyleSheet(SECONDARY_BUTTON_STYLE)
        self.toggle.setAccessibleName(f"Release v{record['version']} notes")
        header.addWidget(self.toggle)
        if self.is_current:
            header.addWidget(badge("Current release"))
        if record["date"]:
            header.addWidget(text_label(record["date"]), 1)
        layout.addLayout(header)
        self.notes = QWidget()
        self.notes.setStyleSheet("QWidget { background: transparent; }")
        notes_layout = QVBoxLayout(self.notes)
        notes_layout.setContentsMargins(0, 0, 0, 0)
        notes_layout.setSpacing(8)
        for note in record["notes"] or [app_metadata.NO_RELEASE_NOTES]:
            notes_layout.addWidget(text_label(note, f"color: {SECONDARY}; font-size: 13px; background: transparent;"))
        layout.addWidget(self.notes)
        self.toggle.toggled.connect(self.set_expanded)
        self.set_expanded(self.is_current)

    def set_expanded(self, expanded):
        self.notes.setVisible(expanded)
        self.toggle.setIcon(outline_icon("chevron-down" if expanded else "chevron-right"))
        self.toggle.setToolTip("Collapse release notes" if expanded else "Expand release notes")


class AboutPage(QWidget):
    def __init__(self, history_path=None):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(20)
        layout.addWidget(text_label(f"About {APP_NAME}", TITLE_STYLE))

        identity, identity_layout = surface()
        identity_row = ResponsiveRow()
        logo = QLabel()
        logo.setFixedSize(72, 72)
        path = get_logo_path("dark")
        if path.exists():
            pixmap = QPixmap(str(path))
            ratio = self.devicePixelRatioF()
            pixmap = pixmap.scaled(round(72 * ratio), round(72 * ratio), Qt.AspectRatioMode.KeepAspectRatio,
                                   Qt.TransformationMode.SmoothTransformation)
            pixmap.setDevicePixelRatio(ratio)
            logo.setPixmap(pixmap)
        else:
            logo.setText(APP_NAME)
            logo.setWordWrap(True)
        logo.setAccessibleName(f"{APP_NAME} logo")
        identity_row.addWidget(logo)
        name_layout = QVBoxLayout()
        name_layout.addWidget(text_label(APP_NAME, SECTION_TITLE_STYLE))
        self.version_badge = badge(f"v{app_metadata.APP_VERSION}")
        name_layout.addWidget(self.version_badge, 0, Qt.AlignmentFlag.AlignLeft)
        identity_row.addLayout(name_layout, 1)
        identity_layout.addLayout(identity_row)
        identity_layout.addWidget(text_label(
            "Academic routine management for university departments. Organize teaching data, "
            "build class schedules and share readable timetables."))
        self.credit_label = text_label(app_metadata.DEVELOPER_CREDIT,
                                       f"font-size: 14px; color: {TEXT}; background: transparent;")
        identity_layout.addWidget(self.credit_label)
        self.copyright_label = text_label(f"© {app_metadata.current_year()} CodeNoir")
        identity_layout.addWidget(self.copyright_label)
        layout.addWidget(identity)

        layout.addWidget(text_label("Features", SECTION_TITLE_STYLE))
        features = CardLayout(card_width=280, max_columns=2)
        for title, description in FEATURES:
            card, card_layout = surface()
            card_layout.addWidget(text_label(title, f"font-size: 14px; font-weight: 600; color: {TEXT}; background: transparent;"))
            card_layout.addWidget(text_label(description))
            features.addWidget(card)
        layout.addLayout(features)

        layout.addWidget(text_label("Built with", SECTION_TITLE_STYLE))
        technologies, technologies_layout = surface()
        for name, purpose in TECHNOLOGIES:
            row = ResponsiveRow()
            row.addWidget(text_label(name, f"font-size: 13px; font-weight: 600; color: {TEXT}; background: transparent;"))
            row.addWidget(text_label(purpose), 1)
            technologies_layout.addLayout(row)
        layout.addWidget(technologies)

        layout.addWidget(text_label("Version history", SECTION_TITLE_STYLE))
        records = app_metadata.load_release_history(history_path or BASE_DIR / app_metadata.HISTORY_FILENAME)
        self.release_cards = [ReleaseCard(record) for record in records]
        for card in self.release_cards:
            layout.addWidget(card)
        layout.addStretch()
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        prepare_page(self)
