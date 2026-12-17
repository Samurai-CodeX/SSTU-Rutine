"""Shelf placement/relocation and native drag events, with isolated SQLite data."""
from tests.isolated_db import IsolatedDBTestCase

import json
from unittest.mock import patch

from PySide6.QtCore import QCoreApplication, QEvent, QMimeData, QPoint, QPointF, Qt, QTimer
from PySide6.QtGui import QDragEnterEvent, QDragLeaveEvent, QDragMoveEvent, QDropEvent, QMouseEvent, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox, QPushButton
from sqlalchemy.exc import OperationalError

import batch_service
import course_offering_service
import course_service
import department_service
import room_service
import routine_entry_service as entries
import routine_plan_service
import semester_service
import teacher_service
from generate_page import DraggableOfferingCard, GeneratePage
from routine_cell_dialog import ScheduledSessionPicker
from routine_grid import MIME_TYPE
from styles import APP_STYLE
from teacher_auth import AuthorizationError, TeacherAuthManager, set_active_account


class TestShelfDragDrop(IsolatedDBTestCase):
    def setUp(self):
        super().setUp()
        self.app = QApplication.instance() or QApplication([])
        self.app.setStyleSheet(APP_STYLE)
        self.auth = TeacherAuthManager(self.db_path)
        self.admin = self.auth.setup_first_admin("ADM", "Admin", "admin@test.com", "Admin1234")
        set_active_account(self.admin)
        self.department = department_service.create_department("Computing", "CSE")
        self.teacher = teacher_service.create_teacher(self.department, "Theory Teacher", "T1")
        self.lab_teacher = teacher_service.create_teacher(self.department, "Lab Teacher", "T2")
        self.course = course_service.create_course(self.department, "CSE-1101", "CSE 1101", "Theory", 3, "Core Course", "Theory")
        self.lab_course = course_service.create_course(self.department, "CSE-1102", "CSE 1102", "Lab", 1.5, "Core Course", "Lab")
        self.batch = batch_service.create_batch(self.department, "Batch", 2026, 2026)
        self.semester = semester_service.create_semester(self.batch, 1, 1)
        self.theory = course_offering_service.create_course_offering(self.semester, self.course, self.teacher, 3, 1)
        self.lab = course_offering_service.create_course_offering(self.semester, self.lab_course, self.lab_teacher, 1, 2)
        self.room = room_service.create_room(self.department, "AB", "101", "Classroom")
        self.lab_room = room_service.create_room(self.department, "AB", "Lab 1", "Lab")
        self.plan = routine_plan_service.create_routine_plan(self.department, "Routine", "2026-2027", self.semester)
        self.windows = []
        self.serial = 0

    def tearDown(self):
        for window in self.windows:
            window.close()
            window.deleteLater()
        self.settle()
        self.auth.close()
        super().tearDown()

    def settle(self):
        for _ in range(4):
            self.app.processEvents()
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def snapshot(self, plan=None):
        return [(entry.id, entry.course_offering_id, entry.teacher_id, entry.room_id,
                 entry.day_of_week, entry.slot_number, entry.start_time, entry.end_time)
                for entry in entries.get_routine_entries(plan or self.plan)]

    def place(self, offering, day, slot):
        return entries.place_course_offering(self.plan, self.semester, offering,
                                            self.lab_room if offering == self.lab else self.room, day, slot)

    def other_plan(self, teacher, day, slot, room=None, same_batch=False):
        self.serial += 1
        batch = self.batch if same_batch else batch_service.create_batch(self.department, f"Other {self.serial}", 2025, 2025)
        semester = semester_service.create_semester(batch, 2, self.serial if same_batch else 1)
        offering = course_offering_service.create_course_offering(semester, self.course, teacher, 3, 1)
        plan = routine_plan_service.create_routine_plan(self.department, f"Other {self.serial}", "2026-2027", semester)
        entries.place_course_offering(plan, semester, offering, self.room if room is None else room, day, slot)
        return plan, offering

    def page(self):
        page = GeneratePage()
        self.windows.append(page)
        page.resize(1440, 900)
        page.show()
        page.selected_plan_id = self.plan
        page.pages.setCurrentIndex(1)
        page.load_selected_grid()
        self.settle()
        return page

    def mime(self, offering=None, **extra):
        payload = {"source": "shelf", "plan_id": self.plan, "offering_id": offering or self.theory}
        payload.update(extra)
        mime = QMimeData()
        mime.setData(MIME_TYPE, json.dumps(payload).encode())
        return mime

    def send_drag(self, table, mime, row, column, drop=False):
        table.scrollToItem(table.item(row, column))
        self.settle()
        point = table.visualItemRect(table.item(row, column)).center()
        actions = Qt.DropAction.CopyAction | Qt.DropAction.MoveAction
        QApplication.sendEvent(table.viewport(), QDragEnterEvent(point, actions, mime, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier))
        move = QDragMoveEvent(point, actions, mime, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
        QApplication.sendEvent(table.viewport(), move)
        if drop:
            event = QDropEvent(QPointF(point), actions, mime, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
            QApplication.sendEvent(table.viewport(), event)
            self.settle()
            return event
        return move

    def test_pending_theory_preview_is_read_only_and_places_one_session(self):
        before = self.snapshot()
        options = entries.get_offering_drop_options(self.plan, self.theory, "Sunday", 1)
        self.assertTrue(options["valid"])
        self.assertEqual(options["mode"], "place")
        self.assertEqual(self.snapshot(), before)
        entries.drop_course_offering(self.plan, self.theory, "Sunday", 1)
        self.assertEqual(len(self.snapshot()), 1)
        self.assertEqual(self.snapshot()[0][3:6], (self.room, "Sunday", 1))
        stats = next(stat for stat in entries.get_semester_offering_stats(self.plan, self.semester) if stat["offering_id"] == self.theory)
        self.assertEqual((stats["scheduled_sessions"], stats["remaining_sessions"]), (1, 2))
        self.engine.dispose()
        self.assertEqual(len(self.snapshot()), 1)

    def test_lab_boundary_validation_complete_placement_and_single_block_move(self):
        for slot in (4, 7):
            options = entries.get_offering_drop_options(self.plan, self.lab, "Sunday", slot)
            self.assertFalse(options["valid"])
            self.assertEqual(options["consecutive_slots"], 2)
            with self.assertRaises(ValueError):
                entries.drop_course_offering(self.plan, self.lab, "Sunday", slot)
        self.assertEqual(self.snapshot(), [])
        entries.drop_course_offering(self.plan, self.lab, "Sunday", 2)
        self.assertEqual([row[5] for row in self.snapshot()], [2, 3])
        options = entries.get_offering_drop_options(self.plan, self.lab, "Monday", 1)
        self.assertEqual((options["mode"], len(options["sessions"])), ("move", 1))
        entries.drop_course_offering(self.plan, self.lab, "Monday", 1)
        self.assertEqual([(row[4], row[5]) for row in self.snapshot()], [("Monday", 1), ("Monday", 2)])
        stats = entries.get_semester_offering_stats(self.plan, self.semester)
        lab = next(stat for stat in stats if stat["offering_id"] == self.lab)
        self.assertEqual((lab["scheduled_sessions"], lab["remaining_sessions"]), (1, 0))

    def test_full_theory_requires_explicit_session_and_keeps_total(self):
        for day in ("Sunday", "Monday", "Tuesday"):
            self.place(self.theory, day, 1)
        options = entries.get_offering_drop_options(self.plan, self.theory, "Thursday", 3)
        self.assertEqual(len(options["sessions"]), 3)
        self.assertTrue(all(session["room"] == "AB / 101" for session in options["sessions"]))
        with self.assertRaisesRegex(ValueError, "Choose which"):
            entries.drop_course_offering(self.plan, self.theory, "Thursday", 3)
        selected = options["sessions"][1]["entry_id"]
        untouched = [row for row in self.snapshot() if row[0] != selected]
        entries.drop_course_offering(self.plan, self.theory, "Thursday", 3, selected)
        after = self.snapshot()
        self.assertEqual(len(after), 3)
        self.assertTrue(all(row in after for row in untouched))
        self.assertEqual({(row[4], row[5]) for row in after}, {("Sunday", 1), ("Tuesday", 1), ("Thursday", 3)})

    def test_adjacent_complete_lab_blocks_are_separate_sessions(self):
        course_offering_service.update_course_offering(self.lab, self.semester, self.lab_course, self.lab_teacher, 2, 2)
        self.place(self.lab, "Sunday", 1)
        self.place(self.lab, "Sunday", 3)
        options = entries.get_offering_drop_options(self.plan, self.lab, "Monday", 1)
        self.assertEqual(len(options["sessions"]), 2)
        self.assertEqual([session["start_time"].hour for session in options["sessions"]], [9, 11])
        entries.drop_course_offering(self.plan, self.lab, "Monday", 1, options["sessions"][1]["entry_id"])
        self.assertEqual({(row[4], row[5]) for row in self.snapshot()},
                         {("Sunday", 1), ("Sunday", 2), ("Monday", 1), ("Monday", 2)})

    def test_teacher_room_batch_and_occupied_block_rejections(self):
        extra_room = room_service.create_room(self.department, "AB", "102", "Classroom")
        self.other_plan(self.teacher, "Sunday", 1, room=extra_room)
        self.other_plan(self.lab_teacher, "Monday", 1, same_batch=True)
        for day, reason in (("Sunday", "Teacher"), ("Monday", "Batch")):
            options = entries.get_offering_drop_options(self.plan, self.theory, day, 1)
            self.assertFalse(options["valid"])
            self.assertIn(reason, options["reason"])
            with self.assertRaises(ValueError):
                entries.drop_course_offering(self.plan, self.theory, day, 1)
        self.assertEqual(self.snapshot(), [])
        self.place(self.theory, "Tuesday", 2)
        before = self.snapshot()
        with self.assertRaisesRegex(ValueError, "occupied"):
            entries.drop_course_offering(self.plan, self.lab, "Tuesday", 1)
        self.assertEqual(self.snapshot(), before)
        # New placement can choose another matching free room.
        self.other_plan(self.lab_teacher, "Wednesday", 1)
        entries.drop_course_offering(self.plan, self.theory, "Wednesday", 1)
        self.assertEqual(next(row[3] for row in self.snapshot() if row[4] == "Wednesday"), extra_room)
        self.place(self.theory, "Thursday", 1)
        # A relocation retains its selected session's room and checks that room.
        self.other_plan(self.lab_teacher, "Thursday", 3)
        source = next(session for session in entries.get_offering_drop_options(self.plan, self.theory, "Thursday", 3)["sessions"] if session["room"] == "AB / 101")
        before = self.snapshot()
        with self.assertRaisesRegex(ValueError, "Room"):
            entries.drop_course_offering(self.plan, self.theory, "Thursday", 3, source["entry_id"])
        self.assertEqual(self.snapshot(), before)

    def test_commit_failure_and_stale_preview_preserve_originals(self):
        self.place(self.lab, "Sunday", 1)
        before = self.snapshot()
        failure = OperationalError("COMMIT", {}, RuntimeError("injected failure"))
        with patch("sqlalchemy.orm.Session.commit", side_effect=failure), self.assertRaises(ValueError):
            entries.drop_course_offering(self.plan, self.lab, "Monday", 1)
        self.assertEqual(self.snapshot(), before)
        original_save = entries._save_class
        raced = []

        def save_after_competing_placement(*args, **kwargs):
            if not kwargs.get("dry_run") and not raced:
                raced.append(True)
                original_save(self.plan, self.semester, self.theory, self.room, "Monday", 1)
            return original_save(*args, **kwargs)

        with patch.object(entries, "_save_class", side_effect=save_after_competing_placement), self.assertRaisesRegex(ValueError, "occupied"):
            entries.drop_course_offering(self.plan, self.lab, "Monday", 1)
        self.assertTrue(all(row in self.snapshot() for row in before))
        self.assertEqual(sum(row[1] == self.lab for row in self.snapshot()), 2)

    def test_plan_eligibility_working_days_permissions_and_publication(self):
        other_plan, other_offering = self.other_plan(self.lab_teacher, "Monday", 1)
        with self.assertRaises(ValueError):
            entries.drop_course_offering(self.plan, other_offering, "Sunday", 1)
        self.assertFalse(entries.get_offering_drop_options(self.plan, self.theory, "Friday", 1)["valid"])
        self.place(self.theory, "Sunday", 1)
        self.assertTrue(entries.get_offering_drop_options(self.plan, self.lab, "Tuesday", 1)["valid"])
        routine_plan_service.publish_routine_plan(self.plan)
        before = self.snapshot()
        with self.assertRaisesRegex(ValueError, "Draft"):
            entries.drop_course_offering(self.plan, self.lab, "Tuesday", 1)
        self.assertEqual(self.snapshot(), before)
        teacher = self.auth.register("T1", "Theory Teacher", "teacher@test.com", "Teacher1234")
        set_active_account(teacher)
        with self.assertRaises(AuthorizationError):
            entries.drop_course_offering(other_plan, other_offering, "Tuesday", 1)

    def test_cards_drag_from_body_and_labels_even_when_fully_scheduled(self):
        for day in ("Sunday", "Monday", "Tuesday"):
            self.place(self.theory, day, 1)
        page = self.page()
        card = next(card for card in page.shelf.findChildren(DraggableOfferingCard) if card.offering_data["offering_id"] == self.theory)
        before = self.snapshot()
        for target in (card, card.code_lbl, card.title_lbl, card.t_lbl, card.cat_badge, card.credits_lbl, card.status_lbl):
            with self.subTest(target=target), patch("generate_page.QDrag") as drag:
                drag.return_value.exec.return_value = Qt.DropAction.IgnoreAction
                QTest.mousePress(target, Qt.MouseButton.LeftButton, pos=QPoint(5, 5))

                def move(distance):
                    local = QPoint(5 + distance, 5)
                    event = QMouseEvent(QEvent.Type.MouseMove, QPointF(local), QPointF(target.mapToGlobal(local)),
                                        Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
                    QApplication.sendEvent(target, event)

                move(QApplication.startDragDistance() - 1)
                drag.assert_not_called()
                move(QApplication.startDragDistance() + 1)
                drag.assert_called_once()
                mime = drag.return_value.setMimeData.call_args.args[0]
                self.assertEqual(json.loads(bytes(mime.data(MIME_TYPE))),
                                 {"source":"shelf", "plan_id":self.plan, "offering_id":self.theory})
                preview = drag.return_value.setPixmap.call_args.args[0]
                self.assertLess(preview.deviceIndependentSize().width(), 400)
                self.assertFalse(card.drag_running)
        button = QPushButton("Inspect", card)
        card.layout().addWidget(button)
        self.settle()
        clicked = []
        button.clicked.connect(lambda: clicked.append(True))
        with patch("generate_page.QDrag") as drag:
            QTest.mouseClick(button, Qt.MouseButton.LeftButton)
            drag.assert_not_called()
        self.assertEqual(clicked, [True])
        self.assertIn("Theory Teacher", card.t_lbl.toolTip())
        self.assertEqual(self.snapshot(), before)

    def test_native_drop_feedback_lab_scrolling_refresh_and_reopen(self):
        page = self.page()
        table = page.grid.table
        table.setFixedHeight(240)
        self.settle()
        table.setCurrentCell(0, 0)
        original = table.item(0, 0)
        mime = self.mime(self.lab, consecutive=99, course_code="untrusted")
        scrolled = self.send_drag(table, mime, 3, 5)
        self.assertTrue(scrolled.isAccepted())
        self.assertGreater(table.horizontalScrollBar().value(), 0)
        self.assertGreater(table.verticalScrollBar().value(), 0)
        self.assertEqual(table.drop_cells, {(3, 5), (3, 6)})
        event = self.send_drag(table, mime, 2, 1)
        self.assertTrue(event.isAccepted())
        self.assertEqual(table.drop_cells, {(2, 1), (2, 2)})
        self.assertTrue(table.drop_valid)
        self.assertEqual(self.snapshot(), [])
        self.assertIs(table.currentItem(), original)
        invalid = self.send_drag(table, mime, 2, 3)
        self.assertFalse(invalid.isAccepted())
        self.assertFalse(table.drop_valid)
        self.assertEqual(table.drop_cells, {(2, 3), (2, 4)})
        QApplication.sendEvent(table.viewport(), QDragLeaveEvent())
        self.assertFalse(table.drop_cells)
        self.assertFalse(table._scroll_timer.isActive())
        dropped = self.send_drag(table, mime, 2, 1, drop=True)
        self.assertTrue(dropped.isAccepted())
        self.assertEqual({(row[4], row[5]) for row in self.snapshot()}, {("Tuesday", 2), ("Tuesday", 3)})
        self.assertFalse(table.drop_cells)
        cards = page.shelf.findChildren(DraggableOfferingCard)
        lab_card = next(card for card in cards if card.offering_data["offering_id"] == self.lab)
        self.assertIn("Fully scheduled", lab_card.status_lbl.text())
        self.assertEqual(lab_card.drag_hint.text(), "Drag to move")
        self.assertIn("1/4", page.selection_label.text())
        reopened = self.page()
        self.assertTrue(reopened.grid.table.item(2, 1).data(Qt.ItemDataRole.UserRole)["is_occupied"])


    def test_shelf_scrolling_and_drag_source_survive_a_successful_drop(self):
        page = self.page()
        page.shelf.scroll.setFixedHeight(180)
        self.settle()
        self.assertGreater(page.shelf.scroll.verticalScrollBar().maximum(), 0)
        card = next(card for card in page.shelf.findChildren(DraggableOfferingCard)
                    if card.offering_data["offering_id"] == self.theory)
        position = QPoint(8, 5)
        viewport = page.shelf.scroll.viewport()
        wheel = QWheelEvent(QPointF(position), QPointF(viewport.mapToGlobal(position)), QPoint(), QPoint(0, -120),
                            Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False)
        QApplication.sendEvent(viewport, wheel)
        self.assertGreater(page.shelf.scroll.verticalScrollBar().value(), 0)
        shelf_position = page.shelf.scroll.verticalScrollBar().value()
        source_alive = []

        def native_drop(*args):
            event = self.send_drag(page.grid.table, self.mime(), 1, 1, drop=True)
            self.assertTrue(event.isAccepted())
            source_alive.append(card.objectName())
            return event.dropAction()

        with patch("generate_page.QDrag") as drag:
            drag.return_value.exec.side_effect = native_drop
            card.drag_start_pos = QPoint(0, 0)
            card._maybe_drag(QPoint(QApplication.startDragDistance() + 1, 0), Qt.MouseButton.LeftButton)
        self.settle()
        self.assertEqual(source_alive, ["offeringCard"])
        self.assertEqual(len(self.snapshot()), 1)
        self.assertEqual(page.shelf.scroll.verticalScrollBar().value(), shelf_position)
        self.assertEqual(sum(current.offering_data["offering_id"] == self.theory
                             for current in page.shelf.findChildren(DraggableOfferingCard)), 1)

    def test_picker_cancellation_and_explicit_selection_are_real_dialog_actions(self):
        for day in ("Sunday", "Monday", "Tuesday"):
            self.place(self.theory, day, 1)
        page = self.page()
        before = self.snapshot()
        original_cell = page.grid.table.item(0, 0)
        seen = []

        def interact(cancel):
            dialog = QApplication.activeModalWidget()
            if isinstance(dialog, ScheduledSessionPicker):
                seen.append([dialog.sessions.item(index).text() for index in range(dialog.sessions.count())])
                if cancel:
                    dialog.reject()
                else:
                    dialog.sessions.setCurrentRow(1)
                    dialog.move_button.click()
            elif dialog is not None:
                dialog.reject()

        QTimer.singleShot(0, lambda: interact(True))
        self.assertFalse(page.handle_offering_dropped(self.plan, self.theory, "Thursday", 3))
        self.assertEqual(self.snapshot(), before)
        self.assertIs(page.grid.table.item(0, 0), original_cell)
        QTimer.singleShot(0, lambda: interact(False))
        self.assertTrue(page.handle_offering_dropped(self.plan, self.theory, "Thursday", 3))
        self.settle()
        self.assertEqual(len(self.snapshot()), 3)
        self.assertEqual({row[4] for row in self.snapshot()}, {"Sunday", "Tuesday", "Thursday"})
        self.assertTrue(all("AB / 101" in label for labels in seen for label in labels))

    def test_malformed_and_wrong_plan_payloads_are_rejected_without_changes(self):
        page = self.page()
        table = page.grid.table
        before = self.snapshot()
        for payload in ([], {"source":"shelf"}, {"source":"shelf", "offering_id":True, "plan_id":self.plan},
                        {"source":"shelf", "offering_id":self.theory, "plan_id":self.plan + 999}):
            mime = QMimeData()
            mime.setData(MIME_TYPE, json.dumps(payload).encode())
            point = table.visualItemRect(table.item(0, 0)).center()
            event = QDropEvent(QPointF(point), Qt.DropAction.CopyAction, mime, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
            table.dropEvent(event)
            self.assertFalse(event.isAccepted())
        self.assertEqual(self.snapshot(), before)
        self.assertFalse(table.drop_cells)
