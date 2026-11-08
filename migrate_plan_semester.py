import sqlite3
from datetime import datetime

from config import DATABASE_PATH


def migrate():
    path = DATABASE_PATH.resolve()

    if not path.is_file():
        raise RuntimeError(
            "Existing database was not found. Run database.py first."
        )

    connection = sqlite3.connect(
        path.as_uri() + "?mode=rw",
        uri=True,
    )

    try:
        connection.execute("PRAGMA foreign_keys=ON")

        backup_path = path.with_name(
            "routine_before_batch_binding_"
            f"{datetime.now():%Y%m%d_%H%M%S_%f}.db"
        )

        with backup_path.open("xb"):
            pass

        backup = sqlite3.connect(str(backup_path))
        try:
            connection.backup(backup)
        finally:
            backup.close()

        print("Backup:", backup_path)

        connection.execute("BEGIN IMMEDIATE")

        columns = {
            row[1]
            for row in connection.execute(
                "PRAGMA table_info(routine_plans)"
            )
        }

        bindings = []

        plans = connection.execute(
            "SELECT id, name, department_id FROM routine_plans"
        ).fetchall()

        for plan_id, name, department_id in plans:
            semester_ids = [
                row[0]
                for row in connection.execute(
                    "SELECT DISTINCT semester_id "
                    "FROM routine_entries "
                    "WHERE routine_plan_id = ?",
                    (plan_id,),
                ).fetchall()
            ]

            if len(semester_ids) > 1:
                raise RuntimeError(
                    f"Plan {plan_id} ({name}) contains multiple semesters. "
                    "It must be split before migration. "
                    "No changes saved."
                )

            old_binding = None

            if "semester_id" in columns:
                old_binding = connection.execute(
                    "SELECT semester_id FROM routine_plans WHERE id = ?",
                    (plan_id,),
                ).fetchone()[0]

            semester_id = (
                semester_ids[0] if semester_ids else old_binding
            )

            if semester_id is None:
                continue

            owner = connection.execute(
                "SELECT b.department_id FROM semesters s "
                "JOIN batches b ON b.id = s.batch_id "
                "WHERE s.id = ?",
                (semester_id,),
            ).fetchone()

            if owner is None or owner[0] != department_id:
                raise RuntimeError(
                    f"Plan {plan_id} has an invalid Batch/Department."
                )

            if old_binding not in (None, semester_id):
                raise RuntimeError(
                    f"Plan {plan_id} has inconsistent saved classes."
                )

            bindings.append((semester_id, plan_id))

        if "semester_id" not in columns:
            connection.execute(
                "ALTER TABLE routine_plans "
                "ADD COLUMN semester_id INTEGER "
                "REFERENCES semesters(id) ON DELETE RESTRICT"
            )

        connection.execute(
            "CREATE INDEX IF NOT EXISTS "
            "ix_routine_plans_semester_id "
            "ON routine_plans(semester_id)"
        )

        connection.executemany(
            "UPDATE routine_plans SET semester_id = ? WHERE id = ?",
            bindings,
        )

        connection.commit()

        print("Migration complete. Existing classes preserved.")

        rows = connection.execute(
            "SELECT p.id, p.name, b.name, s.number "
            "FROM routine_plans p "
            "LEFT JOIN semesters s ON s.id = p.semester_id "
            "LEFT JOIN batches b ON b.id = s.batch_id "
            "ORDER BY p.id"
        )

        for plan_id, name, batch, number in rows:
            if number is None:
                scope = "Choose Batch/Semester when opening"
            else:
                year = (number + 1) // 2
                term = (number - 1) % 2 + 1
                scope = f"{batch} | {year}-{term}"

            print(f"{plan_id}: {name} -> {scope}")

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


if __name__ == "__main__":
    migrate()