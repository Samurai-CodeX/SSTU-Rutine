import sqlite3
from datetime import datetime

from config import DATABASE_PATH
from course_service import compute_short_name


def migrate():
    path = DATABASE_PATH.resolve()

    if not path.is_file():
        raise RuntimeError(
            "Existing database was not found at: " + str(path)
        )

    connection = sqlite3.connect(
        path.as_uri() + "?mode=rw",
        uri=True,
    )

    try:
        connection.execute("PRAGMA foreign_keys=ON")

        backup_path = path.with_name(
            "routine_before_course_short_name_"
            f"{datetime.now():%Y%m%d_%H%M%S_%f}.db"
        )

        with backup_path.open("xb"):
            pass

        backup = sqlite3.connect(str(backup_path))
        try:
            connection.backup(backup)
        finally:
            backup.close()

        print("Backup created at:", backup_path)

        connection.execute("BEGIN IMMEDIATE")

        columns = {
            row[1]
            for row in connection.execute(
                "PRAGMA table_info(courses)"
            )
        }

        if "short_name" not in columns:
            print("Adding 'short_name' column to courses table...")
            connection.execute(
                "ALTER TABLE courses ADD COLUMN short_name VARCHAR(30)"
            )
            print("Column 'short_name' added successfully.")
        else:
            print("Column 'short_name' already exists in courses table.")

        courses = connection.execute(
            "SELECT id, full_code, title, short_name FROM courses"
        ).fetchall()

        updated_count = 0
        for course_id, full_code, title, existing_short in courses:
            if not existing_short or not str(existing_short).strip():
                generated_short = compute_short_name(title or "")
                if generated_short:
                    connection.execute(
                        "UPDATE courses SET short_name = ? WHERE id = ?",
                        (generated_short, course_id),
                    )
                    updated_count += 1
                    print(f"  [{full_code}] '{title}' -> set short_name = '{generated_short}'")
            else:
                print(f"  [{full_code}] '{title}' -> existing short_name = '{existing_short}'")

        connection.commit()
        print(f"\nMigration complete! {updated_count} course(s) updated with short names.")

    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


if __name__ == "__main__":
    migrate()
