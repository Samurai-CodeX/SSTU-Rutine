import shutil

from sqlalchemy import (
    create_engine,
    event,
    inspect,
    text,
)
from sqlalchemy.engine import URL
from sqlalchemy.orm import sessionmaker

from config import DATABASE_PATH
from models import Base


database_url = URL.create(
    drivername="sqlite",
    database=str(DATABASE_PATH),
)

engine = create_engine(database_url)


@event.listens_for(engine, "connect")
def enable_sqlite_foreign_keys(
    dbapi_connection,
    connection_record,
):
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    expire_on_commit=False,
)


def create_database_backup():
    if not DATABASE_PATH.exists():
        return

    backup_path = DATABASE_PATH.with_name(
        "routine_backup.db"
    )

    if backup_path.exists():
        print(
            "Database backup already exists at:",
            backup_path,
        )
        return

    shutil.copy2(DATABASE_PATH, backup_path)

    print(
        "Database backup created:",
        backup_path,
    )


def migrate_batches(connection, inspector):
    if "batches" not in inspector.get_table_names():
        return

    columns = {
        column["name"]
        for column in inspector.get_columns("batches")
    }

    if "session_start_year" not in columns:
        connection.execute(
            text(
                "ALTER TABLE batches "
                "ADD COLUMN session_start_year INTEGER"
            )
        )

    connection.execute(
        text(
            "UPDATE batches "
            "SET session_start_year = admission_year "
            "WHERE session_start_year IS NULL"
        )
    )


def migrate_semesters(connection, inspector):
    if "semesters" not in inspector.get_table_names():
        return

    columns = {
        column["name"]
        for column in inspector.get_columns(
            "semesters"
        )
    }

    if "year_number" not in columns:
        connection.execute(
            text(
                "ALTER TABLE semesters "
                "ADD COLUMN year_number INTEGER"
            )
        )

    if "semester_in_year" not in columns:
        connection.execute(
            text(
                "ALTER TABLE semesters "
                "ADD COLUMN semester_in_year INTEGER"
            )
        )

    unmappable = connection.execute(
        text(
            "SELECT id, number FROM semesters "
            "WHERE ("
            "year_number IS NULL "
            "OR semester_in_year IS NULL"
            ") "
            "AND (number < 1 OR number > 8)"
        )
    ).fetchall()

    if unmappable:
        details = [
            f"ID {row[0]} (number={row[1]})"
            for row in unmappable
        ]

        raise RuntimeError(
            "Invalid semester numbers: "
            + ", ".join(details)
        )

    mapping = {
        1: (1, 1),
        2: (1, 2),
        3: (2, 1),
        4: (2, 2),
        5: (3, 1),
        6: (3, 2),
        7: (4, 1),
        8: (4, 2),
    }

    for flat_number, values in mapping.items():
        year_number, semester_number = values

        connection.execute(
            text(
                "UPDATE semesters "
                "SET year_number = :year_number, "
                "semester_in_year = :semester_number "
                "WHERE number = :flat_number "
                "AND ("
                "year_number IS NULL "
                "OR semester_in_year IS NULL"
                ")"
            ),
            {
                "year_number": year_number,
                "semester_number": semester_number,
                "flat_number": flat_number,
            },
        )

    connection.execute(
        text(
            "CREATE UNIQUE INDEX IF NOT EXISTS "
            "idx_semesters_batch_year_sem "
            "ON semesters("
            "batch_id, year_number, semester_in_year"
            ")"
        )
    )


def migrate_teachers(connection, inspector):
    if "teachers" not in inspector.get_table_names():
        return

    columns = {
        column["name"]
        for column in inspector.get_columns("teachers")
    }

    if "is_guest" not in columns:
        connection.execute(
            text(
                "ALTER TABLE teachers "
                "ADD COLUMN is_guest BOOLEAN "
                "NOT NULL DEFAULT 0"
            )
        )

    if "affiliation" not in columns:
        connection.execute(
            text(
                "ALTER TABLE teachers "
                "ADD COLUMN affiliation VARCHAR(150)"
            )
        )


def migrate_courses(connection, inspector):
    if "courses" not in inspector.get_table_names():
        return

    columns = {
        column["name"]
        for column in inspector.get_columns("courses")
    }

    if "course_category" not in columns:
        connection.execute(
            text(
                "ALTER TABLE courses "
                "ADD COLUMN course_category VARCHAR(20) "
                "NOT NULL DEFAULT 'Theory'"
            )
        )

    if "short_name" not in columns:
        connection.execute(
            text(
                "ALTER TABLE courses "
                "ADD COLUMN short_name VARCHAR(30)"
            )
        )

    connection.execute(
        text(
            "UPDATE courses "
            "SET course_category = course_type "
            "WHERE course_type IN ('Theory', 'Lab') "
            "AND course_category NOT IN ('Theory', 'Lab')"
        )
    )

    connection.execute(
        text(
            "UPDATE courses "
            "SET course_type = 'Core Course' "
            "WHERE course_type IN "
            "('Theory', 'Lab', 'Project')"
        )
    )


def migrate_course_offerings(connection, inspector):
    if "course_offerings" not in inspector.get_table_names():
        return

    # Ensure consecutive_slots and weekly_sessions match course credits and category
    courses = connection.execute(
        text("SELECT id, credits, course_category FROM courses")
    ).fetchall()
    course_map = {row[0]: (float(row[1]), row[2]) for row in courses}

    offerings = connection.execute(
        text("SELECT id, course_id, weekly_sessions, consecutive_slots FROM course_offerings")
    ).fetchall()

    for off_id, course_id, weekly, consec in offerings:
        if course_id not in course_map:
            continue
        cr, cat = course_map[course_id]
        if cat == "Lab":
            exp_consec = 2
            exp_weekly = max(1, int(round(cr / 1.5)))
        else:
            exp_consec = 1
            # Theory: 3 credit -> 3 slots/week, 2 credit -> 2 slots/week
            if cr >= 3.0:
                exp_weekly = 3
            elif cr >= 2.0:
                exp_weekly = 2
            else:
                exp_weekly = 1

        if consec != exp_consec or weekly != exp_weekly:
            connection.execute(
                text(
                    "UPDATE course_offerings "
                    "SET consecutive_slots = :consec, weekly_sessions = :weekly "
                    "WHERE id = :id"
                ),
                {"consec": exp_consec, "weekly": exp_weekly, "id": off_id},
            )

    # Auto-populate short_name for any existing courses if currently empty
    try:
        from course_service import compute_short_name
        rows = connection.execute(
            text("SELECT id, title FROM courses WHERE short_name IS NULL OR TRIM(short_name) = ''")
        ).fetchall()
        for course_id, title in rows:
            abbr = compute_short_name(title or "")
            if abbr:
                connection.execute(
                    text("UPDATE courses SET short_name = :abbr WHERE id = :id"),
                    {"abbr": abbr, "id": course_id},
                )
    except Exception:
        pass


def migrate_teacher_accounts_table(connection, inspector):
    if "teacher_accounts" not in inspector.get_table_names():
        return

    from teacher_auth import TeacherAuthManager

    raw_conn = connection.connection
    TeacherAuthManager._migrate_teacher_accounts(raw_conn)


def migrate_database():
    with engine.begin() as connection:
        inspector = inspect(connection)

        migrate_batches(connection, inspector)
        migrate_semesters(connection, inspector)
        migrate_teachers(connection, inspector)
        migrate_courses(connection, inspector)
        migrate_course_offerings(connection, inspector)
        migrate_teacher_accounts_table(connection, inspector)


def init_db():
    create_database_backup()
    Base.metadata.create_all(engine)
    migrate_database()


if __name__ == "__main__":
    init_db()

    with engine.connect() as connection:
        inspector = inspect(connection)

        foreign_keys_enabled = connection.execute(
            text("PRAGMA foreign_keys")
        ).scalar_one()

        print("Database initialized.")
        print(
            "Foreign keys enabled:",
            foreign_keys_enabled == 1,
        )
        print(
            "Tables:",
            inspector.get_table_names(),
        )
        print(
            "Room columns:",
            [
                column["name"]
                for column in inspector.get_columns(
                    "rooms"
                )
            ],
        )
        print(
            "Database location:",
            DATABASE_PATH,
        )