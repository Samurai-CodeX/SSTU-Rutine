"""Shared cross-batch scope for the weekly routines using the same resources."""
from sqlalchemy import or_, select

from models import BatchScheduleTarget, DepartmentScheduleConfig, RoutinePlan, Semester


def resource_plan_ids():
    """Opt-in department scopes use only explicitly chosen running routines.

    Departments that never configured joint scheduling retain the historical
    reservation scope. Saved alternatives remain available through navigation.
    """
    return (select(RoutinePlan.id).join(Semester,Semester.id==RoutinePlan.semester_id)
            .outerjoin(DepartmentScheduleConfig,DepartmentScheduleConfig.department_id==RoutinePlan.department_id)
            .outerjoin(BatchScheduleTarget,BatchScheduleTarget.batch_id==Semester.batch_id)
            .where(or_(DepartmentScheduleConfig.department_id.is_(None),
                       BatchScheduleTarget.routine_plan_id==RoutinePlan.id)))


def get_resource_plan_ids(session=None):
    if session is None:
        from database import SessionLocal
        with SessionLocal() as session:
            return get_resource_plan_ids(session)
    return set(session.scalars(resource_plan_ids()).all())


def competing_plan_ids(session, plan):
    """Other batches compete for teachers/rooms, regardless of admission session.

    Other plans of this batch are alternative semester/layout records. The open
    plan enforces its own one-class-per-slot rule separately.
    """
    semester = session.get(Semester, plan.semester_id)
    if semester is None:
        raise ValueError('The routine Batch/Semester is invalid.')
    return select(RoutinePlan.id).join(
        Semester, Semester.id == RoutinePlan.semester_id
    ).where(
        RoutinePlan.id.in_(resource_plan_ids()),
        RoutinePlan.id != plan.id,
        Semester.batch_id != semester.batch_id,
    )


def plan_batch_ids(session):
    return dict(session.execute(select(RoutinePlan.id, Semester.batch_id).join(
        Semester, Semester.id == RoutinePlan.semester_id
    )).all())
