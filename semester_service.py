from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from database import SessionLocal
from models import Batch, Semester
from teacher_auth import require_admin


YEAR_NAMES = {
    1: "1st",
    2: "2nd",
    3: "3rd",
    4: "4th",
}

SEMESTER_NAMES = {
    1: "1st",
    2: "2nd",
}


def validate_semester_values(
    year_number: int,
    semester_in_year: int,
) -> None:
    """Validate the fixed four-year semester structure."""

    if year_number < 1 or year_number > 4:
        raise ValueError(
            "Year number must be between 1 and 4."
        )

    if (
        semester_in_year < 1
        or semester_in_year > 2
    ):
        raise ValueError(
            "Semester-in-year must be between 1 and 2."
        )


def build_semester_values(
    year_number: int,
    semester_in_year: int,
) -> tuple[int, str]:
    """Build the flat number and full semester name."""

    validate_semester_values(
        year_number,
        semester_in_year,
    )

    flat_number = (
        ((year_number - 1) * 2)
        + semester_in_year
    )

    full_name = (
        f"{YEAR_NAMES[year_number]} Year "
        f"{SEMESTER_NAMES[semester_in_year]} Semester"
    )

    return flat_number, full_name


def create_semester(
    batch_id: int,
    year_number: int,
    semester_in_year: int,
) -> int:
    """Validate and save a semester, then return its ID."""

    require_admin()
    flat_number, full_name = build_semester_values(
        year_number,
        semester_in_year,
    )

    with SessionLocal() as session:
        batch = session.get(Batch, batch_id)

        if batch is None:
            raise ValueError(
                f"Batch ID {batch_id} was not found."
            )

        semester = Semester(
            batch_id=batch_id,
            number=flat_number,
            name=full_name,
            year_number=year_number,
            semester_in_year=semester_in_year,
        )

        try:
            session.add(semester)
            session.commit()
            session.refresh(semester)

            return semester.id

        except IntegrityError as error:
            session.rollback()
            raise ValueError(
                f"Semester "
                f"{year_number}-{semester_in_year} "
                f"already exists in this batch."
            ) from error


def get_semesters() -> list[Semester]:
    """Return all semesters in academic order."""

    with SessionLocal() as session:
        statement = select(Semester).order_by(
            Semester.batch_id,
            Semester.year_number,
            Semester.semester_in_year,
        )

        semesters = session.scalars(
            statement
        ).all()

        return list(semesters)


def update_semester(
    semester_id: int,
    batch_id: int,
    year_number: int,
    semester_in_year: int,
) -> None:
    """Validate and update an existing semester."""

    require_admin()
    flat_number, full_name = build_semester_values(
        year_number,
        semester_in_year,
    )

    with SessionLocal() as session:
        semester = session.get(
            Semester,
            semester_id,
        )

        if semester is None:
            raise ValueError(
                f"Semester ID {semester_id} was not found."
            )

        batch = session.get(Batch, batch_id)

        if batch is None:
            raise ValueError(
                f"Batch ID {batch_id} was not found."
            )

        semester.batch_id = batch_id
        semester.number = flat_number
        semester.name = full_name
        semester.year_number = year_number
        semester.semester_in_year = (
            semester_in_year
        )

        try:
            session.commit()

        except IntegrityError as error:
            session.rollback()
            raise ValueError(
                f"Semester "
                f"{year_number}-{semester_in_year} "
                f"already exists in this batch."
            ) from error


def delete_semester(
    semester_id: int,
) -> None:
    """Delete an unreferenced semester."""

    require_admin()
    with SessionLocal() as session:
        semester = session.get(
            Semester,
            semester_id,
        )

        if semester is None:
            raise ValueError(
                f"Semester ID {semester_id} was not found."
            )

        try:
            session.delete(semester)
            session.commit()

        except IntegrityError as error:
            session.rollback()
            raise ValueError(
                "This semester is being used by other "
                "academic records and cannot be deleted."
            ) from error