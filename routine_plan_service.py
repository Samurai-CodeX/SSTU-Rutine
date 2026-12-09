import re
from datetime import datetime

from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from database import SessionLocal
from models import Batch, RoutineEntry, RoutinePlan, Semester
from teacher_auth import require_admin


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