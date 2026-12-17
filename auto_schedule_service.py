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
from routine_entry_service import _timing
from schedule_service import get_working_days
from teacher_auth import require_admin

logger = logging.getLogger(__name__)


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
    """
    Ensures that this semester has all required course offerings.
    If the semester has no or very few offerings (e.g. user created a new batch or semester
    and hasn't manually added all offerings one by one):
    1. Check if another batch in the same department has offerings for the same semester (year/term).
       If so, copy those course offerings to this semester.
    2. Otherwise, check courses in this department and automatically create offerings for them.
    """
    require_admin()
    current_offerings = list(
        session.scalars(
            select(CourseOffering).where(
                CourseOffering.semester_id == semester_id
            )
        ).all()
    )
    current_course_ids = {o.course_id for o in current_offerings}

    target_semester = session.get(Semester, semester_id)
    if not target_semester:
        return current_offerings

    # 1. Look for matching semester from another batch in the same department
    if len(current_offerings) < 3:
        all_semesters = list(session.scalars(select(Semester)).all())
        matching_semesters = [
            s
            for s in all_semesters
            if s.id != semester_id
            and (
                (
                    s.year_number == target_semester.year_number
                    and s.semester_in_year == target_semester.semester_in_year
                )
                or s.number == target_semester.number
            )
        ]

        for m_sem in matching_semesters:
            m_offerings = list(
                session.scalars(
                    select(CourseOffering).where(
                        CourseOffering.semester_id == m_sem.id
                    )
                ).all()
            )
            if len(m_offerings) > len(current_offerings):
                for mo in m_offerings:
                    if mo.course_id not in current_course_ids:
                        new_offering = CourseOffering(
                            semester_id=semester_id,
                            course_id=mo.course_id,
                            teacher_id=mo.teacher_id,
                            weekly_sessions=mo.weekly_sessions,
                            consecutive_slots=mo.consecutive_slots,
                        )
                        session.add(new_offering)
                        current_course_ids.add(mo.course_id)
                session.flush()

    # 2. Check if any remaining department courses need offerings
    refreshed_offerings = list(
        session.scalars(
            select(CourseOffering).where(
                CourseOffering.semester_id == semester_id
            )
        ).all()
    )
    refreshed_course_ids = {o.course_id for o in refreshed_offerings}

    dept_courses = list(
        session.scalars(
            select(Course).where(Course.department_id == department_id)
        ).all()
    )
    dept_teachers = list(
        session.scalars(
            select(Teacher).where(Teacher.department_id == department_id)
        ).all()
    )
    if not dept_teachers:
        dept_teachers = list(session.scalars(select(Teacher)).all())

    # Try matching course code (e.g. "21" for Year 2 Term 1, "22" for Year 2 Term 2)
    target_year = target_semester.year_number or (
        (target_semester.number + 1) // 2
    )
    target_term = target_semester.semester_in_year or (
        (target_semester.number - 1) % 2 + 1
    )
    prefix_code = f"{target_year}{target_term}"

    matching_courses = [c for c in dept_courses if prefix_code in c.full_code]
    courses_to_use = matching_courses if matching_courses else dept_courses

    if len(refreshed_offerings) < len(courses_to_use):
        for idx, course in enumerate(courses_to_use):
            if course.id not in refreshed_course_ids and dept_teachers:
                teacher = dept_teachers[idx % len(dept_teachers)]
                weekly, consec = calculate_default_sessions_and_consec(course)
                new_offering = CourseOffering(
                    semester_id=semester_id,
                    course_id=course.id,
                    teacher_id=teacher.id,
                    weekly_sessions=weekly,
                    consecutive_slots=consec,
                )
                session.add(new_offering)
                refreshed_course_ids.add(course.id)
        session.flush()

    # Normalize existing offerings to adhere to credit & category rules
    final_offerings = list(
        session.scalars(
            select(CourseOffering).where(
                CourseOffering.semester_id == semester_id
            )
        ).all()
    )
    for o in final_offerings:
        course = session.get(Course, o.course_id)
        if course:
            exp_w, exp_c = calculate_default_sessions_and_consec(course)
            if course.course_category == "Lab" and (o.consecutive_slots != 2 or o.weekly_sessions != exp_w):
                o.consecutive_slots = 2
                o.weekly_sessions = exp_w
            elif course.course_category != "Lab" and (o.consecutive_slots != 1 or o.weekly_sessions != exp_w):
                o.consecutive_slots = 1
                o.weekly_sessions = exp_w
    session.flush()

    return final_offerings


def auto_schedule_routine_plan(
    plan_id: int,
    clear_existing: bool = True,
) -> Dict[str, Any]:
    """
    Automatically allocates all course offering sessions into schedule slots
    for a routine plan using Google OR-Tools CP-SAT constraint programming.

    Ensures:
    - ALL courses for this batch and semester are included.
    - Zero batch conflicts (max 1 class per slot for this batch).
    - Zero teacher conflicts across all routines.
    - Zero room conflicts across all routines.
    - Room availability does NOT block scheduling: if rooms are limited, slots are still assigned!
    - Consecutive slot sessions stay together without crossing lunch break.
    - Fair distribution across working days.
    """
    require_admin()
    with SessionLocal() as session:
        session.execute(text("BEGIN IMMEDIATE"))
        working_days = get_working_days(session)
        plan = session.get(RoutinePlan, plan_id)
        if plan is None:
            raise ValueError("Routine plan not found.")

        if plan.status != "Draft":
            raise ValueError("Only Draft routines can be auto-scheduled.")

        if plan.semester_id is None:
            raise ValueError(
                "This routine does not have an assigned Batch/Semester."
            )

        slots, short_break, lunch_start, lunch_end = _timing(session)
        if not slots:
            raise ValueError("No slots configured in Schedule Settings.")

        slot_numbers = [s.number for s in slots]
        slot_map = {s.number: s for s in slots}

        # Determine slot just before lunch
        lunch_slot_before = None
        for s in slots:
            if s.end_time <= lunch_start:
                lunch_slot_before = s.number

        def is_valid_start_slot(start_slot: int, consec: int) -> bool:
            end_slot = start_slot + consec - 1
            if end_slot > len(slots):
                return False
            if lunch_slot_before is not None:
                if start_slot <= lunch_slot_before < end_slot:
                    return False
            return True

        # Ensure that ALL courses for this batch/semester are present in offerings
        offerings = ensure_semester_course_offerings(
            session, plan.semester_id, plan.department_id
        )

        if not offerings:
            return {
                "success": False,
                "placed_sessions": 0,
                "total_sessions": 0,
                "message": "No course offerings found for this semester.",
            }

        # Existing entries in this plan
        current_entries = list(
            session.scalars(
                select(RoutineEntry).where(
                    RoutineEntry.routine_plan_id == plan.id
                )
            ).all()
        )

        # Other routines' conflicts to respect
        other_entries = list(
            session.scalars(
                select(RoutineEntry).where(
                    RoutineEntry.routine_plan_id != plan.id
                )
            ).all()
        )

        teacher_busy: Set[Tuple[int, str, int]] = {
            (e.teacher_id, e.day_of_week, e.slot_number)
            for e in other_entries
        }
        room_busy: Set[Tuple[int, str, int]] = {
            (e.room_id, e.day_of_week, e.slot_number)
            for e in other_entries
            if e.room_id is not None
        }

        # Available rooms
        rooms = list(
            session.scalars(
                select(Room).where(
                    Room.department_id.in_([None, plan.department_id])
                )
            ).all()
        )
        theory_rooms = [r.id for r in rooms if r.room_type != "Lab"]
        lab_rooms = [r.id for r in rooms if r.room_type == "Lab"]

        # Deconstruct offerings into individual session requirements
        sessions_to_schedule = []
        for o in offerings:
            course = session.get(Course, o.course_id)
            teacher = session.get(Teacher, o.teacher_id)
            if not course or not teacher:
                continue

            if course.course_category == "Lab":
                consec = 2
            else:
                consec = 1
            for session_num in range(o.weekly_sessions):
                sessions_to_schedule.append({
                    "session_id": len(sessions_to_schedule),
                    "offering_id": o.id,
                    "course_id": course.id,
                    "course_code": course.display_code or course.full_code,
                    "category": course.course_category,
                    "teacher_id": teacher.id,
                    "consecutive": consec,
                })

        total_sessions = len(sessions_to_schedule)
        if total_sessions == 0:
            return {
                "success": False,
                "placed_sessions": 0,
                "total_sessions": 0,
                "message": "No valid courses or teachers found to schedule.",
            }

        # Build CP-SAT Model
        model = cp_model.CpModel()

        placed_vars = {}
        cand_vars = {}
        room_assigned_vars = []

        for item in sessions_to_schedule:
            s_idx = item["session_id"]
            consec = item["consecutive"]
            category = item["category"]
            teacher_id = item["teacher_id"]

            placed_vars[s_idx] = model.NewBoolVar(f"placed_{s_idx}")

            # CRITICAL: Always include None so that lack of free rooms NEVER blocks scheduling!
            if category == "Lab":
                cand_rooms = (
                    lab_rooms + [None] if lab_rooms else [None]
                )
            else:
                cand_rooms = (
                    theory_rooms + [None] if theory_rooms else [None]
                )

            cand_list = []

            for day in working_days:
                for start_slot in slot_numbers:
                    if not is_valid_start_slot(start_slot, consec):
                        continue

                    # Check external teacher conflict
                    has_teacher_conflict = any(
                        (teacher_id, day, start_slot + k) in teacher_busy
                        for k in range(consec)
                    )
                    if has_teacher_conflict:
                        continue

                    for r_id in cand_rooms:
                        if r_id is not None:
                            has_room_conflict = any(
                                (r_id, day, start_slot + k) in room_busy
                                for k in range(consec)
                            )
                            if has_room_conflict:
                                continue

                        v = model.NewBoolVar(
                            f"c_{s_idx}_{day}_{start_slot}_{r_id}"
                        )
                        cand_vars[(s_idx, day, start_slot, r_id)] = v
                        cand_list.append(v)

                        if r_id is not None:
                            room_assigned_vars.append(v)

            if cand_list:
                model.Add(sum(cand_list) == placed_vars[s_idx])
            else:
                model.Add(placed_vars[s_idx] == 0)

        # Batch constraint: At most one class per slot for this batch
        for day in working_days:
            for slot_num in slot_numbers:
                occupants = []
                for (s_idx, d, start_slot, _r), v in cand_vars.items():
                    consec = sessions_to_schedule[s_idx]["consecutive"]
                    if d == day and start_slot <= slot_num < start_slot + consec:
                        occupants.append(v)
                if occupants:
                    model.Add(sum(occupants) <= 1)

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
        for r_id in theory_rooms + lab_rooms:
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
        for off_id in offering_ids:
            off_sessions = [s for s in sessions_to_schedule if s["offering_id"] == off_id]
            if len(off_sessions) <= len(working_days):
                for day in working_days:
                    day_sessions = [
                        v for (s_idx, d, _start_slot, _r), v in cand_vars.items()
                        if sessions_to_schedule[s_idx]["offering_id"] == off_id and d == day
                    ]
                    if len(day_sessions) > 1:
                        model.Add(sum(day_sessions) <= 1)

        # 2. Maximum 1 Lab class per day for this batch if total labs <= len(working_days)
        lab_sessions = [s for s in sessions_to_schedule if s["category"] == "Lab"]
        if len(lab_sessions) <= len(working_days):
            for day in working_days:
                day_lab_vars = [
                    v for (s_idx, d, _start_slot, _r), v in cand_vars.items()
                    if sessions_to_schedule[s_idx]["category"] == "Lab" and d == day
                ]
                if len(day_lab_vars) > 1:
                    model.Add(sum(day_lab_vars) <= 1)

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

        # Objective:
        # Maximize placed sessions heavily (1000 pts per session)
        # Prefer assigning an actual room if available (5 pts)
        # Minimize stacking same course on same day (-15 pts)
        obj_expr = sum(placed_vars.values()) * 1000
        if room_assigned_vars:
            obj_expr += sum(room_assigned_vars) * 5
        if offering_day_penalties:
            obj_expr -= sum(offering_day_penalties) * 15

        model.Maximize(obj_expr)

        # Solve
        solver = cp_model.CpSolver()
        solver.parameters.max_time_in_seconds = 8.0
        status = solver.Solve(model)

        if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            return {
                "success": False,
                "placed_sessions": 0,
                "total_sessions": total_sessions,
                "message": "Could not find a feasible schedule due to tight constraints.",
            }

        placed_count = sum(solver.Value(v) for v in placed_vars.values())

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
                        routine_plan_id=plan.id,
                        semester_id=plan.semester_id,
                        course_offering_id=item["offering_id"],
                        teacher_id=item["teacher_id"],
                        room_id=room_id,
                        day_of_week=day,
                        slot_number=slot_obj.number,
                        start_time=slot_obj.start_time,
                        end_time=slot_obj.end_time,
                    )
                )

        try:
            if clear_existing:
                for old in current_entries:
                    session.delete(old)
                session.flush()

            session.add_all(new_entries)
            session.commit()
        except SQLAlchemyError as error:
            session.rollback()
            raise ValueError(
                f"Failed to save generated schedule to database: {error}"
            )

        unique_courses_placed = len(
            set(e.course_offering_id for e in new_entries)
        )

        msg = (
            f"Successfully auto-scheduled {placed_count} of {total_sessions} sessions "
            f"across {unique_courses_placed} subjects."
        )

        return {
            "success": True,
            "placed_sessions": placed_count,
            "total_sessions": total_sessions,
            "unassigned": unassigned_sessions,
            "message": msg,
        }
