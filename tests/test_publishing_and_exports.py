"""Regression tests for Draft/Published workflow, publish conflict checks, and PDF exports."""

from __future__ import annotations

from datetime import time

import batch_service
import course_offering_service
import course_service
import database
import department_service
import models
import room_service
import routine_entry_service
import routine_plan_service
import routines_page
import semester_service
import teacher_service
from PySide6.QtWidgets import QApplication
from teacher_auth import AuthorizationError, TeacherAuthManager, set_active_account
from tests.isolated_db import IsolatedDBTestCase


class TestPublishingAndExports(IsolatedDBTestCase):
    def test_publish_validation_locking_and_multi_plan_exports(self) -> None:
        auth = TeacherAuthManager(self.db_path)
        admin = auth.setup_first_admin("ADM", "Admin", "admin@sstu.ac.bd", "Admin1234")
        t1_acc = auth.register("T1", "Teacher One", "t1@sstu.ac.bd", "Pass1234")

        set_active_account(admin)
        d1 = department_service.create_department("CSE", "CSE")
        t1 = teacher_service.create_teacher(d1, "Teacher One", "T1", email="t1@sstu.ac.bd")
        t2 = teacher_service.create_teacher(d1, "Teacher Two", "T2", email="t2@sstu.ac.bd")
        TeacherAuthManager(self.db_path)
        t1_acc = auth.get_teacher(t1_acc.id)

        c1 = course_service.create_course(d1, "CSE-1101", "CSE 1101", "CS 1", 3.0, "Core Course", "Theory", "CS1")
        c_lab = course_service.create_course(d1, "CSE-1102", "CSE 1102", "Lab 1", 1.5, "Core Course", "Lab", "LB1")
        b1 = batch_service.create_batch(d1, "B1", 2025, 2025)
        b2 = batch_service.create_batch(d1, "B2", 2024, 2024)
        s1 = semester_service.create_semester(b1, 1, 1)
        s2 = semester_service.create_semester(b2, 2, 1)

        off1 = course_offering_service.create_course_offering(s1, c1, t1, 3, 1)
        off2 = course_offering_service.create_course_offering(s2, c_lab, t1, 1, 2)
        off3 = course_offering_service.create_course_offering(s2, c1, t2, 3, 1)
        r1 = room_service.create_room(d1, "AB", "101", "Classroom")
        r_lab = room_service.create_room(d1, "AB", "Lab-1", "Lab")

        p1 = routine_plan_service.create_routine_plan(d1, "Plan B1", "2025-2026", s1)
        p2 = routine_plan_service.create_routine_plan(d1, "Plan B2", "2025-2026", s2)
        p_draft = routine_plan_service.create_routine_plan(d1, "Plan Draft", "2025-2026", s2)

        routine_entry_service.place_course_offering(p1, s1, off1, r1, "Sunday", 1)
        routine_plan_service.publish_routine_plan(p1)

        # Published plan is locked
        with self.assertRaises(ValueError):
            routine_plan_service.update_routine_plan(p1, d1, "Renamed", "2025-2026", s1)
        with self.assertRaises(ValueError):
            routine_entry_service.place_course_offering(p1, s1, off1, r1, "Monday", 1)

        # Cross-plan teacher conflict blocks publish
        with database.SessionLocal() as s:
            s.add(
                models.RoutineEntry(
                    routine_plan_id=p2, semester_id=s2, course_offering_id=off2,
                    teacher_id=t1, room_id=r_lab, day_of_week="Sunday", slot_number=1,
                    start_time=time(9, 0), end_time=time(9, 50),
                )
            )
            s.commit()
        with self.assertRaises(ValueError):
            routine_plan_service.publish_routine_plan(p2)

        # Fix conflict and publish p2
        with database.SessionLocal() as s:
            s.query(models.RoutineEntry).filter_by(routine_plan_id=p2).delete()
            s.commit()
        routine_entry_service.place_course_offering(p2, s2, off2, r_lab, "Monday", 1)
        routine_plan_service.publish_routine_plan(p2)

        # Draft entry for T2
        routine_entry_service.place_course_offering(p_draft, s2, off3, r1, "Tuesday", 2)

        # Teacher export aggregates Published plans only & renders light-mode logo PDF
        QApplication.instance() or QApplication([])
        set_active_account(t1_acc)
        snap = routines_page.teacher_pdf_snapshot(t1)
        self.assertIn(("Sunday", 1), snap["cells"])
        self.assertIn(("Monday", 1), snap["cells"])
        self.assertIn(("Monday", 2), snap["cells"])
        pdf_bytes = routines_page.build_routine_pdf(snap)
        self.assertTrue(pdf_bytes.startswith(b"%PDF-"))

        with self.assertRaises(AuthorizationError):
            routines_page.teacher_pdf_snapshot(t2)
        with self.assertRaises(AuthorizationError):
            routines_page.room_pdf_snapshot(r1)

        # Admin room export aggregates across plans
        set_active_account(admin)
        room_snap = routines_page.room_pdf_snapshot(r1)
        self.assertIn(("Sunday", 1), room_snap["cells"])
        self.assertIn(("Tuesday", 2), room_snap["cells"])
        self.assertTrue(routines_page.build_routine_pdf(room_snap).startswith(b"%PDF-"))

        # Return to draft unlocks editing
        routine_plan_service.return_routine_plan_to_draft(p1)
        routine_plan_service.update_routine_plan(p1, d1, "Plan B1 Renamed", "2025-2026", s1)
