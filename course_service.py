from decimal import Decimal, InvalidOperation

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from database import SessionLocal
from models import Course, Department
from teacher_auth import require_admin


COURSE_TYPES = {
    "Core Course",
    "Elective",
    "GED",
}

COURSE_CATEGORIES = {
    "Theory",
    "Lab",
}


def compute_short_name(title: str) -> str:
    """Generate smart abbreviation for course title.
    E.g.
    'Theory of Computation' -> 'ToC'
    'Digital Logic Design' -> 'DLD'
    'Differential Equation' / 'Differential Equations' -> 'DE'
    'System Analysis and Design' -> 'SAD'
    """
    if not title:
        return ""
    KNOWN = {
        "theory of computation": "ToC",
        "digital logic design": "DLD",
        "differential equation": "DE",
        "differential equations": "DE",
        "differential equations and coordinate geometry": "DECG",
        "differential equation and coordinate geometry": "DECG",
        "differential equations & coordinate geometry": "DECG",
        "system analysis and design": "SAD",
        "systems analysis and design": "SAD",
        "data structures": "DS",
        "data structure": "DS",
        "data structures and algorithms": "DSA",
        "database management systems": "DBMS",
        "database management system": "DBMS",
        "object oriented programming": "OOP",
        "object-oriented programming": "OOP",
        "artificial intelligence": "AI",
        "computer networks": "CN",
        "computer organization and architecture": "COA",
        "operating systems": "OS",
        "operating system": "OS",
        "software engineering": "SE",
        "discrete mathematics": "DM",
        "compiler design": "CD",
        "microprocessor and microcontrollers": "MPMC",
        "microprocessors and microcontrollers": "MPMC",
        "visual programming": "VP",
    }
    cleaned = title.strip().lower()
    if cleaned in KNOWN:
        return KNOWN[cleaned]
    words = title.replace("-", " ").replace("&", "and").split()
    if not words:
        return ""
    if len(words) == 1:
        return words[0][:4].upper()
    abbr = []
    for w in words:
        wl = w.lower()
        if wl in ("of", "in", "to", "for"):
            abbr.append(wl[0])
        elif wl in ("and", "&"):
            if len(words) <= 3:
                abbr.append("A")
        else:
            abbr.append(w[0].upper())
    return "".join(abbr)


def get_course_short_name(course_obj_or_dict=None, title: str = "") -> str:
    """Return explicit short_name if present (set by backend or user),
    otherwise compute it from the course title."""
    if course_obj_or_dict is not None:
        if isinstance(course_obj_or_dict, dict):
            short = course_obj_or_dict.get("short_name")
            if short and str(short).strip():
                return str(short).strip()
            title = title or course_obj_or_dict.get("title") or course_obj_or_dict.get("course_title", "")
        else:
            short = getattr(course_obj_or_dict, "short_name", None)
            if short and str(short).strip():
                return str(short).strip()
            title = title or getattr(course_obj_or_dict, "title", "")
    return compute_short_name(title)


def clean_course_values(
    full_code: str,
    display_code: str,
    title: str,
    credits: float,
    course_type: str,
    course_category: str,
    short_name: str | None = None,
) -> tuple[
    str,
    str | None,
    str,
    Decimal,
    str,
    str,
    str | None,
]:
    """Clean and validate Course input."""

    clean_full_code = full_code.strip().upper()
    clean_display_code = display_code.strip().upper()
    clean_title = title.strip()
    clean_course_type = course_type.strip()
    clean_course_category = course_category.strip()
    clean_short_name = short_name.strip() if short_name and short_name.strip() else None
    if not clean_short_name and clean_title:
        clean_short_name = compute_short_name(clean_title)

    if not clean_full_code:
        raise ValueError(
            "Full course code is required."
        )

    if not clean_title:
        raise ValueError(
            "Course title is required."
        )

    if clean_course_type not in COURSE_TYPES:
        raise ValueError(
            "Course Type must be Core Course, "
            "Elective, or GED."
        )

    if clean_course_category not in COURSE_CATEGORIES:
        raise ValueError(
            "Course Category must be Theory or Lab."
        )

    try:
        clean_credits = Decimal(
            str(credits)
        ).quantize(
            Decimal("0.01")
        )

    except InvalidOperation as error:
        raise ValueError(
            "Enter a valid credit value."
        ) from error

    if clean_credits <= 0:
        raise ValueError(
            "Credits must be greater than zero."
        )

    if clean_credits > Decimal("3.00"):
        raise ValueError(
            "Credits cannot be greater than 3.00."
        )

    return (
        clean_full_code,
        clean_display_code or None,
        clean_title,
        clean_credits,
        clean_course_type,
        clean_course_category,
        clean_short_name,
    )


def create_course(
    department_id: int,
    full_code: str,
    display_code: str,
    title: str,
    credits: float,
    course_type: str,
    course_category: str,
    short_name: str | None = None,
) -> int:
    """Validate and save a Course."""

    require_admin()
    (
        clean_full_code,
        clean_display_code,
        clean_title,
        clean_credits,
        clean_course_type,
        clean_course_category,
        clean_short_name,
    ) = clean_course_values(
        full_code,
        display_code,
        title,
        credits,
        course_type,
        course_category,
        short_name=short_name,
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

        course = Course(
            department_id=department_id,
            full_code=clean_full_code,
            display_code=clean_display_code,
            title=clean_title,
            credits=clean_credits,
            course_type=clean_course_type,
            course_category=clean_course_category,
            short_name=clean_short_name,
        )

        try:
            session.add(course)
            session.commit()
            session.refresh(course)

            return course.id

        except IntegrityError as error:
            session.rollback()
            raise ValueError(
                f"Course code '{clean_full_code}' already "
                "exists in this department."
            ) from error


def get_courses() -> list[Course]:
    """Return Courses sorted by department and code."""

    with SessionLocal() as session:
        statement = select(Course).order_by(
            Course.department_id,
            Course.full_code,
        )

        courses = session.scalars(
            statement
        ).all()

        return list(courses)


def update_course(
    course_id: int,
    department_id: int,
    full_code: str,
    display_code: str,
    title: str,
    credits: float,
    course_type: str,
    course_category: str,
    short_name: str | None = None,
) -> None:
    """Validate and update a Course."""

    require_admin()
    (
        clean_full_code,
        clean_display_code,
        clean_title,
        clean_credits,
        clean_course_type,
        clean_course_category,
        clean_short_name,
    ) = clean_course_values(
        full_code,
        display_code,
        title,
        credits,
        course_type,
        course_category,
        short_name=short_name,
    )

    with SessionLocal() as session:
        course = session.get(
            Course,
            course_id,
        )

        if course is None:
            raise ValueError(
                f"Course ID {course_id} "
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

        course.department_id = department_id
        course.full_code = clean_full_code
        course.display_code = clean_display_code
        course.title = clean_title
        course.credits = clean_credits
        course.course_type = clean_course_type
        course.course_category = clean_course_category
        if hasattr(Course, "short_name"):
            course.short_name = clean_short_name

        try:
            session.commit()

        except IntegrityError as error:
            session.rollback()
            raise ValueError(
                f"Course code '{clean_full_code}' already "
                "exists in this department."
            ) from error


def delete_course(
    course_id: int,
) -> None:
    """Delete an unreferenced Course."""

    require_admin()
    with SessionLocal() as session:
        course = session.get(
            Course,
            course_id,
        )

        if course is None:
            raise ValueError(
                f"Course ID {course_id} "
                "was not found."
            )

        try:
            session.delete(course)
            session.commit()

        except IntegrityError as error:
            session.rollback()
            raise ValueError(
                "This course is being used by other "
                "academic records and cannot be deleted."
            ) from error