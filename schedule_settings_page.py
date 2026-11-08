from datetime import time

from PySide6.QtCore import QTime
from PySide6.QtWidgets import (
    QWidget,
    QLabel,
    QVBoxLayout,
    QHBoxLayout,
    QGridLayout,
    QFormLayout,
    QGroupBox,
    QTimeEdit,
    QSpinBox,
    QPushButton,
)

from schedule_service import (
    DEFAULT_CLASS_DURATION,
    DEFAULT_DAY_END,
    DEFAULT_DAY_START,
    DEFAULT_LUNCH_END,
    DEFAULT_LUNCH_START,
    DEFAULT_SHORT_BREAK,
    format_time,
    generate_slots,
    get_schedule_settings,
    save_schedule_settings,
)
from styles import (
    CARD_STYLE,
    PRIMARY_BUTTON_STYLE,
    TITLE_STYLE,
)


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
    def __init__(self):
        super().__init__()

        self.loading_values = False

        page_layout = QVBoxLayout(self)
        page_layout.setContentsMargins(30, 30, 30, 30)
        page_layout.setSpacing(15)

        title = QLabel("Schedule Settings")
        title.setWordWrap(True)
        title.setStyleSheet(TITLE_STYLE)
        page_layout.addWidget(title)

        subtitle = QLabel(
            "Set the daily timing rules. "
            "Class slots are calculated automatically."
        )
        subtitle.setWordWrap(True)
        subtitle.setStyleSheet(SUMMARY_STYLE)
        page_layout.addWidget(subtitle)

        content_layout = QHBoxLayout()
        content_layout.setSpacing(18)

        settings_card = self.create_settings_card()
        preview_card = self.create_preview_card()

        content_layout.addWidget(settings_card, 2)
        content_layout.addWidget(preview_card, 3)

        page_layout.addLayout(content_layout)

        self.connect_input_signals()
        self.load_saved_settings()

    def create_settings_card(self) -> QGroupBox:
        settings_card = QGroupBox(
            "Daily Schedule Settings"
        )
        settings_card.setStyleSheet(CARD_STYLE)
        settings_card.setMinimumWidth(360)

        form = QFormLayout(settings_card)
        form.setSpacing(14)

        self.day_start_input = QTimeEdit()
        self.day_start_input.setDisplayFormat(
            "h:mm AP"
        )
        form.addRow(
            "Day Starts:",
            self.day_start_input,
        )

        self.day_end_input = QTimeEdit()
        self.day_end_input.setDisplayFormat(
            "h:mm AP"
        )
        form.addRow(
            "Latest Class End:",
            self.day_end_input,
        )

        self.class_duration_input = QSpinBox()
        self.class_duration_input.setRange(10, 240)
        self.class_duration_input.setSuffix(
            " minutes"
        )
        form.addRow(
            "Class Duration:",
            self.class_duration_input,
        )

        self.short_break_input = QSpinBox()
        self.short_break_input.setRange(0, 120)
        self.short_break_input.setSuffix(
            " minutes"
        )
        form.addRow(
            "Short Break:",
            self.short_break_input,
        )

        self.lunch_start_input = QTimeEdit()
        self.lunch_start_input.setDisplayFormat(
            "h:mm AP"
        )
        form.addRow(
            "Lunch Starts:",
            self.lunch_start_input,
        )

        self.lunch_end_input = QTimeEdit()
        self.lunch_end_input.setDisplayFormat(
            "h:mm AP"
        )
        form.addRow(
            "Lunch Ends:",
            self.lunch_end_input,
        )

        self.validation_label = QLabel()
        self.validation_label.setWordWrap(True)
        self.validation_label.setStyleSheet(
            ERROR_STYLE
        )
        self.validation_label.hide()
        form.addRow("", self.validation_label)

        self.save_button = QPushButton(
            "Save Schedule Settings"
        )
        self.save_button.setStyleSheet(
            PRIMARY_BUTTON_STYLE
        )
        self.save_button.clicked.connect(
            self.save_settings
        )
        form.addRow("", self.save_button)

        self.save_status_label = QLabel()
        self.save_status_label.setWordWrap(True)
        form.addRow("", self.save_status_label)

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

        self.morning_slots_layout = QGridLayout()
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

        self.afternoon_slots_layout = QGridLayout()
        self.afternoon_slots_layout.setSpacing(8)
        preview_layout.addLayout(
            self.afternoon_slots_layout
        )

        preview_layout.addStretch()

        hint = QLabel(
            "Changing Time will instanly updated live preview."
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

        self.loading_values = False
        self.update_preview()

    def get_input_values(self):
        return {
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
        self.save_button.setEnabled(True)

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
        target_layout: QGridLayout,
        slots,
    ):
        self.clear_layout(target_layout)

        columns = 2

        for index, slot in enumerate(slots):
            chip = QLabel(
                f"Slot {slot.number}\n{slot.label}"
            )
            chip.setStyleSheet(SLOT_CHIP_STYLE)

            row = index // columns
            column = index % columns

            target_layout.addWidget(
                chip,
                row,
                column,
            )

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

        except ValueError as error:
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


def create_schedule_settings_page() -> QWidget:
    return ScheduleSettingsPage()