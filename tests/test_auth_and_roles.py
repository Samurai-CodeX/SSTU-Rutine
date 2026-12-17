"""Regression tests for teacher_auth, teacher linking, roles, Remember Me, and backup/restore."""

from __future__ import annotations

import sqlite3
import stat
from datetime import datetime, timedelta, timezone

import database
import department_service
import models
import teacher_service
from teacher_auth import (
    AuthenticationError,
    AuthorizationError,
    ROLE_ADMIN,
    ROLE_TEACHER,
    RegistrationError,
    TeacherAuthManager,
    ValidationError,
    get_active_account,
    hash_password,
    save_remembered_token,
    set_active_account,
    verify_password,
)
from tests.isolated_db import IsolatedDBTestCase


class TestAuthRolesAndBackup(IsolatedDBTestCase):
    def test_password_hashing_and_auth_lifecycle(self) -> None:
        h = hash_password("Secret123")
        self.assertTrue(verify_password("Secret123", h))
        self.assertFalse(verify_password("Wrong123", h))

        auth = TeacherAuthManager(self.db_path)
        with self.assertRaises(ValidationError):
            auth.register("R", "Short Code", "r@sstu.ac.bd", "Pass1234")
        with self.assertRaises(ValidationError):
            auth.register("RA", "Dr. RA", "bad-email", "Pass1234")
        with self.assertRaises(ValidationError):
            auth.register("RA", "Dr. RA", "ra@sstu.ac.bd", "short1")

        acc = auth.register("ra", "Dr. Rahim", "Rahim@SSTU.ac.bd", "Teacher123", "cse", "Prof")
        self.assertEqual(acc.teacher_code, "RA")
        self.assertEqual(acc.role, ROLE_TEACHER)

        with self.assertRaises(RegistrationError):
            auth.register("RA", "Dup", "other@sstu.ac.bd", "Teacher123")

        s1 = auth.login("rahim@sstu.ac.bd", "Teacher123")
        s2 = auth.login("RA", "Teacher123")
        self.assertEqual(auth.verify_session(s1.token).id, acc.id)
        self.assertTrue(auth.logout(s1.token))
        self.assertIsNone(auth.verify_session(s1.token))

        auth.change_password(acc.id, "Teacher123", "NewPass456")
        self.assertIsNone(auth.verify_session(s2.token))
        with self.assertRaises(AuthenticationError):
            auth.login("RA", "Teacher123")

        s3 = auth.login("RA", "NewPass456")
        self.assertTrue(auth.deactivate_account(acc.id))
        self.assertIsNone(auth.verify_session(s3.token))
        with self.assertRaises(AuthenticationError):
            auth.login("RA", "NewPass456")

    def test_teacher_id_backfill_ambiguity_and_profile_edit(self) -> None:
        with database.SessionLocal() as s:
            d1 = models.Department(name="CSE", code="CSE")
            d2 = models.Department(name="EEE", code="EEE")
            s.add_all([d1, d2])
            s.flush()
            t_ra = models.Teacher(department_id=d1.id, name="Dr. RA", code="RA", email=None)
            t_mna = models.Teacher(department_id=d1.id, name="Dr. MNA", code="MNA", email="mna@sstu.ac.bd")
            t_dup1 = models.Teacher(department_id=d1.id, name="Dup1", code="DUP", email=None)
            t_dup2 = models.Teacher(department_id=d2.id, name="Dup2", code="DUP", email=None)
            t_c1 = models.Teacher(department_id=d1.id, name="C1", code="CONF", email="a@sstu.ac.bd")
            t_c2 = models.Teacher(department_id=d2.id, name="C2", code="OTHER", email="b@sstu.ac.bd")
            s.add_all([t_ra, t_mna, t_dup1, t_dup2, t_c1, t_c2])
            s.commit()
            ra_id, mna_id = t_ra.id, t_mna.id

        raw = sqlite3.connect(self.db_path)
        raw.execute(
            """
            CREATE TABLE teacher_accounts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                teacher_code TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE,
                department_code TEXT NOT NULL DEFAULT '',
                designation TEXT NOT NULL DEFAULT '',
                password_hash TEXT NOT NULL,
                is_active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL,
                last_login_at TEXT
            )
            """
        )
        raw.execute(
            "CREATE TABLE teacher_sessions (token TEXT PRIMARY KEY, teacher_id INTEGER NOT NULL, created_at TEXT NOT NULL, expires_at TEXT NOT NULL)"
        )
        raw.executemany(
            "INSERT INTO teacher_accounts (teacher_code, name, email, password_hash, created_at) VALUES (?, ?, ?, ?, ?)",
            [
                ("RA", "RA", "ra@sstu.ac.bd", "h", "2026-01-01T00:00:00+00:00"),
                ("MNA2", "MNA", "mna@sstu.ac.bd", "h", "2026-01-01T00:00:00+00:00"),
                ("DUP", "Dup", "dup@sstu.ac.bd", "h", "2026-01-01T00:00:00+00:00"),
                ("CONF", "Conf", "b@sstu.ac.bd", "h", "2026-01-01T00:00:00+00:00"),
                ("NONE", "None", "none@sstu.ac.bd", "h", "2026-01-01T00:00:00+00:00"),
            ],
        )
        raw.commit()
        raw.close()

        auth = TeacherAuthManager(self.db_path)
        conn = sqlite3.connect(self.db_path)
        by_code = {
            row[1]: auth.get_teacher(row[0])
            for row in conn.execute("SELECT id, teacher_code FROM teacher_accounts").fetchall()
        }
        conn.close()

        self.assertEqual(by_code["RA"].teacher_id, ra_id)
        self.assertEqual(by_code["MNA2"].teacher_id, mna_id)
        self.assertIsNone(by_code["DUP"].teacher_id)
        self.assertIsNone(by_code["CONF"].teacher_id)
        self.assertIsNone(by_code["NONE"].teacher_id)

        updated = auth.update_profile(by_code["RA"].id, "RA_NEW", "New RA", "ra_new@sstu.ac.bd")
        self.assertEqual(updated.teacher_id, ra_id)
        self.assertEqual(updated.role, ROLE_TEACHER)
        with database.SessionLocal() as s:
            self.assertEqual(s.get(models.Teacher, ra_id).code, "RA")

    def test_first_admin_and_service_permissions(self) -> None:
        auth = TeacherAuthManager(self.db_path)
        t_acc = auth.register("T1", "Teacher One", "t1@sstu.ac.bd", "Pass1234")
        self.assertEqual(t_acc.role, ROLE_TEACHER)

        self.assertFalse(auth.has_admin())
        admin = auth.setup_first_admin("ADM", "Admin", "admin@sstu.ac.bd", "Admin1234")
        self.assertEqual(admin.role, ROLE_ADMIN)
        self.assertTrue(auth.has_admin())
        self.assertEqual(auth.get_teacher(t_acc.id).role, ROLE_TEACHER)

        with self.assertRaises(AuthorizationError):
            auth.setup_first_admin("ADM2", "Admin 2", "admin2@sstu.ac.bd", "Admin1234")

        for actor in (None, t_acc):
            set_active_account(actor)
            with self.assertRaises(AuthorizationError):
                department_service.create_department("CSE", "CSE")
        self.assertEqual(len(department_service.get_departments()), 0)

        set_active_account(admin)
        d_id = department_service.create_department("CSE", "CSE")
        teacher_service.create_teacher(d_id, "Teacher One", "T1", email="t1@sstu.ac.bd")
        self.assertEqual(len(department_service.get_departments()), 1)

    def test_remember_me_and_backup_restore(self) -> None:
        auth = TeacherAuthManager(self.db_path)
        admin = auth.setup_first_admin("ADM", "Admin", "admin@sstu.ac.bd", "Admin1234")
        teacher = auth.register("T1", "T1", "t1@sstu.ac.bd", "Pass1234")

        # Token permissions & expiry/malformed validation
        sess = auth.login("T1", "Pass1234")
        save_remembered_token(sess.token, self.token_path)
        self.assertEqual(stat.S_IMODE(self.token_path.stat().st_mode), 0o600)
        self.assertIsNotNone(auth.get_session(sess.token))

        conn = sqlite3.connect(self.db_path)
        conn.execute(
            "UPDATE teacher_sessions SET expires_at = ? WHERE token = ?",
            ((datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat(), sess.token),
        )
        conn.commit()
        conn.close()
        self.assertIsNone(auth.get_session(sess.token))
        self.assertIsNone(auth.get_session("!!bad token!!"))

        # Backup & restore
        set_active_account(admin)
        department_service.create_department("CSE", "CSE")
        backup_path = self.tmp_path / "backup.db"
        database.backup_database(backup_path, source_path=self.db_path)
        department_service.create_department("EEE", "EEE")
        self.assertEqual(len(department_service.get_departments()), 2)

        set_active_account(teacher)
        with self.assertRaises(AuthorizationError):
            database.restore_database(backup_path, target_path=self.db_path, auth_manager=auth)

        set_active_account(admin)
        corrupt = self.tmp_path / "corrupt.db"
        corrupt.write_text("corrupt", encoding="utf-8")
        with self.assertRaises(ValueError):
            database.restore_database(corrupt, target_path=self.db_path, auth_manager=auth)
        self.assertEqual(len(department_service.get_departments()), 2)

        rec = database.restore_database(backup_path, target_path=self.db_path, auth_manager=auth)
        self.assertTrue(rec.exists())
        self.assertIsNone(get_active_account())
        self.assertEqual([d.code for d in department_service.get_departments()], ["CSE"])
