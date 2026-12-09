from datetime import date

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from database import SessionLocal
from models import Batch, Department
from teacher_auth import require_admin


def create_batch(
    department_id: int,
    name: str,
    admission_year: int,
    session_start_year: int,
) -> int:
    """Validate and save a batch, then return its ID."""

    require_admin()
    clean_name = name.strip()
    current_year = date.today().year
    maximum_year = current_year + 1

    if not clean_name:
        raise ValueError("Batch name is required.")

    if admission_year < 1900:
        raise ValueError("Admission year must be 1900 or later.")

    if admission_year > maximum_year:
        raise ValueError(
            f"Admission year cannot be later than {maximum_year}."
        )

    if session_start_year < 1900:
        raise ValueError("Session start year must be 1900 or later.")

    if session_start_year > maximum_year:
        raise ValueError(
            f"Session start year cannot be later than {maximum_year}."
        )

    if session_start_year < admission_year:
        raise ValueError(
            "Session start year cannot be earlier than the admission year."
        )

    with SessionLocal() as session:
        department = session.get(Department, department_id)

        if department is None:
            raise ValueError(
                f"Department ID {department_id} was not found."
            )

        batch = Batch(
            department_id=department_id,
            name=clean_name,
            admission_year=admission_year,
            session_start_year=session_start_year,
        )

        try:
            session.add(batch)
            session.commit()
            session.refresh(batch)

            return batch.id

        except IntegrityError as error:
            session.rollback()
            raise ValueError(
                f"Batch '{clean_name}' already exists in this department."
            ) from error


def get_batches() -> list[Batch]:
    """Return all batches, newest admission year first."""

    with SessionLocal() as session:
        statement = select(Batch).order_by(
            Batch.admission_year.desc(),
            Batch.name,
        )
        batches = session.scalars(statement).all()

        return list(batches)


def update_batch(
    batch_id: int,
    department_id: int,
    name: str,
    admission_year: int,
    session_start_year: int,
) -> None:
    """Validate and update an existing batch."""

    require_admin()
    clean_name = name.strip()
    current_year = date.today().year
    maximum_year = current_year + 1

    if not clean_name:
        raise ValueError("Batch name is required.")

    if admission_year < 1900 or admission_year > maximum_year:
        raise ValueError(
            f"Admission year must be between 1900 and {maximum_year}."
        )

    if session_start_year < 1900 or session_start_year > maximum_year:
        raise ValueError(
            f"Session start year must be between 1900 and {maximum_year}."
        )

    if session_start_year < admission_year:
        raise ValueError(
            "Session start year cannot be earlier than the admission year."
        )

    with SessionLocal() as session:
        batch = session.get(Batch, batch_id)

        if batch is None:
            raise ValueError(f"Batch ID {batch_id} was not found.")

        department = session.get(Department, department_id)

        if department is None:
            raise ValueError(
                f"Department ID {department_id} was not found."
            )

        batch.department_id = department_id
        batch.name = clean_name
        batch.admission_year = admission_year
        batch.session_start_year = session_start_year

        try:
            session.commit()

        except IntegrityError as error:
            session.rollback()
            raise ValueError(
                f"Batch '{clean_name}' already exists in this department."
            ) from error


def delete_batch(batch_id: int) -> None:
    """Delete an unreferenced batch by its ID."""

    require_admin()
    with SessionLocal() as session:
        batch = session.get(Batch, batch_id)

        if batch is None:
            raise ValueError(f"Batch ID {batch_id} was not found.")

        try:
            session.delete(batch)
            session.commit()

        except IntegrityError as error:
            session.rollback()
            raise ValueError(
                "This batch is being used by other academic records and cannot be deleted."
            ) from error