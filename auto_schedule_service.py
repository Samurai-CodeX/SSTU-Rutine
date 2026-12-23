import logging
from datetime import time
from typing import Any, Dict, List, Optional, Set, Tuple

from ortools.sat.python import cp_model
from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError

from database import SessionLocal
from models import (
    Course,
    CourseOffering,
    Room,
    RoutineEntry,
    RoutinePlan,
    Semester,
    Teacher,
)
from routine_entry_service import _offering_sessions, _timing
from schedule_service import get_working_days, valid_session_slots
from teacher_auth import require_admin
from room_service import room_supports_course

logger = logging.getLogger(__name__)


def _pending_summary(sessions):
    grouped = {}
    for item in sessions:
        reason = item.get('reason', 'No conflict-free allocation fits alongside the other required sessions.')
        key = (item['offering_id'],reason)
        count, label = grouped.get(key,(0,f"{item['course_code']} — {item.get('course_title',item['category'])}"))
        grouped[key] = count + 1,label
    return '\n'.join(f'{label}: {count} pending. {reason}' for (_offering,reason),(count,label) in grouped.items())


def calculate_default_sessions_and_consec(course: Course) -> Tuple[int, int]:
    """
    Returns (weekly_sessions, consecutive_slots) based on course credits and category.
    - Theory: consecutive_slots = 1, weekly_sessions = round(credits)
      (e.g., 2.0 cr = 2 classes/week, 3.0 cr = 3 classes/week)
    - Lab: consecutive_slots = 2 (pasha pashi 2 slot on same day),
      weekly_sessions = max(1, round(credits / 1.5))
      (e.g., 1.0 or 1.5 cr = 1 lab session of 2 consecutive slots/week)
    """
    cr = float(course.credits)
    if course.course_category == "Lab":
        consec = 2
        weekly = max(1, int(round(cr / 1.5)))
    else:
        consec = 1
        #Theory: 3 credit -> 3 slots/week, 2 credit -> 2 slots/week
        if cr >= 3.0:
            weekly = 3
        elif cr >= 2.0:
            weekly = 2
        else:
            weekly = 1
    return weekly, consec


def ensure_semester_course_offerings(
    session, semester_id: int, department_id: int
) -> List[CourseOffering]:
    """Return only explicitly saved offerings for this exact semester.

    Never infer ownership from another batch, course-code text, teacher order,
    or credit defaults. Those choices belong to the Course Offerings editor.
    """
    from models import Batch
    from course_offering_service import validate_session_requirements
    require_admin()
    semester = session.get(Semester,semester_id)
    batch = session.get(Batch,semester.batch_id) if semester else None
    if batch is None or batch.department_id!=department_id:
        raise ValueError('The routine Batch/Semester does not belong to this Department.')
    offerings = list(session.scalars(select(CourseOffering).where(
        CourseOffering.semester_id==semester_id).order_by(CourseOffering.id)).all())
    for offering in offerings:
        course = session.get(Course,offering.course_id)
        teacher = session.get(Teacher,offering.teacher_id)
        if course is None or course.department_id!=department_id or teacher is None:
            raise ValueError('A saved Course Offering has an invalid Course or Teacher. Correct it before generating.')
        validate_session_requirements(offering.weekly_sessions,offering.consecutive_slots)
    return offerings


def auto_schedule_routine_plan(
    plan_id: int,
    clear_existing: bool = True,
) -> Dict[str, Any]:
    """
    Automatically allocates all course offering sessions into schedule slots
    for a routine plan using Google OR-Tools CP-SAT constraint programming.

    Ensures:
    - Only saved offerings for this exact batch/semester are included.
    - Every class retains its offering's assigned teacher.
    - Zero batch conflicts (max 1 class per slot for this batch).
    - Zero teacher conflicts across all routines.
    - Zero room conflicts across all routines.
    - Every generated session has a suitable, available room.
    - Consecutive teaching sessions stay together, with a pause across lunch allowed.
    - Fair distribution across working days.
    """
    require_admin()
    with SessionLocal() as session:
        session.execute(text('BEGIN IMMEDIATE'))
        result = _schedule_plan_group(session,[session.get(RoutinePlan,plan_id)],clear_existing=clear_existing)
        if result['success']:
            session.commit()
        return result


def _schedule_plan_group(session, plans, *, clear_existing=True, require_complete=False, department_scope=None):
    """One CP-SAT model and transaction for one or several batch grids.

    The caller owns commit/rollback, including creation of new Draft plans.
    """
    working_days = get_working_days(session)
    if not plans or any(plan is None for plan in plans):
        raise ValueError('Routine plan not found.')
    if any(plan.status != 'Draft' for plan in plans):
        raise ValueError('Only Draft routines can be auto-scheduled.')
    if any(plan.semester_id is None for plan in plans):
        raise ValueError('Assign a Batch/Semester to every routine before scheduling.')
    from routine_plan_service import validate_plan_semester
    batches = {plan.id: validate_plan_semester(session,plan.department_id,plan.semester_id).batch_id for plan in plans}
    if len(set(batches.values())) != len(plans):
        raise ValueError('Select exactly one current semester/routine per running batch.')
    plan_map = {plan.id: plan for plan in plans}
    slots, short_break, lunch_start, lunch_end = _timing(session)
    if not slots:
        raise ValueError('No slots configured in Schedule Settings.')
    slot_numbers = [slot.number for slot in slots]
    slot_map = {slot.number: slot for slot in slots}
    def is_valid_start_slot(start_slot, consec):
        return valid_session_slots([slot_map.get(start_slot+i) for i in range(consec)],
                                   short_break,lunch_start,lunch_end)

    from offering_assignment_service import assignment_map, assigned_teacher
    from routine_conflicts import plan_batch_ids, resource_plan_ids
    assignments = assignment_map(session)
    all_batches = plan_batch_ids(session)
    external_scope = resource_plan_ids()
    if department_scope is not None:
        # The checked running batches replace this department's previous scope
        # only if the complete generation commits successfully.
        external_scope = external_scope.where(RoutinePlan.department_id!=department_scope)
    other_entries = list(session.scalars(select(RoutineEntry).where(
        RoutineEntry.routine_plan_id.in_(external_scope),RoutineEntry.routine_plan_id.not_in(plan_map))).all())
    offerings, current_entries, fixed_entries = [], [], []
    offering_plans, saved_sessions, fixed_blocks, rooms_by_plan = {}, {}, {}, {}
    for plan in plans:
        offered = ensure_semester_course_offerings(session,plan.semester_id,plan.department_id)
        if not offered:
            return {'success':False,'placed_sessions':0,'total_sessions':0,'unassigned':[],
                    'message':f'"{plan.name}" has no saved Course Offerings. Add its current semester offerings first.'}
        offerings.extend(offered)
        offering_plans.update({offering.id:plan for offering in offered})
        current = list(session.scalars(select(RoutineEntry).where(RoutineEntry.routine_plan_id==plan.id)).all())
        current_entries.extend(current)
        fixed = [] if clear_existing else current
        fixed_entries.extend(fixed)
        for offering in offered:
            blocks = _offering_sessions(session,plan.id,offering.id,short_break,lunch_start,lunch_end)
            if not clear_existing and len(blocks)>offering.weekly_sessions:
                raise ValueError('A saved offering exceeds its weekly requirement. Resolve its sessions first.')
            saved_sessions[offering.id] = 0 if clear_existing else len(blocks)
            fixed_blocks[offering.id] = [] if clear_existing else blocks
        offered_ids = {offering.id for offering in offered}
        for entry in fixed:
            slot = slot_map.get(entry.slot_number)
            if (entry.course_offering_id not in offered_ids or entry.semester_id!=plan.semester_id
                    or entry.teacher_id!=assigned_teacher(entry,assignments)
                    or entry.day_of_week not in working_days or slot is None
                    or (entry.start_time,entry.end_time)!=(slot.start_time,slot.end_time)):
                raise ValueError('A saved class no longer matches its offering or Schedule Settings. Resolve it before adding sessions.')
        rooms_by_plan[plan.id] = list(session.scalars(select(Room).where(
            (Room.department_id==plan.department_id) | Room.department_id.is_(None))).all())

    # External reservations retain the existing alternative-plan scope for each batch.
    teacher_busy = {(plan.id,assigned_teacher(entry,assignments),entry.day_of_week,slot.number)
        for plan in plans for entry in other_entries for slot in slots
        if all_batches.get(entry.routine_plan_id)!=batches[plan.id]
        and entry.start_time<slot.end_time and entry.end_time>slot.start_time}
    room_busy = {(plan.id,entry.room_id,entry.day_of_week,slot.number)
        for plan in plans for entry in other_entries for slot in slots
        if entry.room_id is not None and all_batches.get(entry.routine_plan_id)!=batches[plan.id]
        and entry.start_time<slot.end_time and entry.end_time>slot.start_time}
    for entry in fixed_entries:
        if ((entry.routine_plan_id,entry.teacher_id,entry.day_of_week,entry.slot_number) in teacher_busy
            or (entry.room_id is not None and (entry.routine_plan_id,entry.room_id,entry.day_of_week,entry.slot_number) in room_busy)):
            raise ValueError('A saved class conflicts with another batch\'s teacher or room booking. Resolve it before adding sessions.')
        for other in fixed_entries:
            if (other.id!=entry.id and other.day_of_week==entry.day_of_week
                and other.start_time<entry.end_time and other.end_time>entry.start_time
                and (other.routine_plan_id==entry.routine_plan_id or other.teacher_id==entry.teacher_id
                     or (entry.room_id is not None and other.room_id==entry.room_id))):
                raise ValueError('The selected routines already contain conflicting fixed classes.')
    # Fixed classes reserve their teaching slots; lunch itself is not reserved.
    for plan in plans:
        for entry in fixed_entries:
            for slot in slots:
                if entry.start_time<slot.end_time and entry.end_time>slot.start_time:
                    teacher_busy.add((plan.id,entry.teacher_id,entry.day_of_week,slot.number))
                    if entry.room_id is not None:
                        room_busy.add((plan.id,entry.room_id,entry.day_of_week,slot.number))
    fixed_slots = {(entry.routine_plan_id,entry.day_of_week,entry.slot_number) for entry in fixed_entries}
    all_rooms = {room.id:room for rooms in rooms_by_plan.values() for room in rooms}
    dedicated_labs = {room.id for room in all_rooms.values() if room.room_type=='Lab'}
    idle_bookings = {(assigned_teacher(entry,assignments),entry.day_of_week,slot.number)
        for entry in other_entries for slot in slots
        if all_batches.get(entry.routine_plan_id) not in set(batches.values())
        and entry.start_time<slot.end_time and entry.end_time>slot.start_time}
    idle_bookings.update((entry.teacher_id,entry.day_of_week,entry.slot_number) for entry in fixed_entries)

    # Deconstruct offerings into individual session requirements
    sessions_to_schedule = []
    for o in offerings:
        course = session.get(Course, o.course_id)
        teacher = session.get(Teacher, o.teacher_id)
        if not course or not teacher:
            continue

        consec = o.consecutive_slots
        for session_num in range(o.weekly_sessions - saved_sessions[o.id]):
            sessions_to_schedule.append({
                "session_id": len(sessions_to_schedule),
                "offering_id": o.id,
                "plan_id": offering_plans[o.id].id,
                "semester_id": offering_plans[o.id].semester_id,
                "course_id": course.id,
                "course_code": course.display_code or course.full_code,
                "course_title": course.title,
                "category": course.course_category,
                "teacher_id": teacher.id,
                "consecutive": consec,
            })

    total_sessions = sum(o.weekly_sessions for o in offerings)
    fixed_count = sum(saved_sessions.values())
    if not sessions_to_schedule:
        return {
            "success": True,
            "placed_sessions": fixed_count,
            "total_sessions": total_sessions,
            "unassigned": [],
            "message": f'All {fixed_count} required sessions are already scheduled; saved classes were preserved.',
        }

    # Build CP-SAT Model
    model = cp_model.CpModel()

    placed_vars = {}
    cand_vars = {}

    for item in sessions_to_schedule:
        s_idx = item["session_id"]
        consec = item["consecutive"]
        category = item["category"]
        teacher_id = item["teacher_id"]

        placed_vars[s_idx] = model.NewBoolVar(f"placed_{s_idx}")

        # An unavailable room is a real constraint, not an invitation to
        # create a roomless class and claim that all sessions were placed.
        cand_rooms = [room.id for room in rooms_by_plan[item['plan_id']] if room_supports_course(room,category)]

        cand_list = []

        for day in working_days:
            for start_slot in slot_numbers:
                if not is_valid_start_slot(start_slot, consec):
                    continue
                if any((item['plan_id'], day, start_slot + k) in fixed_slots for k in range(consec)):
                    continue

                # Check external teacher conflict
                has_teacher_conflict = any(
                    (item['plan_id'], teacher_id, day, start_slot + k) in teacher_busy
                    for k in range(consec)
                )
                if has_teacher_conflict:
                    continue

                for r_id in cand_rooms:
                    if r_id is not None:
                        has_room_conflict = any(
                            (item['plan_id'], r_id, day, start_slot + k) in room_busy
                            for k in range(consec)
                        )
                        if has_room_conflict:
                            continue

                    v = model.NewBoolVar(
                        f"c_{s_idx}_{day}_{start_slot}_{r_id}"
                    )
                    cand_vars[(s_idx, day, start_slot, r_id)] = v
                    cand_list.append(v)

        if cand_list:
            model.Add(sum(cand_list) == placed_vars[s_idx])
        else:
            model.Add(placed_vars[s_idx] == 0)
            if not cand_rooms:
                kind = 'Classroom or Lab' if category == 'Lab' else 'teaching'
                item['reason'] = (f'No {kind} room is configured for this department. '
                                  'Configure a suitable room in Academic Data → Rooms.')
            elif not any(is_valid_start_slot(number,consec) for number in slot_numbers):
                item['reason'] = f'No complete {consec}-slot teaching block fits within the saved day timing.'
            else:
                item['reason'] = 'No complete block has a free teacher, suitable room and batch slot.'

    # Each batch has its own grid, while teachers and rooms are shared.
    for plan in plans:
        for day in working_days:
            for slot_num in slot_numbers:
                occupants = [v for (idx,d,start,_room),v in cand_vars.items()
                    if sessions_to_schedule[idx]['plan_id']==plan.id and d==day
                    and start<=slot_num<start+sessions_to_schedule[idx]['consecutive']]
                if occupants:
                    model.Add(sum(occupants)<=1)

    # Teacher constraint: Teacher cannot teach 2 classes at once
    unique_teachers = set(s["teacher_id"] for s in sessions_to_schedule)
    for t_id in unique_teachers:
        for day in working_days:
            for slot_num in slot_numbers:
                t_occupants = []
                for (s_idx, d, start_slot, _r), v in cand_vars.items():
                    if (
                        sessions_to_schedule[s_idx]["teacher_id"] == t_id
                        and d == day
                    ):
                        consec = sessions_to_schedule[s_idx]["consecutive"]
                        if start_slot <= slot_num < start_slot + consec:
                            t_occupants.append(v)
                if t_occupants:
                    model.Add(sum(t_occupants) <= 1)

    # Room constraint: Room cannot host 2 classes at once
    for r_id in all_rooms:
        for day in working_days:
            for slot_num in slot_numbers:
                r_occupants = []
                for (s_idx, d, start_slot, room_id), v in cand_vars.items():
                    if room_id == r_id and d == day:
                        consec = sessions_to_schedule[s_idx]["consecutive"]
                        if start_slot <= slot_num < start_slot + consec:
                            r_occupants.append(v)
                if r_occupants:
                    model.Add(sum(r_occupants) <= 1)

    # Fair distribution constraints:
    # 1. Course offerings with <= 5 weekly sessions get at most 1 session per day
    offering_ids = set(s["offering_id"] for s in sessions_to_schedule)
    offering_requirements = {o.id:o.weekly_sessions for o in offerings}
    for off_id in offering_ids:
        if offering_requirements[off_id] <= len(working_days):
            for day in working_days:
                day_sessions = [
                    v for (s_idx, d, _start_slot, _r), v in cand_vars.items()
                    if sessions_to_schedule[s_idx]["offering_id"] == off_id and d == day
                ]
                if day_sessions:
                    already = sum(block['day'] == day for block in fixed_blocks[off_id])
                    model.Add(sum(day_sessions) <= max(0, 1 - already))

    # Keep the existing lab distribution rule per batch, not per department.
    for plan in plans:
        lab_offerings = {offering.id for offering in offerings if offering_plans[offering.id].id==plan.id
                         and session.get(Course,offering.course_id).course_category=='Lab'}
        if sum(offering.weekly_sessions for offering in offerings if offering.id in lab_offerings)<=len(working_days):
            for day in working_days:
                variables = [v for (idx,d,_start,_room),v in cand_vars.items()
                    if d==day and sessions_to_schedule[idx]['offering_id'] in lab_offerings]
                if variables:
                    already = sum(block['day']==day for off_id in lab_offerings for block in fixed_blocks[off_id])
                    model.Add(sum(variables)<=max(0,1-already))

    # Soft preferences:
    # Spread sessions of the same course offering across different days
    offering_day_penalties = []
    for off_id in offering_ids:
        for day in working_days:
            day_sessions = []
            for (s_idx, d, _start_slot, _r), v in cand_vars.items():
                if (
                    sessions_to_schedule[s_idx]["offering_id"] == off_id
                    and d == day
                ):
                    day_sessions.append(v)
            if len(day_sessions) > 1:
                excess = model.NewIntVar(
                    0, len(day_sessions), f"excess_{off_id}_{day}"
                )
                model.Add(excess >= sum(day_sessions) - 1)
                offering_day_penalties.append(excess)

    # Prefer compact days without letting appearance displace a class.
    idle_slots = []
    teacher_idle_slots = []

    def count_idle(occupied, name, penalties):
        for index in range(1, len(occupied) - 1):
            before = model.NewBoolVar(f'before_{name}_{index}')
            after = model.NewBoolVar(f'after_{name}_{index}')
            gap = model.NewBoolVar(f'gap_{name}_{index}')
            model.AddMaxEquality(before, occupied[:index])
            model.AddMaxEquality(after, occupied[index + 1:])
            model.Add(gap >= before + after - occupied[index] - 1)
            penalties.append(gap)

    for day in working_days:
        for plan in plans:
            occupied = []
            for number in slot_numbers:
                used = model.NewBoolVar(f'used_{plan.id}_{day}_{number}')
                covering = [v for (idx,d,start,_room),v in cand_vars.items()
                    if d==day and sessions_to_schedule[idx]['plan_id']==plan.id
                    and start<=number<start+sessions_to_schedule[idx]['consecutive']]
                model.Add(used==sum(covering)+int((plan.id,day,number) in fixed_slots))
                occupied.append(used)
            count_idle(occupied,f'batch_{plan.id}_{day}',idle_slots)
        for teacher_id in unique_teachers:
            occupied = []
            for number in slot_numbers:
                used = model.NewBoolVar(f'teacher_used_{teacher_id}_{day}_{number}')
                covering = [v for (idx,d,start,_room),v in cand_vars.items()
                    if d==day and sessions_to_schedule[idx]['teacher_id']==teacher_id
                    and start<=number<start+sessions_to_schedule[idx]['consecutive']]
                booked = (teacher_id,day,number) in idle_bookings
                model.Add(used==sum(covering)+int(booked))
                occupied.append(used)
            count_idle(occupied,f'teacher_{teacher_id}_{day}',teacher_idle_slots)
    early_cost = sum((start - 1) * v for (_idx,_day,start,_room),v in cand_vars.items())
    # Shared classrooms are valid for labs. Prefer a dedicated lab when it
    # is available, without ever dropping a session just to obtain one.
    shared_lab_cost = sum(v for (idx,_day,_start,room),v in cand_vars.items()
                          if sessions_to_schedule[idx]['category']=='Lab' and room not in dedicated_labs)
    preference_bound = (15 * total_sessions + 3 * len(idle_slots) + 2 * len(teacher_idle_slots)
                        + (max(slot_numbers)+1) * len(sessions_to_schedule))
    obj_expr = (sum(placed_vars.values()) * (preference_bound + 1)
                - 15 * sum(offering_day_penalties) - 3 * sum(idle_slots)
                - 2 * sum(teacher_idle_slots) - early_cost - shared_lab_cost)

    model.Maximize(obj_expr)

    # Solve
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = 15.0 if len(plans)>1 else 8.0
    status = solver.Solve(model)

    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return {
            "success": False,
            "placed_sessions": 0,
            "total_sessions": total_sessions,
            "message": ("No feasible result was found within the scheduling search limit. "
                        "Check teacher, room and batch availability and retry. No routines were changed."),
        }

    placed_count = fixed_count + sum(solver.Value(v) for v in placed_vars.values())

    new_entries: List[RoutineEntry] = []
    unassigned_sessions: List[Dict[str, Any]] = []

    for s_idx, item in enumerate(sessions_to_schedule):
        if not solver.Value(placed_vars[s_idx]):
            unassigned_sessions.append(item)
            continue

        chosen = None
        for key, v in cand_vars.items():
            if key[0] == s_idx and solver.Value(v):
                chosen = key
                break

        if chosen is None:
            unassigned_sessions.append(item)
            continue

        _, day, start_slot, room_id = chosen
        consec = item["consecutive"]

        for k in range(consec):
            slot_obj = slot_map[start_slot + k]
            new_entries.append(
                RoutineEntry(
                    routine_plan_id=item["plan_id"],
                    semester_id=item["semester_id"],
                    course_offering_id=item["offering_id"],
                    teacher_id=item["teacher_id"],
                    room_id=room_id,
                    day_of_week=day,
                    slot_number=slot_obj.number,
                    start_time=slot_obj.start_time,
                    end_time=slot_obj.end_time,
                )
            )

    per_plan = [{
        'plan_id':plan.id,'name':plan.name,
        'total_sessions':sum(offering.weekly_sessions for offering in offerings if offering_plans[offering.id].id==plan.id),
        'placed_sessions':sum(saved_sessions[offering.id] for offering in offerings if offering_plans[offering.id].id==plan.id)
            +sum(solver.Value(placed_vars[item['session_id']]) for item in sessions_to_schedule if item['plan_id']==plan.id),
    } for plan in plans]
    if require_complete and placed_count!=total_sessions:
        return {'success':False,'placed_sessions':placed_count,'total_sessions':total_sessions,
                'unassigned':unassigned_sessions,'per_plan':per_plan,
                'message':'Not all running batches could be scheduled. No routines were changed.\n\n'+_pending_summary(unassigned_sessions)}

    if placed_count == 0:
        return {
            'success': False,
            'placed_sessions': 0,
            'total_sessions': total_sessions,
            'unassigned': unassigned_sessions,
            'message': ('No session could be placed with a suitable free teacher, room and teaching block. '
                        'Existing saved classes were left unchanged.\n\n'+_pending_summary(unassigned_sessions)),
        }

    try:
        if clear_existing:
            for old in current_entries:
                session.delete(old)
            session.flush()

        require_admin()  # Recheck the active permission before any generated rows commit.
        session.add_all(new_entries)
        from datetime import datetime
        for plan in plans:
            plan.updated_at = datetime.now()
        session.flush()
    except SQLAlchemyError as error:
        session.rollback()
        raise ValueError(
            f"Failed to save generated schedule to database: {error}"
        )

    unique_courses_placed = len({e.course_offering_id for e in new_entries + fixed_entries})

    msg = (
        f"Scheduled {placed_count} of {total_sessions} sessions "
        f"across {unique_courses_placed} subjects."
    )
    if unassigned_sessions:
        msg += f' {len(unassigned_sessions)} session(s) remain pending.\n\n'+_pending_summary(unassigned_sessions)

    return {
        "success": True,
        "placed_sessions": placed_count,
        "total_sessions": total_sessions,
        "unassigned": unassigned_sessions,
        "message": msg,
        "per_plan": per_plan,
    }
