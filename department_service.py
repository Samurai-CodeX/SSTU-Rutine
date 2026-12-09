from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from database import SessionLocal
from models import Department
from teacher_auth import require_admin


def create_department(name: str, code: str) -> int:
    """Validate and save a department, then return its generated ID."""

    require_admin()
    clean_name = name.strip()
    clean_code = code.strip().upper()

    if not clean_name:
        raise ValueError("Department name is required.")

    if not clean_code:
        raise ValueError("Department code is required.")

    department = Department(
        name=clean_name,
        code=clean_code,
    )

    with SessionLocal() as session:
        try:
            session.add(department)
            session.commit()
            session.refresh(department)

            return department.id

        except IntegrityError as error:
            session.rollback()
            raise ValueError(
                f"Department code '{clean_code}' already exists."
            ) from error


def get_departments() -> list[Department]:
    """Return all departments sorted by department code."""

    with SessionLocal() as session:
        statement = select(Department).order_by(Department.code)
        departments = session.scalars(statement).all()

        return list(departments)


def update_department(
    department_id: int,
    name: str,
    code: str,
) -> None:
    """Update an existing department."""

    require_admin()
    clean_name = name.strip()
    clean_code = code.strip().upper()

    if not clean_name:
        raise ValueError("Department name is required.")

    if not clean_code:
        raise ValueError("Department code is required.")

    with SessionLocal() as session:
        department = session.get(Department, department_id)

        if department is None:
            raise ValueError(
                f"Department ID {department_id} was not found."
            )

        department.name = clean_name
        department.code = clean_code

        try:
            session.commit()

        except IntegrityError as error:
            session.rollback()
            raise ValueError(
                f"Department code '{clean_code}' already exists."
            ) from error


def delete_department(department_id: int) -> None:
    """Remove a department using its ID."""

    require_admin()
    with SessionLocal() as session:
        department = session.get(Department, department_id)

        if department is None:
            raise ValueError(
                f"Department ID {department_id} was not found."
            )

        session.delete(department)
        session.commit()