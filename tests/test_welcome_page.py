"""Native logged-out welcome, auth routing and data isolation on temporary SQLite."""
from tests.isolated_db import IsolatedDBTestCase

import sqlite3
from unittest.mock import patch

from PySide6.QtCore import QCoreApplication, QEvent, QPoint, Qt
from PySide6.QtGui import QFont
from PySide6.QtTest import QSignalSpy, QTest
from PySide6.QtWidgets import (
    QAbstractItemView, QAbstractScrollArea, QApplication, QLabel, QPushButton, QWidget,
)

import department_service
from firstWindow import MainWindow
from styles import APP_STYLE
from teacher_auth import TeacherAuthManager, set_active_account
from teacher_auth_page import TeacherAuthPage
from welcome_page import BentoWelcomePage, WelcomeSketch


class TestWelcomePage(IsolatedDBTestCase):
    def setUp(self):
        super().setUp()
        self.app = QApplication.instance() or QApplication([])
        self.font = QFont(self.app.font())
        self.app.setStyleSheet(APP_STYLE)
        self.auth = TeacherAuthManager(self.db_path)
        self.admin = self.auth.setup_first_admin("ADM", "Admin", "admin@test.com", "Admin1234")
        self.teacher = self.auth.register("T1", "Private Teacher", "teacher@test.com", "Teacher1234")
        set_active_account(self.admin)
        department_service.create_department("PRIVATE DEPARTMENT NEVER PREVIEWED", "PRIVATE")
        set_active_account(None)
        portal = TeacherAuthPage(self.db_path, auto_login_demo=False, session_token_path=self.token_path)
        with patch("firstWindow.create_teacher_auth_page", return_value=portal):
            self.win = MainWindow()
        self.win.show()
        self.settle()
        self.page = self.win.overview_page.welcome_page

    def tearDown(self):
        self.win.close()
        self.win.deleteLater()
        self.app.setFont(self.font)
        self.settle()
        self.auth.close()
        super().tearDown()

    def settle(self):
        for owner, names in ((self.win, ("_page_anim", "_sidebar_anim")),
                             (self.win.teacher_auth_page, ("_switch_anim",))):
            for name in names:
                animation = getattr(owner, name, None)
                if animation is not None:
                    animation.setCurrentTime(animation.duration())
        for _ in range(8):
            self.app.processEvents()
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def snapshot(self):
        with sqlite3.connect(self.db_path) as connection:
            return list(connection.iterdump())

    def assert_bounds(self):
        for widget in self.page.findChildren(QWidget):
            parent = widget.parentWidget()
            if (not widget.isVisible() or parent is None or isinstance(parent, QAbstractScrollArea)
                    or parent.objectName() == "qt_scrollarea_viewport" or widget.objectName().startswith("qt_")):
                continue
            rect = widget.geometry()
            description = f"{type(widget).__name__}: {getattr(widget, 'text', lambda: '')()}"
            self.assertGreaterEqual(rect.left(), -1, description)
            self.assertGreaterEqual(rect.top(), -1, description)
            self.assertLessEqual(rect.right(), parent.width() + 1, description)
            self.assertLessEqual(rect.bottom(), parent.height() + 1, description)
            if isinstance(widget, QPushButton):
                self.assertGreaterEqual(widget.width() + 2, widget.minimumSizeHint().width(), description)

    def test_logged_out_preview_is_static_read_only_and_never_writes_storage(self):
        before = self.snapshot()
        isolated = BentoWelcomePage()
        isolated.resize(500, 1800)
        isolated.show()
        self.settle()
        try:
            self.assertEqual(self.win.overview_page.stack.currentIndex(), 0)
            text = " ".join(label.text() for label in isolated.findChildren(QLabel))
            self.assertIn("Welcome to SSTU Prohor", text)
            self.assertIn("Sample only", text)
            self.assertNotIn("PRIVATE", text)
            self.assertNotIn("Private Teacher", text)
            self.assertNotIn("02 · BENTO WELCOME", text)
            table = isolated.sample_table
            self.assertEqual([table.horizontalHeaderItem(c).text() for c in range(6)],
                             ["Time", "Sun", "Mon", "Tue", "Wed", "Thu"])
            self.assertEqual(table.rowSpan(0, 2), 2)
            self.assertEqual(table.item(0, 2).text(), "Lab\n2 slots")
            self.assertEqual(table.editTriggers(), QAbstractItemView.EditTrigger.NoEditTriggers)
            self.assertFalse(table.dragEnabled())
            self.assertFalse(table.acceptDrops())
            self.assertEqual(table.verticalScrollBar().maximum(), 0)
            self.assertEqual({b.accessibleName() for b in isolated.findChildren(QPushButton)}, {"Sign in", "Create account"})
            self.assertTrue(all(w.focusPolicy() == Qt.FocusPolicy.NoFocus
                                for w in isolated.findChildren(WelcomeSketch)))
            self.assertFalse(isolated.logo.pixmap().isNull())
            self.assertEqual(self.snapshot(), before)
        finally:
            isolated.close()
            isolated.deleteLater()
            self.settle()

    def test_actions_reuse_existing_forms_and_keep_keyboard_order(self):
        portal = self.win.teacher_auth_page
        spy = QSignalSpy(self.page.auth_requested)
        self.win.activateWindow()
        self.page.sign_in_button.setFocus()
        QTest.keyClick(self.page.sign_in_button, Qt.Key.Key_Tab)
        self.assertIs(self.app.focusWidget(), self.page.create_account_button)
        QTest.keyClick(self.page.create_account_button, Qt.Key.Key_Space)
        self.settle()
        self.assertEqual(spy.count(), 1)
        self.assertIs(self.win.teacher_auth_page, portal)
        self.assertEqual(self.win.pages.currentIndex(), 4)
        self.assertEqual(portal.view_stack.currentIndex(), 0)
        self.assertEqual(portal.form_stack.currentIndex(), 1)
        self.assertIs(self.app.focusWidget(), portal.reg_code)
        portal.reg_name.setText("Unsaved registration")
        self.win._navigate_to(0)
        self.settle()
        self.page.sign_in_button.click()
        self.settle()
        self.assertEqual(spy.count(), 2)
        self.assertEqual(portal.form_stack.currentIndex(), 0)
        self.assertIs(self.app.focusWidget(), portal.login_identifier)
        self.assertEqual(portal.reg_name.text(), "Unsaved registration")

    def test_login_logout_and_account_changes_preserve_role_dashboard(self):
        overview = self.win.overview_page
        portal = self.win.teacher_auth_page
        dashboard = overview.stack.widget(1)
        portal._set_active_session(self.auth.login("ADM", "Admin1234"))
        self.settle()
        self.assertEqual(overview.stack.currentIndex(), 1)
        self.assertTrue(all(not card.isHidden() for card in overview.stat_cards.values()))
        refresh = overview.refresh_dashboard_data
        with patch.object(overview, "refresh_dashboard_data", side_effect=lambda: (
                self.assertEqual(overview.stack.currentIndex(), 0), refresh())):
            portal._set_active_session(self.auth.login("T1", "Teacher1234"))
        self.settle()
        self.assertEqual(overview.stack.currentIndex(), 1)
        self.assertIs(overview.stack.widget(1), dashboard)
        self.assertEqual({key for key, card in overview.stat_cards.items() if not card.isHidden()},
                         {"courses", "departments"})
        portal._handle_logout()
        self.win._navigate_to(0)
        self.settle()
        self.assertEqual(overview.stack.currentIndex(), 0)
        self.assertIs(overview.welcome_page, self.page)
        self.assertTrue(self.page.sign_in_button.isVisible())
        self.assertFalse(overview._countdown_timer.isActive())

    def test_three_layouts_sidebar_reflow_focus_scroll_and_widget_identity(self):
        self.win.toggle_sidebar()  # Check the existing expanded-content breakpoints.
        self.settle()
        cards = [self.page.hero, self.page.smart, self.page.drag, self.page.sample, self.page.labs, self.page.pdf]
        table = self.page.sample_table
        spy = QSignalSpy(self.page.auth_requested)
        for size, mode in (((800, 600), "narrow"), ((1024, 768), "medium"),
                           ((1280, 720), "medium"), ((1440, 900), "wide")):
            self.win.resize(*size)
            self.settle()
            self.assertEqual(self.page.mode, mode)
            self.assert_bounds()
            self.assertIs(self.page.sample_table, table)
            self.assertEqual(table.verticalScrollBar().maximum(), 0)
            if mode == "wide":
                self.assertEqual(self.page.hero.height(), self.page.smart.height() + 16 + self.page.drag.height())
                self.assertEqual([self.page.bottom.getItemPosition(i)[0] for i in range(3)], [0, 0, 0])
            elif mode == "medium":
                self.assertEqual(self.page.top.getItemPosition(0), (0, 0, 1, 2))
                self.assertEqual(self.page.bottom.getItemPosition(0), (0, 0, 1, 2))
            else:
                tops = [card.mapTo(self.page, QPoint()).y() for card in cards]
                self.assertEqual(tops, sorted(tops))
                self.assertGreater(self.page.create_account_button.y(), self.page.sign_in_button.y())
        self.win.resize(1280, 720)
        self.settle()
        self.page.sign_in_button.setFocus()
        self.win.toggle_sidebar()
        self.settle()
        self.assertEqual(self.page.mode, "wide")
        self.assertIs(self.app.focusWidget(), self.page.sign_in_button)
        self.win.toggle_sidebar()
        self.settle()
        scroll = self.win.overview_page.stack.widget(0).verticalScrollBar()
        scroll.setValue(100)
        self.win.resize(1260, 720)
        self.settle()
        self.assertEqual(scroll.value(), 100)
        self.assertEqual(cards, [self.page.hero, self.page.smart, self.page.drag, self.page.sample, self.page.labs, self.page.pdf])
        self.page.sign_in_button.click()
        self.settle()
        self.assertEqual(spy.count(), 1)

    def test_enlarged_fonts_keep_text_controls_and_preview_in_bounds(self):
        for scale in (1.5, 2):
            font = QFont(self.font)
            font.setPointSizeF(font.pointSizeF() * scale)
            self.app.setFont(font)
            for size in ((800, 600), (1024, 768), (1280, 720), (1440, 900)):
                with self.subTest(scale=scale, size=size):
                    self.win.resize(*size)
                    self.settle()
                    self.assertEqual(self.win.size().toTuple(), size)
                    self.assert_bounds()
                    table = self.page.sample_table
                    self.assertEqual(table.verticalScrollBar().maximum(), 0)
                    self.assertGreaterEqual(table.columnWidth(0), table.fontMetrics().horizontalAdvance("10:00–10:50"))
                    self.assertGreaterEqual(table.columnWidth(1), table.fontMetrics().horizontalAdvance("MATH") + 16)
                    self.assertEqual(table.textElideMode(), Qt.TextElideMode.ElideNone)
                    self.assertGreaterEqual(table.rowHeight(0), table.fontMetrics().lineSpacing() * 2)
