"""Native shelf placement: rearrange this batch, enforce cross-batch teachers."""
from datetime import datetime
from sqlalchemy import select, text

from database import SessionLocal
from models import Batch, Course, CourseOffering, Room, RoutineEntry, RoutinePlan, Semester, Teacher
from offering_assignment_service import assignment_map, assigned_teacher
from schedule_service import get_working_days, valid_session_slots
from teacher_auth import require_admin
from room_service import room_supports_course


def save_shelf_session(plan_id,semester_id,offering_id,day,slot_number,*,moving_entry_id=None,dry_run=False):
    from routine_entry_service import (_timing, _class_entries, _offering_sessions,
                                      _check_other_batch_conflicts, _cascading_swap_layout)
    require_admin()
    with SessionLocal() as session:
        session.execute(text('BEGIN' if dry_run else 'BEGIN IMMEDIATE'))
        plan = session.get(RoutinePlan,plan_id)
        offering = session.get(CourseOffering,offering_id)
        if plan is None or plan.status != 'Draft':
            raise ValueError('Only a Draft routine can be edited.')
        if offering is None or plan.semester_id != semester_id or offering.semester_id != semester_id:
            raise ValueError('Use the offering for the open routine\'s Batch/Semester.')
        semester = session.get(Semester,semester_id)
        batch = session.get(Batch,semester.batch_id) if semester else None
        course = session.get(Course,offering.course_id)
        teacher = session.get(Teacher,offering.teacher_id)
        if (batch is None or batch.department_id != plan.department_id or course is None
                or course.department_id != plan.department_id or teacher is None):
            raise ValueError('This offering has an invalid academic assignment.')
        slots,short_break,lunch_start,lunch_end = _timing(session)
        slot_map = {s.number:s for s in slots}
        if day not in get_working_days(session) or type(slot_number) is not int or slot_number not in slot_map:
            raise ValueError('Batch clash: drop onto an available teaching day and slot.')
        blocks = _offering_sessions(session,plan.id,offering.id,short_break,lunch_start,lunch_end)
        rows = list(session.scalars(select(RoutineEntry).where(RoutineEntry.routine_plan_id==plan.id)).all())
        if any(e.semester_id != semester_id for e in rows):
            raise ValueError('The saved routine contains a different-semester class. Refresh its academic assignment.')
        source = []
        if moving_entry_id is not None:
            entry = next((e for e in rows if e.id==moving_entry_id and e.course_offering_id==offering.id),None)
            if type(moving_entry_id) is not int or entry is None:
                raise ValueError('The selected scheduled session changed. Choose it again.')
            source = _class_entries(session,entry,short_break,lunch_start,lunch_end)
        elif len(blocks) >= offering.weekly_sessions:
            raise ValueError('Choose an existing session to move; this offering is fully scheduled.')
        source_ids = {e.id for e in source}
        hit = next((e for e in rows if e.day_of_week==day and e.slot_number==slot_number),None)
        selected_start = slot_number
        if hit and hit.id in source_ids:
            updates = []
            selected_start = min(e.slot_number for e in source)
        elif hit and source:
            target = _class_entries(session,hit,short_break,lunch_start,lunch_end)
            try:
                swaps = _cascading_swap_layout(session,plan,source,target,slots,short_break,
                                               lunch_start,lunch_end,check_rooms=False,fit_at_day_end=True)
            except ValueError as error:
                if 'Teacher ' in str(error):
                    raise
                raise ValueError('Batch clash: '+str(error)) from error
            updates = [(e,dict(routine_plan_id=plan.id,semester_id=semester_id,
                        course_offering_id=e.course_offering_id,teacher_id=t,room_id=e.room_id,
                        day_of_week=d,slot_number=s.number,start_time=s.start_time,end_time=s.end_time))
                       for e,d,s,t in swaps]
            selected_start = min((fields['slot_number'] for e,fields in updates if e.id in source_ids),default=slot_number)
        else:
            assignments = assignment_map(session)
            def spans(length,earliest):
                for number in sorted(n for n in slot_map if n>=earliest):
                    candidate = [slot_map.get(number+i) for i in range(length)]
                    if not valid_session_slots(candidate,short_break,lunch_start,lunch_end):
                        continue
                    yield candidate
            candidates = list(spans(offering.consecutive_slots,1))
            if not candidates:
                raise ValueError('Batch clash: no complete teaching block fits on this day.')
            anchor = slot_number
            if hit:
                anchor = min(e.slot_number for e in _class_entries(session,hit,short_break,lunch_start,lunch_end))
            # Dropping at the last morning/day slot means the pointer may be
            # over the end of a complete block. Fit it backwards at day end;
            # lunch is a permitted pause and does not change the start slot.
            incoming_span = next((c for c in candidates if c[0].number == anchor),None)
            if incoming_span is None:
                incoming_span = next((c for c in reversed(candidates)
                                      if c[0].number <= anchor <= c[-1].number),None)
            if incoming_span is None:
                incoming_span = next((c for c in candidates if c[0].number>=anchor),candidates[-1])
            anchor = incoming_span[0].number
            # Rooms remain descriptive for this manual workflow: prefer a free
            # suitable room, but a room reservation never rejects a shelf drag.
            room_id = source[0].room_id if source else None
            if not source:
                rooms = [r for r in session.scalars(select(Room).where(
                    (Room.department_id==plan.department_id) | Room.department_id.is_(None)).order_by(Room.id)).all()
                    if room_supports_course(r,course.course_category)]
                rooms.sort(key=lambda r:(course.course_category == 'Lab' and r.room_type != 'Lab',r.id))
                busy = set(session.scalars(select(RoutineEntry.room_id).where(
                    RoutineEntry.day_of_week==day,RoutineEntry.start_time<incoming_span[-1].end_time,
                    RoutineEntry.end_time>incoming_span[0].start_time)).all())
                room = next((r for r in rooms if r.id not in busy),rooms[0] if rooms else None)
                room_id = room.id if room else None
            timeline = [(anchor,0,source,True)]
            seen = set(source_ids)
            for entry in sorted(rows,key=lambda e:e.slot_number):
                if entry.id in seen or entry.day_of_week!=day:
                    continue
                block = _class_entries(session,entry,short_break,lunch_start,lunch_end)
                seen.update(e.id for e in block)
                timeline.append((min(e.slot_number for e in block),1,block,False))
            updates, cursor = [], 1
            for at,_priority,block,incoming in sorted(timeline,key=lambda item:item[:2]):
                block = sorted(block,key=lambda e:e.slot_number)
                length = offering.consecutive_slots if incoming else len(block)
                destination = next(spans(length,max(at,cursor)),None)
                if destination is None:
                    raise ValueError('Batch clash: these classes cannot all fit on this day. No changes were saved.')
                assigned = teacher.id if incoming else assigned_teacher(block[0],assignments)
                block_room = room_id if incoming else block[0].room_id
                changed = (incoming or [e.slot_number for e in block]!=[s.number for s in destination]
                           or any(e.start_time!=s.start_time or e.end_time!=s.end_time for e,s in zip(block,destination)))
                if changed:
                    _check_other_batch_conflicts(session,plan.id,assigned,block_room,day,destination,check_rooms=False)
                    for index,s in enumerate(destination):
                        entry = block[index] if index<len(block) else None
                        updates.append((entry,dict(routine_plan_id=plan.id,semester_id=semester_id,
                            course_offering_id=offering.id if incoming else block[0].course_offering_id,
                            teacher_id=assigned,room_id=block_room,day_of_week=day,slot_number=s.number,
                            start_time=s.start_time,end_time=s.end_time)))
                if incoming:
                    selected_start = destination[0].number
                cursor = destination[-1].number+1
        if dry_run:
            return {'consecutive_slots':offering.consecutive_slots,'starting_slot_number':selected_start}
        largest = max((e.slot_number for e in rows),default=0)
        for index,(entry,_fields) in enumerate(updates):
            if entry is not None:
                entry.slot_number = max(10000,largest+1)+index
        session.flush()
        selected_entries = list(source)
        for entry,fields in updates:
            if entry is None:
                entry = RoutineEntry(**fields)
                session.add(entry)
                if fields['course_offering_id']==offering.id:
                    selected_entries.append(entry)
            else:
                for key,value in fields.items():
                    setattr(entry,key,value)
        plan.updated_at = datetime.now()
        session.flush()
        ids = [e.id for e in selected_entries]
        session.commit()
        return ids
