"""Committed Academic Data changes refresh dependent native views immediately."""
from tests.isolated_db import IsolatedDBTestCase

from unittest.mock import patch
import sqlite3
from PySide6.QtCore import QCoreApplication, QEvent, Qt
from PySide6.QtTest import QSignalSpy, QTest
from PySide6.QtWidgets import QApplication, QMessageBox

import batch_service
import course_service
import course_offering_service
import department_service
import room_service
import routine_entry_service
import routine_plan_service
import semester_service
import teacher_service
from firstWindow import MainWindow
from teacher_auth import TeacherAuthManager
from teacher_auth_page import TeacherAuthPage


class TestAcademicSync(IsolatedDBTestCase):
    def setUp(self):
        super().setUp()
        self.app = QApplication.instance() or QApplication([])
        self.auth = TeacherAuthManager(self.db_path)
        from teacher_auth import set_active_account
        set_active_account(self.auth.setup_first_admin('ADM','Admin','admin@test.com','Admin1234'))
        self.dept = department_service.create_department('Computing','CSE')
        self.batch = batch_service.create_batch(self.dept,'Batch One',2025,2025)
        self.sem = semester_service.create_semester(self.batch,1,1)
        self.teacher = teacher_service.create_teacher(self.dept,'Teacher One','T1')
        self.other_teacher = teacher_service.create_teacher(self.dept,'Teacher Two','T2')
        self.course = course_service.create_course(self.dept,'CSE-101','CSE 101','Programming',3,'Core Course','Theory','PRG')
        self.off = course_offering_service.create_course_offering(self.sem,self.course,self.teacher,2,1)
        self.room = room_service.create_room(self.dept,'Building','101','Classroom')
        self.plan = routine_plan_service.create_routine_plan(self.dept,'Current Routine','2025-2026',self.sem)
        routine_entry_service.place_course_offering(self.plan,self.sem,self.off,self.room,'Sunday',1)
        portal = TeacherAuthPage(self.db_path,auto_login_demo=False,session_token_path=self.token_path)
        with patch('firstWindow.create_teacher_auth_page',return_value=portal):
            self.win = MainWindow()
        portal._set_active_session(self.auth.login('ADM','Admin1234'))
        self.win.show()
        self.win._navigate_to(1)
        self.builder = self.win.generate_page
        self.builder.refresh_plans()
        self.builder.selected_plan_id = self.plan
        self.builder.pages.setCurrentIndex(1)
        self.builder.load_selected_grid()
        self.settle()

    def tearDown(self):
        self.win.close()
        self.win.deleteLater()
        self.settle()
        self.auth.close()
        super().tearDown()

    def settle(self):
        for name in ('_page_anim','_sidebar_anim'):
            anim = getattr(self.win,name,None)
            if anim:
                anim.setCurrentTime(anim.duration())
        for _ in range(5):
            self.app.processEvents()
            QCoreApplication.sendPostedEvents(None,QEvent.Type.DeferredDelete)

    def page(self,index):
        return self.win.academic_data_page.tabs.widget(index).widget()

    def save(self,callback):
        with patch.object(QMessageBox,'information'), patch.object(QMessageBox,'warning') as warning:
            callback()
            self.settle()
            warning.assert_not_called()

    def test_department_add_edit_delete_updates_all_dependent_caches_and_kpis(self):
        setup = self.page(0)
        setup.hierarchy.open_editor('department')
        setup.dept_name_input.setText('Mathematics')
        setup.dept_code_input.setText('MAT')
        self.save(setup.save_department)
        new_dept = next(d.id for d in department_service.get_departments() if d.code=='MAT')
        self.assertIn(new_dept,self.builder.department_records)
        self.assertIn(new_dept,self.win.routines_page.departments)
        self.assertEqual(self.win.overview_page.stat_labels['departments'].text(),'2')
        for index in (1,2,4):
            self.assertGreaterEqual(self.page(index).department_input.findData(new_dept),0)
        setup.hierarchy.open_editor('department',self.dept)
        setup.dept_code_input.setText('COMP')
        self.save(setup.save_department)
        self.assertIn('COMP',self.builder.plan_heading.text())
        self.assertEqual(self.page(1).department_codes[self.dept],'COMP')
        self.assertIn('COMP',self.page(3).semester_input.currentText())
        with patch.object(QMessageBox,'question',return_value=QMessageBox.StandardButton.Yes):
            self.save(lambda: setup.delete_context('department',new_dept))
        self.assertNotIn(new_dept,self.builder.department_records)
        self.assertEqual(self.win.overview_page.stat_labels['departments'].text(),'1')

    def test_batch_and_semester_edits_update_open_routine_and_offering_context(self):
        setup = self.page(0)
        setup.hierarchy.open_editor('batch',self.batch)
        setup.batch_name_input.setText('Renamed Batch')
        self.save(setup.save_batch)
        self.assertIn('Renamed Batch',self.builder.plan_heading.text())
        self.assertIn('Renamed Batch',self.page(3).semester_input.currentText())
        setup.hierarchy.open_editor('semester',self.sem)
        setup.year_combo.setCurrentIndex(setup.year_combo.findData(2))
        setup.sem_in_year_combo.setCurrentIndex(setup.sem_in_year_combo.findData(2))
        self.save(setup.save_semester)
        self.assertIn('2-2',self.builder.plan_heading.text())
        self.assertIn('2-2',self.page(3).semester_input.currentText())
        self.assertEqual(self.win.routines_page.semesters[self.sem].year_number,2)

    def test_batch_and_semester_creation_and_deletion_update_existing_dropdowns(self):
        setup = self.page(0)
        setup.hierarchy.open_editor('batch',parent_id=self.dept)
        setup.batch_name_input.setText('New Batch')
        self.save(setup.save_batch)
        new_batch = next(b.id for b in batch_service.get_batches() if b.name=='New Batch')
        self.assertGreaterEqual(self.builder.batch_input.findData(new_batch),0)
        self.builder.batch_input.setCurrentIndex(self.builder.batch_input.findData(new_batch))
        setup.hierarchy.open_editor('semester',parent_id=new_batch)
        self.save(setup.save_semester)
        new_sem = next(s.id for s in semester_service.get_semesters() if s.batch_id==new_batch)
        self.assertGreaterEqual(self.builder.semester_input.findData(new_sem),0)
        self.assertGreaterEqual(self.page(3).semester_input.findData(new_sem),0)
        with patch.object(QMessageBox,'question',return_value=QMessageBox.StandardButton.Yes):
            self.save(lambda: setup.delete_context('semester',new_sem))
            self.save(lambda: setup.delete_context('batch',new_batch))
        self.assertEqual(self.builder.batch_input.findData(new_batch),-1)
        self.assertEqual(self.page(3).semester_input.findData(new_sem),-1)

    def test_room_edit_updates_grid_saved_targets_and_filters_without_navigation(self):
        self.win._navigate_to(2)
        self.settle()
        table = self.builder.grid.table
        # A normal click may retain a potential drag payload, but is not an
        # active native drag and must never postpone synchronization forever.
        with patch('generate_page.RoutineCellDialog.exec',return_value=0):
            QTest.mouseClick(table.viewport(),Qt.MouseButton.LeftButton,pos=table.visualItemRect(table.item(0,0)).center())
        page = self.page(4)
        page.directory.select_id(str(self.room))
        page.edit_selected_room()
        page.building_name_input.setText('New Building')
        page.room_name_input.setText('999')
        self.save(page.save_room)
        self.assertIn('New Building - 999',self.builder.grid.table.item(0,0).toolTip())
        self.assertEqual(self.win.routines_page.rooms[self.room].room_name,'999')
        self.assertIn('999',self.builder.grid.filters.labels['room'][self.room])

    def test_teacher_course_and_offering_changes_refresh_the_open_builder(self):
        page = self.page(1)
        page.directory.select_id(str(self.teacher))
        page.edit_selected_teacher()
        page.teacher_code_input.setText('NEW')
        self.save(page.save_teacher)
        self.assertIn('NEW',self.builder.grid.table.item(0,0).text())
        page = self.page(2)
        page.directory.select_id(str(self.course))
        page.edit_selected_course()
        page.title_input.setText('New Course Title')
        self.save(page.save_course)
        self.assertIn('New Course Title',self.builder.grid.table.item(0,0).toolTip())
        page = self.page(3)
        page.directory.select_id(str(self.off))
        page.edit_selected_offering()
        page.teacher_input.setCurrentIndex(page.teacher_input.findData(self.other_teacher))
        self.save(page.save_offering)
        self.assertIn('T2',self.builder.grid.table.item(0,0).text())
        self.assertEqual(self.builder.shelf.cards_by_id[self.off].offering_data['teacher_id'],self.other_teacher)
        self.assertEqual(self.win.routines_page.filters.records[0]['teacher'],{self.other_teacher})

    def test_unsaved_forms_filters_and_record_selection_survive_sync(self):
        offering = self.page(3)
        offering.weekly_sessions_input.setValue(1)
        self.builder.plan_name_input.setText('Unsaved routine title')
        self.builder.plan_filters.set_selected('teacher',(self.teacher,))
        self.builder.plans_table.selectRow(0)
        page = self.page(1)
        page.teacher_name_input.setText('Unsaved teacher name')
        room_page = self.page(4)
        room_page.directory.select_id(str(self.room))
        room_page.edit_selected_room()
        room_page.room_name_input.setText('202')
        self.save(room_page.save_room)
        self.assertEqual(page.teacher_name_input.text(),'Unsaved teacher name')
        self.assertEqual(offering.weekly_sessions_input.value(),1)
        self.assertEqual(offering.course_input.currentData(),self.course)
        self.assertEqual(offering.teacher_input.currentData(),self.teacher)
        self.assertEqual(self.builder.plan_name_input.text(),'Unsaved routine title')
        self.assertEqual(self.builder.plan_filters.selected_values('teacher'),{self.teacher})
        self.assertEqual(self.builder.plans_table.item(self.builder.plans_table.currentRow(),0).text(),str(self.plan))

    def test_deleted_teacher_is_not_silently_replaced_in_an_unsaved_offering(self):
        offering = self.page(3)
        offering.teacher_input.setCurrentIndex(offering.teacher_input.findData(self.other_teacher))
        page = self.page(1)
        page.directory.select_id(str(self.other_teacher))
        with patch.object(QMessageBox,'question',return_value=QMessageBox.StandardButton.Yes):
            self.save(page.delete_selected_teacher)
        self.assertIsNone(offering.teacher_input.currentData())
        self.assertFalse(offering.save_button.isEnabled())
        self.assertEqual(routine_entry_service.get_routine_entries(self.plan)[0].teacher_id,self.teacher)
        offering.teacher_input.setCurrentIndex(offering.teacher_input.findData(self.teacher))
        self.assertTrue(offering.save_button.isEnabled())

    def test_saved_schedule_settings_refresh_the_existing_grid(self):
        from datetime import time
        before = routine_entry_service.get_routine_entries(self.plan)[0]
        page = self.page(5)
        page.day_buttons['Friday'].setChecked(True)
        page.class_duration_input.setValue(45)
        page.short_break_input.setValue(5)
        self.save(page.save_settings)
        self.assertIn('Friday',self.builder.grid.working_days)
        after = routine_entry_service.get_routine_entries(self.plan)
        self.assertEqual(len(after),1)
        self.assertEqual((after[0].id,after[0].day_of_week,after[0].slot_number),
                         (before.id,before.day_of_week,before.slot_number))
        self.assertEqual(after[0].end_time,time(9,45))
        self.assertIn('9:45',self.builder.grid.table.horizontalHeaderItem(0).text())

    def test_failed_save_does_not_signal_and_logout_does_not_repopulate_admin_views(self):
        spy = QSignalSpy(self.win.academic_data_page.data_changed)
        page = self.page(4)
        page.room_name_input.clear()
        with patch.object(QMessageBox,'warning') as warning:
            page.save_room()
        self.assertTrue(warning.called)
        self.assertEqual(spy.count(),0)
        self.win.teacher_auth_page._handle_logout()
        self.win.academic_data_page.data_changed.emit('teachers')
        self.settle()
        self.assertFalse(self.builder.plan_filters.records)
        self.assertFalse(self.page(3).directory.filters.records)

    def test_native_drag_defers_refresh_until_the_source_is_released(self):
        card = self.builder.shelf.cards_by_id[self.off]
        card.drag_running = True
        page = self.page(4)
        page.directory.select_id(str(self.room))
        page.edit_selected_room()
        page.room_name_input.setText('303')
        self.save(page.save_room)
        self.assertIs(self.builder.shelf.cards_by_id[self.off],card)
        card.drag_running = False
        QTest.qWait(80)
        self.settle()
        self.assertIn('303',self.builder.grid.table.item(0,0).toolTip())

    def test_external_database_commit_refreshes_the_running_app_without_a_ui_signal(self):
        self.page(1).teacher_name_input.setText('Keep this unsaved input')
        with sqlite3.connect(self.db_path) as connection:
            connection.execute('UPDATE rooms SET room_name=? WHERE id=?',('External 404',self.room))
        QTest.qWait(1150)
        self.settle()
        self.assertIn('External 404',self.builder.grid.table.item(0,0).toolTip())
        self.assertEqual(self.win.routines_page.rooms[self.room].room_name,'External 404')
        self.assertEqual(self.page(1).teacher_name_input.text(),'Keep this unsaved input')

    def test_routine_edits_moves_and_publication_refresh_other_pages_without_polling(self):
        self.win._database_watcher.timer.stop()
        self.win._database_watcher._files.blockSignals(True)
        routine_plan_service.update_routine_plan(self.plan,self.dept,'Live Routine','2025-2026',self.sem)
        self.settle()
        self.assertIn('Live Routine',self.builder.plan_heading.text())
        self.assertEqual(self.win.routines_page.plans[self.plan].name,'Live Routine')
        routine_entry_service.move_routine_session(self.plan,'Sunday',1,'Monday',2)
        self.settle()
        self.assertIn('CSE 101',self.builder.grid.table.item(1,1).text())
        routine_plan_service.publish_routine_plan(self.plan)
        self.settle()
        self.assertIn('Published',self.builder.plan_heading.text())
        self.assertFalse(self.builder.builder_publish_btn.isEnabled())
        self.assertEqual(self.win.routines_page.plans[self.plan].status,'Published')

    def test_another_open_window_refreshes_after_a_local_save_without_polling(self):
        portal = TeacherAuthPage(self.db_path,auto_login_demo=False,session_token_path=self.token_path)
        with patch('firstWindow.create_teacher_auth_page',return_value=portal):
            other = MainWindow()
        try:
            portal._set_active_session(self.auth.login('ADM','Admin1234'))
            other.show()
            for window in (self.win,other):
                window._database_watcher.timer.stop()
                window._database_watcher._files.blockSignals(True)
            other.generate_page.selected_plan_id = self.plan
            other.generate_page.load_selected_grid()
            other.academic_data_page.tabs.widget(1).widget().teacher_name_input.setText('Unsaved input')
            page = self.page(4)
            page.directory.select_id(str(self.room))
            page.edit_selected_room()
            page.room_name_input.setText('Live 808')
            self.save(page.save_room)
            self.assertIn('Live 808',other.generate_page.grid.table.item(0,0).toolTip())
            self.assertEqual(other.routines_page.rooms[self.room].room_name,'Live 808')
            self.assertEqual(other.academic_data_page.tabs.widget(1).widget().teacher_name_input.text(),
                             'Unsaved input')
        finally:
            other.close()
            other.deleteLater()
            self.settle()

    def test_local_save_acknowledges_revision_without_a_second_refresh(self):
        spy = QSignalSpy(self.win._database_watcher.changed)
        page = self.page(4)
        page.directory.select_id(str(self.room))
        page.edit_selected_room()
        page.room_name_input.setText('505')
        self.save(page.save_room)
        QTest.qWait(1150)
        self.settle()
        self.assertEqual(spy.count(),0)
        self.assertIn('505',self.builder.grid.table.item(0,0).toolTip())

    def test_tracking_migration_reruns_and_backup_preserve_saved_records(self):
        import database
        from sync_database import apply_tracking
        with sqlite3.connect(self.db_path) as connection:
            before = connection.execute('SELECT * FROM routine_entries ORDER BY id').fetchall()
        result = apply_tracking(self.db_path)
        self.assertTrue(result['saved_records_unchanged'])
        self.assertEqual(result['tracking_triggers'],30)
        self.assertTrue(__import__('pathlib').Path(result['backup']).is_file())
        database.migrate_database()
        with sqlite3.connect(self.db_path) as connection:
            self.assertEqual(connection.execute('SELECT * FROM routine_entries ORDER BY id').fetchall(),before)
            self.assertEqual(connection.execute('PRAGMA quick_check').fetchone()[0],'ok')
            self.assertFalse(connection.execute('PRAGMA foreign_key_check').fetchall())

    def test_database_replacement_is_detected_even_when_revision_number_matches(self):
        import database
        from sync_database import backup_database
        replacement = self.tmp_path/'replacement.db'
        backup_database(self.db_path,replacement)
        with sqlite3.connect(replacement) as connection:
            revision = connection.execute('SELECT revision FROM app_data_revision').fetchone()[0]
            connection.execute('UPDATE rooms SET room_name=? WHERE id=?',('Replacement 606',self.room))
            connection.execute('UPDATE app_data_revision SET revision=?',(revision,))
        database.engine.dispose()
        replacement.replace(self.db_path)
        QTest.qWait(1150)
        self.settle()
        self.assertIn('Replacement 606',self.builder.grid.table.item(0,0).toolTip())

    def test_external_commit_after_logout_does_not_repopulate_admin_views(self):
        self.win.teacher_auth_page._handle_logout()
        with sqlite3.connect(self.db_path) as connection:
            connection.execute('UPDATE rooms SET room_name=? WHERE id=?',('Private 707',self.room))
        QTest.qWait(1150)
        self.settle()
        self.assertFalse(self.builder.plan_filters.records)
        self.assertFalse(self.page(3).directory.filters.records)
