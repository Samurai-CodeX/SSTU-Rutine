import os
import shutil
import sqlite3
from pathlib import Path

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


def _sqlite_backup_file(source_path: Path, dest_path: Path) -> None:
    """Create a consistent SQLite snapshot using SQLite's online backup API."""
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    src_conn = sqlite3.connect(str(source_path))
    dst_conn = sqlite3.connect(str(dest_path))
    try:
        src_conn.backup(dst_conn)
        dst_conn.commit()
    finally:
        dst_conn.close()
        src_conn.close()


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

    _sqlite_backup_file(DATABASE_PATH, backup_path)

    print(
        "Database backup created:",
        backup_path,
    )


def validate_backup_database(backup_path: str | Path) -> None:
    """Verify SQLite integrity and required SSTU Prohor schema compatibility."""
    src = Path(backup_path)
    if not src.exists() or not src.is_file() or src.stat().st_size == 0:
        raise ValueError("Selected backup file does not exist or is empty.")

    try:
        conn = sqlite3.connect(str(src))
    except sqlite3.Error as err:
        raise ValueError(f"Could not open SQLite database: {err}") from err

    try:
        try:
            integrity = conn.execute("PRAGMA integrity_check").fetchone()
        except sqlite3.DatabaseError as err:
            raise ValueError(f"Invalid or corrupted SQLite file: {err}") from err

        if not integrity or str(integrity[0]).lower() != "ok":
            raise ValueError("Backup failed SQLite integrity check.")

        existing_tables = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }
        required_tables = set(Base.metadata.tables.keys())
        missing = sorted(required_tables - existing_tables)
        if missing:
            raise ValueError(
                "Backup is missing required application table(s): "
                + ", ".join(missing)
            )

        required_columns = {
            "routine_plans": {"id", "department_id", "name", "academic_session", "status"},
            "teachers": {"id", "department_id", "name", "code"},
            "courses": {"id", "department_id", "full_code", "credits"},
            "routine_entries": {
                "id", "routine_plan_id", "semester_id",
                "course_offering_id", "teacher_id", "day_of_week", "slot_number",
            },
        }
        for table_name, req_cols in required_columns.items():
            cols = {
                row[1]
                for row in conn.execute(f"PRAGMA table_info({table_name})").fetchall()
            }
            missing_cols = sorted(req_cols - cols)
            if missing_cols:
                raise ValueError(
                    f"Backup table '{table_name}' is incompatible (missing: {', '.join(missing_cols)})."
                )
    finally:
        conn.close()


def backup_database(
    destination_path: str | Path,
    source_path: str | Path | None = None,
) -> Path:
    """Admin-only consistent database backup using SQLite's backup API."""
    from teacher_auth import require_admin

    require_admin()
    src = Path(source_path) if source_path is not None else Path(DATABASE_PATH)
    dst = Path(destination_path)
    if not src.exists():
        raise ValueError("Source database does not exist.")
    if src.resolve() == dst.resolve():
        raise ValueError("Backup destination must be different from the live database.")

    tmp_dst = dst.with_name(f".{dst.name}.tmp")
    try:
        _sqlite_backup_file(src, tmp_dst)
        validate_backup_database(tmp_dst)
        os.replace(tmp_dst, dst)
        return dst
    finally:
        if tmp_dst.exists():
            tmp_dst.unlink(missing_ok=True)


def restore_database(
    backup_path: str | Path,
    target_path: str | Path | None = None,
    auth_manager=None,
    on_before_replace=None,
) -> Path:
    """Admin-only validated restore with recovery backup, connection cleanup,
    session invalidation, and automatic recovery on failure.
    """
    from teacher_auth import require_admin, set_active_account

    require_admin()
    src = Path(backup_path)
    dst = Path(target_path) if target_path is not None else Path(DATABASE_PATH)

    # 1. Validate backup integrity and schema before touching the live DB.
    validate_backup_database(src)

    # 2. Create a consistent recovery backup of the current live database.
    recovery_path = dst.with_name(f"{dst.stem}_pre_restore_recovery{dst.suffix}")
    had_original = dst.exists()
    if had_original:
        _sqlite_backup_file(dst, recovery_path)

    # 3. Safely close SQLAlchemy and auth connections before replacing.
    engine.dispose()
    if auth_manager is not None:
        auth_manager.close()
    if on_before_replace is not None:
        on_before_replace()

    # 4. Restore via SQLite backup API and migrate/invalidate sessions.
    try:
        for sidecar_suffix in ("-wal", "-shm"):
            sidecar = Path(f"{dst}{sidecar_suffix}")
            if sidecar.exists():
                sidecar.unlink()

        _sqlite_backup_file(src, dst)

        # Migrate & invalidate any stored sessions in the restored database.
        if dst.resolve() == Path(DATABASE_PATH).resolve():
            migrate_database()

        conn = sqlite3.connect(str(dst))
        try:
            has_sessions = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='teacher_sessions'"
            ).fetchone()
            if has_sessions:
                with conn:
                    conn.execute("DELETE FROM teacher_sessions")
        finally:
            conn.close()

        set_active_account(None)
        return recovery_path
    except Exception:
        engine.dispose()
        if had_original and recovery_path.exists():
            for sidecar_suffix in ("-wal", "-shm"):
                sidecar = Path(f"{dst}{sidecar_suffix}")
                if sidecar.exists():
                    sidecar.unlink()
            if dst.exists():
                dst.unlink()
            _sqlite_backup_file(recovery_path, dst)
        raise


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

    # Repair invalid legacy requirements while retaining valid saved choices.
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

        # Defaults repair invalid legacy values, never overwrite an explicit
        # valid requirement or split an existing longer lab block on restart.
        exp_weekly = weekly if isinstance(weekly,int) and 1<=weekly<=20 else exp_weekly
        exp_consec = consec if isinstance(consec,int) and 1<=consec<=4 else exp_consec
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


def migrate_routine_plans(connection, inspector):
    if "routine_plans" not in inspector.get_table_names():
        return

    table_sql = connection.execute(
        text(
            "SELECT sql FROM sqlite_master "
            "WHERE type = 'table' AND name = 'routine_plans'"
        )
    ).scalar_one_or_none()

    needs_rebuild = table_sql is None or "'Published'" not in table_sql
    if needs_rebuild:
        fk_state = connection.execute(text("PRAGMA foreign_keys")).scalar_one()
        connection.execute(text("PRAGMA foreign_keys = OFF"))
        try:
            connection.execute(
                text(
                    """
                    CREATE TABLE routine_plans_new (
                        id INTEGER PRIMARY KEY,
                        department_id INTEGER NOT NULL REFERENCES departments(id) ON DELETE RESTRICT,
                        semester_id INTEGER REFERENCES semesters(id) ON DELETE RESTRICT,
                        name VARCHAR(150) NOT NULL,
                        academic_session VARCHAR(20) NOT NULL,
                        status VARCHAR(20) NOT NULL DEFAULT 'Draft',
                        created_at DATETIME NOT NULL,
                        updated_at DATETIME NOT NULL,
                        CONSTRAINT uq_routine_plan_identity UNIQUE (department_id, academic_session, name),
                        CONSTRAINT ck_routine_plan_status CHECK (status IN ('Draft', 'Published'))
                    )
                    """
                )
            )
            connection.execute(
                text(
                    """
                    INSERT INTO routine_plans_new (
                        id, department_id, semester_id, name, academic_session,
                        status, created_at, updated_at
                    )
                    SELECT
                        id, department_id, semester_id, name, academic_session,
                        'Draft', created_at, updated_at
                    FROM routine_plans
                    """
                )
            )
            connection.execute(text("DROP TABLE routine_plans"))
            connection.execute(text("ALTER TABLE routine_plans_new RENAME TO routine_plans"))
            connection.execute(
                text(
                    "CREATE INDEX IF NOT EXISTS ix_routine_plans_department_id "
                    "ON routine_plans (department_id)"
                )
            )
            connection.execute(
                text(
                    "CREATE INDEX IF NOT EXISTS ix_routine_plans_semester_id "
                    "ON routine_plans (semester_id)"
                )
            )
        finally:
            connection.execute(text(f"PRAGMA foreign_keys = {int(fk_state)}"))
    else:
        connection.execute(
            text(
                "UPDATE routine_plans SET status = 'Draft' "
                "WHERE status NOT IN ('Draft', 'Published')"
            )
        )


def migrate_teacher_accounts_table(connection, inspector):
    if "teacher_accounts" not in inspector.get_table_names():
        return

    from teacher_auth import TeacherAuthManager

    raw_conn = connection.connection
    TeacherAuthManager._migrate_teacher_accounts(raw_conn)


def migrate_schedule_settings(connection, inspector):
    if "schedule_settings" not in inspector.get_table_names():
        return
    columns = {column["name"] for column in inspector.get_columns("schedule_settings")}
    if "working_days" not in columns:
        connection.execute(text("ALTER TABLE schedule_settings ADD COLUMN working_days VARCHAR(120)"))


def migrate_routine_teacher_guards(connection):
    if not {'routine_entries','course_offerings'}.issubset(inspect(connection).get_table_names()):
        return
    for name,event in (('insert','INSERT'),('update','UPDATE OF teacher_id, course_offering_id, semester_id')):
        connection.exec_driver_sql(f"""CREATE TRIGGER IF NOT EXISTS routine_offering_teacher_{name}
            BEFORE {event} ON routine_entries
            WHEN NOT EXISTS (SELECT 1 FROM course_offerings
                             WHERE id=NEW.course_offering_id AND teacher_id=NEW.teacher_id
                             AND semester_id=NEW.semester_id)
            BEGIN SELECT RAISE(ABORT,'Routine teacher must match its Course Offering'); END""")


ACADEMIC_SYNC_TABLES = (
    'departments', 'batches', 'semesters', 'teachers', 'courses',
    'course_offerings', 'rooms', 'schedule_settings', 'routine_plans', 'routine_entries',
)


def migrate_academic_change_tracking(connection, inspector):
    """Persist one academic revision so every app instance can notice commits."""
    connection.exec_driver_sql('''CREATE TABLE IF NOT EXISTS app_data_revision (
        id INTEGER PRIMARY KEY CHECK (id = 1), revision INTEGER NOT NULL DEFAULT 0)''')
    connection.exec_driver_sql('INSERT OR IGNORE INTO app_data_revision (id, revision) VALUES (1, 0)')
    tables = set(inspector.get_table_names())
    for table in ACADEMIC_SYNC_TABLES:
        if table not in tables:
            continue
        for operation in ('INSERT', 'UPDATE', 'DELETE'):
            connection.exec_driver_sql(f'''CREATE TRIGGER IF NOT EXISTS academic_revision_{table}_{operation.lower()}
                AFTER {operation} ON {table}
                BEGIN UPDATE app_data_revision SET revision = revision + 1 WHERE id = 1; END''')


def migrate_department_schedule_tables(connection):
    """Add optional department/current-semester preferences without backfills."""
    from models import BatchScheduleTarget, DepartmentScheduleConfig
    BatchScheduleTarget.__table__.create(connection, checkfirst=True)
    DepartmentScheduleConfig.__table__.create(connection, checkfirst=True)


def migrate_database():
    with engine.begin() as connection:
        inspector = inspect(connection)

        migrate_batches(connection, inspector)
        migrate_semesters(connection, inspector)
        migrate_teachers(connection, inspector)
        migrate_courses(connection, inspector)
        migrate_routine_plans(connection, inspector)
        migrate_course_offerings(connection, inspector)
        migrate_teacher_accounts_table(connection, inspector)
        migrate_schedule_settings(connection, inspector)
        migrate_routine_teacher_guards(connection)
        migrate_department_schedule_tables(connection)
        migrate_academic_change_tracking(connection, inspector)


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
