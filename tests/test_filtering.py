"""Real-record filter, permission, persistence and scheduling-scope regressions."""
from tests.isolated_db import IsolatedDBTestCase

import sqlite3
import json
from unittest.mock import patch

from PySide6.QtCore import QCoreApplication, QEvent, QMimeData, QPoint, QPointF, Qt
from PySide6.QtGui import QDragEnterEvent, QDropEvent, QFont
from PySide6.QtTest import QSignalSpy, QTest
from PySide6.QtWidgets import QApplication, QMessageBox
from sqlalchemy import event

import batch_service as batches
import course_service as courses
import course_offering_service as offerings
import department_service as departments
import room_service as rooms
import routine_entry_service as entries
import routine_plan_service as plans
import semester_service as semesters
import teacher_service as teachers
from filter_toolbar import FilterToolbar, UNASSIGNED
from filter_records import catalog_records
from firstWindow import MainWindow
from routines_page import routine_pdf_snapshot
from styles import APP_STYLE
from teacher_auth import AuthorizationError, TeacherAuthManager, set_active_account
from teacher_auth_page import TeacherAuthPage
from routine_grid import MIME_TYPE


class TestFiltering(IsolatedDBTestCase):
    def setUp(self):
        super().setUp()
        self.app = QApplication.instance() or QApplication([])
        self.font = QFont(self.app.font())
        self.app.setStyleSheet(APP_STYLE)
        self.auth = TeacherAuthManager(self.db_path)
        self.admin = self.auth.setup_first_admin('ADM','Admin','admin@test.com','Admin1234')
        set_active_account(self.admin)
        self.d1 = departments.create_department('Computer Science','CSE')
        self.d2 = departments.create_department('Mathematics','MAT')
        self.t1 = teachers.create_teacher(self.d1,'Alice Teacher','T1','Lecturer','alice@test.com')
        self.t2 = teachers.create_teacher(self.d2,'Bob Teacher','T2','Professor','bob@test.com')
        self.t3 = teachers.create_teacher(self.d1,'Carol Teacher','T3')
        self.account = self.auth.register('T1','Alice Teacher','alice@test.com','Teacher1234')
        self.b1 = batches.create_batch(self.d1,'Same Batch',2025,2025)
        self.b2 = batches.create_batch(self.d1,'Second Batch',2026,2026)
        self.b3 = batches.create_batch(self.d2,'Same Batch',2025,2025)
        self.s1 = semesters.create_semester(self.b1,1,1)
        self.s2 = semesters.create_semester(self.b2,2,1)
        self.s3 = semesters.create_semester(self.b3,1,1)
        self.c1 = courses.create_course(self.d1,'CSE-101','CSE 101','Algorithms',3,'Core Course','Theory','ALG')
        self.cl = courses.create_course(self.d1,'CSE-102','CSE 102','Systems Lab',1.5,'Core Course','Lab','SYS')
        self.c2 = courses.create_course(self.d1,'CSE-201','CSE 201','Networks',2,'Elective','Theory','NET')
        self.c3 = courses.create_course(self.d2,'MAT-101','MAT 101','Algebra',3,'Core Course','Theory','MAT')
        self.o1 = offerings.create_course_offering(self.s1,self.c1,self.t1,2,1)
        self.ol = offerings.create_course_offering(self.s1,self.cl,self.t2,1,2)
        self.op = offerings.create_course_offering(self.s1,self.c2,self.t3,1,1)
        self.o2 = offerings.create_course_offering(self.s2,self.c1,self.t2,1,1)
        self.o3 = offerings.create_course_offering(self.s3,self.c3,self.t1,1,1)
        self.room = rooms.create_room(None,'Shared Hall','101','Classroom')
        self.lab_room = rooms.create_room(None,'Shared Hall','Lab 1','Lab')
        self.own_room = rooms.create_room(self.d2,'Science Building','102','Classroom')
        self.p1 = plans.create_routine_plan(self.d1,'Alpha Routine','2025-2026',self.s1)
        self.p2 = plans.create_routine_plan(self.d1,'Beta Routine','2026-2027',self.s2)
        self.p3 = plans.create_routine_plan(self.d2,'Gamma Routine','2025-2026',self.s3)
        entries.place_course_offering(self.p1,self.s1,self.o1,self.room,'Sunday',1)
        entries.place_course_offering(self.p1,self.s1,self.ol,self.lab_room,'Tuesday',1)
        entries.place_course_offering(self.p2,self.s2,self.o2,self.room,'Wednesday',1)
        entries.place_course_offering(self.p3,self.s3,self.o3,self.own_room,'Thursday',1)
        plans.publish_routine_plan(self.p2)
        plans.publish_routine_plan(self.p3)
        portal = TeacherAuthPage(self.db_path,auto_login_demo=False,session_token_path=self.token_path)
        with patch('firstWindow.create_teacher_auth_page',return_value=portal):
            self.win = MainWindow()
        portal._set_active_session(self.auth.login('ADM','Admin1234'))
        self.win.resize(1440,900)
        self.win.show()
        self.settle()

    def tearDown(self):
        self.win.close()
        self.win.deleteLater()
        self.app.setFont(self.font)
        self.settle()
        self.auth.close()
        super().tearDown()

    def settle(self):
        for name in ('_page_anim','_sidebar_anim'):
            animation = getattr(self.win,name,None)
            if animation is not None:
                animation.setCurrentTime(animation.duration())
        for _ in range(6):
            self.app.processEvents()
            QCoreApplication.sendPostedEvents(None,QEvent.Type.DeferredDelete)

    def select(self, toolbar, key, value):
        combo = toolbar.combos[key]
        index = combo.findData(value)
        self.assertGreaterEqual(index,0,f'{key}: missing ID/value {value}')
        combo.setCurrentIndex(index)
        self.settle()

    def search(self, toolbar, value):
        toolbar.search.setText(value)
        QTest.qWait(280)
        self.settle()

    def directory(self, index):
        self.win._navigate_to(1)
        self.win.academic_data_page.tabs.setCurrentIndex(index)
        self.settle()
        return self.win.academic_data_page.tabs.widget(index).widget().directory

    def visible_ids(self, directory):
        return {int(directory.table.item(r,0).text()) for r in range(directory.table.rowCount())
                if not directory.table.isRowHidden(r)}

    def builder(self):
        self.win._navigate_to(2)
        page = self.win.generate_page
        page.selected_plan_id = self.p1
        page.pages.setCurrentIndex(1)
        page.load_selected_grid()
        self.settle()
        return page

    def snapshot(self):
        with sqlite3.connect(self.db_path) as connection:
            return list(connection.iterdump())

    def test_shared_debounce_and_search_or_fields_and_dropdown_and(self):
        directory = self.directory(1)
        f = directory.filters
        before = self.snapshot()
        spy = QSignalSpy(f.changed)
        f.search.setText('al')
        QTest.qWait(100)
        f.search.setText('  ALICE@Test.COM  ')
        QTest.qWait(150)
        self.assertEqual(spy.count(),0)
        QTest.qWait(130)
        self.assertEqual(spy.count(),1)
        self.assertEqual(self.visible_ids(directory),{self.t1})
        self.select(f,'department',self.d2)
        self.assertEqual(self.visible_ids(directory),set())
        self.assertIn('No matching records',f.empty.text())
        self.assertIn('Showing 0 of 3',f.summary.text())
        f.clear_button.click()
        self.assertEqual(self.visible_ids(directory),{self.t1,self.t2,self.t3})
        self.assertFalse(f.active.isVisible())
        self.assertEqual(f.search.text(),'')
        self.assertTrue(all(c.currentData() is None for c in f.combos.values()))
        self.assertEqual(self.snapshot(),before)

    def test_teacher_course_room_supported_filters_and_unassigned(self):
        directory = self.directory(1)
        for key, value, ids in (('department',self.d1,{self.t1,self.t3}),('designation','Professor',{self.t2})):
            directory.filters.clear()
            self.select(directory.filters,key,value)
            self.assertEqual(self.visible_ids(directory),ids)
        directory.filters.clear()
        self.select(directory.filters,'designation',UNASSIGNED)
        self.assertEqual(self.visible_ids(directory),{self.t3})
        unassigned = teachers.create_teacher(self.d2,'No assigned courses','FREE')
        directory.page.load_teachers()
        self.assertEqual(self.visible_ids(directory),{self.t3,unassigned})
        self.search(directory.filters,'FREE')
        self.assertEqual(self.visible_ids(directory),{unassigned})
        directory = self.directory(2)
        f = directory.filters
        for key,value,ids in (('department',self.d2,{self.c3}),('type','Lab',{self.cl}),
                              ('credits',3.0,{self.c1,self.c3}),('category','Elective',{self.c2})):
            f.clear()
            self.select(f,key,value)
            self.assertEqual(self.visible_ids(directory),ids)
        f.clear()
        self.select(f,'department',self.d1)
        self.select(f,'type','Theory')
        self.select(f,'credits',2.0)
        self.select(f,'category','Elective')
        self.search(f,' net ')
        self.assertEqual(self.visible_ids(directory),{self.c2})
        self.assertNotIn('teacher',f.combos)
        directory = self.directory(4)
        f = directory.filters
        for key,value,ids in (('department',UNASSIGNED,{self.room,self.lab_room}),
                              ('type','Classroom',{self.room,self.own_room}),
                              ('building','Science Building',{self.own_room})):
            f.clear()
            self.select(f,key,value)
            self.assertEqual(self.visible_ids(directory),ids)
        f.clear()
        self.select(f,'department',UNASSIGNED)
        self.select(f,'type','Lab')
        self.select(f,'building','Shared Hall')
        self.search(f,'LAB 1')
        self.assertEqual(self.visible_ids(directory),{self.lab_room})
        f.clear()
        self.assertEqual(self.visible_ids(directory),{self.room,self.lab_room,self.own_room})
        self.assertNotIn('capacity',f.combos)

    def test_offering_combination_ids_cascades_and_cross_department_teacher(self):
        directory = self.directory(3)
        f = directory.filters
        for key,value,ids in (('department',self.d2,{self.o3}),('batch',self.b1,{self.o1,self.ol,self.op}),
                              ('semester',self.s2,{self.o2}),('teacher',self.t2,{self.ol,self.o2}),('type','Lab',{self.ol})):
            f.clear()
            self.select(f,key,value)
            self.assertEqual(self.visible_ids(directory),ids)
        f.clear()
        self.select(f,'department',self.d1)
        self.select(f,'batch',self.b1)
        self.select(f,'semester',self.s1)
        # Bob's home department is MAT; this CSE offering must remain accessible.
        self.select(f,'teacher',self.t2)
        self.select(f,'type','Lab')
        self.search(f,'bob')
        self.assertEqual(self.visible_ids(directory),{self.ol})
        self.select(f,'department',self.d2)
        self.assertIsNone(f.combos['batch'].currentData())
        self.assertIsNone(f.combos['semester'].currentData())
        self.assertIsNone(f.combos['teacher'].currentData())
        self.assertEqual(f.combos['batch'].findData(self.b1),-1)
        self.assertGreaterEqual(f.combos['batch'].findData(self.b3),0)
        f.clear()
        self.select(f,'batch',self.b3)
        self.assertEqual(self.visible_ids(directory),{self.o3})

    def test_navigation_crud_preserve_valid_filters_and_reset_invalid_values(self):
        directory = self.directory(1)
        f = directory.filters
        self.select(f,'department',self.d1)
        self.select(f,'designation','Lecturer')
        self.search(f,'alice')
        self.win._navigate_to(0)
        self.win._navigate_to(1)
        self.settle()
        self.assertEqual(f.combos['department'].currentData(),self.d1)
        self.assertEqual(f.combos['designation'].currentData(),'Lecturer')
        self.assertEqual(f.search.text(),'alice')
        teachers.update_teacher(self.t1,self.d1,'Alice Teacher','T1','Senior Lecturer','alice@test.com')
        directory.page.load_teachers()
        self.assertEqual(f.combos['department'].currentData(),self.d1)
        self.assertIsNone(f.combos['designation'].currentData())
        self.assertEqual(f.search.text(),'alice')
        self.assertEqual(self.visible_ids(directory),{self.t1})

    def test_structure_filters_and_detailed_table_use_same_paths(self):
        self.win._navigate_to(1)
        page = self.win.academic_data_page.tabs.widget(0).widget()
        h, f = page.hierarchy,page.hierarchy.filters
        self.select(f,'department',self.d1)
        self.select(f,'batch',self.b2)
        self.select(f,'session',2026)
        self.select(f,'year',2)
        self.select(f,'semester',self.s2)
        self.search(f,'second')
        self.assertTrue(h.batch_rows[self.b2].isVisible())
        self.assertFalse(h.batch_rows[self.b1].isVisible())
        h.detailed_button.click()
        self.assertEqual({page.table.item(r,0).data(Qt.ItemDataRole.UserRole)['sem_id']
                          for r in range(page.table.rowCount()) if not page.table.isRowHidden(r)}, {self.s2})
        f.clear()
        self.assertTrue(all(not page.table.isRowHidden(r) for r in range(page.table.rowCount())))

    def test_saved_and_generator_plan_filters_distinct_teachers_full_pdf_and_scope(self):
        self.win._navigate_to(3)
        page = self.win.routines_page
        for key,value,ids in (('department',self.d1,{self.p1,self.p2}),('batch',self.b2,{self.p2}),
                              ('semester',self.s3,{self.p3}),('session','2025-2026',{self.p1,self.p3}),
                              ('status','Published',{self.p2,self.p3})):
            page.filters.clear()
            self.select(page.filters,key,value)
            self.assertEqual(page.filters.matching_ids(),ids)
        page.filters.clear()
        self.select(page.filters,'teacher',self.t2)
        self.assertEqual(page.filters.matching_ids(),{self.p1,self.p2})
        self.assertEqual(page.table.rowCount(),2)  # The lab's two entries do not duplicate the plan.
        self.select(page.filters,'department',self.d1)
        self.select(page.filters,'batch',self.b1)
        self.select(page.filters,'status','Draft')
        self.assertEqual(page.table.rowCount(),1)
        before = routine_pdf_snapshot(self.p1)
        builder = self.builder()
        self.select(builder.grid.filters,'type','Theory')
        self.select(builder.shelf.filters,'placement','Pending')
        self.assertEqual(routine_pdf_snapshot(self.p1),before)
        with patch.object(QMessageBox,'question',return_value=QMessageBox.StandardButton.Yes), \
             patch.object(QMessageBox,'information'), \
             patch('generate_page.auto_schedule_routine_plan',return_value={
                 'success':True,'message':'Checked full scope','placed_sessions':1,'total_sessions':1}) as solver:
            builder.handle_auto_schedule()
        solver.assert_called_once_with(self.p1,clear_existing=True)
        self.select(builder.plan_filters,'teacher',self.t2)
        self.assertEqual(builder.plan_filters.matching_ids(),{self.p1,self.p2})

    def test_shelf_statuses_counts_identity_and_native_drag_after_filtering(self):
        page = self.builder()
        f = page.shelf.filters
        cards = dict(page.shelf.cards_by_id)
        for status, ids in (('Pending',{self.op}),('Partially scheduled',{self.o1}),('Fully scheduled',{self.ol})):
            self.select(f,'placement',status)
            self.assertEqual({key for key,card in cards.items() if card.isVisible()},ids)
            self.assertIn('Showing 1 of 3',f.summary.text())
            self.assertEqual(page.shelf.cards_by_id,cards)
        f.clear()
        self.select(f,'teacher',self.t1)
        card = cards[self.o1]
        before = self.snapshot()
        card.drag_start_pos = QPoint(1,1)
        with patch('generate_page.QDrag.exec',return_value=Qt.DropAction.IgnoreAction) as drag:
            card._maybe_drag(QPoint(80,20),Qt.MouseButton.LeftButton)
            drag.assert_called_once()
        self.assertEqual(self.snapshot(),before)
        f.clear()
        self.select(f,'placement','Pending')
        table = page.grid.table
        target = table.visualItemRect(table.item(page.grid.working_days.index('Monday'),0)).center()
        mime = QMimeData()
        mime.setData(MIME_TYPE,json.dumps({'source':'shelf','plan_id':self.p1,'offering_id':self.op}).encode())
        enter = QDragEnterEvent(target,Qt.DropAction.CopyAction|Qt.DropAction.MoveAction,mime,
                                Qt.MouseButton.LeftButton,Qt.KeyboardModifier.NoModifier)
        table.dragEnterEvent(enter)
        drop = QDropEvent(QPointF(target),Qt.DropAction.CopyAction|Qt.DropAction.MoveAction,mime,
                          Qt.MouseButton.LeftButton,Qt.KeyboardModifier.NoModifier)
        with patch.object(QMessageBox,'warning') as warning:
            table.dropEvent(drop)
            warning.assert_not_called()
        self.settle()
        self.assertTrue(drop.isAccepted())
        self.assertEqual(f.combos['placement'].currentData(),'Pending')
        self.assertEqual(f.matching_ids(),set())
        self.select(f,'placement','Partially scheduled')
        self.assertEqual(f.matching_ids(),{self.o1})
        # op explicitly requires one session. Startup must not replace that
        # choice with its course's two-credit default.
        self.select(f,'placement','Fully scheduled')
        self.assertEqual(f.matching_ids(),{self.ol,self.op})

    def test_grid_filter_dims_without_changing_structure_entries_or_sql(self):
        page = self.builder()
        grid, f = page.grid,page.grid.filters
        before = self.snapshot()
        cells = [grid.table.item(r,c) for r in range(grid.table.rowCount()) for c in range(grid.table.columnCount())]
        sql = []
        def capture(*args): sql.append(args[2])
        event.listen(self.engine,'before_cursor_execute',capture)
        try:
            self.select(f,'teacher',self.t2)
            self.select(f,'type','Lab')
            self.select(f,'room',self.lab_room)
            self.search(f,'systems')
            self.assertEqual(len(grid.filtered_entry_ids),2)
            self.assertEqual(sql,[])
        finally:
            event.remove(self.engine,'before_cursor_execute',capture)
        self.assertEqual([grid.table.item(r,c) for r in range(grid.table.rowCount()) for c in range(grid.table.columnCount())],cells)
        self.assertEqual(self.snapshot(),before)
        f.clear()
        self.assertIsNone(grid.filtered_entry_ids)
        page.selected_plan_id = self.p2
        page.load_selected_grid()
        self.assertFalse(grid.editable)
        self.assertTrue(grid.filters.isEnabled())
        self.select(grid.filters,'type','Lab')
        self.assertEqual(grid.filtered_entry_ids,set())

    def test_teacher_dashboard_permission_boundary_and_logout_clears_admin_options(self):
        self.directory(3)
        portal = self.win.teacher_auth_page
        portal._set_active_session(self.auth.login('T1','Teacher1234'))
        self.win._navigate_to(0)
        self.settle()
        page = self.win.overview_page
        page.class_filters.clear()
        self.assertEqual({r['id'] for r in page.class_filters.records},
                         {e.id for e in entries.get_routine_entries(self.p3)})
        self.select(page.class_filters,'department',self.d2)
        self.select(page.class_filters,'batch',self.b3)
        self.select(page.class_filters,'day','Thursday')
        self.select(page.class_filters,'type','Theory')
        self.assertEqual(len(page.class_filters.matching_ids()),1)
        self.assertEqual(self.win.academic_data_page.tabs.widget(3).widget().directory.filters.records,[])
        with self.assertRaises(AuthorizationError):
            plans.get_plan_teacher_ids([self.p1,self.p2])
        rows,_ = catalog_records('Teacher',teachers.get_teachers(),departments=departments.get_departments())
        self.assertEqual(rows,[])
        portal._handle_logout()
        self.assertEqual(page.class_filters.records,[])
        self.assertEqual(page.stack.currentIndex(),0)
        self.assertFalse(self.win.nav_group.button(1).isVisible())

    def test_narrow_keyboard_filter_controls_and_clear(self):
        directory = self.directory(3)
        self.win.resize(800,600)
        self.settle()
        f = directory.filters
        self.select(f,'department',self.d1)
        self.assertIn('Department:',f.active.text())
        self.win.activateWindow()
        f.search.setFocus()
        QTest.keyClick(f.search,Qt.Key.Key_Tab)
        self.assertIs(self.app.focusWidget(),f.clear_button)
        QTest.keyClick(f.clear_button,Qt.Key.Key_Space)
        self.assertTrue(all(c.currentData() is None for c in f.combos.values()))
        for combo in f.combos.values():
            self.assertGreaterEqual(combo.width(),combo.minimumWidth())
            self.assertLessEqual(combo.geometry().right(),combo.parentWidget().width())

    def test_filter_panels_stay_closed_until_requested(self):
        before = self.snapshot()
        for index in (1, 2, 3, 4):
            with self.subTest(directory=index):
                f = self.directory(index).filters
                self.assertFalse(f.panel.isVisible())
                self.assertFalse(f.drawer.isVisible())
                self.assertFalse(f.filter_button.isChecked())
        self.win._navigate_to(3)
        self.settle()
        self.assertFalse(self.win.routines_page.filters.panel.isVisible())
        self.win._navigate_to(2)
        self.settle()
        self.assertFalse(self.win.generate_page.plan_filters.panel.isVisible())
        f = self.directory(1).filters
        self.select(f, 'department', self.d1)
        for size in ((800,600), (1024,768), (1280,720), (1440,900)):
            self.win.resize(*size)
            self.settle()
            self.assertFalse(f.panel.isVisible())
            self.assertFalse(f.drawer.isVisible())
            self.assertFalse(f.filter_button.isChecked())
        f.filter_button.setFocus()
        QTest.keyClick(f.filter_button, Qt.Key.Key_Space)
        self.settle()
        self.assertTrue(f.panel.isVisible())
        QTest.keyClick(f.filter_button, Qt.Key.Key_Space)
        self.settle()
        self.assertFalse(f.panel.isVisible())
        self.win._navigate_to(0)
        self.directory(1)
        self.assertFalse(f.panel.isVisible())
        self.assertEqual(f.selected_values('department'), {self.d1})
        self.assertEqual(self.snapshot(), before)

    def test_catalog_checkboxes_multi_select_counts_chips_and_no_writes(self):
        directory = self.directory(1)
        f = directory.filters
        before = self.snapshot()
        self.assertTrue(f._results_host._wide)
        self.assertFalse(f.panel.isVisible())
        f.filter_button.click()
        self.assertTrue(f.panel.isVisible())
        self.assertTrue(all(combo.isHidden() for combo in f.combos.values()))
        dept = f.sections['department']
        for value in (self.d1,self.d2):
            QTest.mouseClick(dept.checkboxes[value],Qt.MouseButton.LeftButton)
            self.settle()
        self.assertEqual(f.selected_values('department'),{self.d1,self.d2})
        self.assertEqual(self.visible_ids(directory),{self.t1,self.t2,self.t3})
        self.assertEqual(dept.counts[self.d1].text(),'2')
        professor = f.sections['designation'].checkboxes['Professor']
        professor.setFocus()
        QTest.keyClick(professor,Qt.Key.Key_Space)
        self.settle()
        self.assertIs(self.app.focusWidget(),professor)
        self.assertEqual(self.visible_ids(directory),{self.t2})
        self.assertEqual(dept.counts[self.d1].text(),'0')
        # Checked zero-count options stay operable so a selection can be undone.
        self.assertTrue(dept.checkboxes[self.d1].isEnabled())
        f.active.chips['department'].click()
        self.assertFalse(f.selected_values('department'))
        self.assertEqual(self.visible_ids(directory),{self.t2})
        f.clear_button.click()
        self.assertFalse(f.is_active())
        self.assertEqual(self.visible_ids(directory),{self.t1,self.t2,self.t3})
        self.assertEqual(self.snapshot(),before)

    def test_catalog_multi_parent_cascades_and_refresh_preserve_valid_selections(self):
        directory = self.directory(3)
        f = directory.filters
        f.set_selected('department',(self.d1,self.d2))
        f.set_selected('batch',(self.b1,self.b3))
        f.set_selected('teacher',(self.t1,self.t2))
        self.assertEqual(f.matching_ids(),{self.o1,self.ol,self.o3})
        identities = dict(f.sections['department'].checkboxes)
        directory.refresh()
        self.assertEqual(f.selected_values('department'),{self.d1,self.d2})
        self.assertEqual(f.selected_values('batch'),{self.b1,self.b3})
        self.assertEqual(f.sections['department'].checkboxes,identities)
        self.assertTrue(f.sections['department'].checkboxes[self.d2].isEnabled())
        f.set_selected('department',(self.d2,))
        self.assertEqual(f.selected_values('batch'),{self.b3})
        self.assertEqual(f.selected_values('teacher'),{self.t1})
        self.assertEqual(f.matching_ids(),{self.o3})
        self.assertNotIn(self.b1,f.sections['batch'].checkboxes)
        f.set_selected('department',(999999,))
        self.assertFalse(f.selected_values('department'))
        # Unknown IDs never become visible options or change record scope.
        self.assertNotIn(999999,f.sections['department'].checkboxes)

    def test_catalog_drawer_resize_scroll_and_keyboard_preserve_state(self):
        directory = self.directory(3)
        f = directory.filters
        f.set_selected('department',(self.d1,self.d2))
        identity = dict(f.sections['department'].checkboxes)
        selected_id = directory.table.item(0,0).text()
        directory.table.selectRow(0)
        self.assertFalse(f.panel.isVisible())
        f.filter_button.click()
        self.assertTrue(f.panel.isVisible())
        f.filter_button.click()
        self.assertFalse(f.panel.isVisible())
        f.filter_button.click()
        self.assertTrue(f.panel.isVisible())
        for size in ((800,600),(1024,768),(1280,720),(1440,900)):
            self.win.resize(*size)
            self.settle()
            if f._results_host._wide:
                self.assertFalse(f.drawer.isVisible())
                self.assertFalse(f.panel.isVisible())
                f.filter_button.click()
                self.assertTrue(f.panel.isVisible())
                self.assertLess(f.panel.geometry().right(),f._results_host.content.geometry().left())
                f.filter_button.click()
            else:
                f.filter_button.click()
                self.settle()
                self.assertTrue(f.drawer.isVisible())
                self.assertLessEqual(f.drawer.width(),f.drawer.screen().availableGeometry().width())
                f.panel.verticalScrollBar().setValue(f.panel.verticalScrollBar().maximum())
                QTest.keyClick(f.drawer,Qt.Key.Key_Escape)
                self.settle()
                self.assertFalse(f.drawer.isVisible())
            self.assertEqual(f.selected_values('department'),{self.d1,self.d2})
            self.assertEqual(f.sections['department'].checkboxes,identity)
            self.assertEqual(directory.table.item(directory.table.currentRow(),0).text(),selected_id)

    def test_catalog_option_search_show_more_long_text_and_light_dark(self):
        f = FilterToolbar((('department','Department','All departments'),))
        records = [{'id':i,'department':i,'search':f'Course {i}'} for i in range(18)]
        labels = {'department':{i:f'Department {i:02d} with a very long descriptive name' for i in range(18)}}
        f.set_records(records,labels)
        self.win.resize(800,600)
        f.setParent(self.win)
        f.resize(500,150)
        f.show()
        self.settle()
        try:
            f.filter_button.click()
            self.settle()
            section = f.sections['department']
            self.assertTrue(section.search.isVisible())
            self.assertEqual(sum(row.isVisible() for row in section.rows.values()),6)
            section.more_button.click()
            self.assertEqual(sum(row.isVisible() for row in section.rows.values()),18)
            section.search.setText('Department 17')
            self.settle()
            self.assertEqual({key for key,row in section.rows.items() if row.isVisible()},{17})
            box = section.checkboxes[17]
            self.assertIn('very long',box.toolTip())
            QTest.mouseClick(box,Qt.MouseButton.LeftButton)
            self.assertEqual(f.matching_ids(),{17})
            for mode in ('light','dark'):
                self.win.theme_manager.set_theme(mode,persist=False)
                self.settle()
                self.assertTrue(box.isChecked())
                self.assertEqual(f.matching_ids(),{17})
            f.drawer_done.click()
            self.assertFalse(f.drawer.isVisible())
            self.assertTrue(f.is_active())
        finally:
            f.drawer.close()
            f.deleteLater()
            self.win.theme_manager.set_theme('dark',persist=False)
