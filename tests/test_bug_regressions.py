"""Regression coverage for navigation lifetime and department session selection."""
from tests.isolated_db import IsolatedDBTestCase

from unittest.mock import patch

from PySide6.QtCore import QCoreApplication, QEvent, QParallelAnimationGroup, QPropertyAnimation
from PySide6.QtWidgets import QApplication

import database
import department_service
from department_schedule_dialog import DepartmentScheduleDialog
from firstWindow import MainWindow
from models import DepartmentScheduleConfig
from teacher_auth import TeacherAuthManager, set_active_account
from teacher_auth_page import TeacherAuthPage


class TestBugRegressions(IsolatedDBTestCase):
    def setUp(self):
        super().setUp()
        self.app = QApplication.instance() or QApplication([])
        self.auth = TeacherAuthManager(self.db_path)
        set_active_account(self.auth.setup_first_admin('ADM', 'Admin', 'admin@test.com', 'Admin1234'))
        self.department = department_service.create_department('Computing', 'CSE')
        self.windows = []

    def settle(self):
        self.app.processEvents()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def tearDown(self):
        for window in self.windows:
            window.close()
            window.deleteLater()
        self.settle()
        self.auth.close()
        super().tearDown()

    def window(self):
        portal = TeacherAuthPage(self.db_path, auto_login_demo=False, session_token_path=self.token_path)
        with patch('firstWindow.create_teacher_auth_page', return_value=portal):
            window = MainWindow()
        self.windows.append(window)
        return window

    def test_repeated_navigation_releases_replaced_animations_and_effects(self):
        window = self.window()
        initial_animations = len(window.findChildren(QPropertyAnimation))
        for _ in range(10):
            window._navigate_to(4)
            window._navigate_to(window.about_page_id)
            window._navigate_to(0)
            self.settle()
        window._page_anim.setCurrentTime(window._page_anim.duration())
        self.settle()
        self.assertLessEqual(len(window.findChildren(QPropertyAnimation)), initial_animations + 1)
        for index in (0, 4, window.about_page_id):
            self.assertIsNone(window.pages.widget(index).graphicsEffect())

    def test_repeated_sidebar_toggles_release_replaced_animation_groups(self):
        window = self.window()
        initial_animations = len(window.findChildren(QPropertyAnimation))
        for _ in range(10):
            window.toggle_sidebar()
            window._sidebar_anim.setCurrentTime(window._sidebar_anim.duration())
            self.settle()
        self.assertLessEqual(len(window.findChildren(QParallelAnimationGroup)), 1)
        self.assertLessEqual(len(window.findChildren(QPropertyAnimation)), initial_animations + 2)

    def test_explicit_academic_session_overrides_remembered_department_session(self):
        with database.SessionLocal() as session:
            session.add(DepartmentScheduleConfig(department_id=self.department, academic_session='2025-2026'))
            session.commit()
        dialog = DepartmentScheduleDialog(self.department, '2026-2027')
        self.windows.append(dialog)
        self.assertEqual(dialog.session_input.text(), '2026-2027')
        remembered = DepartmentScheduleDialog(self.department)
        self.windows.append(remembered)
        self.assertEqual(remembered.session_input.text(), '2025-2026')
