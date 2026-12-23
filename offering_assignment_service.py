"""Course Offering is the authority for every scheduled class's teacher."""
from datetime import datetime

from sqlalchemy import select, text

from database import SessionLocal
from models import CourseOffering, RoutineEntry, RoutinePlan, Teacher
from teacher_auth import require_admin
from routine_conflicts import plan_batch_ids, resource_plan_ids


def assignment_map(session):
    return {o.id:(o.teacher_id,o.semester_id) for o in session.scalars(select(CourseOffering)).all()}


def assigned_teacher(entry, assignments):
    assigned = assignments.get(entry.course_offering_id)
    if assigned is None or assigned[1]!=entry.semester_id:
        raise ValueError('A scheduled class has a missing or different-semester Course Offering. Resolve it before editing.')
    return assigned[0]


def validate_teacher_changes(session, entries, *, overrides=None):
    """Check new assignments in each plan and against other batches."""
    entries = list(entries)
    assignments = assignment_map(session)
    for offering_id,teacher_id in (overrides or {}).items():
        if offering_id not in assignments:
            raise ValueError('The Course Offering no longer exists.')
        assignments[offering_id] = (teacher_id,assignments[offering_id][1])
    own_plans = {entry.routine_plan_id for entry in entries}
    all_entries = list(session.scalars(select(RoutineEntry).where(
        RoutineEntry.routine_plan_id.in_(resource_plan_ids()) | RoutineEntry.routine_plan_id.in_(own_plans))).all())
    batches = plan_batch_ids(session)
    teachers = {t.id:t for t in session.scalars(select(Teacher)).all()}
    for entry in entries:
        teacher_id = assigned_teacher(entry,assignments)
        if teacher_id not in teachers:
            raise ValueError('The assigned teacher no longer exists.')
        for other in all_entries:
            if other.id==entry.id or other.day_of_week!=entry.day_of_week:
                continue
            if (other.routine_plan_id != entry.routine_plan_id
                    and batches.get(other.routine_plan_id) == batches.get(entry.routine_plan_id)):
                continue
            if (other.start_time<entry.end_time and other.end_time>entry.start_time
                    and assigned_teacher(other,assignments)==teacher_id):
                from routine_entry_service import describe_entry
                raise ValueError(f'Teacher {teachers[teacher_id].code} is already assigned at this time. '
                                 'No changes were saved.\n\n'+describe_entry(session,other))
    return assignments


def sync_plan_teachers(plan_id):
    """Repair legacy Draft teacher IDs atomically, preserving every slot/room."""
    require_admin()
    with SessionLocal() as session:
        session.execute(text('BEGIN IMMEDIATE'))
        plan = session.get(RoutinePlan,plan_id)
        if plan is None or plan.status!='Draft':
            raise ValueError('Return this routine to Draft before syncing its teachers.')
        entries = list(session.scalars(select(RoutineEntry).where(RoutineEntry.routine_plan_id==plan.id)).all())
        assignments = assignment_map(session)
        changed = [e for e in entries if e.teacher_id!=assigned_teacher(e,assignments)]
        validate_teacher_changes(session,changed)
        for entry in changed:
            entry.teacher_id = assigned_teacher(entry,assignments)
        if changed:
            plan.updated_at = datetime.now()
        session.commit()
        return len(changed)
