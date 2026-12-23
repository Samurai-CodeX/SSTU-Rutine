"""Reconcile saved Draft placements with an explicitly edited offering."""
from sqlalchemy import select

from models import CourseOffering, Room, RoutineEntry
from offering_assignment_service import assignment_map, assigned_teacher
from schedule_service import WEEKDAYS, get_working_days, valid_session_slots
from room_service import room_supports_course


def plan_offering_reconciliation(session, offering, plans, *, semester_id, course,
                                 teacher_id, weekly_sessions, consecutive_slots):
    """Return row changes without writing, so the offering and layouts commit together.

    Shorten complete sessions; grow them by shifting subsequent blocks on the
    same day. If a plan cannot accommodate the new requirement safely, only this
    offering's placements become pending in that plan. Other courses stay put.
    """
    from routine_entry_service import _class_entries, _timing, _check_other_batch_conflicts
    slots, short_break, lunch_start, lunch_end = _timing(session)
    slot_map = {s.number:s for s in slots}
    assignments = assignment_map(session)
    working_days = get_working_days(session)
    room_map = {r.id:r for r in session.scalars(select(Room)).all()}
    result = {'delete': [], 'updates': [], 'adjusted_sessions': 0,
              'removed_sessions': 0, 'pending_sessions': 0, 'notes': []}
    day_order = {day:index for index,day in enumerate(WEEKDAYS)}

    for plan in plans.values():
        rows = list(session.scalars(select(RoutineEntry).where(
            RoutineEntry.routine_plan_id == plan.id)).all())
        target_rows = [e for e in rows if e.course_offering_id == offering.id]
        if not target_rows:
            continue
        old_count = len(target_rows) // offering.consecutive_slots
        if semester_id != plan.semester_id:
            result['delete'].extend(target_rows)
            result['removed_sessions'] += old_count
            result['notes'].append(f'{plan.name}: previous placements cleared because the offering now belongs to another semester.')
            continue
        try:
            seen, blocks = set(), []
            for entry in sorted(rows,key=lambda e:(day_order.get(e.day_of_week,7),e.slot_number)):
                if entry.id in seen:
                    continue
                block = _class_entries(session,entry,short_break,lunch_start,lunch_end)
                seen.update(e.id for e in block)
                blocks.append(block)
            target_blocks = [b for b in blocks if b[0].course_offering_id == offering.id]
            retained = {b[0].id for b in target_blocks[:weekly_sessions]}
            updates, deletes = [], []
            cursors = {}
            for block in blocks:
                block = sorted(block,key=lambda e:e.slot_number)
                entry = block[0]
                target = entry.course_offering_id == offering.id
                if target and entry.id not in retained:
                    deletes.extend(block)
                    continue
                day = entry.day_of_week
                size = consecutive_slots if target else len(block)
                assigned = teacher_id if target else assigned_teacher(entry,assignments)
                if day not in working_days:
                    raise ValueError('A saved class is outside the working days.')
                for old in block:
                    s = slot_map.get(old.slot_number)
                    if (old.semester_id != plan.semester_id or s is None
                            or old.start_time != s.start_time or old.end_time != s.end_time):
                        raise ValueError('A saved class does not match the current Schedule Settings.')
                start = max(entry.slot_number,cursors.get(day,1))
                destination = None
                for number in sorted(n for n in slot_map if n >= start):
                    candidate = [slot_map.get(number+i) for i in range(size)]
                    if any(s is None for s in candidate):
                        continue
                    if not valid_session_slots(candidate,short_break,lunch_start,lunch_end):
                        continue
                    destination = candidate
                    break
                if destination is None:
                    raise ValueError(f'{day}: following classes cannot all fit before the day ends.')
                room_id = entry.room_id
                changed = target or [e.slot_number for e in block] != [s.number for s in destination]
                if target:
                    matching = [r for r in room_map.values()
                                if r.department_id in (None,plan.department_id)
                                and room_supports_course(r,course.course_category)]
                    matching.sort(key=lambda r:(r.id != room_id,
                        course.course_category == 'Lab' and r.room_type != 'Lab',r.id))
                    if not matching:
                        raise ValueError('No suitable room is configured for the edited course.')
                    last_conflict = None
                    for room in matching:
                        try:
                            _check_other_batch_conflicts(session,plan.id,assigned,room.id,day,destination)
                            room_id = room.id
                            break
                        except ValueError as error:
                            last_conflict = error
                    else:
                        raise last_conflict
                elif changed:
                    _check_other_batch_conflicts(session,plan.id,assigned,room_id,day,destination)
                if changed:
                    for index, slot in enumerate(destination):
                        existing = block[index] if index < len(block) else None
                        updates.append((existing,dict(routine_plan_id=plan.id,semester_id=plan.semester_id,
                            course_offering_id=entry.course_offering_id,teacher_id=assigned,room_id=room_id,
                            day_of_week=day,slot_number=slot.number,start_time=slot.start_time,end_time=slot.end_time)))
                    deletes.extend(block[size:])
                cursors[day] = destination[-1].number + 1
            result['updates'].extend(updates)
            result['delete'].extend(deletes)
            result['adjusted_sessions'] += len(retained)
            result['removed_sessions'] += max(0,len(target_blocks)-weekly_sessions)
        except ValueError as error:
            # Save the authoritative offering, but never leave a stale/partial
            # block or overwrite another course to make its placement fit.
            result['delete'].extend(target_rows)
            result['pending_sessions'] += min(old_count,weekly_sessions)
            result['removed_sessions'] += max(0,old_count-weekly_sessions)
            result['notes'].append(f'{plan.name}: sessions are now pending. {error}')
    return result
