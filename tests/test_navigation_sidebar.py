"""Login routing and compact logo navigation with temporary authentication data."""
from tests.isolated_db import IsolatedDBTestCase

import sqlite3
from unittest.mock import patch

from PySide6.QtCore import QCoreApplication, QEvent, Qt
from PySide6.QtGui import QFont
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from firstWindow import MainWindow
from styles import APP_STYLE
from teacher_auth import TeacherAuthManager
from teacher_auth_page import TeacherAuthPage


class TestNavigationSidebar(IsolatedDBTestCase):
    def setUp(self):
        super().setUp()
        self.app = QApplication.instance() or QApplication([])
        self.font = QFont(self.app.font())
        self.app.setStyleSheet(APP_STYLE)
        self.auth = TeacherAuthManager(self.db_path)
        self.admin = self.auth.setup_first_admin('ADM','Admin','admin@test.com','Admin1234')
        self.teacher = self.auth.register('T1','Teacher','teacher@test.com','Teacher1234')
        self.windows = []
        self.win = self.window()

    def window(self, session=None):
        portal = TeacherAuthPage(self.db_path,auto_login_demo=False,session_token_path=self.token_path)
        if session is not None:
            portal._set_active_session(session)
        with patch('firstWindow.create_teacher_auth_page',return_value=portal):
            window = MainWindow()
        self.windows.append(window)
        window.show()
        self.settle()
        return window

    def settle(self):
        for window in self.windows:
            for name in ('_page_anim','_sidebar_anim'):
                animation = getattr(window,name,None)
                if animation is not None:
                    animation.setCurrentTime(animation.duration())
        for _ in range(6):
            self.app.processEvents()
            QCoreApplication.sendPostedEvents(None,QEvent.Type.DeferredDelete)

    def tearDown(self):
        for window in self.windows:
            window.close()
            window.deleteLater()
        self.app.setFont(self.font)
        self.settle()
        self.auth.close()
        super().tearDown()

    def test_startup_logo_expands_and_adjacent_arrow_collapses_without_writes(self):
        w = self.win
        with sqlite3.connect(self.db_path) as connection:
            before = list(connection.iterdump())
        self.assertTrue(w._sidebar_collapsed)
        self.assertEqual(w.sidebar.width(),68)
        self.assertFalse(w._sidebar_toggle_btn.isVisible())
        self.assertTrue(w._sidebar_icon.isVisible())
        self.assertEqual(w._sidebar_icon.accessibleName(),'Expand sidebar')
        self.assertFalse(w._sidebar_icon.icon().isNull())
        self.assertEqual(w.nav_group.button(0).toolTip(),'Dashboard')
        self.assertEqual(w.nav_group.button(0).accessibleName(),'Dashboard')
        self.assertEqual(w.pages.currentIndex(),0)
        QTest.mouseClick(w._sidebar_icon,Qt.MouseButton.LeftButton)
        self.settle()
        self.assertFalse(w._sidebar_collapsed)
        self.assertEqual(w.nav_group.button(0).text(),'Dashboard')
        self.assertTrue(w._sidebar_toggle_btn.isVisible())
        logo, arrow = w._sidebar_icon.geometry(),w._sidebar_toggle_btn.geometry()
        self.assertEqual(w._sidebar_icon.parentWidget(),w._sidebar_toggle_btn.parentWidget())
        self.assertLess(logo.right(),arrow.left())
        self.assertAlmostEqual(logo.center().y(),arrow.center().y(),delta=1)
        QTest.mouseClick(w._sidebar_toggle_btn,Qt.MouseButton.LeftButton)
        self.settle()
        self.assertTrue(w._sidebar_collapsed)
        self.assertFalse(w._sidebar_toggle_btn.isVisible())
        self.assertEqual(w.sidebar.width(),68)
        with sqlite3.connect(self.db_path) as connection:
            self.assertEqual(list(connection.iterdump()),before)

    def test_login_routes_teacher_and_admin_to_dashboard_but_profile_updates_stay(self):
        w = self.win
        for identifier,password,role in (('T1','Teacher1234','Teacher'),('ADM','Admin1234','Admin')):
            w._open_teacher_auth(0)
            self.settle()
            self.assertEqual(w.pages.currentIndex(),4)
            portal = w.teacher_auth_page
            portal.login_identifier.setText(identifier)
            portal.login_password.setText(password)
            portal.login_btn.click()
            self.settle()
            self.assertEqual(w.pages.currentIndex(),0)
            self.assertEqual(w.overview_page.stack.currentIndex(),1)
            self.assertEqual(w.overview_page.current_teacher.role,role)
            self.assertTrue(w.nav_group.button(0).isChecked())
            self.assertTrue(w._sidebar_collapsed)
            w._navigate_to(4)
            self.settle()
            # Profile changes emit the same auth signal; they must not steal navigation.
            portal.auth_changed.emit(portal.current_session.teacher)
            self.settle()
            self.assertEqual(w.pages.currentIndex(),4)
            portal._handle_logout()
            self.settle()

    def test_restored_session_starts_on_dashboard_with_compact_sidebar(self):
        session = self.auth.login('T1','Teacher1234')
        w = self.window(session)
        self.assertEqual(w.pages.currentIndex(),0)
        self.assertEqual(w.overview_page.stack.currentIndex(),1)
        self.assertEqual(w.overview_page.current_teacher.id,self.teacher.id)
        self.assertTrue(w._sidebar_collapsed)
        self.assertFalse(w._sidebar_toggle_btn.isVisible())

    def test_keyboard_logo_and_resize_preserve_portal_inputs_and_page(self):
        w = self.win
        w._open_teacher_auth(1)
        w.teacher_auth_page.reg_name.setText('Unsaved registration')
        self.settle()
        w.activateWindow()
        w._sidebar_icon.setFocus()
        QTest.keyClick(w._sidebar_icon,Qt.Key.Key_Space)
        self.settle()
        self.assertFalse(w._sidebar_collapsed)
        for factor in (1,1.5):
            font = QFont(self.font)
            font.setPointSizeF(font.pointSizeF()*factor)
            self.app.setFont(font)
            for size in ((800,600),(1024,768),(1280,720),(1440,900)):
                w.resize(*size)
                self.settle()
                self.assertEqual(w.size().toTuple(),size)
                self.assertLess(w._sidebar_icon.geometry().right(),w._sidebar_toggle_btn.geometry().left())
                self.assertLessEqual(w._sidebar_toggle_btn.geometry().right(),w._sidebar_toggle_btn.parentWidget().width())
                self.assertEqual(w.pages.currentIndex(),4)
                self.assertEqual(w.teacher_auth_page.reg_name.text(),'Unsaved registration')
        w._sidebar_toggle_btn.click()
        self.settle()
        self.assertTrue(w._sidebar_collapsed)
        self.assertFalse(w._sidebar_toggle_btn.isVisible())
