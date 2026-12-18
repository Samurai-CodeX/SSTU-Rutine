from datetime import datetime

from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError, OperationalError

from database import SessionLocal
from models import (
    Batch,
    Course,
    CourseOffering,
    Room,
    RoutineEntry,
    RoutinePlan,
    ScheduleSettings,
    Semester,
    Teacher,
)
from schedule_service import (
    DEFAULT_CLASS_DURATION,
    DEFAULT_DAY_END,
    DEFAULT_DAY_START,
    DEFAULT_LUNCH_END,
    DEFAULT_LUNCH_START,
    DEFAULT_SHORT_BREAK,
    DEFAULT_WORKING_DAYS,
    WEEKDAYS,
    generate_slots,
    get_working_days,
    time_to_minutes,
)
from teacher_auth import require_admin


# Retain the exported historical default for compatibility. Scheduling reads the
# saved selection through get_working_days within its transaction.
WORKING_DAYS = list(DEFAULT_WORKING_DAYS)


def _timing(session):
    settings = session.get(ScheduleSettings, 1)

    if settings:
        values = (
            settings.day_start,
            settings.day_end,
            settings.class_duration_minutes,
            settings.short_break_minutes,
            settings.lunch_start,
            settings.lunch_end,
        )
    else:
        values = (
            DEFAULT_DAY_START,
            DEFAULT_DAY_END,
            DEFAULT_CLASS_DURATION,
            DEFAULT_SHORT_BREAK,
            DEFAULT_LUNCH_START,
            DEFAULT_LUNCH_END,
        )

    return (
        generate_slots(*values),
        values[3],
        values[4],
        values[5],
    )


def get_current_slots():
    with SessionLocal() as session:
        slots, short_break, _, _ = _timing(session)
        return slots, short_break


def describe_entry(session, entry):
    plan = session.get(
        RoutinePlan,
        entry.routine_plan_id,
    )
    semester = session.get(
        Semester,
        entry.semester_id,
    )
    batch = (
        session.get(Batch, semester.batch_id)
        if semester
        else None
    )
    offering = session.get(
        CourseOffering,
        entry.course_offering_id,
    )
    course = (
        session.get(Course, offering.course_id)
        if offering
        else None
    )

    return (
        f"Routine: {plan.name if plan else entry.routine_plan_id}\n"
        f"Batch: {batch.name if batch else 'Unknown'}\n"
        f"Course: {course.full_code if course else 'Unknown'}\n"
        f"{entry.day_of_week} | "
        f"{entry.start_time:%I:%M %p} - "
        f"{entry.end_time:%I:%M %p}"
    )


def validate_room_for_course(room, course):
    if (
        course.course_category == "Lab"
        and room.room_type != "Lab"
    ):
        raise ValueError(
            "A Lab course requires a Lab room."
        )


def _class_entries(
    session,
    entry,
    short_break,
    lunch_start,
    lunch_end,
):
    """Find the complete session containing the selected cell."""

    offering = session.get(
        CourseOffering,
        entry.course_offering_id,
    )

    if offering is None:
        raise ValueError(
            "The original Course Offering was not found."
        )

    if offering.consecutive_slots == 1:
        return [entry]

    statement = (
        select(RoutineEntry)
        .where(
            RoutineEntry.routine_plan_id == entry.routine_plan_id,
            RoutineEntry.semester_id == entry.semester_id,
            RoutineEntry.course_offering_id == entry.course_offering_id,
            RoutineEntry.day_of_week == entry.day_of_week,
            RoutineEntry.teacher_id == entry.teacher_id,
            RoutineEntry.room_id == entry.room_id,
        )
        .order_by(RoutineEntry.slot_number)
    )

    candidates = list(
        session.scalars(statement).all()
    )

    groups = []

    for candidate in candidates:
        previous = groups[-1][-1] if groups else None

        adjacent = previous is not None and (
            candidate.slot_number == previous.slot_number + 1
            and (
                time_to_minutes(candidate.start_time)
                - time_to_minutes(previous.end_time)
                == short_break
            )
            and not (
                previous.end_time <= lunch_start
                and candidate.start_time >= lunch_end
            )
        )

        if adjacent:
            groups[-1].append(candidate)
        else:
            groups.append([candidate])

    group = next(
        group
        for group in groups
        if any(item.id == entry.id for item in group)
    )

    if len(group) % offering.consecutive_slots:
        raise ValueError(
            "This consecutive class has incomplete or ambiguous "
            "session boundaries. It cannot be changed safely. "
            "No changes were saved."
        )

    # Adjacent complete blocks of the same offering still represent separate
    # sessions. Tile the contiguous run by the offering's required block length.
    position = next(index for index, item in enumerate(group) if item.id == entry.id)
    start = (position // offering.consecutive_slots) * offering.consecutive_slots
    return group[start:start + offering.consecutive_slots]


def _save_class(
    plan_id,
    semester_id,
    offering_id,
    room_id,
    day_of_week,
    starting_slot_number,
    entry_id=None,
    *,
    shelf_drop=False,
    moving_entry_id=None,
    dry_run=False,
):
    """Shared validation and transaction for placement and editing."""

    with SessionLocal() as session:
        try:
            session.execute(text("BEGIN" if dry_run else "BEGIN IMMEDIATE"))

            slots, short_break, lunch_start, lunch_end = (
                _timing(session)
            )

            slot_map = {
                slot.number: slot
                for slot in slots
            }

            old_entries = []

            if moving_entry_id is not None:
                if type(moving_entry_id) is not int:
                    raise ValueError("Choose a valid scheduled session.")
                source = session.get(RoutineEntry, moving_entry_id)
                if (source is None or source.routine_plan_id != plan_id
                        or source.semester_id != semester_id
                        or source.course_offering_id != offering_id):
                    raise ValueError("The selected session has changed. Refresh the routine and choose it again.")
                old_entries = _class_entries(session, source, short_break, lunch_start, lunch_end)
                room_id = source.room_id

            if entry_id is not None:
                entry = session.get(
                    RoutineEntry,
                    entry_id,
                )

                if entry is None:
                    raise ValueError(
                        "This class no longer exists. "
                        "Refresh the routine."
                    )

                plan_id = entry.routine_plan_id
                semester_id = entry.semester_id
                day_of_week = entry.day_of_week

                old_entries = _class_entries(
                    session,
                    entry,
                    short_break,
                    lunch_start,
                    lunch_end,
                )

                starting_slot_number = min(
                    item.slot_number
                    for item in old_entries
                )

            old_ids = {
                item.id
                for item in old_entries
            }

            plan = session.get(
                RoutinePlan,
                plan_id,
            )

            if plan is None or plan.status != "Draft":
                raise ValueError(
                    "Only a Draft routine can be edited."
                )

            if (
                plan.semester_id is None
                or plan.semester_id != semester_id
            ):
                raise ValueError(
                    "This routine belongs to a different Batch/Semester."
                )

            semester = session.get(
                Semester,
                semester_id,
            )

            batch = (
                session.get(Batch, semester.batch_id)
                if semester
                else None
            )

            if (
                batch is None
                or batch.department_id != plan.department_id
            ):
                raise ValueError(
                    "The routine's Batch/Department is inconsistent."
                )

            offering = (
                session.get(CourseOffering, offering_id)
                if offering_id is not None
                else None
            )

            if (
                offering is None
                or offering.semester_id != plan.semester_id
            ):
                raise ValueError(
                    "Choose a Course Offering for this "
                    "routine's Batch/Semester."
                )

            course = session.get(
                Course,
                offering.course_id,
            )
            teacher = session.get(
                Teacher,
                offering.teacher_id,
            )

            if course is None or teacher is None:
                raise ValueError(
                    "The assigned Course or Teacher was not found."
                )

            if course.department_id != plan.department_id:
                raise ValueError(
                    "The Course does not belong to this Department."
                )

            room = (
                session.get(Room, room_id)
                if room_id is not None
                else None
            )

            if room_id is not None:
                if (
                    room is None
                    or room.department_id
                    not in (None, plan.department_id)
                ):
                    raise ValueError(
                        "Choose this Department's Room "
                        "or a shared Room."
                    )

                validate_room_for_course(room, course)

            working_days = get_working_days(session)
            if day_of_week not in working_days:
                raise ValueError(
                    "Select a valid working day."
                )

            if (
                not isinstance(starting_slot_number, int)
                or starting_slot_number < 1
            ):
                raise ValueError(
                    "Select a valid starting slot."
                )

            selected_slots = [
                slot_map.get(number)
                for number in range(
                    starting_slot_number,
                    starting_slot_number + offering.consecutive_slots,
                )
            ]

            if (
                not selected_slots
                or any(slot is None for slot in selected_slots)
            ):
                raise ValueError(
                    "Not enough remaining slots for this Course."
                )

            for slot in selected_slots:
                if (
                    slot.start_time < lunch_end
                    and slot.end_time > lunch_start
                ):
                    raise ValueError(
                        "A class cannot overlap lunch."
                    )

            for previous, following in zip(
                selected_slots,
                selected_slots[1:],
            ):
                gap = (
                    time_to_minutes(following.start_time)
                    - time_to_minutes(previous.end_time)
                )

                crosses_lunch = (
                    previous.end_time <= lunch_start
                    and following.start_time >= lunch_end
                )

                if gap != short_break or crosses_lunch:
                    raise ValueError(
                        "A consecutive class cannot cross lunch."
                    )

            current_entries = list(
                session.scalars(
                    select(RoutineEntry).where(
                        RoutineEntry.routine_plan_id == plan.id
                    )
                ).all()
            )

            if shelf_drop and any(
                item.id not in old_ids and item.day_of_week == day_of_week
                and item.slot_number in {slot.number for slot in selected_slots}
                for item in current_entries
            ):
                raise ValueError("The target session block is occupied. Drop onto empty slots.")

            for existing in current_entries:
                slot = slot_map.get(existing.slot_number)

                if existing.semester_id != plan.semester_id:
                    raise ValueError(
                        "This routine contains another Semester. "
                        "Run the migration."
                    )

                if (
                    slot is None
                    or slot.start_time != existing.start_time
                    or slot.end_time != existing.end_time
                    or existing.day_of_week not in working_days
                ):
                    raise ValueError(
                        "Restore this routine's original "
                        "Schedule Settings before editing."
                    )

            existing_count = sum(
                item.course_offering_id == offering.id
                for item in current_entries
                if item.id not in old_ids
            )

            if shelf_drop:
                blocks = _offering_sessions(session, plan.id, offering.id, short_break, lunch_start, lunch_end)
                if moving_entry_id is None and len(blocks) >= offering.weekly_sessions:
                    raise ValueError("This offering is fully scheduled. Choose an existing session to move.")

            maximum = (
                offering.weekly_sessions
                * offering.consecutive_slots
            )

            if existing_count + len(selected_slots) > maximum:
                raise ValueError(
                    f"{course.full_code} would exceed "
                    "its weekly requirement."
                )

            # Compare actual times across all saved routines.
            possible_conflicts = session.scalars(
                select(RoutineEntry).where(
                    RoutineEntry.day_of_week == day_of_week,
                    RoutineEntry.start_time
                    < selected_slots[-1].end_time,
                    RoutineEntry.end_time
                    > selected_slots[0].start_time,
                )
            ).all()

            if shelf_drop and moving_entry_id is None:
                # Keep the shelf's room-type policy, selecting a free room for
                # the entire block. Roomless placement remains available when
                # no matching room exists, as in manual placement.
                eligible_rooms = list(session.scalars(select(Room).where(
                    (Room.department_id == plan.department_id) | Room.department_id.is_(None),
                    Room.room_type == "Lab" if course.course_category == "Lab" else Room.room_type != "Lab",
                ).order_by(Room.id)).all())
                busy_rooms = {item.room_id for item in possible_conflicts if item.id not in old_ids
                              and any(item.start_time < slot.end_time and item.end_time > slot.start_time
                                      for slot in selected_slots)}
                room = next((candidate for candidate in eligible_rooms if candidate.id not in busy_rooms), None)
                if eligible_rooms and room is None:
                    raise ValueError("No matching room is free for the complete session block.")
                room_id = room.id if room else None

            semester_batch_ids = dict(
                session.execute(
                    select(
                        Semester.id,
                        Semester.batch_id,
                    )
                ).all()
            )

            for existing in possible_conflicts:
                if existing.id in old_ids:
                    continue

                overlaps = any(
                    existing.start_time < slot.end_time
                    and existing.end_time > slot.start_time
                    for slot in selected_slots
                )

                if not overlaps:
                    continue

                reason = None

                if (
                    semester_batch_ids.get(existing.semester_id)
                    == batch.id
                ):
                    reason = "This Batch already has a class."

                elif existing.teacher_id == teacher.id:
                    reason = (
                        f"Teacher {teacher.code} "
                        "is already assigned."
                    )

                elif (
                    room_id is not None
                    and existing.room_id == room_id
                ):
                    reason = (
                        f"Room {room.room_name} "
                        "is already assigned."
                    )

                if reason:
                    raise ValueError(
                        reason
                        + "\n\n"
                        + describe_entry(session, existing)
                    )

            if dry_run:
                return {"consecutive_slots": offering.consecutive_slots,
                        "room_id": room_id, "course_code": course.full_code}

            # Delete only after all validation succeeds.
            # Rollback restores the old class if saving fails.
            for old_entry in old_entries:
                session.delete(old_entry)

            session.flush()

            new_entries = [
                RoutineEntry(
                    routine_plan_id=plan.id,
                    semester_id=plan.semester_id,
                    course_offering_id=offering.id,
                    teacher_id=teacher.id,
                    room_id=room_id,
                    day_of_week=day_of_week,
                    slot_number=slot.number,
                    start_time=slot.start_time,
                    end_time=slot.end_time,
                )
                for slot in selected_slots
            ]

            session.add_all(new_entries)
            plan.updated_at = datetime.now()

            session.flush()

            entry_ids = [
                item.id
                for item in new_entries
            ]

            session.commit()
            return entry_ids

        except IntegrityError as error:
            session.rollback()
            raise ValueError(
                "The class conflicts with a saved record. "
                "No changes were saved."
            ) from error

        except OperationalError as error:
            session.rollback()
            raise ValueError(
                "The database could not save this change. "
                "Refresh and try again."
            ) from error

        except Exception:
            session.rollback()
            raise


def _offering_sessions(session, plan_id, offering_id, short_break, lunch_start, lunch_end):
    entries = list(session.scalars(select(RoutineEntry).where(
        RoutineEntry.routine_plan_id == plan_id,
        RoutineEntry.course_offering_id == offering_id,
    ).order_by(RoutineEntry.day_of_week, RoutineEntry.slot_number)).all())
    seen = set()
    blocks = []
    for entry in entries:
        if entry.id in seen:
            continue
        block = _class_entries(session, entry, short_break, lunch_start, lunch_end)
        seen.update(item.id for item in block)
        room = session.get(Room, entry.room_id) if entry.room_id is not None else None
        blocks.append({
            "entry_id": block[0].id,
            "day": entry.day_of_week,
            "start_time": block[0].start_time,
            "end_time": block[-1].end_time,
            "room": f"{room.building_name} / {room.room_name}" if room else "Room not assigned",
        })
    order = {day: index for index, day in enumerate(WEEKDAYS)}
    return sorted(blocks, key=lambda block: (order.get(block["day"], 7), block["start_time"]))


def get_offering_drop_options(plan_id, offering_id, day, slot):
    """Read-only shelf preview using the same validator as manual placement."""
    require_admin()
    if type(plan_id) is not int or type(offering_id) is not int:
        raise ValueError("Drag a course offering from the current routine's shelf.")
    with SessionLocal() as session:
        plan = session.get(RoutinePlan, plan_id)
        offering = session.get(CourseOffering, offering_id)
        if plan is None or plan.status != "Draft":
            raise ValueError("Only a Draft routine can be edited.")
        if offering is None or plan.semester_id is None or offering.semester_id != plan.semester_id:
            raise ValueError("This offering does not belong to the current routine's Batch/Semester.")
        _, short_break, lunch_start, lunch_end = _timing(session)
        blocks = _offering_sessions(session, plan.id, offering.id, short_break, lunch_start, lunch_end)
        if len(blocks) > offering.weekly_sessions:
            raise ValueError("This offering exceeds its weekly requirement. Resolve its existing sessions first.")
        semester_id = plan.semester_id
        consecutive = offering.consecutive_slots
        moving = len(blocks) == offering.weekly_sessions

    candidates = blocks if moving else [{"entry_id": None}]
    for candidate in candidates:
        try:
            _save_class(plan_id, semester_id, offering_id, None, day, slot,
                        shelf_drop=True, moving_entry_id=candidate["entry_id"], dry_run=True)
            candidate["valid"] = True
            candidate["reason"] = ""
        except ValueError as error:
            candidate["valid"] = False
            candidate["reason"] = str(error)
    valid = any(candidate["valid"] for candidate in candidates)
    reason = ("Choose a scheduled session to move" if moving else "Place one required session") if valid else candidates[0]["reason"]
    return {"valid": valid, "reason": reason, "mode": "move" if moving else "place",
            "consecutive_slots": consecutive, "sessions": blocks if moving else []}


def drop_course_offering(plan_id, offering_id, day, slot, moving_entry_id=None):
    """Commit a shelf placement/relocation atomically, without swapping targets."""
    require_admin()
    options = get_offering_drop_options(plan_id, offering_id, day, slot)
    if not options["valid"]:
        raise ValueError(options["reason"])
    if moving_entry_id is None and options["mode"] == "move":
        if len(options["sessions"]) != 1:
            raise ValueError("Choose which scheduled session to move.")
        moving_entry_id = options["sessions"][0]["entry_id"]
    with SessionLocal() as session:
        plan = session.get(RoutinePlan, plan_id)
        if plan is None:
            raise ValueError("This routine no longer exists.")
        semester_id = plan.semester_id
    return _save_class(plan_id, semester_id, offering_id, None, day, slot,
                       shelf_drop=True, moving_entry_id=moving_entry_id)


def place_course_offering(
    plan_id,
    semester_id,
    offering_id,
    room_id,
    day_of_week,
    starting_slot_number,
):
    """Place a new class after checking all saved routines."""

    require_admin()
    return _save_class(
        plan_id=plan_id,
        semester_id=semester_id,
        offering_id=offering_id,
        room_id=room_id,
        day_of_week=day_of_week,
        starting_slot_number=starting_slot_number,
    )


def replace_routine_entry(
    entry_id,
    offering_id,
    room_id,
):
    """Edit a class; preserve the original if validation fails."""

    require_admin()
    return _save_class(
        plan_id=None,
        semester_id=None,
        offering_id=offering_id,
        room_id=room_id,
        day_of_week=None,
        starting_slot_number=None,
        entry_id=entry_id,
    )


def get_routine_entries(
    plan_id,
    semester_id=None,
):
    with SessionLocal() as session:
        statement = select(RoutineEntry).where(
            RoutineEntry.routine_plan_id == plan_id
        )

        if semester_id is not None:
            statement = statement.where(
                RoutineEntry.semester_id == semester_id
            )

        statement = statement.order_by(
            RoutineEntry.day_of_week,
            RoutineEntry.slot_number,
        )

        return list(
            session.scalars(statement).all()
        )


def delete_routine_entry(entry_id):
    """Remove the full class session, including consecutive cells."""

    require_admin()
    with SessionLocal() as session:
        session.execute(text("BEGIN IMMEDIATE"))

        entry = session.get(
            RoutineEntry,
            entry_id,
        )

        if entry is None:
            raise ValueError(
                "This class no longer exists."
            )

        plan = session.get(
            RoutinePlan,
            entry.routine_plan_id,
        )

        if plan is None or plan.status != "Draft":
            raise ValueError(
                "Only a Draft routine can be edited."
            )

        _, short_break, lunch_start, lunch_end = (
            _timing(session)
        )

        entries = _class_entries(
            session,
            entry,
            short_break,
            lunch_start,
            lunch_end,
        )

        for item in entries:
            session.delete(item)

        plan.updated_at = datetime.now()
        session.commit()


def unschedule_slot_session(plan_id: int, day_of_week: str, slot_number: int):
    """Unschedule the class session located at (day_of_week, slot_number)."""
    require_admin()
    with SessionLocal() as session:
        session.execute(text("BEGIN IMMEDIATE"))

        entry = session.scalar(
            select(RoutineEntry).where(
                RoutineEntry.routine_plan_id == plan_id,
                RoutineEntry.day_of_week == day_of_week,
                RoutineEntry.slot_number == slot_number,
            )
        )

        if entry is None:
            raise ValueError("No class found in this slot.")

        plan = session.get(RoutinePlan, entry.routine_plan_id)
        if plan is None or plan.status != "Draft":
            raise ValueError("Only a Draft routine can be edited.")

        _, short_break, lunch_start, lunch_end = _timing(session)
        entries = _class_entries(
            session,
            entry,
            short_break,
            lunch_start,
            lunch_end,
        )

        for item in entries:
            session.delete(item)

        plan.updated_at = datetime.now()
        session.commit()


def _check_other_batch_conflicts(
    session,
    current_plan_id: int,
    teacher_id: int,
    room_id: int | None,
    day: str,
    slots: list,
):
    """
    Ensure the teacher and room do NOT conflict with any OTHER batches
    on the specified day and slots.
    """
    current_plan = session.get(RoutinePlan, current_plan_id)
    if not current_plan or not current_plan.semester_id:
        return
    current_sem = session.get(Semester, current_plan.semester_id)
    current_batch_id = current_sem.batch_id if current_sem else None

    slot_numbers = [s.number for s in slots]

    other_entries = list(
        session.scalars(
            select(RoutineEntry).where(
                RoutineEntry.routine_plan_id != current_plan_id,
                RoutineEntry.day_of_week == day,
                RoutineEntry.slot_number.in_(slot_numbers),
            )
        ).all()
    )
    if not other_entries:
        return

    sem_batch_map = dict(
        session.execute(select(Semester.id, Semester.batch_id)).all()
    )

    teacher = session.get(Teacher, teacher_id)
    room = session.get(Room, room_id) if room_id is not None else None

    for existing in other_entries:
        other_batch_id = sem_batch_map.get(existing.semester_id)
        # Only check conflicts with OTHER batches
        if other_batch_id is not None and other_batch_id != current_batch_id:
            other_batch = session.get(Batch, other_batch_id)
            other_plan = session.get(RoutinePlan, existing.routine_plan_id)
            batch_label = (
                f"{other_batch.name} ({other_plan.name if other_plan else 'Routine'})"
                if other_batch
                else "Another Batch"
            )

            if existing.teacher_id == teacher_id:
                t_label = f"Teacher {teacher.code}" if teacher else "This teacher"
                raise ValueError(
                    f"{t_label} is already teaching {batch_label} on {day} Slot {existing.slot_number}."
                )

            if room_id is not None and existing.room_id == room_id:
                r_label = f"Room {room.room_name}" if room else f"Room {room_id}"
                raise ValueError(
                    f"{r_label} is already booked by {batch_label} on {day} Slot {existing.slot_number}."
                )


def move_routine_session(
    plan_id: int,
    source_day: str,
    source_slot: int,
    target_day: str,
    target_slot: int,
):
    """Move or interchange a class session from source to target slot."""
    require_admin()
    if source_day == target_day and source_slot == target_slot:
        return True

    with SessionLocal() as session:
        try:
            session.execute(text("BEGIN IMMEDIATE"))
            working_days = get_working_days(session)
            if source_day not in working_days or target_day not in working_days:
                raise ValueError("Select a saved working day for moving classes.")

            plan = session.get(RoutinePlan, plan_id)
            if plan is None or plan.status != "Draft":
                raise ValueError("Only a Draft routine can be modified.")

            source_entry = session.scalar(
                select(RoutineEntry).where(
                    RoutineEntry.routine_plan_id == plan.id,
                    RoutineEntry.day_of_week == source_day,
                    RoutineEntry.slot_number == source_slot,
                )
            )
            if source_entry is None:
                raise ValueError("Source slot contains no class to move.")

            slots, short_break, lunch_start, lunch_end = _timing(session)
            slot_map = {slot.number: slot for slot in slots}

            source_entries = _class_entries(
                session,
                source_entry,
                short_break,
                lunch_start,
                lunch_end,
            )
            source_entry_ids = {e.id for e in source_entries}
            source_slot_numbers = {e.slot_number for e in source_entries}

            # If user dropped on another slot of the SAME session, do nothing
            if source_day == target_day and target_slot in source_slot_numbers:
                return True

            min_source_slot = min(e.slot_number for e in source_entries)
            slot_offset = source_slot - min_source_slot
            new_starting_slot = target_slot - slot_offset
            if new_starting_slot < 1:
                new_starting_slot = 1

            consec = len(source_entries)
            target_slot_numbers = list(range(new_starting_slot, new_starting_slot + consec))

            # Check if target slot(s) already contain another class in this routine
            target_entries_in_plan = list(
                session.scalars(
                    select(RoutineEntry).where(
                        RoutineEntry.routine_plan_id == plan.id,
                        RoutineEntry.day_of_week == target_day,
                        RoutineEntry.slot_number.in_(target_slot_numbers),
                    )
                ).all()
            )
            target_other_entries = [e for e in target_entries_in_plan if e.id not in source_entry_ids]

            # If target is occupied, SWAP / INTERCHANGE with that session!
            if target_other_entries:
                first_target_entry = target_other_entries[0]
                target_session_entries = _class_entries(
                    session,
                    first_target_entry,
                    short_break,
                    lunch_start,
                    lunch_end,
                )
                target_min_slot = min(e.slot_number for e in target_session_entries)
                session.rollback()
                return swap_routine_sessions(
                    plan_id,
                    source_day,
                    min_source_slot,
                    target_day,
                    target_min_slot,
                )

            # Otherwise, target is FREE: move session into the free slots
            for s_num in target_slot_numbers:
                if s_num not in slot_map:
                    raise ValueError(f"Slot {s_num} does not exist in the daily schedule.")

            selected_slots = [slot_map[s_num] for s_num in target_slot_numbers]

            for slot in selected_slots:
                if slot.start_time < lunch_end and slot.end_time > lunch_start:
                    raise ValueError("A class cannot overlap lunch break.")

            for prev, nxt in zip(selected_slots, selected_slots[1:]):
                gap = time_to_minutes(nxt.start_time) - time_to_minutes(prev.end_time)
                crosses_lunch = prev.end_time <= lunch_start and nxt.start_time >= lunch_end
                if gap != short_break or crosses_lunch:
                    raise ValueError("Consecutive class cannot cross lunch break.")

            # Check conflicts against other batches
            _check_other_batch_conflicts(
                session, plan.id, source_entry.teacher_id, source_entry.room_id, target_day, selected_slots
            )

            source_entries.sort(key=lambda e: e.slot_number)
            # Stage into temporary slots
            for idx, entry in enumerate(source_entries):
                entry.slot_number = 9000 + idx
            session.flush()

            for idx, entry in enumerate(source_entries):
                new_slot = selected_slots[idx]
                entry.day_of_week = target_day
                entry.slot_number = new_slot.number
                entry.start_time = new_slot.start_time
                entry.end_time = new_slot.end_time

            plan.updated_at = datetime.now()
            session.commit()
            return True

        except Exception:
            session.rollback()
            raise


def swap_routine_sessions(
    plan_id: int,
    day1: str,
    slot1: int,
    day2: str,
    slot2: int,
):
    """Swap / interchange two class sessions on the routine grid."""
    require_admin()
    if day1 == day2 and slot1 == slot2:
        return True

    with SessionLocal() as session:
        try:
            session.execute(text("BEGIN IMMEDIATE"))
            working_days = get_working_days(session)
            if day1 not in working_days or day2 not in working_days:
                raise ValueError("Select saved working days for swapping classes.")

            plan = session.get(RoutinePlan, plan_id)
            if plan is None or plan.status != "Draft":
                raise ValueError("Only a Draft routine can be modified.")

            slots, short_break, lunch_start, lunch_end = _timing(session)
            slot_map = {slot.number: slot for slot in slots}

            entry1 = session.scalar(
                select(RoutineEntry).where(
                    RoutineEntry.routine_plan_id == plan.id,
                    RoutineEntry.day_of_week == day1,
                    RoutineEntry.slot_number == slot1,
                )
            )
            entry2 = session.scalar(
                select(RoutineEntry).where(
                    RoutineEntry.routine_plan_id == plan.id,
                    RoutineEntry.day_of_week == day2,
                    RoutineEntry.slot_number == slot2,
                )
            )

            if not entry1 or not entry2:
                raise ValueError("Both slots must contain classes to swap.")

            sess1_entries = _class_entries(session, entry1, short_break, lunch_start, lunch_end)
            sess2_entries = _class_entries(session, entry2, short_break, lunch_start, lunch_end)

            sess1_ids = {e.id for e in sess1_entries}
            sess2_ids = {e.id for e in sess2_entries}

            if sess1_ids == sess2_ids:
                return True

            sess1_start = min(e.slot_number for e in sess1_entries)
            sess2_start = min(e.slot_number for e in sess2_entries)

            consec1 = len(sess1_entries)
            consec2 = len(sess2_entries)

            # Determine destination slot numbers for both sessions
            if consec1 == consec2:
                # Same size (1-slot with 1-slot, or 2-slot with 2-slot)
                dest1_slot_nums = list(range(sess2_start, sess2_start + consec1))
                dest2_slot_nums = list(range(sess1_start, sess1_start + consec2))
            elif day1 == day2 and (sess1_start + consec1 == sess2_start or sess2_start + consec2 == sess1_start):
                # Same day and adjacent: invert their order!
                min_span = min(sess1_start, sess2_start)
                if sess1_start < sess2_start:
                    dest2_slot_nums = list(range(min_span, min_span + consec2))
                    dest1_slot_nums = list(range(min_span + consec2, min_span + consec2 + consec1))
                else:
                    dest1_slot_nums = list(range(min_span, min_span + consec1))
                    dest2_slot_nums = list(range(min_span + consec1, min_span + consec1 + consec2))
            else:
                dest1_slot_nums = list(range(sess2_start, sess2_start + consec1))
                dest2_slot_nums = list(range(sess1_start, sess1_start + consec2))

                # Check if dest slots conflict with any OTHER entries in this plan
                all_current_entries = list(
                    session.scalars(
                        select(RoutineEntry).where(RoutineEntry.routine_plan_id == plan.id)
                    ).all()
                )
                plan_occupied = {
                    (e.day_of_week, e.slot_number): e.id
                    for e in all_current_entries
                    if e.id not in sess1_ids and e.id not in sess2_ids
                }

                for s in dest1_slot_nums:
                    if (day2, s) in plan_occupied:
                        raise ValueError(
                            f"Cannot interchange: Slot {s} on {day2} is occupied by another class. Please swap with a session of matching duration or a free slot."
                        )
                for s in dest2_slot_nums:
                    if (day1, s) in plan_occupied:
                        raise ValueError(
                            f"Cannot interchange: Slot {s} on {day1} is occupied by another class. Please swap with a session of matching duration or a free slot."
                        )

            for s in dest1_slot_nums + dest2_slot_nums:
                if s not in slot_map:
                    raise ValueError(f"Cannot swap: Slot {s} exceeds the daily schedule limit.")

            dest1_slots = [slot_map[s] for s in dest1_slot_nums]
            dest2_slots = [slot_map[s] for s in dest2_slot_nums]

            def validate_lunch_and_breaks(slots_list, label):
                for slot in slots_list:
                    if slot.start_time < lunch_end and slot.end_time > lunch_start:
                        raise ValueError(f"Cannot swap: {label} would overlap lunch break.")
                for prev, nxt in zip(slots_list, slots_list[1:]):
                    gap = time_to_minutes(nxt.start_time) - time_to_minutes(prev.end_time)
                    crosses_lunch = prev.end_time <= lunch_start and nxt.start_time >= lunch_end
                    if gap != short_break or crosses_lunch:
                        raise ValueError(f"Cannot swap: {label} cannot cross lunch break.")

            validate_lunch_and_breaks(dest1_slots, "Session 1")
            validate_lunch_and_breaks(dest2_slots, "Session 2")

            # Check other batch conflicts for Session 1 at its destination (day2, dest1_slots)
            _check_other_batch_conflicts(
                session, plan.id, entry1.teacher_id, entry1.room_id, day2, dest1_slots
            )
            # Check other batch conflicts for Session 2 at its destination (day1, dest2_slots)
            _check_other_batch_conflicts(
                session, plan.id, entry2.teacher_id, entry2.room_id, day1, dest2_slots
            )

            # Execution: Stage both sessions to temporary negative/high slot numbers to avoid unique collision
            sess1_entries.sort(key=lambda e: e.slot_number)
            sess2_entries.sort(key=lambda e: e.slot_number)

            for idx, entry in enumerate(sess1_entries):
                entry.slot_number = 9100 + idx
            for idx, entry in enumerate(sess2_entries):
                entry.slot_number = 9200 + idx
            session.flush()

            for idx, entry in enumerate(sess1_entries):
                s_obj = dest1_slots[idx]
                entry.day_of_week = day2
                entry.slot_number = s_obj.number
                entry.start_time = s_obj.start_time
                entry.end_time = s_obj.end_time

            for idx, entry in enumerate(sess2_entries):
                s_obj = dest2_slots[idx]
                entry.day_of_week = day1
                entry.slot_number = s_obj.number
                entry.start_time = s_obj.start_time
                entry.end_time = s_obj.end_time

            session.flush()
            plan.updated_at = datetime.now()
            session.commit()
            return True

        except Exception:
            session.rollback()
            raise


def get_semester_offering_stats(plan_id: int, semester_id: int) -> list[dict]:
    """Return status of all course offerings for a semester, including how many sessions are scheduled."""
    require_admin()
    with SessionLocal() as session:
        offerings = list(
            session.scalars(
                select(CourseOffering).where(CourseOffering.semester_id == semester_id)
            ).all()
        )
        current_entries = list(
            session.scalars(
                select(RoutineEntry).where(RoutineEntry.routine_plan_id == plan_id)
            ).all()
        )
        stats = []
        courses = {c.id:c for c in session.scalars(select(Course).where(Course.id.in_({o.course_id for o in offerings}))).all()}
        teachers = {t.id:t for t in session.scalars(select(Teacher).where(Teacher.id.in_({o.teacher_id for o in offerings}))).all()}
        from collections import Counter
        occupied = Counter(e.course_offering_id for e in current_entries)
        from course_service import get_course_short_name
        for o in offerings:
            course = courses.get(o.course_id)
            teacher = teachers.get(o.teacher_id)
            consec = o.consecutive_slots or 1
            slots_occupied = occupied[o.id]
            scheduled_sessions = slots_occupied // consec
            short_name = get_course_short_name(course, course.title if course else "")
            stats.append({
                "plan_id": plan_id,
                "offering_id": o.id,
                "course_id": o.course_id,
                "course_code": (course.display_code or course.full_code) if course else "Unknown",
                "course_full_code": course.full_code if course else "Unknown",
                "course_title": course.title if course else "Unknown",
                "short_name": short_name,
                "course_category": course.course_category if course else "Theory",
                "credits": float(course.credits) if course else 0.0,
                "teacher_id": o.teacher_id,
                "teacher_code": teacher.code if teacher else "Unknown",
                "teacher_name": teacher.name if teacher else "Unknown",
                "weekly_sessions": o.weekly_sessions,
                "consecutive_slots": consec,
                "scheduled_sessions": scheduled_sessions,
                "remaining_sessions": max(0, o.weekly_sessions - scheduled_sessions),
            })
        return stats
