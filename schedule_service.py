from dataclasses import dataclass
from datetime import time
import json

from sqlalchemy import func, select, text
from database import SessionLocal
from models import RoutineEntry, ScheduleSettings
from teacher_auth import require_admin


DEFAULT_DAY_START = time(9, 0)
DEFAULT_DAY_END = time(17, 0)
DEFAULT_CLASS_DURATION = 50
DEFAULT_SHORT_BREAK = 10
DEFAULT_LUNCH_START = time(13, 0)
DEFAULT_LUNCH_END = time(13, 30)

# These names are the persisted RoutineEntry weekday identifiers, not row indexes.
WEEKDAYS = ("Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday")
DEFAULT_WORKING_DAYS = WEEKDAYS[:5]


def validate_working_days(days) -> list[str]:
    if not isinstance(days, (list, tuple)) or any(day not in WEEKDAYS for day in days):
        raise ValueError("Select valid working days from Sunday to Saturday.")
    if not days:
        raise ValueError("Select at least one working day.")
    return [day for day in WEEKDAYS if day in days]


def get_working_days(session=None) -> list[str]:
    """Read saved days in display order without changing their stored identifiers."""
    if session is None:
        with SessionLocal() as session:
            return get_working_days(session)
    settings = session.get(ScheduleSettings, 1)
    if settings is None or settings.working_days is None:
        return list(DEFAULT_WORKING_DAYS)
    try:
        return validate_working_days(json.loads(settings.working_days))
    except (ValueError, TypeError) as error:
        raise ValueError("Saved working days are invalid. Select the working days and save settings again.") from error


def count_entries_outside_working_days(days, session=None) -> int:
    days = validate_working_days(days)
    if session is None:
        with SessionLocal() as session:
            return count_entries_outside_working_days(days, session)
    return session.scalar(select(func.count()).select_from(RoutineEntry).where(
        RoutineEntry.day_of_week.not_in(days)
    ))


def validate_working_day_change(days, session=None) -> list[str]:
    days = validate_working_days(days)
    affected = count_entries_outside_working_days(days, session)
    if affected:
        noun = "entry remains" if affected == 1 else "entries remain"
        raise ValueError(
            f"{affected} scheduled {noun} on unselected days. "
            "Move or unschedule those entries before saving these working days. "
            "Published routines must be returned to Draft before editing."
        )
    return days


@dataclass(frozen=True)
class GeneratedSlot:
    number: int
    start_time: time
    end_time: time
    label: str


def time_to_minutes(value: time) -> int:
    """Convert a time value into minutes after midnight."""

    return (value.hour * 60) + value.minute


def consecutive_teaching_times(previous_end, next_start, short_break, lunch_start, lunch_end):
    """Lunch may separate consecutive teaching slots, but is never a class."""
    gap = time_to_minutes(next_start) - time_to_minutes(previous_end)
    return gap >= 0 and (gap == short_break or
                        (previous_end <= lunch_start and next_start >= lunch_end))


def valid_session_slots(slots, short_break, lunch_start, lunch_end):
    """A complete same-day block can pause for lunch between teaching slots."""
    if not slots or any(slot is None or
            (slot.start_time < lunch_end and slot.end_time > lunch_start) for slot in slots):
        return False
    return all(second.number == first.number + 1 and consecutive_teaching_times(
        first.end_time, second.start_time, short_break, lunch_start, lunch_end)
        for first, second in zip(slots, slots[1:]))


def minutes_to_time(total_minutes: int) -> time:
    """Convert minutes after midnight into a time value."""

    hours = total_minutes // 60
    minutes = total_minutes % 60

    return time(
        hour=hours,
        minute=minutes,
    )


def format_time(value: time) -> str:
    """Format time as a user-friendly 12-hour value."""

    return value.strftime("%I:%M %p").lstrip("0")


def validate_schedule_settings(
    day_start: time,
    day_end: time,
    class_duration_minutes: int,
    short_break_minutes: int,
    lunch_start: time,
    lunch_end: time,
) -> None:
    """Validate schedule timing rules."""

    start_minutes = time_to_minutes(day_start)
    end_minutes = time_to_minutes(day_end)
    lunch_start_minutes = time_to_minutes(
        lunch_start
    )
    lunch_end_minutes = time_to_minutes(
        lunch_end
    )

    if start_minutes >= end_minutes:
        raise ValueError(
            "Day end must be later than day start."
        )

    if class_duration_minutes < 10:
        raise ValueError(
            "Class duration must be at least 10 minutes."
        )

    if class_duration_minutes > 240:
        raise ValueError(
            "Class duration cannot exceed 240 minutes."
        )

    if short_break_minutes < 0:
        raise ValueError(
            "Short break cannot be negative."
        )

    if short_break_minutes > 120:
        raise ValueError(
            "Short break cannot exceed 120 minutes."
        )

    if not (
        start_minutes
        < lunch_start_minutes
        < lunch_end_minutes
        < end_minutes
    ):
        raise ValueError(
            "Lunch break must be inside the class day "
            "and its end must be later than its start."
        )


def generate_slots(
    day_start: time,
    day_end: time,
    class_duration_minutes: int,
    short_break_minutes: int,
    lunch_start: time,
    lunch_end: time,
) -> list[GeneratedSlot]:
    """Generate valid class slots around the lunch break."""

    validate_schedule_settings(
        day_start,
        day_end,
        class_duration_minutes,
        short_break_minutes,
        lunch_start,
        lunch_end,
    )

    generated_slots = []

    segments = [
        (
            time_to_minutes(day_start),
            time_to_minutes(lunch_start),
        ),
        (
            time_to_minutes(lunch_end),
            time_to_minutes(day_end),
        ),
    ]

    slot_number = 1

    for segment_start, segment_end in segments:
        current_start = segment_start

        while (
            current_start + class_duration_minutes
            <= segment_end
        ):
            current_end = (
                current_start
                + class_duration_minutes
            )

            start_time = minutes_to_time(
                current_start
            )
            end_time = minutes_to_time(
                current_end
            )

            generated_slots.append(
                GeneratedSlot(
                    number=slot_number,
                    start_time=start_time,
                    end_time=end_time,
                    label=(
                        f"{format_time(start_time)}"
                        f"–{format_time(end_time)}"
                    ),
                )
            )

            slot_number += 1
            current_start = (
                current_end
                + short_break_minutes
            )

    if not generated_slots:
        raise ValueError(
            "These settings do not produce any class slots."
        )

    return generated_slots


def get_schedule_settings() -> ScheduleSettings | None:
    """Return the saved global schedule settings."""

    with SessionLocal() as session:
        return session.get(
            ScheduleSettings,
            1,
        )


def save_schedule_settings(
    day_start: time,
    day_end: time,
    class_duration_minutes: int,
    short_break_minutes: int,
    lunch_start: time,
    lunch_end: time,
    working_days: list[str] | None = None,
) -> int:
    """Validate and save the global schedule settings."""

    require_admin()
    slots = generate_slots(
        day_start,
        day_end,
        class_duration_minutes,
        short_break_minutes,
        lunch_start,
        lunch_end,
    )

    with SessionLocal() as session:
        # Serialize the protection check with manual placement/move transactions.
        session.execute(text("BEGIN IMMEDIATE"))
        days = get_working_days(session) if working_days is None else working_days
        days = validate_working_day_change(days, session)
        settings = session.get(
            ScheduleSettings,
            1,
        )

        # Persist the clock and every affected class together. Previously only
        # the settings row changed, leaving old lab gaps under new grid headers.
        from routine_entry_service import _timing
        from schedule_timing_sync import synchronize_routine_times
        old_slots, old_break, old_lunch_start, old_lunch_end = _timing(session)
        synchronize_routine_times(
            session, slots, short_break_minutes, lunch_start, lunch_end,
            previous_slots=old_slots, previous_short_break=old_break,
            previous_lunch_start=old_lunch_start, previous_lunch_end=old_lunch_end,
        )

        if settings is None:
            settings = ScheduleSettings(
                id=1,
                day_start=day_start,
                day_end=day_end,
                class_duration_minutes=(
                    class_duration_minutes
                ),
                short_break_minutes=(
                    short_break_minutes
                ),
                lunch_start=lunch_start,
                lunch_end=lunch_end,
            )
            session.add(settings)

        else:
            settings.day_start = day_start
            settings.day_end = day_end
            settings.class_duration_minutes = (
                class_duration_minutes
            )
            settings.short_break_minutes = (
                short_break_minutes
            )
            settings.lunch_start = lunch_start
            settings.lunch_end = lunch_end

        settings.working_days = json.dumps(days)
        session.commit()

        return settings.id
