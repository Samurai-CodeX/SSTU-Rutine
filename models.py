from datetime import datetime, time

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Time,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Department(Base):
    __tablename__ = "departments"

    id: Mapped[int] = mapped_column(primary_key=True)

    name: Mapped[str] = mapped_column(
        String(150),
        nullable=False,
    )

    code: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        unique=True,
    )


class Batch(Base):
    __tablename__ = "batches"

    __table_args__ = (
        UniqueConstraint(
            "department_id",
            "name",
            name="uq_batch_department_name",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    department_id: Mapped[int] = mapped_column(
        ForeignKey("departments.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    name: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )

    admission_year: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        index=True,
    )

    session_start_year: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
        index=True,
    )


class Semester(Base):
    __tablename__ = "semesters"

    __table_args__ = (
        UniqueConstraint(
            "batch_id",
            "number",
            name="uq_semester_batch_number",
        ),
        UniqueConstraint(
            "batch_id",
            "year_number",
            "semester_in_year",
            name="uq_semester_batch_year_sem",
        ),
        CheckConstraint(
            "year_number >= 1 AND year_number <= 4",
            name="ck_semester_year_number",
        ),
        CheckConstraint(
            "semester_in_year >= 1 AND semester_in_year <= 2",
            name="ck_semester_in_year",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    batch_id: Mapped[int] = mapped_column(
        ForeignKey("batches.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    # 1 to 8: 1-1, 1-2, 2-1, 2-2, ... 4-2.
    number: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    name: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )

    year_number: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )

    semester_in_year: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )


class Teacher(Base):
    __tablename__ = "teachers"

    __table_args__ = (
        UniqueConstraint(
            "department_id",
            "code",
            name="uq_teacher_department_code",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    department_id: Mapped[int] = mapped_column(
        ForeignKey("departments.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    name: Mapped[str] = mapped_column(
        String(150),
        nullable=False,
    )

    code: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
    )

    designation: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )

    email: Mapped[str | None] = mapped_column(
        String(150),
        nullable=True,
    )

    is_guest: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default="0",
    )

    affiliation: Mapped[str | None] = mapped_column(
        String(150),
        nullable=True,
    )


class Course(Base):
    __tablename__ = "courses"

    __table_args__ = (
        UniqueConstraint(
            "department_id",
            "full_code",
            name="uq_course_department_full_code",
        ),
        CheckConstraint(
            "credits > 0",
            name="ck_course_credits_positive",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    department_id: Mapped[int] = mapped_column(
        ForeignKey("departments.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    full_code: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
    )

    display_code: Mapped[str | None] = mapped_column(
        String(20),
        nullable=True,
    )

    title: Mapped[str] = mapped_column(
        String(200),
        nullable=False,
    )

    credits: Mapped[float] = mapped_column(
        Numeric(4, 2),
        nullable=False,
    )

    # Core Course / Elective / GED.
    course_type: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
    )

    # Theory / Lab.
    course_category: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="Theory",
        server_default="Theory",
    )

    # Short acronym e.g. ToC, DLD, DE, SAD
    short_name: Mapped[str | None] = mapped_column(
        String(30),
        nullable=True,
    )


class Room(Base):
    __tablename__ = "rooms"

    __table_args__ = (
        UniqueConstraint(
            "building_name",
            "room_name",
            name="uq_room_building_name",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    # None means the Room is shared.
    department_id: Mapped[int | None] = mapped_column(
        ForeignKey("departments.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )

    building_name: Mapped[str] = mapped_column(
        String(150, collation="NOCASE"),
        nullable=False,
    )

    room_name: Mapped[str] = mapped_column(
        String(150, collation="NOCASE"),
        nullable=False,
    )

    room_type: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
    )


class ScheduleSettings(Base):
    __tablename__ = "schedule_settings"

    __table_args__ = (
        CheckConstraint(
            "class_duration_minutes > 0",
            name="ck_schedule_class_duration",
        ),
        CheckConstraint(
            "short_break_minutes >= 0",
            name="ck_schedule_short_break",
        ),
        CheckConstraint(
            "day_start < lunch_start",
            name="ck_schedule_lunch_after_start",
        ),
        CheckConstraint(
            "lunch_start < lunch_end",
            name="ck_schedule_lunch_range",
        ),
        CheckConstraint(
            "lunch_end < day_end",
            name="ck_schedule_end_after_lunch",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    # NULL retains the historical Sun–Thu default for existing settings rows.
    working_days: Mapped[str | None] = mapped_column(String(120), nullable=True)

    day_start: Mapped[time] = mapped_column(
        Time,
        nullable=False,
    )

    day_end: Mapped[time] = mapped_column(
        Time,
        nullable=False,
    )

    class_duration_minutes: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    short_break_minutes: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    lunch_start: Mapped[time] = mapped_column(
        Time,
        nullable=False,
    )

    lunch_end: Mapped[time] = mapped_column(
        Time,
        nullable=False,
    )


class CourseOffering(Base):
    __tablename__ = "course_offerings"

    __table_args__ = (
        UniqueConstraint(
            "semester_id",
            "course_id",
            name="uq_offering_semester_course",
        ),
        CheckConstraint(
            "weekly_sessions > 0",
            name="ck_offering_weekly_sessions",
        ),
        CheckConstraint(
            "consecutive_slots > 0",
            name="ck_offering_consecutive_slots",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    semester_id: Mapped[int] = mapped_column(
        ForeignKey("semesters.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    course_id: Mapped[int] = mapped_column(
        ForeignKey("courses.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    teacher_id: Mapped[int] = mapped_column(
        ForeignKey("teachers.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    weekly_sessions: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    consecutive_slots: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default="1",
    )


class RoutinePlan(Base):
    __tablename__ = "routine_plans"

    __table_args__ = (
        UniqueConstraint(
            "department_id",
            "academic_session",
            "name",
            name="uq_routine_plan_identity",
        ),
        CheckConstraint(
            "status IN ('Draft', 'Published')",
            name="ck_routine_plan_status",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    department_id: Mapped[int] = mapped_column(
        ForeignKey("departments.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    # Each routine belongs to one fixed Semester.
    # Its Batch is available through Semester.batch_id.
    # Nullable allows existing empty plans to be migrated safely.
    # The updated service will require it for every new routine.
    semester_id: Mapped[int | None] = mapped_column(
        ForeignKey("semesters.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )

    name: Mapped[str] = mapped_column(
        String(150),
        nullable=False,
    )

    academic_session: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
    )

    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="Draft",
        server_default="Draft",
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        default=datetime.now,
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        default=datetime.now,
        onupdate=datetime.now,
    )


class DepartmentScheduleConfig(Base):
    __tablename__ = 'department_schedule_config'

    department_id: Mapped[int] = mapped_column(
        ForeignKey('departments.id', ondelete='CASCADE'), primary_key=True)
    academic_session: Mapped[str] = mapped_column(String(20), nullable=False)


class BatchScheduleTarget(Base):
    """An explicitly selected running semester and Draft routine per batch."""
    __tablename__ = 'batch_schedule_targets'

    batch_id: Mapped[int] = mapped_column(
        ForeignKey('batches.id', ondelete='CASCADE'), primary_key=True)
    semester_id: Mapped[int] = mapped_column(
        ForeignKey('semesters.id', ondelete='CASCADE'), nullable=False)
    routine_plan_id: Mapped[int | None] = mapped_column(
        ForeignKey('routine_plans.id', ondelete='SET NULL'), nullable=True)


class RoutineEntry(Base):
    __tablename__ = "routine_entries"

    __table_args__ = (
        UniqueConstraint(
            "routine_plan_id",
            "semester_id",
            "day_of_week",
            "slot_number",
            name="uq_entry_semester_slot",
        ),
        UniqueConstraint(
            "routine_plan_id",
            "teacher_id",
            "day_of_week",
            "slot_number",
            name="uq_entry_teacher_slot",
        ),
        UniqueConstraint(
            "routine_plan_id",
            "room_id",
            "day_of_week",
            "slot_number",
            name="uq_entry_room_slot",
        ),
        CheckConstraint(
            "slot_number > 0",
            name="ck_entry_slot_number",
        ),
        CheckConstraint(
            "start_time < end_time",
            name="ck_entry_time_range",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    routine_plan_id: Mapped[int] = mapped_column(
        ForeignKey("routine_plans.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    semester_id: Mapped[int] = mapped_column(
        ForeignKey("semesters.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    course_offering_id: Mapped[int] = mapped_column(
        ForeignKey("course_offerings.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    teacher_id: Mapped[int] = mapped_column(
        ForeignKey("teachers.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    room_id: Mapped[int | None] = mapped_column(
        ForeignKey("rooms.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )

    day_of_week: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
    )

    slot_number: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    start_time: Mapped[time] = mapped_column(
        Time,
        nullable=False,
    )

    end_time: Mapped[time] = mapped_column(
        Time,
        nullable=False,
    )
