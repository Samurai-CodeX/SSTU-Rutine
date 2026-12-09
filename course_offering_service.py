from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from database import SessionLocal
from models import (
    Batch,
    Course,
    CourseOffering,
    Semester,
    Teacher,
)
from teacher_auth import require_admin


def calculate_offering_defaults(credits: float, category: str) -> tuple[int, int]:
    """
    Returns (weekly_sessions, consecutive_slots) based on course credits and category.
    - Theory: weekly_sessions = round(credits), consecutive_slots = 1
    - Lab: weekly_sessions = max(1, round(credits / 1.5)), consecutive_slots = 2 (pasha pashi 2 slot)
    """
    cr = float(credits)
    if category == "Lab":
        return max(1, int(round(cr / 1.5))), 2
    # Theory: 3 credit -> 3 slots/week, 2 credit -> 2 slots/week
    if cr >= 3.0:
        return 3, 1
    elif cr >= 2.0:
        return 2, 1
    return 1, 1


def validate_session_requirements(
    weekly_sessions: int,
    consecutive_slots: int,
) -> None:
    if weekly_sessions < 1:
        raise ValueError(
            "Weekly sessions must be at least 1."
        )

    if weekly_sessions > 20:
        raise ValueError(
            "Weekly sessions cannot exceed 20."
        )

    if consecutive_slots < 1:
        raise ValueError(
            "Consecutive slots must be at least 1."
        )

    if consecutive_slots > 4:
        raise ValueError(
            "Consecutive slots cannot exceed 4."
        )


def validate_offering_references(
    session,
    semester_id: int,
    course_id: int,
    teacher_id: int,
):
    semester = session.get(
        Semester,
        semester_id,
    )

    if semester is None:
        raise ValueError(
            f"Semester ID {semester_id} "
            "was not found."
        )

    batch = session.get(
        Batch,
        semester.batch_id,
    )

    if batch is None:
        raise ValueError(
            "The Semester's Batch was not found."
        )

    course = session.get(
        Course,
        course_id,
    )

    if course is None:
        raise ValueError(
            f"Course ID {course_id} was not found."
        )

    teacher = session.get(
        Teacher,
        teacher_id,
    )

    if teacher is None:
        raise ValueError(
            f"Teacher ID {teacher_id} was not found."
        )

    if course.department_id != batch.department_id:
        raise ValueError(
            "The selected Course does not belong "
            "to the Batch's Department."
        )

    # A teacher may teach courses for any Department.
    # The existing Teacher ID is reused for cross-routine conflict checks.

    return semester, batch, course, teacher


def create_course_offering(
    semester_id: int,
    course_id: int,
    teacher_id: int,
    weekly_sessions: int,
    consecutive_slots: int,
) -> int:
    """Validate and create a Course Offering."""

    require_admin()
    validate_session_requirements(
        weekly_sessions,
        consecutive_slots,
    )

    with SessionLocal() as session:
        semester, batch, course, teacher = validate_offering_references(
            session,
            semester_id,
            course_id,
            teacher_id,
        )

        if course.course_category == "Lab" and consecutive_slots < 2:
            consecutive_slots = 2

        offering = CourseOffering(
            semester_id=semester_id,
            course_id=course_id,
            teacher_id=teacher_id,
            weekly_sessions=weekly_sessions,
            consecutive_slots=consecutive_slots,
        )

        try:
            session.add(offering)
            session.commit()
            session.refresh(offering)

            return offering.id

        except IntegrityError as error:
            session.rollback()
            raise ValueError(
                "This Course already has an Offering "
                "for the selected Semester."
            ) from error


def get_course_offerings() -> list[CourseOffering]:
    """Return all Course Offerings."""

    with SessionLocal() as session:
        statement = select(
            CourseOffering
        ).order_by(
            CourseOffering.semester_id,
            CourseOffering.course_id,
        )

        offerings = session.scalars(
            statement
        ).all()

        return list(offerings)


def update_course_offering(
    offering_id: int,
    semester_id: int,
    course_id: int,
    teacher_id: int,
    weekly_sessions: int,
    consecutive_slots: int,
) -> None:
    """Validate and update a Course Offering."""

    require_admin()
    validate_session_requirements(
        weekly_sessions,
        consecutive_slots,
    )

    with SessionLocal() as session:
        offering = session.get(
            CourseOffering,
            offering_id,
        )

        if offering is None:
            raise ValueError(
                f"Course Offering ID {offering_id} "
                "was not found."
            )

        semester, batch, course, teacher = validate_offering_references(
            session,
            semester_id,
            course_id,
            teacher_id,
        )

        if course.course_category == "Lab" and consecutive_slots < 2:
            consecutive_slots = 2

        offering.semester_id = semester_id
        offering.course_id = course_id
        offering.teacher_id = teacher_id
        offering.weekly_sessions = weekly_sessions
        offering.consecutive_slots = (
            consecutive_slots
        )

        try:
            session.commit()

        except IntegrityError as error:
            session.rollback()
            raise ValueError(
                "This Course already has an Offering "
                "for the selected Semester."
            ) from error


def delete_course_offering(
    offering_id: int,
) -> None:
    """Delete an unreferenced Course Offering."""

    require_admin()
    with SessionLocal() as session:
        offering = session.get(
            CourseOffering,
            offering_id,
        )

        if offering is None:
            raise ValueError(
                f"Course Offering ID {offering_id} "
                "was not found."
            )

        try:
            session.delete(offering)
            session.commit()

        except IntegrityError as error:
            session.rollback()
            raise ValueError(
                "This Course Offering is already used "
                "in a Routine and cannot be deleted."
            ) from error