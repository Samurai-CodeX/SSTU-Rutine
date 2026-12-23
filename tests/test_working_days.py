"""Saved weekday selection, protection, and scheduler/UI integration on temp DBs."""
from tests.isolated_db import IsolatedDBTestCase

from datetime import time
import json
import subprocess
import sys
from unittest.mock import patch

from PySide6.QtCore import QCoreApplication, QEvent, QMimeData, QPointF, Qt
from PySide6.QtGui import QDropEvent, QFont
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from sqlalchemy import inspect, text

import auto_schedule_service
import batch_service
import course_offering_service
import course_service
import database
import department_service
import room_service
import routine_entry_service
import routine_plan_service
import schedule_service as schedule
import semester_service
import teacher_service
from firstWindow import MainWindow
from models import ScheduleSettings
from responsive_ui import install_responsive_ui, scroll_page
from routine_grid import MIME_TYPE, RoutineGrid
from routines_page import build_routine_pdf, room_pdf_snapshot, routine_pdf_snapshot, teacher_pdf_snapshot
from schedule_settings_page import ScheduleSettingsPage
from styles import APP_STYLE
from teacher_auth import AuthorizationError, TeacherAuthManager, set_active_account
from teacher_auth_page import TeacherAuthPage


TIMING = {
    "day_start": time(9), "day_end": time(17),
    "class_duration_minutes": 50, "short_break_minutes": 10,
    "lunch_start": time(13), "lunch_end": time(13, 30),
}


class TestWorkingDays(IsolatedDBTestCase):
    def setUp(self):
        super().setUp()
        self.app = QApplication.instance() or QApplication([])
        self.original_font = QFont(self.app.font())
        self.app.setStyleSheet(APP_STYLE)
        install_responsive_ui()
        self.auth = TeacherAuthManager(self.db_path)
        self.admin = self.auth.setup_first_admin("ADM", "Admin", "admin@test.com", "Admin1234")
        set_active_account(self.admin)
        self.windows = []

    def tearDown(self):
        for window in self.windows:
            window.close()
            window.deleteLater()
        self.app.setFont(self.original_font)
        self.settle()
        self.auth.close()
        super().tearDown()

    def settle(self):
        for _ in range(4):
            self.app.processEvents()
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def page(self, width=800):
        page = ScheduleSettingsPage()
        window = scroll_page(page)
        self.windows.append(window)
        window.resize(width, 600)
        window.show()
        self.settle()
        return page, window

    def select(self, page, days):
        for day, button in page.day_buttons.items():
            button.setChecked(day in days)
        self.settle()

    def seed(self):
        self.department = department_service.create_department("Computing", "CSE")
        self.teacher = teacher_service.create_teacher(self.department, "Teacher", "T1")
        self.lab_teacher = teacher_service.create_teacher(self.department, "Lab Teacher", "T2")
        batch = batch_service.create_batch(self.department, "Batch 1", 2026, 2026)
        self.semester = semester_service.create_semester(batch, 1, 1)
        theory = course_service.create_course(self.department, "CSE-1101", "CSE 1101", "Theory", 3, "Core Course", "Theory")
        lab = course_service.create_course(self.department, "CSE-1102", "CSE 1102", "Lab", 1.5, "Core Course", "Lab")
        self.offering = course_offering_service.create_course_offering(self.semester, theory, self.teacher, 3, 1)
        self.lab_offering = course_offering_service.create_course_offering(self.semester, lab, self.lab_teacher, 1, 2)
        self.room = room_service.create_room(self.department, "AB", "101", "Classroom")
        room_service.create_room(self.department, "AB", "Lab", "Lab")
        self.plan = routine_plan_service.create_routine_plan(self.department, "Routine", "2026-2027", self.semester)

    def test_legacy_migration_reruns_and_omitted_argument_compatibility(self):
        ScheduleSettings.__table__.drop(self.engine)
        with self.engine.begin() as connection:
            connection.execute(text("""CREATE TABLE schedule_settings (
                id INTEGER PRIMARY KEY, day_start TIME, day_end TIME,
                class_duration_minutes INTEGER, short_break_minutes INTEGER,
                lunch_start TIME, lunch_end TIME)"""))
            connection.execute(text("INSERT INTO schedule_settings VALUES (1, '09:00:00', '17:00:00', 50, 10, '13:00:00', '13:30:00')"))
        for _ in range(2):
            database.migrate_database()
        self.assertEqual(schedule.get_working_days(), list(schedule.DEFAULT_WORKING_DAYS))
        self.assertEqual(schedule.get_schedule_settings().class_duration_minutes, 50)
        schedule.save_schedule_settings(**TIMING, working_days=["Saturday", "Monday", "Friday"])
        database.migrate_database()
        schedule.save_schedule_settings(**TIMING)  # Existing timing-only callers keep saved days.
        self.assertEqual(schedule.get_working_days(), ["Monday", "Friday", "Saturday"])
        self.assertIn("working_days", {column["name"] for column in inspect(self.engine).get_columns("schedule_settings")})

    def test_independent_selection_empty_validation_reset_and_reopen(self):
        page, window = self.page()
        self.assertEqual(page.get_input_values()["working_days"], list(schedule.DEFAULT_WORKING_DAYS))
        page.day_buttons["Friday"].click()
        page.day_buttons["Monday"].click()
        self.assertTrue(page.day_buttons["Sunday"].isChecked())
        self.assertTrue(page.day_buttons["Friday"].isChecked())
        self.assertFalse(page.day_buttons["Monday"].isChecked())
        self.assertEqual(page.working_days_summary.text(), "5 working days selected")
        page.reset_button.click()
        self.assertEqual(page.get_input_values()["working_days"], list(schedule.DEFAULT_WORKING_DAYS))
        self.select(page, [])
        self.assertFalse(page.save_button.isEnabled())
        self.assertIn("at least one", page.working_days_error.text())
        page.save_settings()
        self.assertIsNone(schedule.get_schedule_settings())
        self.select(page, ["Friday", "Saturday"])
        page.save_button.click()
        self.assertEqual(schedule.get_working_days(), ["Friday", "Saturday"])
        self.select(page, ["Tuesday"])
        page.reset_button.click()
        self.assertEqual(page.get_input_values()["working_days"], ["Friday", "Saturday"])
        window.close()
        self.engine.dispose()  # Reopen through fresh SQLite connections and a new page.
        reopened, _ = self.page()
        self.assertEqual(reopened.get_input_values()["working_days"], ["Friday", "Saturday"])
        with self.engine.connect() as connection:
            saved = connection.scalar(text("SELECT working_days FROM schedule_settings WHERE id=1"))
        self.assertEqual(json.loads(saved), ["Friday", "Saturday"])
        process = subprocess.run(
            [sys.executable, "-B", "-c",
             "import config, json, sys; from pathlib import Path; "
             "config.DATABASE_PATH = Path(sys.argv[1]); "
             "from schedule_service import get_working_days; print(json.dumps(get_working_days()))",
             str(self.db_path)],
            check=True, capture_output=True, text=True,
        )
        self.assertEqual(json.loads(process.stdout), ["Friday", "Saturday"])

    def test_day_colors_follow_mouse_keyboard_reset_and_saved_selection(self):
        page, _ = self.page()

        def assert_color(day, working):
            self.settle()
            button = page.day_buttons[day]
            color = button.grab().toImage().pixelColor(button.width()//2, 5)
            self.assertEqual(button.isChecked(),working)
            self.assertEqual(color.green() > color.red(),working, f'{day}: {color.name()}')
            self.assertEqual(button.icon().isNull(),not working)

        assert_color('Sunday',True)
        assert_color('Friday',False)
        QTest.mouseClick(page.day_buttons['Friday'],Qt.MouseButton.LeftButton)
        assert_color('Friday',True)
        page.day_buttons['Friday'].setFocus()
        QTest.keyClick(page.day_buttons['Friday'],Qt.Key.Key_Space)
        assert_color('Friday',False)
        page.day_buttons['Sunday'].click()
        assert_color('Sunday',False)
        page.reset_button.click()
        assert_color('Sunday',True)
        self.select(page,['Friday','Saturday'])
        page.save_button.click()
        page.load_saved_settings()
        assert_color('Friday',True)
        assert_color('Saturday',True)
        assert_color('Sunday',False)

    def test_invalid_days_and_permissions_do_not_write(self):
        schedule.save_schedule_settings(**TIMING, working_days=["Saturday"])
        for invalid in ([], ["Fri"], [0], ["Sunday", "Invalid"]):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                schedule.save_schedule_settings(**{**TIMING, "day_end": time(18)}, working_days=invalid)
        self.assertEqual(schedule.get_working_days(), ["Saturday"])
        self.assertEqual(schedule.get_schedule_settings().day_end, time(17))
        teacher = self.auth.register("T1", "Teacher", "teacher@test.com", "Teacher1234")
        set_active_account(teacher)
        page, _ = self.page()
        self.assertFalse(page.save_button.isEnabled())
        self.assertTrue(all(not button.isEnabled() for button in page.day_buttons.values()))
        with self.assertRaises(AuthorizationError):
            schedule.save_schedule_settings(**TIMING, working_days=["Sunday"])
        page.save_settings()
        self.assertIn("Administrator", page.validation_label.text())
        self.assertEqual(schedule.get_working_days(), ["Saturday"])

    def test_existing_draft_and_published_entries_are_protected_atomically(self):
        self.seed()
        for slot in (1, 2):
            routine_entry_service.place_course_offering(self.plan, self.semester, self.offering, self.room, "Sunday", slot)
        original = [(entry.id, entry.day_of_week, entry.start_time) for entry in routine_entry_service.get_routine_entries(self.plan)]
        self.assertEqual(schedule.count_entries_outside_working_days(["Friday"]), 2)
        with self.assertRaisesRegex(ValueError, "2 scheduled entries"):
            schedule.save_schedule_settings(**TIMING, working_days=["Friday"])
        routine_plan_service.publish_routine_plan(self.plan)
        with self.assertRaisesRegex(ValueError, "2 scheduled entries"):
            schedule.save_schedule_settings(**{**TIMING, "day_end": time(18)}, working_days=["Friday"])
        self.assertIsNone(schedule.get_schedule_settings())
        page, _ = self.page()
        self.select(page, ["Friday"])
        self.assertIn("2 scheduled entries", page.working_days_error.text())
        self.assertFalse(page.save_button.isEnabled())
        self.assertEqual([(entry.id, entry.day_of_week, entry.start_time) for entry in routine_entry_service.get_routine_entries(self.plan)], original)
        schedule.save_schedule_settings(**TIMING, working_days=["Sunday", "Friday"])
        routine_plan_service.return_routine_plan_to_draft(self.plan)
        for slot in (1, 2):
            routine_entry_service.move_routine_session(self.plan, "Sunday", slot, "Friday", slot)
        schedule.save_schedule_settings(**TIMING, working_days=["Friday"])
        self.assertEqual({entry.day_of_week for entry in routine_entry_service.get_routine_entries(self.plan)}, {"Friday"})

    def test_scheduler_and_pdf_use_saved_weekend_days_and_constraints(self):
        self.seed()
        schedule.save_schedule_settings(**TIMING, working_days=["Friday", "Saturday"])
        other_batch = batch_service.create_batch(self.department, "Batch 2", 2025, 2025)
        other_semester = semester_service.create_semester(other_batch, 1, 1)
        theory = next(offering.course_id for offering in course_offering_service.get_course_offerings() if offering.id == self.offering)
        other_offering = course_offering_service.create_course_offering(other_semester, theory, self.teacher, 3, 1)
        other_plan = routine_plan_service.create_routine_plan(self.department, "Other routine", "2026-2027", other_semester)
        routine_entry_service.place_course_offering(other_plan, other_semester, other_offering, self.room, "Friday", 1)
        result = auto_schedule_service.auto_schedule_routine_plan(self.plan)
        self.assertTrue(result["success"], result["message"])
        entries = routine_entry_service.get_routine_entries(self.plan)
        self.assertEqual(len(entries), 5)
        self.assertTrue({entry.day_of_week for entry in entries} <= {"Friday", "Saturday"})
        self.assertFalse(any(entry.day_of_week == "Friday" and entry.slot_number == 1
                             and (entry.teacher_id == self.teacher or entry.room_id == self.room)
                             for entry in entries))
        lab_entries = sorted((entry for entry in entries if entry.course_offering_id == self.lab_offering), key=lambda entry: entry.slot_number)
        self.assertEqual(lab_entries[0].day_of_week, lab_entries[1].day_of_week)
        self.assertEqual(lab_entries[0].slot_number + 1, lab_entries[1].slot_number)
        self.assertTrue(all(e.end_time <= time(13) or e.start_time >= time(13,30) for e in lab_entries))
        routine_plan_service.publish_routine_plan(self.plan)
        snapshots = (routine_pdf_snapshot(self.plan), teacher_pdf_snapshot(self.teacher), room_pdf_snapshot(self.room))
        for snapshot in snapshots:
            self.assertEqual(snapshot["working_days"], ["Friday", "Saturday"])
            self.assertTrue(build_routine_pdf(snapshot).startswith(b"%PDF"))

    def test_manual_grid_weekday_ids_clicks_drop_and_move_validation(self):
        self.seed()
        schedule.save_schedule_settings(**TIMING, working_days=["Saturday", "Friday"])
        grid = RoutineGrid()
        self.windows.append(grid)
        grid.resize(900, 500)
        grid.show()
        self.settle()
        self.assertEqual(grid.working_days, ["Friday", "Saturday"])
        self.assertEqual(grid.table.verticalHeaderItem(1).text(), "Saturday")
        clicked = []
        grid.slot_clicked.connect(lambda day, slot: clicked.append((day, slot)))
        grid.handle_cell_clicked(1, 1)
        self.assertEqual(clicked, [("Saturday", 2)])
        moved = []
        grid.session_moved.connect(lambda *args: moved.append(args))
        mime = QMimeData()
        mime.setData(MIME_TYPE, json.dumps({"source":"grid", "day":"Saturday", "slot_number":1}).encode())
        position = grid.table.visualItemRect(grid.table.item(0, 2)).center()
        event = QDropEvent(QPointF(position), Qt.DropAction.MoveAction, mime, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
        grid.table.dropEvent(event)
        self.assertEqual(moved, [("Saturday", 1, "Friday", 3)])
        with self.assertRaises(ValueError):
            routine_entry_service.place_course_offering(self.plan, self.semester, self.offering, self.room, "Sunday", 1)
        routine_entry_service.place_course_offering(self.plan, self.semester, self.offering, self.room, "Friday", 1)
        with self.assertRaises(ValueError):
            routine_entry_service.move_routine_session(self.plan, "Friday", 1, "Sunday", 1)
        routine_entry_service.move_routine_session(self.plan, "Friday", 1, "Saturday", 1)
        self.assertEqual(routine_entry_service.get_routine_entries(self.plan)[0].day_of_week, "Saturday")

    def test_wrap_font_scaling_keyboard_and_mainwindow_navigation(self):
        page, window = self.page()
        buttons = list(page.day_buttons.values())
        self.assertEqual(len({button.y() for button in buttons}), 1)
        button = page.day_buttons["Friday"]
        QTest.keyClick(button, Qt.Key.Key_Space)
        self.assertTrue(button.isChecked())
        QTest.keyClick(button, Qt.Key.Key_Space)
        self.assertFalse(button.isChecked())
        button.setFocus()
        QTest.keyClick(button, Qt.Key.Key_Tab)
        self.assertIs(self.app.focusWidget(), page.day_buttons["Saturday"])
        font = QFont(self.original_font)
        font.setPointSizeF(font.pointSizeF() * 1.5)
        self.app.setFont(font)
        window.resize(420, 600)
        self.settle()
        self.assertGreater(len({button.y() for button in buttons}), 1)
        for button in buttons:
            self.assertGreaterEqual(button.width(), button.minimumSizeHint().width())
            self.assertTrue(button.parentWidget().rect().contains(button.geometry()))
        self.app.setFont(self.original_font)
        auth_page = TeacherAuthPage(self.db_path, auto_login_demo=False, session_token_path=self.token_path)
        with patch("firstWindow.create_teacher_auth_page", return_value=auth_page):
            main = MainWindow()
        self.windows.append(main)
        main.show()
        auth_page._set_active_session(self.auth.login("ADM", "Admin1234"))
        main._navigate_to(1)
        main.academic_data_page.tabs.setCurrentIndex(5)
        settings = main.academic_data_page.schedule_settings_page
        self.select(settings, ["Friday", "Saturday"])
        settings.save_button.click()
        self.assertEqual(main.generate_page.grid.working_days, ["Friday", "Saturday"])
        main._navigate_to(2)
        main._navigate_to(1)
        self.settle()
        self.assertEqual(settings.get_input_values()["working_days"], ["Friday", "Saturday"])
