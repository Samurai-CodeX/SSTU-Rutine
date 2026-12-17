"""Content-width and state-preservation regression checks, using only a temp DB."""

from tests.isolated_db import IsolatedDBTestCase

import batch_service
import course_offering_service
import course_service
import department_service
import room_service
import routine_entry_service
import routine_plan_service
import semester_service
import teacher_service
from PySide6.QtCore import QCoreApplication, QEvent, QMimeData, QPoint, Qt
from PySide6.QtGui import QDragEnterEvent, QDragLeaveEvent, QDragMoveEvent, QFont
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QAbstractScrollArea,
    QApplication,
    QDialogButtonBox,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from firstWindow import MainWindow
from generate_page import DraggableOfferingCard
from responsive_ui import ResponsiveDialog
from routine_cell_dialog import RoutineCellDialog
from routines_page import RoutinePdfPreview, build_routine_pdf, routine_pdf_snapshot
from styles import APP_STYLE
from teacher_auth import TeacherAuthManager, set_active_account


SIZES = ((800, 600), (1024, 768), (1280, 720), (1440, 900))


class TestResponsiveLayouts(IsolatedDBTestCase):
    def setUp(self):
        super().setUp()
        self.app = QApplication.instance() or QApplication([])
        self.original_font = QFont(self.app.font())
        self.app.setStyleSheet(APP_STYLE)
        self.auth = TeacherAuthManager(self.db_path)
        self.admin = self.auth.setup_first_admin(
            "ADM", "Administrator with a long descriptive display name",
            "admin@sstu.ac.bd", "Admin1234")
        set_active_account(self.admin)
        self.department = department_service.create_department(
            "Computer Science and Engineering with an Extended Department Name", "CSE")
        self.teacher = teacher_service.create_teacher(
            self.department, "Teacher with a very long full name", "T1")
        batch = batch_service.create_batch(self.department, "18th Batch", 2025, 2025)
        self.semester = semester_service.create_semester(batch, 1, 1)
        course = course_service.create_course(
            self.department, "CSE-1101", "CSE 1101",
            "Introduction to Software Engineering and Problem Solving with an Extended Title",
            3, "Core Course", "Theory", "SE")
        self.offering = course_offering_service.create_course_offering(self.semester, course, self.teacher, 3, 1)
        self.room = room_service.create_room(self.department, "Academic Building", "101", "Classroom")
        self.plan = routine_plan_service.create_routine_plan(
            self.department, "Routine with an extended descriptive name", "2025-2026", self.semester)
        set_active_account(None)
        self.win = MainWindow()
        self.win.show()
        self.settle()

    def tearDown(self):
        self.win.close()
        self.win.deleteLater()
        self.app.setFont(self.original_font)
        self.settle()
        super().tearDown()

    def settle(self):
        # Complete animations deterministically; no sleeps or data reloads.
        for name in ("_page_anim", "_sidebar_anim"):
            animation = getattr(self.win, name, None)
            if animation is not None:
                animation.setCurrentTime(animation.duration())
        for _ in range(4):
            self.app.processEvents()
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def login(self):
        self.win.teacher_auth_page._set_active_session(self.auth.login("ADM", "Admin1234"))
        self.settle()

    def assert_content_bounds(self, window=None):
        window = window or self.win
        for widget in window.findChildren(QWidget):
            if not widget.isVisible() or widget.isWindow():
                continue
            parent = widget.parentWidget()
            if parent is None or isinstance(parent, QAbstractScrollArea):
                continue
            if parent.objectName() == "qt_scrollarea_viewport" or widget.objectName().startswith("qt_"):
                continue
            rect = widget.geometry()
            description = f"{type(widget).__name__}: {getattr(widget, 'text', lambda: '')()}"
            self.assertGreaterEqual(rect.left(), -1, description)
            self.assertGreaterEqual(rect.top(), -1, description)
            self.assertLessEqual(rect.right(), parent.width() + 1, description)
            self.assertLessEqual(rect.bottom(), parent.height() + 1, description)
            if isinstance(widget, QPushButton):
                self.assertGreaterEqual(widget.width() + 2, widget.minimumSizeHint().width(), description)

    def test_all_pages_and_tabs_at_requested_sizes_and_large_fonts(self):
        # The offscreen platform permits logical window geometry beyond its desktop.
        # Dialog tests separately enforce the actual available screen bounds.
        for multiplier in (1, 1.5):
            font = QFont(self.original_font)
            font.setPointSizeF(self.original_font.pointSizeF() * multiplier)
            self.app.setFont(font)
            self.settle()
            for width, height in SIZES:
                with self.subTest(font=multiplier, size=(width, height)):
                    self.win.resize(width, height)
                    self.win.overview_page.set_teacher(None)
                    self.win.pages.setCurrentIndex(0)
                    self.settle()
                    self.assertEqual(self.win.size().toTuple(), (width, height))
                    self.assert_content_bounds()
                    self.win.pages.setCurrentIndex(4)
                    self.win.teacher_auth_page.view_stack.setCurrentIndex(0)
                    for index in (0, 1, 2):
                        self.win.teacher_auth_page.form_stack.setCurrentIndex(index)
                        self.settle()
                        self.assert_content_bounds()
                    self.login()
                    for page in range(5):
                        self.win._navigate_to(page)
                        self.settle()
                        self.assert_content_bounds()
                        if page == 0 and width == 1440 and multiplier == 1:
                            dashboard = self.win.overview_page
                            self.assertGreaterEqual(
                                dashboard.today_list_container.parentWidget().width(),
                                dashboard.pie_chart_view.parentWidget().width())
                        if page == 1:
                            tabs = self.win.academic_data_page.tabs
                            for index in range(tabs.count()):
                                tabs.setCurrentIndex(index)
                                self.settle()
                                self.assert_content_bounds()
                                if index == 0:
                                    setup = tabs.widget(0).widget()
                                    for mode in range(3):
                                        setup._switch_form_mode(mode)
                                        setup._switch_view_mode(mode)
                                        self.settle()
                                        self.assert_content_bounds()
                        if page == 3:
                            for mode in range(3):
                                self.win.routines_page.mode_combo.setCurrentIndex(mode)
                                self.settle()
                                self.assert_content_bounds()
                        self.win.toggle_sidebar()
                        self.settle()
                        self.assert_content_bounds()
                        self.win.toggle_sidebar()
                        self.settle()

    def test_resize_preserves_forms_selection_shelf_and_drag_state(self):
        self.login()
        self.win._navigate_to(2)
        self.settle()
        page = self.win.generate_page
        page.plan_name_input.setText("Unsaved input survives resize")
        page.plans_table.selectRow(0)
        selected_id = page.plans_table.item(0, 0).data(Qt.ItemDataRole.UserRole)
        for width, height in SIZES:
            self.win.resize(width, height)
            self.win.toggle_sidebar()
            self.settle()
            self.assertEqual(page.plan_name_input.text(), "Unsaved input survives resize")
            self.assertEqual(page.plans_table.currentRow(), 0)
            self.assertEqual(page.plans_table.item(0, 0).data(Qt.ItemDataRole.UserRole), selected_id)
        page.selected_plan_id = self.plan
        page.pages.setCurrentIndex(1)
        page.load_selected_grid()
        self.settle()
        table = page.grid.table
        table.setCurrentCell(1, 2)
        table.drag_start_pos = QPoint(10, 10)
        table.drag_cell_data = {"day": "Sunday", "slot_number": 1}
        cards = page.shelf.findChildren(DraggableOfferingCard)
        self.assertEqual(len(cards), 1)
        page.plan_heading.setText("Routine: " + "W" * 150)
        cards[0].title_lbl.setText("W" * 150)
        cards[0].drag_start_pos = QPoint(4, 4)
        item = table.item(1, 2)
        for width, height in SIZES:
            self.win.resize(width, height)
            self.win.toggle_sidebar()
            self.settle()
            self.assertIs(table.item(1, 2), item)
            self.assertEqual((table.currentRow(), table.currentColumn()), (1, 2))
            self.assertEqual(table.drag_start_pos, QPoint(10, 10))
            self.assertEqual(table.drag_cell_data, {"day": "Sunday", "slot_number": 1})
            self.assertEqual(page.shelf.findChildren(DraggableOfferingCard), cards)
            self.assertEqual(cards[0].drag_start_pos, QPoint(4, 4))
            self.assertEqual(cards[0].title_lbl.text(), "W" * 150)
            self.assert_content_bounds()
        self.win.resize(800, 600)
        self.settle()
        self.assertGreater(table.horizontalScrollBar().maximum(), 0)
        self.assertGreaterEqual(table.horizontalHeader().minimumSectionSize(), 140)
        scroll = page.pages.currentWidget()
        scroll.verticalScrollBar().setValue(100)
        self.win.resize(800, 640)
        self.settle()
        self.assertEqual(scroll.verticalScrollBar().value(), 100)
        self.assertIn("Teacher with a very long full name", cards[0].t_lbl.toolTip())
        # An actual drag event at the page edge must reveal the grid above the shelf.
        mime = QMimeData()
        mime.setData("application/x-routine-session", b'{"source":"shelf"}')
        for event_class in (QDragEnterEvent, QDragMoveEvent):
            event = event_class(QPoint(5, 2), Qt.DropAction.CopyAction, mime,
                                Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
            QApplication.sendEvent(scroll.viewport(), event)
        QTest.qWait(150)
        self.assertLess(scroll.verticalScrollBar().value(), 100)
        QApplication.sendEvent(scroll.viewport(), QDragLeaveEvent())
        self.assertFalse(scroll._drag_timer.isActive())

    def test_teacher_dashboard_with_long_scheduled_class_text(self):
        self.login()
        account = self.auth.register("T1", "Teacher with a very long full name", "teacher@sstu.ac.bd", "Teacher1234")
        routine_entry_service.place_course_offering(
            self.plan, self.semester, self.offering, self.room, "Sunday", 1)
        routine_plan_service.publish_routine_plan(self.plan)
        self.win.teacher_auth_page._set_active_session(self.auth.login("T1", "Teacher1234"))
        self.assertEqual(account.teacher_id, self.teacher)
        self.win._navigate_to(0)
        page = self.win.overview_page
        # Exercise today's card even when the test runs on a weekend.
        page._update_today_classes(
            [(routine_plan_service.get_routine_plans()[0], routine_entry_service.get_routine_entries(self.plan)[0])],
            course_service.get_courses(), course_offering_service.get_course_offerings(),
            room_service.get_rooms(), routine_plan_service.get_routine_plans(), department_service.get_departments())
        font = QFont(self.original_font)
        font.setPointSizeF(font.pointSizeF() * 1.5)
        self.app.setFont(font)
        for size in SIZES:
            self.win.resize(*size)
            self.settle()
            self.assert_content_bounds()
            self.assertIn("Weekly workload: 3 classes", page.teaching_summary_lbl.text())
            self.assertFalse(self.win.nav_group.button(1).isVisible())

    def test_dialog_actions_and_pdf_preview_stay_accessible(self):
        self.login()
        font = QFont(self.original_font)
        font.setPointSizeF(font.pointSizeF() * 1.5)
        self.app.setFont(font)
        self.settle()
        dialog = RoutineCellDialog(self.semester, self.department, "Sunday — Slot 1", self.win)
        dialog.show()
        self.settle()
        self.assertTrue(dialog.screen().availableGeometry().contains(dialog.geometry()))
        self.assertTrue(dialog.buttons.isVisible())
        self.assert_content_bounds(dialog)
        dialog.close()

        # A deliberately long edit dialog keeps its action bar outside the scroll body.
        edit = ResponsiveDialog(self.win)
        layout = QVBoxLayout(edit)
        for number in range(20):
            layout.addWidget(QLineEdit(f"Editable field {number}"))
        actions = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        layout.addWidget(actions)
        edit.resize(560, 1600)
        edit.show()
        self.settle()
        edit.resize(560, 440)
        self.settle()
        body = edit.findChild(QScrollArea)
        self.assertGreater(body.verticalScrollBar().maximum(), 0)
        self.assertTrue(edit.screen().availableGeometry().contains(edit.geometry()))
        self.assertLessEqual(actions.geometry().bottom(), edit.height())
        edit.close()

        pdf = build_routine_pdf(routine_pdf_snapshot(self.plan))
        preview = RoutinePdfPreview(pdf, "Routine with a long name", self.win)
        preview.show()
        self.settle()
        from PySide6.QtPdfWidgets import QPdfView
        self.assertEqual(preview.view.zoomMode(), QPdfView.ZoomMode.FitInView)
        page_size = preview.document.pagePointSize(0)
        self.assertGreater(page_size.width(), page_size.height())
        for size in ((760, 560), (600, 450)):
            preview.resize(*size)
            self.settle()
            self.assert_content_bounds(preview)
            self.assertGreater(preview.view.height(), 100)
            self.assertTrue(preview.screen().availableGeometry().contains(preview.geometry()))
        preview.close()
