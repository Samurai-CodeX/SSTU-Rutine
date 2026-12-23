"""Validate timing changes before updating any saved routine cells."""
from collections import defaultdict
from datetime import datetime

from sqlalchemy import select

from models import CourseOffering, RoutineEntry, RoutinePlan
from routine_conflicts import plan_batch_ids
from schedule_service import consecutive_teaching_times


def synchronize_routine_times(session, slots, short_break, lunch_start, lunch_end,
                              *, previous_slots, previous_short_break,
                              previous_lunch_start, previous_lunch_end):
    """Keep slot/session identity when changing the global teaching clock.

    Only timestamps and affected Draft plans' modification dates can change.
    The caller owns the transaction. Known old/new slot maps also allow a
    maintenance repair of databases left partly stale by older app versions.
    """
    rows = list(session.scalars(select(RoutineEntry).order_by(RoutineEntry.id)).all())
    target = {slot.number: slot for slot in slots}
    source = {slot.number: slot for slot in previous_slots}
    plans = {plan.id: plan for plan in session.scalars(select(RoutinePlan)).all()}
    offerings = {offering.id: offering for offering in session.scalars(select(CourseOffering)).all()}

    def matches(entry, mapping):
        slot = mapping.get(entry.slot_number)
        return slot is not None and (entry.start_time, entry.end_time) == (slot.start_time, slot.end_time)

    changed = []
    groups = defaultdict(list)
    for entry in rows:
        plan = plans.get(entry.routine_plan_id)
        offering = offerings.get(entry.course_offering_id)
        if (plan is None or offering is None or entry.semester_id != plan.semester_id
                or entry.semester_id != offering.semester_id):
            raise ValueError('A routine has an invalid Batch/Semester or offering. No timing changes were saved.')
        if entry.slot_number not in target:
            raise ValueError(f'"{plan.name}" uses slot {entry.slot_number}, which the new timing removes. '
                             'Move those classes into retained slots before saving. No changes were saved.')
        if not matches(entry, target):
            if plan.status != 'Draft':
                raise ValueError(f'Return "{plan.name}" to Draft before changing its class times. No changes were saved.')
            if not matches(entry, source):
                raise ValueError(f'"{plan.name}" has class times that do not match the saved Schedule Settings. '
                                 'Its previous timing must be verified before repair. No changes were saved.')
            changed.append(entry)
        groups[(plan.id, offering.id, entry.day_of_week, entry.room_id)].append(entry)

    if not changed:
        return 0

    def adjacent(a, b, mapping, pause, lunch_a, lunch_b):
        first, second = mapping.get(a.slot_number), mapping.get(b.slot_number)
        return (b.slot_number == a.slot_number + 1 and first is not None and second is not None
                and consecutive_teaching_times(first.end_time, second.start_time, pause, lunch_a, lunch_b))

    # Check complete sessions, including same-room adjacent repeated sessions.
    # Do not interpret the old 10-minute gap using a newly saved 5-minute rule.
    for (plan_id, offering_id, day, _), group in groups.items():
        length = offerings[offering_id].consecutive_slots
        if length == 1:
            continue
        runs = []
        for entry in sorted(group, key=lambda row: row.slot_number):
            previous = runs[-1][-1] if runs else None
            joins = previous is not None and adjacent(previous, entry, target, short_break, lunch_start, lunch_end)
            if joins and not (matches(previous, target) and matches(entry, target)):
                joins = adjacent(previous, entry, source, previous_short_break,
                                 previous_lunch_start, previous_lunch_end)
            if joins:
                runs[-1].append(entry)
            else:
                runs.append([entry])
        if any(len(run) % length for run in runs):
            raise ValueError(f'"{plans[plan_id].name}" has a {length}-slot session on {day} that would be '
                             'incomplete with these timings. Keep the existing timing or '
                             'move that complete session first. No changes were saved.')

    batches = plan_batch_ids(session)
    changed_ids = {entry.id for entry in changed}
    by_day = defaultdict(list)
    for entry in rows:
        by_day[entry.day_of_week].append(entry)
    for day_rows in by_day.values():
        for index, entry in enumerate(day_rows):
            first = target[entry.slot_number]
            for other in day_rows[index + 1:]:
                if not ({entry.id, other.id} & changed_ids):
                    continue
                if (entry.routine_plan_id != other.routine_plan_id
                        and batches[entry.routine_plan_id] == batches[other.routine_plan_id]):
                    continue  # Alternative semester plans of the same batch.
                second = target[other.slot_number]
                if first.start_time >= second.end_time or first.end_time <= second.start_time:
                    continue
                resource = ('Batch' if entry.routine_plan_id == other.routine_plan_id else
                            'Teacher' if offerings[entry.course_offering_id].teacher_id == offerings[other.course_offering_id].teacher_id else
                            'Room' if entry.room_id is not None and entry.room_id == other.room_id else None)
                if resource is None:
                    continue
                # Existing shelf room overlaps are not a side effect of retiming;
                # reject newly introduced overlaps rather than rewrite the layout.
                if entry.start_time < other.end_time and entry.end_time > other.start_time:
                    continue
                raise ValueError(f'{resource} clash between "{plans[entry.routine_plan_id].name}" and '
                                 f'"{plans[other.routine_plan_id].name}" on {entry.day_of_week}. '
                                 'Resolve these classes before changing timing. No changes were saved.')

    # No writes until every plan and complete block has passed validation.
    for entry in changed:
        entry.start_time = target[entry.slot_number].start_time
        entry.end_time = target[entry.slot_number].end_time
    now = datetime.now()
    for plan_id in {entry.routine_plan_id for entry in changed}:
        plans[plan_id].updated_at = now
    return len(changed)
