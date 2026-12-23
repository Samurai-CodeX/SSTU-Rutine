import re
from datetime import datetime

from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from database import SessionLocal
from models import Batch, BatchScheduleTarget, CourseOffering, DepartmentScheduleConfig, Room, RoutineEntry, RoutinePlan, Semester, Teacher
from teacher_auth import require_admin
from routine_conflicts import competing_plan_ids


STATUS_DRAFT = "Draft"
STATUS_PUBLISHED = "Published"
VALID_PLAN_STATUSES = frozenset({STATUS_DRAFT, STATUS_PUBLISHED})
SESSION_PATTERN = re.compile(r"^(\d{4})-(\d{4})$")


def clean_plan_values(name, academic_session):
    name = name.strip()
    academic_session = academic_session.strip()

    if not name:
        raise ValueError("Routine name is required.")

    if len(name) > 150:
        raise ValueError(
            "Routine name cannot exceed 150 characters."
        )

    match = SESSION_PATTERN.fullmatch(academic_session)

    if not match or int(match[2]) != int(match[1]) + 1:
        raise ValueError(
            "Use an academic session such as 2025-2026."
        )

    return name, academic_session


def validate_plan_semester(
    session,
    department_id,
    semester_id,
):
    semester = (
        session.get(Semester, semester_id)
        if semester_id is not None
        else None
    )

    batch = (
        session.get(Batch, semester.batch_id)
        if semester
        else None
    )

    if batch is None or batch.department_id != department_id:
        raise ValueError(
            "Choose a Batch/Semester from the selected Department."
        )

    return semester


def create_routine_plan(
    department_id,
    name,
    academic_session,
    semester_id,
):
    require_admin()
    name, academic_session = clean_plan_values(
        name,
        academic_session,
    )

    with SessionLocal() as session:
        try:
            session.execute(text("BEGIN IMMEDIATE"))

            validate_plan_semester(
                session,
                department_id,
                semester_id,
            )

            plan = RoutinePlan(
                department_id=department_id,
                semester_id=semester_id,
                name=name,
                academic_session=academic_session,
                status="Draft",
            )

            session.add(plan)
            session.flush()

            plan_id = plan.id

            session.commit()
            return plan_id

        except IntegrityError as error:
            session.rollback()
            raise ValueError(
                "A routine with this name and session already exists."
            ) from error


def get_routine_plans():
    with SessionLocal() as session:
        statement = select(RoutinePlan).order_by(
            RoutinePlan.updated_at.desc(),
            RoutinePlan.id.desc(),
        )

        return list(session.scalars(statement).all())


def get_plan_teacher_ids(plan_ids):
    """Bulk, distinct relationships for admin browse filters (never export scope)."""
    require_admin()
    ids = list(plan_ids)
    if not ids:
        return {}
    with SessionLocal() as session:
        rows = session.execute(select(RoutineEntry.routine_plan_id, CourseOffering.teacher_id)
                               .join(CourseOffering,CourseOffering.id==RoutineEntry.course_offering_id)
                               .where(RoutineEntry.routine_plan_id.in_(ids)).distinct()).all()
        result = {}
        for plan_id, teacher_id in rows:
            result.setdefault(plan_id, set()).add(teacher_id)
        return result


def bind_routine_plan(plan_id, semester_id):
    """Assign a fixed Semester to an old empty Draft routine."""

    require_admin()
    with SessionLocal() as session:
        session.execute(text("BEGIN IMMEDIATE"))

        plan = session.get(RoutinePlan, plan_id)

        if plan is None or plan.status != "Draft":
            raise ValueError(
                "Only an empty Draft routine can be assigned a Batch."
            )

        if plan.semester_id is not None:
            if plan.semester_id == semester_id:
                return

            raise ValueError(
                "This routine already belongs to a fixed Batch/Semester."
            )

        existing_entry = session.scalar(
            select(RoutineEntry.id)
            .where(RoutineEntry.routine_plan_id == plan_id)
            .limit(1)
        )

        if existing_entry is not None:
            raise ValueError(
                "Run migrate_plan_semester.py to bind this saved routine."
            )

        validate_plan_semester(
            session,
            plan.department_id,
            semester_id,
        )

        plan.semester_id = semester_id
        plan.updated_at = datetime.now()

        session.commit()


def update_routine_plan(
    plan_id,
    department_id,
    name,
    academic_session,
    semester_id=None,
):
    require_admin()
    name, academic_session = clean_plan_values(
        name,
        academic_session,
    )

    with SessionLocal() as session:
        try:
            session.execute(text("BEGIN IMMEDIATE"))

            plan = session.get(RoutinePlan, plan_id)

            if plan is None or plan.status != "Draft":
                raise ValueError(
                    "Only a Draft routine can be edited."
                )

            if department_id != plan.department_id:
                raise ValueError(
                    "A routine's Department cannot be changed."
                )

            if (
                semester_id is not None
                and semester_id != plan.semester_id
            ):
                raise ValueError(
                    "A routine's Batch/Semester cannot be changed."
                )

            plan.name = name
            plan.academic_session = academic_session
            plan.updated_at = datetime.now()

            session.commit()

        except IntegrityError as error:
            session.rollback()
            raise ValueError(
                "A routine with this name and session already exists."
            ) from error


def delete_routine_plan(plan_id):
    require_admin()
    with SessionLocal() as session:
        try:
            session.execute(text("BEGIN IMMEDIATE"))

            plan = session.get(RoutinePlan, plan_id)

            if plan is None or plan.status != "Draft":
                raise ValueError(
                    "Only a Draft routine can be deleted."
                )

            session.delete(plan)
            session.commit()

        except IntegrityError as error:
            session.rollback()
            raise ValueError(
                "This routine could not be deleted."
            ) from error


def validate_plan_for_publish(session, plan: RoutinePlan) -> None:
    """Validate teacher, room, and batch conflicts within the plan and against
    other batches' Published plans before publishing.
    """
    from routine_entry_service import describe_entry

    if plan.semester_id is None:
        raise ValueError(
            "Assign this routine to a valid Batch/Semester before publishing."
        )

    semester = session.get(Semester, plan.semester_id)
    batch = session.get(Batch, semester.batch_id) if semester else None
    if semester is None or batch is None or batch.department_id != plan.department_id:
        raise ValueError(
            "Routine Batch/Semester is invalid for the selected Department."
        )

    plan_entries = list(
        session.scalars(
            select(RoutineEntry).where(RoutineEntry.routine_plan_id == plan.id)
        ).all()
    )
    if not plan_entries:
        raise ValueError(
            "Add at least one scheduled class before publishing this routine."
        )

    from schedule_service import get_working_days
    working_days = get_working_days(session)
    if any(entry.day_of_week not in working_days for entry in plan_entries):
        raise ValueError("This routine has classes outside the saved working days. Resolve them before publishing.")

    semester_batch_ids = dict(
        session.execute(select(Semester.id, Semester.batch_id)).all()
    )
    teachers = {t.id: t for t in session.scalars(select(Teacher)).all()}
    rooms = {r.id: r for r in session.scalars(select(Room)).all()}

    from offering_assignment_service import assignment_map, assigned_teacher
    assignments = assignment_map(session)
    for entry in plan_entries:
        if entry.teacher_id!=assigned_teacher(entry,assignments):
            raise ValueError('This routine has stale teacher assignments. Use Sync teachers before publishing.')

    def _check_pair(entry_a: RoutineEntry, entry_b: RoutineEntry) -> None:
        if entry_a.day_of_week != entry_b.day_of_week:
            return
        if not (
            entry_a.start_time < entry_b.end_time
            and entry_a.end_time > entry_b.start_time
        ):
            return

        batch_a = semester_batch_ids.get(entry_a.semester_id)
        batch_b = semester_batch_ids.get(entry_b.semester_id)

        if batch_a is not None and batch_a == batch_b:
            raise ValueError(
                "This Batch already has a conflicting class.\n\n"
                + describe_entry(session, entry_b)
            )

        teacher_a = assigned_teacher(entry_a,assignments)
        teacher_b = assigned_teacher(entry_b,assignments)
        if teacher_a == teacher_b:
            teacher = teachers.get(teacher_a)
            t_code = teacher.code if teacher else f"ID {teacher_a}"
            raise ValueError(
                f"Teacher {t_code} is already assigned.\n\n"
                + describe_entry(session, entry_b)
            )

        if (
            entry_a.room_id is not None
            and entry_b.room_id is not None
            and entry_a.room_id == entry_b.room_id
        ):
            room = rooms.get(entry_a.room_id)
            r_name = room.room_name if room else f"ID {entry_a.room_id}"
            raise ValueError(
                f"Room {r_name} is already assigned.\n\n"
                + describe_entry(session, entry_b)
            )

    # 1. Within-plan conflicts
    for idx, entry_a in enumerate(plan_entries):
        for entry_b in plan_entries[idx + 1:]:
            _check_pair(entry_a, entry_b)

    # 2. Cross-plan conflicts against other Published plans in the same scope
    other_published_ids = list(
        session.scalars(
            select(RoutinePlan.id).where(
                RoutinePlan.id.in_(competing_plan_ids(session, plan)),
                RoutinePlan.status == STATUS_PUBLISHED,
            )
        ).all()
    )
    if not other_published_ids:
        return

    other_entries = list(
        session.scalars(
            select(RoutineEntry).where(
                RoutineEntry.routine_plan_id.in_(other_published_ids)
            )
        ).all()
    )
    for entry in plan_entries:
        for other in other_entries:
            _check_pair(entry, other)


def publish_routine_plan(plan_id: int) -> None:
    """Validate conflicts and publish a Draft routine plan."""
    require_admin()
    with SessionLocal() as session:
        session.execute(text("BEGIN IMMEDIATE"))
        plan = session.get(RoutinePlan, plan_id)
        if plan is None:
            raise ValueError("This routine no longer exists.")
        if plan.status == STATUS_PUBLISHED:
            return

        validate_plan_for_publish(session, plan)
        plan.status = STATUS_PUBLISHED
        plan.updated_at = datetime.now()
        if session.get(DepartmentScheduleConfig,plan.department_id) is not None:
            semester = session.get(Semester,plan.semester_id)
            target = session.get(BatchScheduleTarget,semester.batch_id)
            if target is None:
                session.add(BatchScheduleTarget(batch_id=semester.batch_id,semester_id=semester.id,routine_plan_id=plan.id))
            else:
                target.semester_id = semester.id
                target.routine_plan_id = plan.id
        session.commit()


def return_routine_plan_to_draft(plan_id: int) -> None:
    """Explicitly return a Published routine plan back to Draft for editing."""
    require_admin()
    with SessionLocal() as session:
        session.execute(text("BEGIN IMMEDIATE"))
        plan = session.get(RoutinePlan, plan_id)
        if plan is None:
            raise ValueError("This routine no longer exists.")
        if plan.status == STATUS_DRAFT:
            return

        plan.status = STATUS_DRAFT
        plan.updated_at = datetime.now()
        session.commit()
