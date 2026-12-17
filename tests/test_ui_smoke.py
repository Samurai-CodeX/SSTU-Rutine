"""Minimal offscreen UI smoke checks (no timing-sensitive animation assertions)."""

from __future__ import annotations

import batch_service
import course_offering_service
import course_service
import department_service
import room_service
import routine_entry_service
import routine_plan_service
import semester_service
import teacher_service
from PySide6.QtWidgets import QApplication
from firstWindow import MainWindow
from teacher_auth import TeacherAuthManager, set_active_account
from tests.isolated_db import IsolatedDBTestCase


class TestUISmoke(IsolatedDBTestCase):
    def test_mainwindow_navigation_dashboard_and_badges(self) -> None:
        app = QApplication.instance() or QApplication([])
        auth = TeacherAuthManager(self.db_path)
        admin = auth.setup_first_admin("ADM", "Admin", "admin@sstu.ac.bd", "Admin1234")
        t1_acc = auth.register("T1", "Teacher One", "t1@sstu.ac.bd", "Pass1234")

        set_active_account(admin)
        d1 = department_service.create_department("CSE", "CSE")
        t1 = teacher_service.create_teacher(d1, "Teacher One", "T1", email="t1@sstu.ac.bd")
        TeacherAuthManager(self.db_path)
        t1_acc = auth.get_teacher(t1_acc.id)

        c1 = course_service.create_course(d1, "CSE-1101", "CSE 1101", "CS 1", 3.0, "Core Course", "Theory")
        b1 = batch_service.create_batch(d1, "B1", 2025, 2025)
        s1 = semester_service.create_semester(b1, 1, 1)
        off1 = course_offering_service.create_course_offering(s1, c1, t1, 3, 1)
        r1 = room_service.create_room(d1, "AB", "101", "Classroom")
        p1 = routine_plan_service.create_routine_plan(d1, "Plan 1", "2025-2026", s1)
        routine_entry_service.place_course_offering(p1, s1, off1, r1, "Sunday", 1)
        routine_plan_service.publish_routine_plan(p1)

        set_active_account(None)
        win = MainWindow()
        win.show()

        # Logged-out landing
        self.assertEqual(win.overview_page.stack.currentIndex(), 0)
        self.assertFalse(win.nav_group.button(1).isVisible())
        self.assertFalse(win.nav_group.button(2).isVisible())
        self.assertFalse(win.nav_group.button(3).isVisible())

        # Teacher login -> Dashboard + pie chart + Published schedule
        win.teacher_auth_page._set_active_session(auth.login("T1", "Pass1234"))
        self.assertEqual(win.overview_page.stack.currentIndex(), 1)
        self.assertGreaterEqual(win.overview_page.pie_series.count(), 1)
        self.assertIn("Weekly workload: 3 classes", win.overview_page.teaching_summary_lbl.text())
        self.assertEqual(win.overview_page.stat_labels["courses"].text(), "1")
        self.assertEqual(win.overview_page.stat_labels["departments"].text(), "1")
        self.assertFalse(win.overview_page.stat_cards["teachers"].isVisible())
        self.assertFalse(win.overview_page.stat_cards["routines"].isVisible())
        self.assertFalse(win.nav_group.button(1).isVisible())
        self.assertTrue(win.nav_group.button(3).isVisible())

        # Admin login -> all 5 tabs & GeneratePage status badge
        win.teacher_auth_page._set_active_session(auth.login("ADM", "Admin1234"))
        self.assertTrue(all(card.isVisible() for card in win.overview_page.stat_cards.values()))
        self.assertTrue(all(win.nav_group.button(i).isVisible() for i in range(5)))
        win._navigate_to(2)
        self.assertEqual(win.pages.currentIndex(), 2)
        self.assertIn("Published", win.generate_page.plans_table.item(0, 6).text())

        win.close()
