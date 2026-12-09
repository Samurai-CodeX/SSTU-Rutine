from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from database import SessionLocal
from models import Department, Teacher
from teacher_auth import require_admin


def clean_teacher_values(
    name: str,
    code: str,
    designation: str,
    email: str,
    is_guest: bool,
    affiliation: str,
) -> tuple[str, str, str | None, str | None, bool, str | None]:
    """Clean and validate Teacher input."""

    clean_name = name.strip()
    clean_code = code.strip().upper()
    clean_designation = designation.strip()
    clean_email = email.strip().lower()
    clean_affiliation = affiliation.strip()
    guest_status = bool(is_guest)

    if not clean_name:
        raise ValueError(
            "Teacher name is required."
        )

    if not clean_code:
        raise ValueError(
            "Teacher code is required."
        )

    if clean_email:
        email_parts = clean_email.split("@")

        if (
            len(email_parts) != 2
            or not email_parts[0]
            or "." not in email_parts[1]
        ):
            raise ValueError(
                "Enter a valid email address."
            )

    if not guest_status:
        clean_affiliation = ""

    return (
        clean_name,
        clean_code,
        clean_designation or None,
        clean_email or None,
        guest_status,
        clean_affiliation or None,
    )


def create_teacher(
    department_id: int,
    name: str,
    code: str,
    designation: str = "",
    email: str = "",
    is_guest: bool = False,
    affiliation: str = "",
) -> int:
    """Validate and save a Teacher."""

    require_admin()
    (
        clean_name,
        clean_code,
        clean_designation,
        clean_email,
        guest_status,
        clean_affiliation,
    ) = clean_teacher_values(
        name,
        code,
        designation,
        email,
        is_guest,
        affiliation,
    )

    with SessionLocal() as session:
        department = session.get(
            Department,
            department_id,
        )

        if department is None:
            raise ValueError(
                f"Department ID {department_id} "
                "was not found."
            )

        teacher = Teacher(
            department_id=department_id,
            name=clean_name,
            code=clean_code,
            designation=clean_designation,
            email=clean_email,
            is_guest=guest_status,
            affiliation=clean_affiliation,
        )

        try:
            session.add(teacher)
            session.commit()
            session.refresh(teacher)

            return teacher.id

        except IntegrityError as error:
            session.rollback()
            raise ValueError(
                f"Teacher code '{clean_code}' already "
                "exists in this department."
            ) from error


def get_teachers() -> list[Teacher]:
    """Return Teachers sorted by department and code."""

    with SessionLocal() as session:
        statement = select(Teacher).order_by(
            Teacher.department_id,
            Teacher.code,
        )

        teachers = session.scalars(
            statement
        ).all()

        return list(teachers)


def update_teacher(
    teacher_id: int,
    department_id: int,
    name: str,
    code: str,
    designation: str = "",
    email: str = "",
    is_guest: bool = False,
    affiliation: str = "",
) -> None:
    """Validate and update a Teacher."""

    require_admin()
    (
        clean_name,
        clean_code,
        clean_designation,
        clean_email,
        guest_status,
        clean_affiliation,
    ) = clean_teacher_values(
        name,
        code,
        designation,
        email,
        is_guest,
        affiliation,
    )

    with SessionLocal() as session:
        teacher = session.get(
            Teacher,
            teacher_id,
        )

        if teacher is None:
            raise ValueError(
                f"Teacher ID {teacher_id} "
                "was not found."
            )

        department = session.get(
            Department,
            department_id,
        )

        if department is None:
            raise ValueError(
                f"Department ID {department_id} "
                "was not found."
            )

        teacher.department_id = department_id
        teacher.name = clean_name
        teacher.code = clean_code
        teacher.designation = clean_designation
        teacher.email = clean_email
        teacher.is_guest = guest_status
        teacher.affiliation = clean_affiliation

        try:
            session.commit()

        except IntegrityError as error:
            session.rollback()
            raise ValueError(
                f"Teacher code '{clean_code}' already "
                "exists in this department."
            ) from error


def delete_teacher(
    teacher_id: int,
) -> None:
    """Delete an unreferenced Teacher."""

    require_admin()
    with SessionLocal() as session:
        teacher = session.get(
            Teacher,
            teacher_id,
        )

        if teacher is None:
            raise ValueError(
                f"Teacher ID {teacher_id} "
                "was not found."
            )

        try:
            session.delete(teacher)
            session.commit()

        except IntegrityError as error:
            session.rollback()
            raise ValueError(
                "This teacher is assigned to other "
                "academic records and cannot be deleted."
            ) from error