"""Department-wide scheduling through the existing shared CP-SAT engine."""
from sqlalchemy import delete, select, text
from sqlalchemy.exc import SQLAlchemyError

from auto_schedule_service import _schedule_plan_group, ensure_semester_course_offerings
from database import SessionLocal
from models import Batch, BatchScheduleTarget, CourseOffering, Department, DepartmentScheduleConfig, RoutinePlan, Semester
from routine_plan_service import clean_plan_values, validate_plan_semester
from teacher_auth import require_admin


def get_department_schedule_options(department_id):
    """Return persisted selections without guessing current semesters from age."""
    require_admin()
    with SessionLocal() as session:
        if session.get(Department,department_id) is None:
            raise ValueError('Choose an existing department.')
        batches = list(session.scalars(select(Batch).where(Batch.department_id==department_id)
                       .order_by(Batch.admission_year.desc(),Batch.name)).all())
        semesters = list(session.scalars(select(Semester).join(Batch).where(
            Batch.department_id==department_id).order_by(Semester.number)).all())
        plans = list(session.scalars(select(RoutinePlan).where(
            RoutinePlan.department_id==department_id).order_by(RoutinePlan.updated_at.desc())).all())
        targets = {row.batch_id:row for row in session.scalars(select(BatchScheduleTarget).join(Batch).where(
            Batch.department_id==department_id)).all()}
        offerings = list(session.scalars(select(CourseOffering).where(
            CourseOffering.semester_id.in_([row.id for row in semesters]))).all())
        counts = {semester.id:{'courses':0,'teachers':set(),'sessions':0} for semester in semesters}
        for offering in offerings:
            stats = counts[offering.semester_id]
            stats['courses'] += 1
            stats['teachers'].add(offering.teacher_id)
            stats['sessions'] += offering.weekly_sessions
        return {'batches':batches,'semesters':semesters,'plans':plans,'targets':targets,
                'config':session.get(DepartmentScheduleConfig,department_id),
                'counts':{key:{**value,'teachers':len(value['teachers'])} for key,value in counts.items()}}


def schedule_department(department_id, academic_session, selections):
    """Re-optimize one explicitly chosen current semester per running batch.

    New/existing Drafts, entries and remembered selections commit together only
    when every required session in every selected batch has been allocated.
    Other departments, unselected routines and Published plans remain intact.
    """
    require_admin()
    if not isinstance(academic_session,str):
        raise ValueError('Enter an academic session such as 2026-2027.')
    _, academic_session = clean_plan_values('Department scheduling',academic_session)
    if type(department_id) is not int or not isinstance(selections,list) or not selections:
        raise ValueError('Select at least one running batch and its current semester.')
    normalized, seen = [], set()
    for selection in selections:
        if not isinstance(selection,dict):
            raise ValueError('Select valid batch/semester records.')
        batch_id, semester_id, plan_id = (selection.get(key) for key in ('batch_id','semester_id','plan_id'))
        if (type(batch_id) is not int or type(semester_id) is not int
                or (plan_id is not None and type(plan_id) is not int) or batch_id in seen):
            raise ValueError('Choose exactly one current semester/routine per running batch.')
        seen.add(batch_id)
        normalized.append((batch_id,semester_id,plan_id))
    try:
        with SessionLocal() as session:
            session.execute(text('BEGIN IMMEDIATE'))
            department = session.get(Department,department_id)
            if department is None:
                raise ValueError('This department no longer exists.')
            plans, selected, labels = [], {}, {}
            for batch_id,semester_id,plan_id in normalized:
                semester = validate_plan_semester(session,department_id,semester_id)
                if semester.batch_id!=batch_id:
                    raise ValueError('The selected semester does not belong to that batch.')
                batch = session.get(Batch,batch_id)
                if not ensure_semester_course_offerings(session,semester_id,department_id):
                    raise ValueError(f'{batch.name} has no saved Course Offerings for the selected semester.')
                if plan_id is not None:
                    plan = session.get(RoutinePlan,plan_id)
                    if (plan is None or plan.department_id!=department_id or plan.semester_id!=semester_id
                            or plan.academic_session!=academic_session or plan.status!='Draft'):
                        raise ValueError(f'{batch.name}: choose a Draft for this semester and academic session, or create a new Draft.')
                else:
                    base = f'{department.code} · {batch.name} · {semester.name} · Department Routine'[:140]
                    name, suffix = base, 2
                    while session.scalar(select(RoutinePlan.id).where(RoutinePlan.department_id==department_id,
                            RoutinePlan.academic_session==academic_session,RoutinePlan.name==name)) is not None:
                        name = f'{base[:130]} ({suffix})'
                        suffix += 1
                    plan = RoutinePlan(department_id=department_id,semester_id=semester_id,name=name,
                                       academic_session=academic_session,status='Draft')
                    session.add(plan)
                    session.flush()
                plans.append(plan)
                selected[batch_id] = (semester_id,plan)
                labels[plan.id] = {'batch_name':batch.name,'semester_name':semester.name}
            result = _schedule_plan_group(session,plans,clear_existing=True,require_complete=True,department_scope=department_id)
            for row in result.get('per_plan',[]):
                row.update(labels[row['plan_id']])
            if not result['success']:
                session.rollback()
                return result
            # Persist the included batches only after a successful joint result.
            department_batches = select(Batch.id).where(Batch.department_id==department_id)
            session.execute(delete(BatchScheduleTarget).where(BatchScheduleTarget.batch_id.in_(department_batches)))
            session.add_all(BatchScheduleTarget(batch_id=batch_id,semester_id=semester_id,routine_plan_id=plan.id)
                            for batch_id,(semester_id,plan) in selected.items())
            config = session.get(DepartmentScheduleConfig,department_id)
            if config is None:
                session.add(DepartmentScheduleConfig(department_id=department_id,academic_session=academic_session))
            else:
                config.academic_session = academic_session
            require_admin()
            session.commit()
            result['plan_ids'] = [plan.id for plan in plans]
            result['message'] = (f"Scheduled {len(plans)} running batches together: "
                                 f"{result['placed_sessions']}/{result['total_sessions']} sessions. All routines are Drafts.")
            return result
    except SQLAlchemyError as error:
        raise ValueError('Department scheduling could not be saved. No routines were changed. '+str(error)) from error
