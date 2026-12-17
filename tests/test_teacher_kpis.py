"""Teacher assignment counts and role switching, using only temporary data."""
from tests.isolated_db import IsolatedDBTestCase

from unittest.mock import patch

from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtWidgets import QApplication
from sqlalchemy.exc import SQLAlchemyError

import batch_service
import course_offering_service
import course_service
import department_service
import routine_plan_service
import semester_service
import teacher_service
from overview_page import OverviewPage
from styles import APP_STYLE
from teacher_auth import TeacherAuthManager, set_active_account


class TestTeacherKpis(IsolatedDBTestCase):
    def setUp(self):
        super().setUp()
        self.app = QApplication.instance() or QApplication([])
        self.app.setStyleSheet(APP_STYLE)
        self.auth = TeacherAuthManager(self.db_path)
        self.admin = self.auth.setup_first_admin("ADM", "Admin", "admin@test.com", "Admin1234")
        set_active_account(self.admin)
        departments = [department_service.create_department(name, code) for name, code in (
            ("Computing", "CSE"), ("Mathematics", "MAT"), ("Physics", "PHY"))]
        teacher = teacher_service.create_teacher(departments[2], "Teacher One", "T1")
        other_teacher = teacher_service.create_teacher(departments[0], "Other Teacher", "T2")
        self.teacher = self.auth.register("T1", "Teacher One", "one@test.com", "Teacher1234")
        self.assertEqual(self.teacher.teacher_id, teacher)
        self.unlinked = self.auth.register("UNLINKED", "Unlinked Teacher", "unlinked@test.com", "Teacher1234")
        semesters = []
        for index, department in enumerate(departments):
            batch = batch_service.create_batch(department, f"Batch {index}", 2026, 2026)
            semesters.append(semester_service.create_semester(batch, 1, 1))
        courses = [course_service.create_course(department, f"C-{index}", f"C {index}", f"Course {index}",
                                                3, "Core Course", "Theory")
                   for index, department in enumerate(departments)]
        course_offering_service.create_course_offering(semesters[0], courses[0], teacher, 3, 1)
        course_offering_service.create_course_offering(semesters[1], courses[1], teacher, 3, 1)
        another_batch = batch_service.create_batch(departments[0], "Another Batch", 2025, 2025)
        another_semester = semester_service.create_semester(another_batch, 1, 1)
        course_offering_service.create_course_offering(another_semester, courses[0], teacher, 3, 1)
        course_offering_service.create_course_offering(semesters[2], courses[2], other_teacher, 3, 1)
        routine_plan_service.create_routine_plan(departments[0], "Draft routine", "2026-2027", semesters[0])
        self.page = OverviewPage(lambda: None)
        self.page.resize(1440, 900)
        self.page.show()

    def tearDown(self):
        self.page.close()
        self.page.deleteLater()
        self.settle()
        self.auth.close()
        super().tearDown()

    def settle(self):
        for _ in range(4):
            self.app.processEvents()
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def show_account(self, account):
        set_active_account(account)
        self.page.set_teacher(account)
        self.settle()

    def test_teacher_counts_distinct_assigned_courses_and_teaching_departments(self):
        self.show_account(self.teacher)
        self.assertEqual(self.page.stat_labels["courses"].text(), "2")
        self.assertEqual(self.page.stat_labels["departments"].text(), "2")
        self.assertEqual({key for key, card in self.page.stat_cards.items() if card.isVisible()},
                         {"courses", "departments"})
        department_card = self.page.stat_cards["departments"]
        course_card = self.page.stat_cards["courses"]
        self.assertAlmostEqual(department_card.width(), course_card.width(), delta=1)
        self.assertGreater(course_card.geometry().right(), course_card.parentWidget().width() * 0.9)

    def test_admin_totals_and_cards_return_after_teacher_and_unlinked_sessions(self):
        self.show_account(self.admin)
        expected = {"departments":"3", "teachers":"2", "courses":"3", "routines":"1"}
        self.assertEqual({key: label.text() for key, label in self.page.stat_labels.items()}, expected)
        self.assertTrue(all(card.isVisible() for card in self.page.stat_cards.values()))
        self.show_account(self.teacher)
        self.show_account(self.unlinked)
        self.assertEqual(self.page.stat_labels["courses"].text(), "0")
        self.assertEqual(self.page.stat_labels["departments"].text(), "0")
        self.assertFalse(self.page.stat_cards["teachers"].isVisible())
        self.assertFalse(self.page.stat_cards["routines"].isVisible())
        self.show_account(self.admin)
        self.assertEqual({key: label.text() for key, label in self.page.stat_labels.items()}, expected)
        self.assertTrue(all(card.isVisible() for card in self.page.stat_cards.values()))

    def test_teacher_refresh_failure_does_not_show_previous_admin_totals(self):
        self.show_account(self.admin)
        with patch("overview_page.get_departments", side_effect=SQLAlchemyError("unavailable")):
            self.show_account(self.teacher)
        self.assertEqual(self.page.stat_labels["courses"].text(), "0")
        self.assertEqual(self.page.stat_labels["departments"].text(), "0")
        self.page.refresh_dashboard_data()
        self.assertEqual(self.page.stat_labels["courses"].text(), "2")
        self.assertEqual(self.page.stat_labels["departments"].text(), "2")
