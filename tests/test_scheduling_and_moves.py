"""Regression tests for credit rules, auto_schedule_service, and routine_entry_service moves/swaps."""

from __future__ import annotations
from datetime import time

import auto_schedule_service
import batch_service
import course_offering_service
import course_service
import department_service
import room_service
import routine_entry_service
import routine_plan_service
import semester_service
import teacher_service
from teacher_auth import TeacherAuthManager, set_active_account
from tests.isolated_db import IsolatedDBTestCase


class TestSchedulingAndMoves(IsolatedDBTestCase):
    def _seed_admin_and_dept(self):
        auth = TeacherAuthManager(self.db_path)
        admin = auth.setup_first_admin("ADM", "Admin", "admin@sstu.ac.bd", "Admin1234")
        set_active_account(admin)
        d_id = department_service.create_department("CSE", "CSE")
        return d_id

    def test_credit_rules_and_max_credit_cap(self) -> None:
        d_id = self._seed_admin_and_dept()
        with self.assertRaises(ValueError):
            course_service.create_course(d_id, "CSE-4000", "CSE 4000", "Too High", 4.0, "Core Course", "Theory")

        self.assertEqual(course_offering_service.calculate_offering_defaults(3.0, "Theory"), (3, 1))
        self.assertEqual(course_offering_service.calculate_offering_defaults(2.0, "Theory"), (2, 1))
        self.assertEqual(course_offering_service.calculate_offering_defaults(1.5, "Lab"), (1, 2))

    def test_auto_schedule_keeps_labs_in_consecutive_teaching_slots(self) -> None:
        d_id = self._seed_admin_and_dept()
        t1 = teacher_service.create_teacher(d_id, "Teacher 1", "T1")
        t2 = teacher_service.create_teacher(d_id, "Teacher 2", "T2")
        c_th = course_service.create_course(d_id, "CSE-1101", "CSE 1101", "Theory 1", 3.0, "Core Course", "Theory")
        c_lab = course_service.create_course(d_id, "CSE-1102", "CSE 1102", "Lab 1", 1.5, "Core Course", "Lab")
        b1 = batch_service.create_batch(d_id, "Batch 1", 2025, 2025)
        s1 = semester_service.create_semester(b1, 1, 1)
        course_offering_service.create_course_offering(s1, c_th, t1, 3, 1)
        course_offering_service.create_course_offering(s1, c_lab, t2, 1, 2)
        room_service.create_room(d_id, "AB", "101", "Classroom")
        room_service.create_room(d_id, "AB", "Lab-1", "Lab")
        p1 = routine_plan_service.create_routine_plan(d_id, "Plan 1", "2025-2026", s1)

        res = auto_schedule_service.auto_schedule_routine_plan(p1, clear_existing=True)
        self.assertTrue(res["success"], res["message"])

        entries = routine_entry_service.get_routine_entries(p1)
        self.assertEqual(len(entries), 5)  # 3 theory + 2 lab slots

        # Lunch is an allowed pause between the two consecutive teaching slots.
        lab_entries = sorted([e for e in entries if e.teacher_id == t2], key=lambda e: e.slot_number)
        self.assertEqual(len(lab_entries), 2)
        self.assertEqual(lab_entries[0].day_of_week, lab_entries[1].day_of_week)
        self.assertEqual(lab_entries[1].slot_number, lab_entries[0].slot_number + 1)
        self.assertFalse(any(e.start_time < time(13,30)
                             and e.end_time > time(13) for e in lab_entries))

    def test_moves_swaps_and_cross_batch_conflicts(self) -> None:
        d_id = self._seed_admin_and_dept()
        t1 = teacher_service.create_teacher(d_id, "Teacher 1", "T1")
        t2 = teacher_service.create_teacher(d_id, "Teacher 2", "T2")
        c1 = course_service.create_course(d_id, "CSE-1101", "CSE 1101", "CS 1", 3.0, "Core Course", "Theory")
        c2 = course_service.create_course(d_id, "CSE-1103", "CSE 1103", "CS 2", 3.0, "Core Course", "Theory")
        c_lab = course_service.create_course(d_id, "CSE-1102", "CSE 1102", "Lab 1", 1.5, "Core Course", "Lab")

        b1 = batch_service.create_batch(d_id, "B1", 2025, 2025)
        b2 = batch_service.create_batch(d_id, "B2", 2024, 2024)
        s1 = semester_service.create_semester(b1, 1, 1)
        s2 = semester_service.create_semester(b2, 2, 1)

        off1 = course_offering_service.create_course_offering(s1, c1, t1, 3, 1)
        off2 = course_offering_service.create_course_offering(s1, c2, t2, 3, 1)
        off_lab = course_offering_service.create_course_offering(s1, c_lab, t1, 1, 2)
        off_b2 = course_offering_service.create_course_offering(s2, c1, t2, 3, 1)

        r1 = room_service.create_room(d_id, "AB", "101", "Classroom")
        r2 = room_service.create_room(d_id, "AB", "102", "Classroom")
        r_lab = room_service.create_room(d_id, "AB", "Lab-1", "Lab")

        p1 = routine_plan_service.create_routine_plan(d_id, "P1", "2025-2026", s1)
        p2 = routine_plan_service.create_routine_plan(d_id, "P2", "2025-2026", s2)

        routine_entry_service.place_course_offering(p1, s1, off1, r1, "Sunday", 1)
        routine_entry_service.place_course_offering(p1, s1, off2, r1, "Sunday", 2)
        routine_entry_service.place_course_offering(p1, s1, off_lab, r_lab, "Monday", 2)
        routine_entry_service.place_course_offering(p2, s2, off_b2, r2, "Tuesday", 1)

        # Same-session lab drag onto sibling slot succeeds silently
        self.assertTrue(routine_entry_service.move_routine_session(p1, "Monday", 2, "Monday", 3))

        # Moving to slot 4 keeps the entire session across the lunch pause.
        routine_entry_service.move_routine_session(p1, "Monday", 2, "Monday", 4)
        self.assertEqual({e.slot_number for e in routine_entry_service.get_routine_entries(p1)
                          if e.course_offering_id == off_lab},{4,5})

        # Same-batch swap between Sunday Slot 1 (off1) and Sunday Slot 2 (off2)
        routine_entry_service.move_routine_session(p1, "Sunday", 1, "Sunday", 2)
        entries = {(e.day_of_week, e.slot_number): e.course_offering_id for e in routine_entry_service.get_routine_entries(p1)}
        self.assertEqual(entries[("Sunday", 1)], off2)
        self.assertEqual(entries[("Sunday", 2)], off1)

        # Cross-batch teacher conflict blocked when moving off2 (teacher t2) to Tuesday Slot 1 (occupied by off_b2 with t2)
        with self.assertRaises(ValueError):
            routine_entry_service.move_routine_session(p1, "Sunday", 1, "Tuesday", 1)
