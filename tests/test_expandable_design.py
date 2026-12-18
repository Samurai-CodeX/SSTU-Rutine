"""Interaction regression checks for the shared directories and academic hierarchy."""
from tests.isolated_db import IsolatedDBTestCase

from unittest.mock import patch
from PySide6.QtCore import QCoreApplication, QEvent, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox, QPushButton, QToolButton
import batch_service
import course_service
import course_offering_service
import department_service
import room_service
import semester_service
import teacher_service
from firstWindow import MainWindow
from styles import APP_STYLE
from teacher_auth import TeacherAuthManager, set_active_account
from teacher_auth_page import TeacherAuthPage


class TestExpandableDesign(IsolatedDBTestCase):
    def setUp(self):
        super().setUp()
        self.app = QApplication.instance() or QApplication([])
        self.app.setStyleSheet(APP_STYLE)
        self.auth = TeacherAuthManager(self.db_path)
        self.admin = self.auth.setup_first_admin('ADM','Administrator','admin@test.com','Admin1234')
        set_active_account(self.admin)
        self.department = department_service.create_department('Computer Science and Engineering','CSE')
        self.other_department = department_service.create_department('Mathematics','MAT')
        self.batch = batch_service.create_batch(self.department,'First Batch',2024,2024)
        self.other_batch = batch_service.create_batch(self.other_department,'Special Cohort',2025,2025)
        self.semester = semester_service.create_semester(self.batch,1,1)
        self.teacher = teacher_service.create_teacher(self.department,'Teacher with a long display name','TT',designation='Professor',email='teacher@test.com')
        self.course = course_service.create_course(self.department,'CSE-1101','CSE 1101','Data Structures',3.0,'Core Course','Theory','DS')
        self.room = room_service.create_room(self.department,'Academic Building','101','Classroom')
        page = TeacherAuthPage(self.db_path, auto_login_demo=False,session_token_path=self.token_path)
        with patch('firstWindow.create_teacher_auth_page',return_value=page):
            self.win = MainWindow()
        self.win.show()
        page._set_active_session(self.auth.login('ADM','Admin1234'))
        self.win._navigate_to(1)
        self.settle()
        self.setup = self.win.academic_data_page.tabs.widget(0).widget()
        self.hierarchy = self.setup.hierarchy

    def tearDown(self):
        self.win.close()
        self.win.deleteLater()
        self.settle()
        super().tearDown()

    def settle(self):
        for name in ('_page_anim','_sidebar_anim'):
            animation = getattr(self.win,name,None)
            if animation:
                animation.setCurrentTime(animation.duration())
        for _ in range(4):
            self.app.processEvents()
            QCoreApplication.sendPostedEvents(None,QEvent.Type.DeferredDelete)

    def test_expansion_search_and_edit_actions_preserve_state(self):
        h = self.hierarchy
        root = h.department_rows[self.department]
        root.chevron.click()
        child = h.batch_rows[self.batch]
        self.assertTrue(root.expanded)
        self.assertFalse(child.expanded)
        edit = next(b for b in child.header.findChildren(QToolButton) if b.toolTip()=='Edit batch')
        edit.click()
        self.assertFalse(child.expanded)
        self.assertEqual(self.setup.editing_batch_id,self.batch)
        self.setup.batch_name_input.setText('Unsaved batch name')
        editor = self.setup.form_stack.widget(1)
        for width,height in ((800,600),(1024,768),(1280,720),(1440,900)):
            self.win.resize(width,height)
            self.win.toggle_sidebar()
            self.settle()
            self.assertEqual(self.setup.batch_name_input.text(),'Unsaved batch name')
            self.assertIs(self.setup.form_stack.widget(1),editor)
            self.assertFalse(child.expanded)
        self.setup.cancel_batch_btn.click()
        self.assertEqual(next(b for b in batch_service.get_batches() if b.id==self.batch).name,'First Batch')
        self.assertIsNone(h.active_editor)
        h.search.setText('Special Cohort')
        QTest.qWait(280)
        self.settle()
        self.assertFalse(h.department_rows[self.department].isVisible())
        self.assertTrue(h.department_rows[self.other_department].isVisible())
        self.assertTrue(h.department_rows[self.other_department].body.isVisible())
        self.setup.load_all_data()
        self.settle()
        self.assertEqual(h.search.text(),'Special Cohort')
        h.search.clear()
        QTest.qWait(280)
        self.assertTrue(h.department_rows[self.department].expanded)
        self.assertFalse(h.department_rows[self.other_department].expanded)
        h.search.setText('1st Year')
        QTest.qWait(280)
        self.assertTrue(h.batch_rows[self.batch].body.isVisible())

    def test_inline_semester_create_edit_cancel_validation_and_delete(self):
        h,p = self.hierarchy,self.setup
        h.open_editor('semester',parent_id=self.batch)
        self.assertEqual(p.sem_form_batch_combo.currentData(),self.batch)
        self.assertEqual(p.sem_form_dept_combo.currentData(),self.department)
        p.year_combo.setCurrentIndex(p.year_combo.findData(2))
        p.sem_in_year_combo.setCurrentIndex(p.sem_in_year_combo.findData(2))
        self.assertEqual(p.sem_preview_label.text(),'2-2')
        p.cancel_sem_btn.click()
        self.assertEqual(len(semester_service.get_semesters()),1)
        h.open_editor('semester',parent_id=self.batch)
        p.year_combo.setCurrentIndex(p.year_combo.findData(2))
        p.sem_in_year_combo.setCurrentIndex(p.sem_in_year_combo.findData(2))
        with patch.object(QMessageBox,'information',return_value=QMessageBox.StandardButton.Ok):
            p.save_sem_btn.click()
        records = semester_service.get_semesters()
        created = next(s for s in records if s.id!=self.semester)
        self.assertEqual((created.batch_id,created.year_number,created.semester_in_year),(self.batch,2,2))
        self.assertIsNone(h.active_editor)
        self.assertTrue(h.department_rows[self.department].expanded)
        self.assertTrue(h.batch_rows[self.batch].expanded)
        h.open_editor('semester',created.id)
        p.year_combo.setCurrentIndex(p.year_combo.findData(1))
        p.sem_in_year_combo.setCurrentIndex(p.sem_in_year_combo.findData(1))
        with patch.object(QMessageBox,'warning',return_value=QMessageBox.StandardButton.Ok) as warning:
            p.save_sem_btn.click()
            warning.assert_called_once()
        self.assertIsNotNone(h.active_editor)
        self.assertEqual(len(semester_service.get_semesters()),2)
        p.year_combo.setCurrentIndex(p.year_combo.findData(3))
        with patch.object(QMessageBox,'information',return_value=QMessageBox.StandardButton.Ok):
            p.save_sem_btn.click()
        updated = next(s for s in semester_service.get_semesters() if s.id==created.id)
        self.assertEqual((updated.batch_id,updated.year_number,updated.semester_in_year),(self.batch,3,1))
        with patch.object(QMessageBox,'question',return_value=QMessageBox.StandardButton.No):
            p.delete_context('semester',created.id)
        self.assertEqual(len(semester_service.get_semesters()),2)
        with patch.object(QMessageBox,'question',return_value=QMessageBox.StandardButton.Yes):
            p.delete_context('semester',created.id)
        self.assertEqual(len(semester_service.get_semesters()),1)

    def test_department_batch_context_edit_and_empty_semester_view(self):
        h,p = self.hierarchy,self.setup
        h.open_editor('department')
        p.dept_name_input.setText('Physics')
        p.dept_code_input.setText('PHY')
        with patch.object(QMessageBox,'information',return_value=QMessageBox.StandardButton.Ok):
            p.save_dept_btn.click()
        department = next(d for d in department_service.get_departments() if d.code=='PHY')
        h.open_editor('batch',parent_id=department.id)
        p.batch_name_input.setText('Physics Cohort')
        p.batch_adm_input.setValue(2023)
        p.batch_sess_input.setValue(2024)
        with patch.object(QMessageBox,'information',return_value=QMessageBox.StandardButton.Ok):
            p.save_batch_btn.click()
        batch = next(b for b in batch_service.get_batches() if b.department_id==department.id)
        self.assertEqual((batch.admission_year,batch.session_start_year),(2023,2024))
        h.open_editor('batch',batch.id)
        self.assertTrue(p.batch_form_dept_combo.isVisible())
        p.batch_name_input.setText('Should not be saved')
        p.cancel_batch_btn.click()
        self.assertEqual(next(b for b in batch_service.get_batches() if b.id==batch.id).name,'Physics Cohort')
        h.tabs.setCurrentIndex(2)
        self.settle()
        self.assertTrue(h.batch_rows[batch.id].body.isVisible())
        self.assertTrue(any(w.accessibleName()=='Add Semester' for w in h.batch_rows[batch.id].body.findChildren(QPushButton)))
        h.detailed_button.click()
        self.assertEqual(h.tabs.currentIndex(),3)
        self.assertTrue(h.detailed_button.isChecked())
        self.assertIs(h.stack.currentWidget(),p.table.parentWidget())
        self.assertEqual(p.table.columnCount(),8)
        p.table.selectRow(0)
        selected = p.table.item(0,0).data(Qt.ItemDataRole.UserRole)
        p.load_all_data()
        self.assertEqual(p.table.item(p.table.currentRow(),0).data(Qt.ItemDataRole.UserRole),selected)
        h.tabs.setCurrentIndex(0)
        self.assertFalse(h.detailed_button.isChecked())

    def test_empty_academic_structure_has_accessible_add_action(self):
        room_service.delete_room(self.room)
        course_service.delete_course(self.course)
        teacher_service.delete_teacher(self.teacher)
        semester_service.delete_semester(self.semester)
        for key in (self.batch,self.other_batch):
            batch_service.delete_batch(key)
        for key in (self.department,self.other_department):
            department_service.delete_department(key)
        with patch('sys.excepthook') as qt_error:
            self.setup.load_all_data()
            self.settle()
            qt_error.assert_not_called()
        self.assertTrue(self.hierarchy.empty.isVisible())
        self.assertTrue(self.hierarchy.empty_add.isVisible())
        self.hierarchy.empty_add.click()
        self.assertEqual(self.hierarchy.active_editor,('department',None,None))
        self.assertTrue(self.setup.dept_name_input.isVisible())

    def test_directory_add_edit_cancel_filters_and_refresh(self):
        for tab,kind,field,record_id,loader in (
            (1,'Teacher','teacher_name_input',self.teacher,'load_teachers'),
            (2,'Course','title_input',self.course,'load_courses'),
            (4,'Room','room_name_input',self.room,'load_rooms')):
            self.win.academic_data_page.tabs.setCurrentIndex(tab)
            page = self.win.academic_data_page.tabs.widget(tab).widget()
            directory = page.directory
            self.settle()
            directory.select_id(str(record_id))
            before = directory.selected_id()
            getattr(page,loader)()
            self.assertEqual(directory.selected_id(),before)
            directory.search.setText('not-a-match')
            QTest.qWait(280)
            self.assertTrue(all(directory.table.isRowHidden(r) for r in range(directory.table.rowCount())))
            self.assertFalse(page.edit_button.isEnabled())
            directory.search.clear()
            QTest.qWait(280)
            directory.select_id(str(record_id))
            page.edit_button.click()
            self.settle()
            self.assertTrue(directory.dialog.isVisible())
            original = getattr(page,field).text()
            getattr(page,field).setText('Cancelled change')
            self.win.resize(800,600)
            self.settle()
            self.assertEqual(getattr(page,field).text(),'Cancelled change')
            directory.cancel_button.click()

            self.assertFalse(directory.dialog.isVisible())
            directory.select_id(str(record_id))
            page.edit_button.click()
            self.settle()
            self.assertEqual(getattr(page,field).text(),original)
            getattr(page,field).setText('Updated '+kind)
            with patch.object(QMessageBox,'information',return_value=QMessageBox.StandardButton.Ok):
                page.save_button.click()
            self.settle()
            self.assertFalse(directory.dialog.isVisible())
            directory.select_id(str(record_id))
            page.edit_button.click()
            self.settle()
            self.assertEqual(getattr(page,field).text(),'Updated '+kind)
            directory.cancel_button.click()
            directory.add_button.click()
            self.settle()
            self.assertTrue(directory.dialog.isVisible())
            directory.cancel_button.click()

    def test_directory_create_delete_and_validation(self):
        cases = (
            (1, teacher_service.get_teachers, {'teacher_name_input':'New Teacher','teacher_code_input':'NEW'}),
            (2, course_service.get_courses, {'full_code_input':'CSE-2201','display_code_input':'CSE 2201','title_input':'New Course'}),
            (4, room_service.get_rooms, {'building_name_input':'New Building','room_name_input':'202'}),
        )
        for tab, records, fields in cases:
            with self.subTest(tab=tab):
                self.win.academic_data_page.tabs.setCurrentIndex(tab)
                page = self.win.academic_data_page.tabs.widget(tab).widget()
                directory = page.directory
                before = {record.id for record in records()}
                directory.add_button.click()
                with patch.object(QMessageBox,'warning') as warning:
                    page.save_button.click()
                    warning.assert_called_once()
                self.assertTrue(directory.dialog.isVisible())
                if hasattr(page,'department_input'):
                    page.department_input.setCurrentIndex(page.department_input.findData(self.department))
                for field,value in fields.items():
                    getattr(page,field).setText(value)
                with patch.object(QMessageBox,'information'), patch.object(QMessageBox,'warning') as warning:
                    page.save_button.click()
                    warning.assert_not_called()
                self.settle()
                self.assertFalse(directory.dialog.isVisible())
                created = next(record for record in records() if record.id not in before)
                directory.select_id(str(created.id))
                with patch.object(QMessageBox,'question',return_value=QMessageBox.StandardButton.No):
                    page.delete_button.click()
                self.assertIn(created.id,{record.id for record in records()})
                with patch.object(QMessageBox,'question',return_value=QMessageBox.StandardButton.Yes), patch.object(QMessageBox,'information'):
                    page.delete_button.click()
                self.assertEqual({record.id for record in records()},before)

    def test_offering_directory_crud_and_empty_state(self):
        self.win.academic_data_page.tabs.setCurrentIndex(3)
        page = self.win.academic_data_page.tabs.widget(3).widget()
        d = page.directory
        self.settle()
        self.assertTrue(d.empty.isVisible())
        d.add_button.click()
        page.semester_input.setCurrentIndex(page.semester_input.findData(self.semester))
        page.course_input.setCurrentIndex(page.course_input.findData(self.course))
        page.teacher_input.setCurrentIndex(page.teacher_input.findData(self.teacher))
        with patch.object(QMessageBox,'information'), patch.object(QMessageBox,'warning') as warning:
            page.save_button.click()
            warning.assert_not_called()
        offering = course_offering_service.get_course_offerings()[0]
        self.assertEqual((offering.semester_id,offering.course_id,offering.teacher_id),(self.semester,self.course,self.teacher))
        context = d.table.item(0,2).text()
        d.refresh()
        self.assertEqual(d.table.item(0,2).text(),context)
        d.select_id(str(offering.id))
        d.edit_selected()
        page.weekly_sessions_input.setValue(2)
        d.cancel_button.click()
        self.assertEqual(course_offering_service.get_course_offerings()[0].weekly_sessions,3)
        d.edit_selected()
        page.weekly_sessions_input.setValue(2)
        with patch.object(QMessageBox,'information'):
            page.save_button.click()
        self.assertEqual(course_offering_service.get_course_offerings()[0].weekly_sessions,2)
        d.search.setText('First Batch')
        QTest.qWait(280)
        self.assertFalse(d.table.isRowHidden(0))
        d.select_id(str(offering.id))
        with patch.object(QMessageBox,'question',return_value=QMessageBox.StandardButton.Yes), patch.object(QMessageBox,'information'):
            page.delete_button.click()
        self.assertEqual(course_offering_service.get_course_offerings(),[])
        self.assertTrue(d.empty.isVisible())
