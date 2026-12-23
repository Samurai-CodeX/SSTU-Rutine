from datetime import time

from PySide6.QtCore import QTime, Qt, Signal
from PySide6.QtGui import QIcon
from sqlalchemy.exc import SQLAlchemyError
from PySide6.QtWidgets import (
    QWidget,
    QLabel,
    QVBoxLayout,
    QFormLayout,
    QGroupBox,
    QTimeEdit,
    QSpinBox,
)
from ui_components import AppButton as QPushButton, outline_icon

from responsive_ui import MEDIUM, ResponsiveRow, CardLayout, prepare_page

from schedule_service import (
    DEFAULT_CLASS_DURATION,
    DEFAULT_DAY_END,
    DEFAULT_DAY_START,
    DEFAULT_LUNCH_END,
    DEFAULT_LUNCH_START,
    DEFAULT_SHORT_BREAK,
    WEEKDAYS,
    format_time,
    generate_slots,
    get_schedule_settings,
    get_working_days,
    save_schedule_settings,
    validate_working_day_change,
)
from styles import (
    CARD_STYLE,
    PRIMARY_BUTTON_STYLE,
    TITLE_STYLE,
    SECTION_TITLE_STYLE,
    DAY_BUTTON_STYLE,
    SUCCESS_TEXT,
)
from teacher_auth import AuthError, ROLE_ADMIN, get_active_account


SUMMARY_STYLE = """
    QLabel {
        color: #94a3b8;
        font-size: 14px;
        background: transparent;
    }
"""

SUMMARY_ACCENT_STYLE = """
    QLabel {
        color: #a5b4fc;
        font-size: 17px;
        font-weight: 700;
        background: transparent;
    }
"""

SECTION_LABEL_STYLE = """
    QLabel {
        color: #cbd5e1;
        font-size: 13px;
        font-weight: 600;
        background: transparent;
    }
"""

SLOT_CHIP_STYLE = """
    QLabel {
        color: #e2e8f0;
        background-color: #17243a;
        border: 1px solid #2d4263;
        border-radius: 9px;
        padding: 9px 12px;
        font-size: 13px;
        font-weight: 600;
    }
"""

LUNCH_STYLE = """
    QLabel {
        color: #fbbf24;
        background-color: #332814;
        border: 1px solid #6b531c;
        border-radius: 9px;
        padding: 10px 12px;
        font-size: 13px;
        font-weight: 700;
    }
"""

ERROR_STYLE = """
    QLabel {
        color: #fca5a5;
        background-color: #3b1820;
        border: 1px solid #7f1d2d;
        border-radius: 8px;
        padding: 9px;
        font-size: 13px;
    }
"""

SAVED_STYLE = """
    QLabel {
        color: #86efac;
        background: transparent;
        font-size: 13px;
        font-weight: 600;
    }
"""

UNSAVED_STYLE = """
    QLabel {
        color: #fbbf24;
        background: transparent;
        font-size: 13px;
        font-weight: 600;
    }
"""


def python_time_to_qtime(value: time) -> QTime:
    return QTime(
        value.hour,
        value.minute,
    )


def qtime_to_python(value: QTime) -> time:
    return time(
        value.hour(),
        value.minute(),
    )


class ScheduleSettingsPage(QWidget):
    settings_saved = Signal()

    def __init__(self):
        super().__init__()

        self.loading_values = False

        page_layout = QVBoxLayout(self)
        page_layout.setContentsMargins(0, 20, 0, 0)
        page_layout.setSpacing(20)

        title = QLabel("Schedule Settings")
        title.setWordWrap(True)
        title.setStyleSheet(SECTION_TITLE_STYLE)
        page_layout.addWidget(title)

        subtitle = QLabel(
            "Set the daily timing rules. "
            "Class slots are calculated automatically."
        )
        subtitle.setWordWrap(True)
        subtitle.setStyleSheet(SUMMARY_STYLE)
        page_layout.addWidget(subtitle)

        content_layout = ResponsiveRow(breakpoint=MEDIUM)
        content_layout.setSpacing(18)

        settings_card = self.create_settings_card()
        preview_card = self.create_preview_card()

        content_layout.addWidget(settings_card, 2)
        content_layout.addWidget(preview_card, 3)

        page_layout.addLayout(content_layout)

        self.connect_input_signals()
        self.load_saved_settings()
        prepare_page(self)

    def create_settings_card(self) -> QGroupBox:
        from styles import DESCRIPTION_STYLE, SECTION_TITLE_STYLE
        from ui_components import action_button
        settings_card = QGroupBox("Schedule rules")
        settings_card.setStyleSheet(CARD_STYLE)
        layout = QVBoxLayout(settings_card)
        layout.setContentsMargins(18,24,18,18)
        layout.setSpacing(16)
        days_title = QLabel("Working days")
        days_title.setStyleSheet(SECTION_TITLE_STYLE)
        layout.addWidget(days_title)
        days = CardLayout(card_width=76, max_columns=7)
        self.day_buttons = {}
        for day in WEEKDAYS:
            button = QPushButton(day[:3])
            button.setCheckable(True)
            button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            button.setAccessibleName(day)
            button.setToolTip(day)
            button.setStyleSheet(DAY_BUTTON_STYLE)
            button.toggled.connect(lambda checked, current=button: self._day_toggled(current, checked))
            self.day_buttons[day] = button
            days.addWidget(button)
        layout.addLayout(days)
        note = QLabel("Select the days available for scheduling.")
        note.setWordWrap(True)
        note.setStyleSheet(DESCRIPTION_STYLE)
        layout.addWidget(note)
        self.working_days_summary = QLabel()
        self.working_days_summary.setWordWrap(True)
        self.working_days_summary.setStyleSheet(DESCRIPTION_STYLE)
        layout.addWidget(self.working_days_summary)
        self.working_days_error = QLabel()
        self.working_days_error.setWordWrap(True)
        self.working_days_error.setStyleSheet(ERROR_STYLE)
        self.working_days_error.hide()
        layout.addWidget(self.working_days_error)
        timing_title = QLabel("Class-slot timing")
        timing_title.setStyleSheet(SECTION_TITLE_STYLE)
        layout.addWidget(timing_title)
        timing = QFormLayout()
        timing.setSpacing(12)
        self.day_start_input = QTimeEdit()
        self.day_start_input.setDisplayFormat("h:mm AP")
        timing.addRow("Day starts",self.day_start_input)
        self.day_end_input = QTimeEdit()
        self.day_end_input.setDisplayFormat("h:mm AP")
        timing.addRow("Latest class end",self.day_end_input)
        self.class_duration_input = QSpinBox()
        self.class_duration_input.setRange(10,240)
        self.class_duration_input.setSuffix(" minutes")
        timing.addRow("Class duration",self.class_duration_input)
        layout.addLayout(timing)
        breaks_title = QLabel("Lunch & breaks")
        breaks_title.setStyleSheet(SECTION_TITLE_STYLE)
        layout.addWidget(breaks_title)
        breaks = QFormLayout()
        breaks.setSpacing(12)
        self.short_break_input = QSpinBox()
        self.short_break_input.setRange(0,120)
        self.short_break_input.setSuffix(" minutes")
        breaks.addRow("Short break",self.short_break_input)
        self.lunch_start_input = QTimeEdit()
        self.lunch_start_input.setDisplayFormat("h:mm AP")
        breaks.addRow("Lunch starts",self.lunch_start_input)
        self.lunch_end_input = QTimeEdit()
        self.lunch_end_input.setDisplayFormat("h:mm AP")
        breaks.addRow("Lunch ends",self.lunch_end_input)
        layout.addLayout(breaks)
        self.validation_label = QLabel()
        self.validation_label.setWordWrap(True)
        self.validation_label.setStyleSheet(ERROR_STYLE)
        self.validation_label.hide()
        layout.addWidget(self.validation_label)
        actions = ResponsiveRow(breakpoint=0)
        self.reset_button = action_button("Reset")
        self.reset_button.clicked.connect(self.load_saved_settings)
        self.save_button = action_button("Save settings",'save',primary=True)
        self.save_button.clicked.connect(self.save_settings)
        actions.addWidget(self.reset_button)
        actions.addWidget(self.save_button)
        layout.addLayout(actions)
        self.save_status_label = QLabel()
        self.save_status_label.setWordWrap(True)
        layout.addWidget(self.save_status_label)
        return settings_card

    def create_preview_card(self) -> QGroupBox:
        preview_card = QGroupBox("Live Preview")
        preview_card.setStyleSheet(CARD_STYLE)

        preview_layout = QVBoxLayout(preview_card)
        preview_layout.setSpacing(12)

        self.slot_count_label = QLabel()
        self.slot_count_label.setStyleSheet(
            SUMMARY_ACCENT_STYLE
        )
        preview_layout.addWidget(
            self.slot_count_label
        )

        self.slot_summary_label = QLabel()
        self.slot_summary_label.setWordWrap(True)
        self.slot_summary_label.setStyleSheet(
            SUMMARY_STYLE
        )
        preview_layout.addWidget(
            self.slot_summary_label
        )

        morning_label = QLabel("Before Lunch")
        morning_label.setStyleSheet(
            SECTION_LABEL_STYLE
        )
        preview_layout.addWidget(morning_label)

        self.morning_slots_layout = CardLayout(card_width=180, max_columns=2)
        self.morning_slots_layout.setSpacing(8)
        preview_layout.addLayout(
            self.morning_slots_layout
        )

        self.lunch_preview_label = QLabel()
        self.lunch_preview_label.setAlignment(
            self.lunch_preview_label
            .alignment()
        )
        self.lunch_preview_label.setStyleSheet(
            LUNCH_STYLE
        )
        preview_layout.addWidget(
            self.lunch_preview_label
        )

        afternoon_label = QLabel("After Lunch")
        afternoon_label.setStyleSheet(
            SECTION_LABEL_STYLE
        )
        preview_layout.addWidget(
            afternoon_label
        )

        self.afternoon_slots_layout = CardLayout(card_width=180, max_columns=2)
        self.afternoon_slots_layout.setSpacing(8)
        preview_layout.addLayout(
            self.afternoon_slots_layout
        )

        preview_layout.addStretch()

        hint = QLabel(
            "Saving timing changes updates Draft classes in their existing slots. "
            "Published routines must be returned to Draft before their times can change."
        )
        hint.setWordWrap(True)
        hint.setStyleSheet(SUMMARY_STYLE)
        preview_layout.addWidget(hint)

        return preview_card

    def connect_input_signals(self):
        time_inputs = [
            self.day_start_input,
            self.day_end_input,
            self.lunch_start_input,
            self.lunch_end_input,
        ]

        for time_input in time_inputs:
            time_input.timeChanged.connect(
                self.handle_input_change
            )

        number_inputs = [
            self.class_duration_input,
            self.short_break_input,
        ]

        for number_input in number_inputs:
            number_input.valueChanged.connect(
                self.handle_input_change
            )

    def load_saved_settings(self):
        self.loading_values = True

        settings = get_schedule_settings()
        working_days = get_working_days()

        if settings is None:
            day_start = DEFAULT_DAY_START
            day_end = DEFAULT_DAY_END
            class_duration = (
                DEFAULT_CLASS_DURATION
            )
            short_break = DEFAULT_SHORT_BREAK
            lunch_start = DEFAULT_LUNCH_START
            lunch_end = DEFAULT_LUNCH_END

            self.save_status_label.setText(
                "● Default values are not saved yet."
            )
            self.save_status_label.setStyleSheet(
                UNSAVED_STYLE
            )
        else:
            day_start = settings.day_start
            day_end = settings.day_end
            class_duration = (
                settings.class_duration_minutes
            )
            short_break = (
                settings.short_break_minutes
            )
            lunch_start = settings.lunch_start
            lunch_end = settings.lunch_end

            self.save_status_label.setText(
                "✓ Saved settings loaded"
            )
            self.save_status_label.setStyleSheet(
                SAVED_STYLE
            )

        self.day_start_input.setTime(
            python_time_to_qtime(day_start)
        )
        self.day_end_input.setTime(
            python_time_to_qtime(day_end)
        )
        self.class_duration_input.setValue(
            class_duration
        )
        self.short_break_input.setValue(
            short_break
        )
        self.lunch_start_input.setTime(
            python_time_to_qtime(lunch_start)
        )
        self.lunch_end_input.setTime(
            python_time_to_qtime(lunch_end)
        )
        for day, button in self.day_buttons.items():
            button.setChecked(day in working_days)

        self.loading_values = False
        self._apply_permissions()
        self.update_preview()

    def _day_toggled(self, button, checked):
        button.setIcon(outline_icon('check', SUCCESS_TEXT) if checked else QIcon())
        self.handle_input_change()

    def _can_edit(self):
        account = get_active_account()
        return bool(account and account.is_active and account.role == ROLE_ADMIN)

    def _apply_permissions(self):
        allowed = self._can_edit()
        controls = [*self.day_buttons.values(), self.day_start_input, self.day_end_input,
                    self.class_duration_input, self.short_break_input,
                    self.lunch_start_input, self.lunch_end_input, self.reset_button]
        for control in controls:
            control.setEnabled(allowed)

    def showEvent(self, event):
        super().showEvent(event)
        self._apply_permissions()
        self.update_preview()

    def get_input_values(self):
        return {
            "working_days": [day for day, button in self.day_buttons.items() if button.isChecked()],
            "day_start": qtime_to_python(
                self.day_start_input.time()
            ),
            "day_end": qtime_to_python(
                self.day_end_input.time()
            ),
            "class_duration_minutes": (
                self.class_duration_input.value()
            ),
            "short_break_minutes": (
                self.short_break_input.value()
            ),
            "lunch_start": qtime_to_python(
                self.lunch_start_input.time()
            ),
            "lunch_end": qtime_to_python(
                self.lunch_end_input.time()
            ),
        }

    def handle_input_change(self):
        if self.loading_values:
            return

        self.save_status_label.setText(
            "● Unsaved changes"
        )
        self.save_status_label.setStyleSheet(
            UNSAVED_STYLE
        )

        self.update_preview()

    def update_preview(self):
        values = self.get_input_values()
        working_days = values.pop("working_days")
        count = len(working_days)
        self.working_days_summary.setText(f"{count} working {'day' if count == 1 else 'days'} selected")
        day_error = ""
        try:
            validate_working_day_change(working_days)
        except (ValueError, SQLAlchemyError) as error:
            day_error = str(error)
        self.working_days_error.setText(day_error)
        self.working_days_error.setVisible(bool(day_error))

        try:
            slots = generate_slots(**values)

        except ValueError as error:
            self.validation_label.setText(
                str(error)
            )
            self.validation_label.show()
            self.save_button.setEnabled(False)

            self.slot_count_label.setText(
                "No valid slots"
            )
            self.slot_summary_label.setText(
                "Update the settings to generate slots."
            )

            self.clear_layout(
                self.morning_slots_layout
            )
            self.clear_layout(
                self.afternoon_slots_layout
            )
            return

        self.validation_label.hide()
        self.save_button.setEnabled(not day_error and self._can_edit())

        lunch_start = values["lunch_start"]
        lunch_end = values["lunch_end"]

        morning_slots = [
            slot
            for slot in slots
            if slot.end_time <= lunch_start
        ]

        afternoon_slots = [
            slot
            for slot in slots
            if slot.start_time >= lunch_end
        ]

        teaching_minutes = (
            len(slots)
            * values["class_duration_minutes"]
        )

        last_end = slots[-1].end_time

        self.slot_count_label.setText(
            f"{len(slots)} slots available per day"
        )

        self.slot_summary_label.setText(
            f"{len(morning_slots)} before lunch"
            f"  •  "
            f"{len(afternoon_slots)} after lunch"
            f"  •  "
            f"{teaching_minutes} teaching minutes"
            f"\nLast class ends at "
            f"{format_time(last_end)}"
        )

        self.lunch_preview_label.setText(
            "Lunch Break  •  "
            f"{format_time(lunch_start)}"
            f"–{format_time(lunch_end)}"
        )

        self.render_slots(
            self.morning_slots_layout,
            morning_slots,
        )
        self.render_slots(
            self.afternoon_slots_layout,
            afternoon_slots,
        )

    def render_slots(
        self,
        target_layout: CardLayout,
        slots,
    ):
        self.clear_layout(target_layout)

        for slot in slots:
            chip = QLabel(
                f"Slot {slot.number}\n{slot.label}"
            )
            chip.setStyleSheet(SLOT_CHIP_STYLE)

            chip.setWordWrap(True)
            target_layout.addWidget(chip)

    def clear_layout(self, target_layout):
        while target_layout.count():
            item = target_layout.takeAt(0)
            widget = item.widget()

            if widget is not None:
                widget.deleteLater()

    def save_settings(self):
        values = self.get_input_values()

        try:
            save_schedule_settings(**values)

        except (ValueError, AuthError, SQLAlchemyError) as error:
            self.validation_label.setText(
                str(error)
            )
            self.validation_label.show()
            self.save_button.setEnabled(False)
            return

        self.validation_label.hide()

        self.save_status_label.setText(
            "✓ Schedule settings saved"
        )
        self.save_status_label.setStyleSheet(
            SAVED_STYLE
        )

        self.update_preview()
        self.settings_saved.emit()


def create_schedule_settings_page() -> QWidget:
    return ScheduleSettingsPage()
