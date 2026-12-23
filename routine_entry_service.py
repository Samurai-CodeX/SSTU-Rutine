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
    consecutive_teaching_times,
    valid_session_slots,
)
from teacher_auth import require_admin
from routine_conflicts import competing_plan_ids
from room_service import room_supports_course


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
    teacher = session.get(Teacher, offering.teacher_id) if offering else None
    room = session.get(Room, entry.room_id) if entry.room_id is not None else None

    return (
        f"Routine: {plan.name if plan else entry.routine_plan_id}\n"
        f"Academic session: {plan.academic_session if plan else 'Unknown'}\n"
        f"Batch: {batch.name if batch else 'Unknown'}\n"
        f"Course: {course.full_code if course else 'Unknown'}\n"
        f"Teacher: {teacher.code if teacher else 'Unknown'}\n"
        f"Room: {room.building_name + ' / ' + room.room_name if room else 'Not assigned'}\n"
        f"{entry.day_of_week} | "
        f"{entry.start_time:%I:%M %p} - "
        f"{entry.end_time:%I:%M %p}"
    )


def validate_room_for_course(room, course):
    if (
        course.course_category == "Lab"
        and not room_supports_course(room,'Lab')
    ):
        raise ValueError(
            "A Lab course requires a Classroom or Lab room."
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
            and consecutive_teaching_times(previous.end_time, candidate.start_time,
                                           short_break, lunch_start, lunch_end)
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

    if shelf_drop:
        from shelf_placement_service import save_shelf_session
        try:
            return save_shelf_session(plan_id,semester_id,offering_id,day_of_week,
                                      starting_slot_number,moving_entry_id=moving_entry_id,dry_run=dry_run)
        except (IntegrityError,OperationalError) as error:
            raise ValueError('This change could not be saved. The original routine was preserved; try again.') from error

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

            if not valid_session_slots(selected_slots, short_break, lunch_start, lunch_end):
                raise ValueError("Select consecutive teaching slots on the same day.")

            current_entries = list(
                session.scalars(
                    select(RoutineEntry).where(
                        RoutineEntry.routine_plan_id == plan.id
                    )
                ).all()
            )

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

            maximum = (
                offering.weekly_sessions
                * offering.consecutive_slots
            )

            if existing_count + len(selected_slots) > maximum:
                raise ValueError(
                    f"{course.full_code} would exceed "
                    "its weekly requirement."
                )

            # Ignore this batch's alternative plans; check the open plan and
            # other batches sharing teachers/rooms, including different cohorts.
            possible_conflicts = session.scalars(
                select(RoutineEntry).where(
                    (RoutineEntry.routine_plan_id == plan.id)
                    | RoutineEntry.routine_plan_id.in_(competing_plan_ids(session, plan)),
                    RoutineEntry.day_of_week == day_of_week,
                    RoutineEntry.start_time
                    < selected_slots[-1].end_time,
                    RoutineEntry.end_time
                    > selected_slots[0].start_time,
                )
            ).all()

            from offering_assignment_service import assignment_map, assigned_teacher
            assignments = assignment_map(session)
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

                if existing.routine_plan_id == plan.id:
                    reason = "The target time is occupied by another class in this routine."

                elif assigned_teacher(existing,assignments) == teacher.id:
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
            preview = _save_class(plan_id, semester_id, offering_id, None, day, slot,
                        shelf_drop=True, moving_entry_id=candidate["entry_id"], dry_run=True)
            candidate["valid"] = True
            candidate["reason"] = ""
            candidate['starting_slot_number'] = preview.get('starting_slot_number',slot)
        except ValueError as error:
            candidate["valid"] = False
            candidate["reason"] = str(error)
    valid = any(candidate["valid"] for candidate in candidates)
    reason = ("Choose a scheduled session to move" if moving else "Place one required session") if valid else candidates[0]["reason"]
    return {"valid": valid, "reason": reason, "mode": "move" if moving else "place",
            "consecutive_slots": consecutive, "sessions": blocks if moving else [],
            'starting_slot_number': next((c['starting_slot_number'] for c in candidates if c['valid']),slot)}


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


def get_routine_entries(plan_id, semester_id=None):
    """Read offering-owned teachers in one query without rewriting legacy rows."""
    with SessionLocal() as session:
        statement = select(RoutineEntry,CourseOffering.teacher_id,CourseOffering.semester_id,RoutinePlan.semester_id).join(
            RoutinePlan,RoutinePlan.id==RoutineEntry.routine_plan_id).outerjoin(
            CourseOffering,CourseOffering.id==RoutineEntry.course_offering_id).where(
            RoutineEntry.routine_plan_id==plan_id)
        if semester_id is not None:
            statement = statement.where(RoutineEntry.semester_id==semester_id)
        statement = statement.order_by(RoutineEntry.day_of_week,RoutineEntry.slot_number)
        entries = []
        for entry,teacher_id,offering_semester,plan_semester in session.execute(statement).all():
            if teacher_id is None or offering_semester!=entry.semester_id or plan_semester!=entry.semester_id:
                raise ValueError('A scheduled class has a missing or different-semester Course Offering. Resolve it before editing.')
            session.expunge(entry)
            entry.stored_teacher_id = entry.teacher_id
            entry.teacher_id = teacher_id
            entries.append(entry)
        return entries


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
    *, check_rooms=True,
):
    """Validate teachers/rooms against other batches using actual class times."""
    current_plan = session.get(RoutinePlan,current_plan_id)
    current_sem = session.get(Semester,current_plan.semester_id) if current_plan else None
    if current_sem is None:
        raise ValueError('The routine Batch/Semester is invalid.')
    other_entries = list(session.scalars(select(RoutineEntry).where(
        RoutineEntry.routine_plan_id.in_(competing_plan_ids(session, current_plan)),
        RoutineEntry.day_of_week==day,
        RoutineEntry.start_time<max(slot.end_time for slot in slots),
        RoutineEntry.end_time>min(slot.start_time for slot in slots),
    )).all())
    from offering_assignment_service import assignment_map, assigned_teacher
    assignments = assignment_map(session)
    teacher = session.get(Teacher,teacher_id)
    room = session.get(Room,room_id) if room_id is not None else None
    for existing in other_entries:
        if not any(existing.start_time<slot.end_time and existing.end_time>slot.start_time for slot in slots):
            continue
        reason = None
        if assigned_teacher(existing,assignments)==teacher_id:
            reason = f'Teacher {teacher.code if teacher else teacher_id} is already assigned.'
        elif check_rooms and room_id is not None and existing.room_id==room_id:
            reason = f'Room {room.room_name if room else room_id} is already assigned.'
        if reason:
            raise ValueError(reason+'\n\n'+describe_entry(session,existing))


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

            if not valid_session_slots(selected_slots, short_break, lunch_start, lunch_end):
                raise ValueError("Select consecutive teaching slots on the same day.")

            from offering_assignment_service import assignment_map, assigned_teacher
            source_teacher_id = assigned_teacher(source_entry,assignment_map(session))
            # Check conflicts against other batches
            _check_other_batch_conflicts(
                session, plan.id, source_teacher_id, source_entry.room_id, target_day, selected_slots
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
                entry.teacher_id = source_teacher_id

            plan.updated_at = datetime.now()
            session.commit()
            return True

        except Exception:
            session.rollback()
            raise


def _cascading_swap_layout(session, plan, first, second, slots, short_break, lunch_start, lunch_end, *, check_rooms=True, fit_at_day_end=False):
    """Swap whole sessions and push following blocks later on their own day.

    Build and validate the complete result before the caller writes any rows.
    Session identity, room, teacher and the relative order of following classes
    are retained. Consecutive teaching blocks may pause across lunch.
    """
    from offering_assignment_service import assignment_map, assigned_teacher
    assignments = assignment_map(session)
    first_ids, second_ids = {e.id for e in first}, {e.id for e in second}
    selected_ids = first_ids | second_ids
    days = {first[0].day_of_week, second[0].day_of_week}
    slot_map = {slot.number: slot for slot in slots}
    rows = list(session.scalars(select(RoutineEntry).where(
        RoutineEntry.routine_plan_id == plan.id,
        RoutineEntry.day_of_week.in_(days),
    ).order_by(RoutineEntry.day_of_week, RoutineEntry.slot_number)).all())
    for entry in rows:
        slot = slot_map.get(entry.slot_number)
        if (entry.semester_id != plan.semester_id or slot is None
                or entry.start_time != slot.start_time or entry.end_time != slot.end_time):
            raise ValueError('Restore this routine\'s original Schedule Settings before rearranging its classes.')

    first_start, second_start = min(e.slot_number for e in first), min(e.slot_number for e in second)
    adjacent = (len(first) != len(second) and first[0].day_of_week == second[0].day_of_week
                and (first_start + len(first) == second_start or second_start + len(second) == first_start))
    seen, updates = set(), []
    for day in sorted(days):
        cursor = min(slot_map)
        for entry in (row for row in rows if row.day_of_week == day):
            if entry.id in seen:
                continue
            original = _class_entries(session, entry, short_break, lunch_start, lunch_end)
            ids = {e.id for e in original}
            seen.update(ids)
            block = second if ids == first_ids else first if ids == second_ids else original
            block = sorted(block, key=lambda e: e.slot_number)
            anchor = min(e.slot_number for e in original)
            if adjacent and anchor == max(first_start, second_start):
                # Adjacent unequal blocks keep their combined footprint compact.
                anchor = cursor
            earliest = max(anchor, cursor)
            teacher_id = assigned_teacher(block[0], assignments)
            destination = None
            starts = sorted(number for number in slot_map if number >= earliest)
            if fit_at_day_end:
                starts += sorted((number for number in slot_map if cursor <= number < earliest),reverse=True)
            for start in starts:
                candidate = [slot_map.get(start + index) for index in range(len(block))]
                if any(slot is None for slot in candidate):
                    continue
                if not valid_session_slots(candidate, short_break, lunch_start, lunch_end):
                    continue
                changed = (block[0].day_of_week != day
                           or [e.slot_number for e in block] != [slot.number for slot in candidate])
                if changed or ids & selected_ids:
                    _check_other_batch_conflicts(session,plan.id,teacher_id,block[0].room_id,day,candidate,check_rooms=check_rooms)
                destination = candidate
                break
            if destination is None:
                offering = session.get(CourseOffering, block[0].course_offering_id)
                course = session.get(Course, offering.course_id)
                reason = (f'Cannot rearrange {day}: {course.full_code} needs {len(block)} consecutive '
                          'teaching slot(s), but the following classes cannot all fit before the day ends. '
                          'No classes were changed.')
                raise ValueError(reason)
            updates.extend((entry,day,slot,teacher_id) for entry,slot in zip(block,destination)
                           if entry.day_of_week != day or entry.slot_number != slot.number
                           or (ids & selected_ids and entry.teacher_id != teacher_id))
            cursor = destination[-1].number + 1
    return updates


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

            updates = _cascading_swap_layout(
                session, plan, sess1_entries, sess2_entries,
                slots, short_break, lunch_start, lunch_end,
            )
            # Stage every affected class so destination rows never overwrite
            # each other or violate the per-plan slot uniqueness constraint.
            largest_slot = max(session.scalars(select(RoutineEntry.slot_number).where(
                RoutineEntry.routine_plan_id == plan.id)).all(), default=0)
            staging_start = max(10000, largest_slot + 1)
            for index, (entry, _day, _slot, _teacher) in enumerate(updates):
                entry.slot_number = staging_start + index
            session.flush()
            for entry, day, slot, teacher_id in updates:
                entry.day_of_week = day
                entry.slot_number = slot.number
                entry.start_time = slot.start_time
                entry.end_time = slot.end_time
                entry.teacher_id = teacher_id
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
        plan = session.get(RoutinePlan, plan_id)
        if plan is None or plan.semester_id != semester_id:
            raise ValueError('Course Offerings must belong to the open routine\'s batch semester.')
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
