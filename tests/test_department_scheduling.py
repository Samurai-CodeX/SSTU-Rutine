"""Joint department scheduling, persisted current semesters and atomic Draft saves."""
from tests.isolated_db import IsolatedDBTestCase

from datetime import time
import sqlite3
from unittest.mock import patch

from PySide6.QtCore import QCoreApplication, QEvent, QTimer
from PySide6.QtGui import QFont
from PySide6.QtTest import QSignalSpy, QTest
from PySide6.QtWidgets import QApplication, QDialogButtonBox
from sqlalchemy import event, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

import auto_schedule_service as scheduler
import batch_service as batches
import course_offering_service as offerings
import course_service as courses
import database
import department_service as departments
import room_service as rooms
import routine_entry_service as entries
import routine_plan_service as plans
import schedule_service
import semester_service as semesters
import teacher_service as teachers
from department_schedule_dialog import DepartmentScheduleDialog
from department_schedule_service import get_department_schedule_options, schedule_department
from models import BatchScheduleTarget, CourseOffering, RoutineEntry, RoutinePlan
from teacher_auth import AuthorizationError, TeacherAuthManager, set_active_account


class TestDepartmentScheduling(IsolatedDBTestCase):
    def setUp(self):
        super().setUp()
        self.app = QApplication.instance() or QApplication([])
        self.auth = TeacherAuthManager(self.db_path)
        self.admin = self.auth.setup_first_admin('ADM','Admin','admin@test.com','Admin1234')
        set_active_account(self.admin)
        self.dept = departments.create_department('Computing','CSE')
        self.teachers = [teachers.create_teacher(self.dept,f'Teacher {i}',f'T{i}') for i in range(3)]
        self.rooms = [rooms.create_room(None,'Shared building',str(401+i),'Classroom') for i in range(3)]
        self.java = courses.create_course(self.dept,'CSE-2201','CSE 2201','Java',3,'Core Course','Theory','JAVA')
        self.math = courses.create_course(self.dept,'MATH-2201','MATH 2201','Math',3,'Core Course','Theory','MATH')
        self.lab = courses.create_course(self.dept,'CSE-2202','CSE 2202','Java Lab',1.5,'Core Course','Lab','JAVA-Lab')
        self.batches, self.semesters, self.offered = [],[],[]
        for i in range(3):
            batch = batches.create_batch(self.dept,f'Batch {i+1}',2024+i,2024+i)
            semester = semesters.create_semester(batch,2,1)
            self.batches.append(batch)
            self.semesters.append(semester)
            self.offered.append((
                offerings.create_course_offering(semester,self.java,self.teachers[0],2,1),
                offerings.create_course_offering(semester,self.math,self.teachers[1],2,1),
                offerings.create_course_offering(semester,self.lab,self.teachers[i],1,2)))
        self.selections = [{'batch_id':batch,'semester_id':semester,'plan_id':None}
                           for batch,semester in zip(self.batches,self.semesters)]
        self.windows = []

    def tearDown(self):
        for window in self.windows:
            if isinstance(window,DepartmentScheduleDialog) and window.worker is not None:
                self.wait_worker(window)
            window.close()
            window.deleteLater()
        self.settle()
        self.auth.close()
        super().tearDown()

    def settle(self):
        for _ in range(3):
            self.app.processEvents()
            QCoreApplication.sendPostedEvents(None,QEvent.Type.DeferredDelete)

    def snapshot(self):
        with sqlite3.connect(self.db_path) as connection:
            return list(connection.iterdump())

    def run_department(self,selections=None):
        return schedule_department(self.dept,'2026-2027',self.selections if selections is None else selections)

    def assert_valid_joint_result(self,result):
        self.assertTrue(result['success'],result)
        self.assertEqual(result['placed_sessions'],result['total_sessions'])
        all_rows = [row for plan_id in result['plan_ids'] for row in entries.get_routine_entries(plan_id)]
        for plan_id in result['plan_ids']:
            plan = next(plan for plan in plans.get_routine_plans() if plan.id==plan_id)
            stats = entries.get_semester_offering_stats(plan_id,plan.semester_id)
            self.assertTrue(all(row['scheduled_sessions']==row['weekly_sessions'] for row in stats))
            for row in (r for r in all_rows if r.routine_plan_id==plan_id):
                self.assertEqual(row.semester_id,plan.semester_id)
                with database.SessionLocal() as session:
                    offering = session.get(CourseOffering,row.course_offering_id)
                    self.assertEqual(row.teacher_id,offering.teacher_id)
                self.assertIn(row.day_of_week,schedule_service.get_working_days())
                self.assertIn(row.room_id,self.rooms)
        for index,first in enumerate(all_rows):
            for second in all_rows[index+1:]:
                if first.day_of_week==second.day_of_week and first.start_time<second.end_time and first.end_time>second.start_time:
                    self.assertNotEqual(first.routine_plan_id,second.routine_plan_id)
                    self.assertNotEqual(first.teacher_id,second.teacher_id)
                    self.assertNotEqual(first.room_id,second.room_id)

    def existing_selections(self):
        result = []
        for i,(batch,semester,offered) in enumerate(zip(self.batches,self.semesters,self.offered)):
            plan = plans.create_routine_plan(self.dept,f'Existing {i}','2026-2027',semester)
            entries.place_course_offering(plan,semester,offered[0],self.rooms[i],'Sunday',i+1)
            result.append({'batch_id':batch,'semester_id':semester,'plan_id':plan})
        return result

    def test_joint_generation_all_batches_ownership_counts_and_persistence(self):
        before = get_department_schedule_options(self.dept)
        self.assertFalse(before['targets'])
        result = self.run_department()
        self.assertEqual((result['placed_sessions'],result['total_sessions']),(15,15))
        self.assert_valid_joint_result(result)
        self.engine.dispose()
        options = get_department_schedule_options(self.dept)
        self.assertEqual(set(options['targets']),set(self.batches))
        self.assertEqual({row.semester_id for row in options['targets'].values()},set(self.semesters))
        selected = [{'batch_id':row.batch_id,'semester_id':row.semester_id,'plan_id':row.routine_plan_id}
                    for row in options['targets'].values()]
        rerun = self.run_department(selected)
        self.assertEqual(set(rerun['plan_ids']),set(result['plan_ids']))
        self.assertEqual(len(plans.get_routine_plans()),3)
        self.assert_valid_joint_result(rerun)
        from routines_page import build_routine_pdf, routine_pdf_snapshot
        from tests.test_pdf_single_page import load_pdf
        document,buffer = load_pdf(build_routine_pdf(routine_pdf_snapshot(result['plan_ids'][0])))
        try:
            self.assertEqual(document.pageCount(),1)
        finally:
            document.close()
            buffer.close()

    def test_joint_solver_avoids_the_greedy_batch_order_trap(self):
        for group in self.offered:
            for offering in group:
                offerings.delete_course_offering(offering)
        for room in self.rooms[1:]:
            rooms.delete_room(room)
        first = offerings.create_course_offering(self.semesters[0],self.java,self.teachers[0],1,1)
        second = offerings.create_course_offering(self.semesters[1],self.lab,self.teachers[1],1,2)
        other_dept = departments.create_department('Physics','PHY')
        other_course = courses.create_course(other_dept,'PHY-1101','PHY 1101','Physics',3,'Core Course','Theory')
        other_batch = batches.create_batch(other_dept,'Other batch',2023,2023)
        other_sem = semesters.create_semester(other_batch,1,1)
        other_off = offerings.create_course_offering(other_sem,other_course,self.teachers[1],1,1)
        other_plan = plans.create_routine_plan(other_dept,'Existing teacher reservation','2025-2026',other_sem)
        entries.place_course_offering(other_plan,other_sem,other_off,None,'Sunday',3)
        with database.SessionLocal() as session:
            slots,pause,la,lb = entries._timing(session)
        with patch('auto_schedule_service.get_working_days',return_value=['Sunday']), \
             patch('auto_schedule_service._timing',return_value=(slots[:3],pause,la,lb)):
            result = self.run_department(self.selections[:2])
        self.assertTrue(result['success'],result)
        rows = [row for plan in result['plan_ids'] for row in entries.get_routine_entries(plan)]
        self.assertEqual({row.slot_number for row in rows if row.course_offering_id==first},{3})
        self.assertEqual({row.slot_number for row in rows if row.course_offering_id==second},{1,2})

    def test_complete_lab_blocks_can_cross_lunch_for_several_batches_together(self):
        for group in self.offered:
            for offering in group[:2]:
                offerings.delete_course_offering(offering)
        with database.SessionLocal() as session:
            slots,pause,la,lb = entries._timing(session)
        with patch('auto_schedule_service.get_working_days',return_value=['Friday']), \
             patch('auto_schedule_service._timing',return_value=(slots[3:5],pause,la,lb)):
            result = self.run_department()
        self.assertTrue(result['success'],result)
        for plan_id in result['plan_ids']:
            rows = entries.get_routine_entries(plan_id)
            self.assertEqual({row.slot_number for row in rows},{4,5})
            self.assertEqual({row.day_of_week for row in rows},{'Friday'})
            self.assertEqual(len({row.room_id for row in rows}),1)

    def test_infeasible_department_changes_nothing_including_drafts_and_targets(self):
        selections = self.existing_selections()
        before = self.snapshot()
        with database.SessionLocal() as session:
            slots,pause,la,lb = entries._timing(session)
        with patch('auto_schedule_service.get_working_days',return_value=['Sunday']), \
             patch('auto_schedule_service._timing',return_value=(slots[:1],pause,la,lb)):
            result = self.run_department(selections)
        self.assertFalse(result['success'])
        self.assertIn('No routines were changed',result['message'])
        self.assertEqual(self.snapshot(),before)
        # New Drafts must also roll back on failure, leaving no empty plans.
        with patch('auto_schedule_service._timing',return_value=(slots[:1],pause,la,lb)):
            self.assertFalse(self.run_department()['success'])
        self.assertEqual(self.snapshot(),before)

    def test_external_published_teacher_and_room_reservations_are_protected(self):
        other_dept = departments.create_department('Physics','PHY')
        other_course = courses.create_course(other_dept,'PHY-1101','PHY 1101','Physics',3,'Core Course','Theory')
        batch = batches.create_batch(other_dept,'Unselected batch',2023,2023)
        sem = semesters.create_semester(batch,1,1)
        off = offerings.create_course_offering(sem,other_course,self.teachers[0],1,1)
        plan = plans.create_routine_plan(other_dept,'Published external','2025-2026',sem)
        entries.place_course_offering(plan,sem,off,self.rooms[0],'Sunday',1)
        plans.publish_routine_plan(plan)
        old = [(row.id,row.start_time,row.end_time,row.room_id) for row in entries.get_routine_entries(plan)]
        result = self.run_department()
        self.assert_valid_joint_result(result)
        for plan_id in result['plan_ids']:
            for row in entries.get_routine_entries(plan_id):
                if row.day_of_week=='Sunday' and row.slot_number==1:
                    self.assertNotEqual(row.teacher_id,self.teachers[0])
                    self.assertNotEqual(row.room_id,self.rooms[0])
        self.assertEqual(old,[(row.id,row.start_time,row.end_time,row.room_id) for row in entries.get_routine_entries(plan)])

    def test_published_target_invalid_scope_and_missing_offerings_never_write(self):
        selected = self.existing_selections()
        plans.publish_routine_plan(selected[1]['plan_id'])
        before = self.snapshot()
        with self.assertRaisesRegex(ValueError,'Draft'):
            self.run_department(selected)
        self.assertEqual(self.snapshot(),before)
        wrong = [dict(self.selections[0],semester_id=self.semesters[1])]
        with self.assertRaisesRegex(ValueError,'does not belong'):
            self.run_department(wrong)
        self.assertEqual(self.snapshot(),before)
        empty_semester = semesters.create_semester(self.batches[0],3,1)
        before = self.snapshot()
        with self.assertRaisesRegex(ValueError,'no saved Course Offerings'):
            self.run_department([dict(self.selections[0],semester_id=empty_semester)])
        self.assertEqual(self.snapshot(),before)

    def test_permissions_and_malformed_selections_do_not_change_data(self):
        before = self.snapshot()
        for selected in ([],[self.selections[0],self.selections[0]],[{'batch_id':True,'semester_id':1}],['bad']):
            with self.subTest(selected=selected),self.assertRaises(ValueError):
                self.run_department(selected)
        set_active_account(None)
        with self.assertRaises(AuthorizationError):
            self.run_department()
        with self.assertRaises(AuthorizationError):
            get_department_schedule_options(self.dept)
        self.assertEqual(self.snapshot(),before)

    def test_write_failure_rolls_back_every_batch_and_new_plan(self):
        selected = self.existing_selections()
        before = self.snapshot()
        def fail(session,*_):
            if any(isinstance(row,RoutineEntry) for row in session.new):
                raise OperationalError('Simulated department write failure',{},Exception('test'))
        event.listen(Session,'before_flush',fail)
        try:
            with self.assertRaisesRegex(ValueError,'No routines were changed|Failed to save'):
                self.run_department(selected)
        finally:
            event.remove(Session,'before_flush',fail)
        self.assertEqual(self.snapshot(),before)

    def test_new_draft_option_preserves_old_layout_and_backup_includes_selections(self):
        selected = self.existing_selections()
        old = {row['plan_id']:[(e.id,e.slot_number,e.day_of_week) for e in entries.get_routine_entries(row['plan_id'])]
               for row in selected}
        result = self.run_department()
        self.assert_valid_joint_result(result)
        for plan_id,rows in old.items():
            self.assertEqual(rows,[(e.id,e.slot_number,e.day_of_week) for e in entries.get_routine_entries(plan_id)])
        backup = self.tmp_path/'department-backup.db'
        database.backup_database(backup)
        with sqlite3.connect(backup) as connection:
            self.assertEqual(connection.execute('SELECT count(*) FROM batch_schedule_targets').fetchone()[0],3)
            self.assertEqual(connection.execute('SELECT academic_session FROM department_schedule_config').fetchone()[0],'2026-2027')

    def test_running_scope_keeps_history_but_manual_moves_and_teacher_exports_use_current_plans(self):
        from routine_conflicts import get_resource_plan_ids
        from routines_page import teacher_pdf_snapshot, routine_pdf_snapshot
        old_batch = batches.create_batch(self.dept,'Finished batch',2022,2022)
        old_sem = semesters.create_semester(old_batch,1,1)
        old_off = offerings.create_course_offering(old_sem,self.java,self.teachers[0],1,1)
        history = plans.create_routine_plan(self.dept,'Old published timetable','2024-2025',old_sem)
        old_ids = entries.place_course_offering(history,old_sem,old_off,self.rooms[0],'Sunday',7)
        plans.publish_routine_plan(history)
        self.assertIn(history,get_resource_plan_ids())  # Legacy scope until explicitly configured.
        result = self.run_department()
        self.assertEqual(get_resource_plan_ids(),set(result['plan_ids']))
        # Historical records and Published status are intact and still exportable.
        self.assertEqual([row.id for row in entries.get_routine_entries(history)],old_ids)
        self.assertEqual(routine_pdf_snapshot(history)['status'],'Published')
        first = result['plan_ids'][0]
        source = next(row for row in entries.get_routine_entries(first) if row.course_offering_id==self.offered[0][0])
        self.assertFalse(any(row.day_of_week=='Sunday' and row.slot_number==7 for row in entries.get_routine_entries(first)))
        entries.move_routine_session(first,source.day_of_week,source.slot_number,'Sunday',7)
        plans.publish_routine_plan(first)
        account = self.auth.register('T0','Teacher 0','teacher0@test.com','Teacher1234')
        set_active_account(account)
        snapshot = teacher_pdf_snapshot(self.teachers[0])
        self.assertIn(('Sunday',7),snapshot['cells'])
        # Same-time history must not create a duplicate/conflicting published export.
        self.assertEqual(len(snapshot['cells']),sum(row.teacher_id==self.teachers[0]
                         for row in entries.get_routine_entries(first)))

    def test_single_batch_scheduler_respects_other_current_batches_after_joint_generation(self):
        result = self.run_department()
        first = result['plan_ids'][0]
        untouched = {plan:[(r.id,r.slot_number,r.day_of_week,r.room_id) for r in entries.get_routine_entries(plan)]
                     for plan in result['plan_ids'][1:]}
        single = scheduler.auto_schedule_routine_plan(first)
        self.assertTrue(single['success'],single)
        self.assertEqual(single['placed_sessions'],single['total_sessions'])
        self.assert_valid_joint_result(result)
        for plan,rows in untouched.items():
            self.assertEqual(rows,[(r.id,r.slot_number,r.day_of_week,r.room_id) for r in entries.get_routine_entries(plan)])

    def test_publishing_a_manual_alternative_makes_it_current_without_requiring_department_generation(self):
        from routine_conflicts import get_resource_plan_ids
        result = self.run_department()
        manual = plans.create_routine_plan(self.dept,'Manual alternative','2026-2027',self.semesters[0])
        scheduled = scheduler.auto_schedule_routine_plan(manual)
        self.assertEqual(scheduled['placed_sessions'],scheduled['total_sessions'])
        self.assertNotIn(manual,get_resource_plan_ids())
        plans.publish_routine_plan(manual)
        options = get_department_schedule_options(self.dept)
        self.assertEqual(options['targets'][self.batches[0]].routine_plan_id,manual)
        self.assertIn(manual,get_resource_plan_ids())
        self.assertNotIn(result['plan_ids'][0],get_resource_plan_ids())
        self.assertTrue(entries.get_routine_entries(result['plan_ids'][0]))

    def test_unchecked_batch_becomes_history_and_failed_rerun_preserves_running_scope(self):
        from routine_conflicts import get_resource_plan_ids
        first = self.run_department()
        options = get_department_schedule_options(self.dept)
        selected = [{'batch_id':row.batch_id,'semester_id':row.semester_id,'plan_id':row.routine_plan_id}
                    for row in options['targets'].values()]
        history = selected[-1]['plan_id']
        old = [(row.id,row.slot_number,row.day_of_week) for row in entries.get_routine_entries(history)]
        result = self.run_department(selected[:-1])
        self.assertTrue(result['success'],result)
        self.assertNotIn(history,get_resource_plan_ids())
        self.assertEqual(old,[(row.id,row.slot_number,row.day_of_week) for row in entries.get_routine_entries(history)])
        before = self.snapshot()
        with database.SessionLocal() as session:
            slots,pause,la,lb = entries._timing(session)
        with patch('auto_schedule_service._timing',return_value=(slots[:1],pause,la,lb)):
            self.assertFalse(self.run_department(selected)['success'])
        self.assertEqual(self.snapshot(),before)
        self.assertEqual(get_resource_plan_ids(),set(result['plan_ids']))

    def test_selection_migration_reruns_preserve_existing_offerings(self):
        BatchScheduleTarget.__table__.drop(self.engine)
        database.migrate_database()
        database.migrate_database()
        self.assertFalse(get_department_schedule_options(self.dept)['targets'])
        self.assertEqual(len(offerings.get_course_offerings()),9)

    def test_schema_finalizer_adds_missing_preferences_preserves_records_and_reruns(self):
        from models import DepartmentScheduleConfig
        from sync_database import apply_tracking
        BatchScheduleTarget.__table__.drop(self.engine)
        DepartmentScheduleConfig.__table__.drop(self.engine)
        with sqlite3.connect(self.db_path) as connection:
            before = {table:connection.execute(f'SELECT * FROM "{table}" ORDER BY rowid').fetchall()
                      for table in ('departments','batches','semesters','teachers','courses','course_offerings','teacher_accounts')}
        result = apply_tracking(self.db_path,finalize_schema=True)
        self.assertTrue(result['schema_ready'])
        self.assertTrue(result['saved_records_unchanged'])
        self.assertTrue(__import__('pathlib').Path(result['backup']).is_file())
        self.assertTrue(apply_tracking(self.db_path,backup=False,finalize_schema=True)['schema_ready'])
        with sqlite3.connect(self.db_path) as connection:
            for table,rows in before.items():
                self.assertEqual(connection.execute(f'SELECT * FROM "{table}" ORDER BY rowid').fetchall(),rows)
            self.assertEqual(connection.execute('SELECT count(*) FROM batch_schedule_targets').fetchone()[0],0)
            self.assertEqual(connection.execute('SELECT count(*) FROM department_schedule_config').fetchone()[0],0)

    def test_other_department_shared_room_reservations_use_actual_time_overlap(self):
        other_dept = departments.create_department('Physics','PHY')
        other_teacher = teachers.create_teacher(other_dept,'Physics Teacher','PHY1')
        course = courses.create_course(other_dept,'PHY-1101','PHY 1101','Physics',3,'Core Course','Theory')
        batch = batches.create_batch(other_dept,'Physics Batch',2025,2025)
        sem = semesters.create_semester(batch,1,1)
        off = offerings.create_course_offering(sem,course,other_teacher,1,1)
        plan = plans.create_routine_plan(other_dept,'Physics timetable','2025-2026',sem)
        with database.SessionLocal() as session:
            session.add(RoutineEntry(routine_plan_id=plan,semester_id=sem,course_offering_id=off,
                teacher_id=other_teacher,room_id=self.rooms[0],day_of_week='Sunday',slot_number=1,
                start_time=time(9,20),end_time=time(10,20)))
            session.commit()
        old = [(row.id,row.start_time,row.end_time) for row in entries.get_routine_entries(plan)]
        result = self.run_department()
        self.assert_valid_joint_result(result)
        for plan_id in result['plan_ids']:
            for row in entries.get_routine_entries(plan_id):
                if row.day_of_week=='Sunday' and row.start_time<time(10,20) and row.end_time>time(9,20):
                    self.assertNotEqual(row.room_id,self.rooms[0])
        self.assertEqual(old,[(row.id,row.start_time,row.end_time) for row in entries.get_routine_entries(plan)])

    def dialog(self):
        dialog = DepartmentScheduleDialog(self.dept,'2026-2027')
        self.windows.append(dialog)
        dialog.show()
        self.settle()
        return dialog

    def select_all(self,dialog):
        by_batch = dict(zip(self.batches,self.semesters))
        for row in dialog.rows:
            row['include'].setChecked(True)
            row['semester'].setCurrentIndex(row['semester'].findData(by_batch[row['batch_id']]))
        self.settle()

    def wait_worker(self,dialog):
        for _ in range(400):
            self.app.processEvents()
            if dialog.worker is None:
                return
            QTest.qWait(50)
        self.fail('Department scheduling worker did not finish.')

    def test_dialog_requires_explicit_semesters_cancel_is_read_only_and_remembers_success(self):
        dialog = self.dialog()
        self.assertTrue(all(not row['include'].isChecked() for row in dialog.rows))
        self.assertFalse(dialog.generate_button.isEnabled())
        before = self.snapshot()
        self.select_all(dialog)
        self.assertTrue(dialog.generate_button.isEnabled())
        dialog.reject()
        self.assertEqual(self.snapshot(),before)
        result = self.run_department()
        reopened = self.dialog()
        self.assertTrue(all(row['include'].isChecked() for row in reopened.rows))
        self.assertEqual({row['plan'].currentData() for row in reopened.rows},set(result['plan_ids']))
        # Explicitly choosing New Draft is never reverted by another batch edit.
        reopened.rows[0]['plan'].setCurrentIndex(0)
        reopened.rows[1]['semester'].setCurrentIndex(0)
        self.assertIsNone(reopened.rows[0]['plan'].currentData())

    def test_native_worker_saves_all_batches_once_and_emits_refresh(self):
        dialog = self.dialog()
        self.select_all(dialog)
        spy = QSignalSpy(dialog.scheduled)
        dialog.generate_button.click()
        self.assertIsNotNone(dialog.worker)
        self.assertFalse(dialog.controls.isEnabled())
        self.assertFalse(dialog.buttons.isEnabled())
        dialog.reject()
        self.assertTrue(dialog.isVisible())
        self.wait_worker(dialog)
        self.assertEqual(spy.count(),1)
        self.assertTrue(dialog.outcome['success'],dialog.status.text())
        self.assertIn('15/15',dialog.status.text())
        self.assertFalse(dialog.isVisible())
        self.assertEqual(dialog.result(), dialog.DialogCode.Accepted)
        self.assert_valid_joint_result(dialog.outcome)

    def test_mainwindow_department_button_refreshes_all_existing_views(self):
        from firstWindow import MainWindow
        from teacher_auth_page import TeacherAuthPage
        portal = TeacherAuthPage(self.db_path,auto_login_demo=False,session_token_path=self.token_path)
        with patch('firstWindow.create_teacher_auth_page',return_value=portal):
            window = MainWindow()
        self.windows.append(window)
        portal._set_active_session(self.auth.login('ADM','Admin1234'))
        window.show()
        self.settle()
        generator = window.generate_page
        window._navigate_to(2)
        seen = []
        def configure():
            dialog = self.app.activeModalWidget()
            if not isinstance(dialog,DepartmentScheduleDialog):
                QTimer.singleShot(10,configure)
                return
            seen.append(dialog)
            self.select_all(dialog)
            dialog.generate_button.click()
        QTimer.singleShot(0,configure)
        generator.department_auto_button.click()
        self.settle()
        self.assertEqual(len(seen),1)
        self.assertTrue(seen[0].outcome['success'])
        self.assertEqual(len(generator.plan_records),3)
        self.assertEqual(len(window.routines_page.plans),3)
        self.assertEqual(window.overview_page.stat_labels['routines'].text(),'3')
        self.assertEqual(len(generator.plan_filters.records),3)
        self.assertFalse(seen[0].isVisible())
        generated_ids = seen[0].outcome['plan_ids']
        self.assertEqual(generator.pages.currentIndex(),1)
        self.assertEqual(generator.selected_plan_id,generated_ids[0])
        self.assertEqual(generator.grid.plan_id,generated_ids[0])
        self.assertTrue(generator.department_results.isVisible())
        self.assertEqual(generator.department_routine_input.count(),3)
        before = self.snapshot()
        for plan_id in generated_ids:
            picker = generator.department_routine_input
            picker.setCurrentIndex(picker.findData(plan_id))
            self.settle()
            self.assertEqual(generator.selected_plan_id,plan_id)
            self.assertEqual(generator.grid.plan_id,plan_id)
            self.assertIn(generator.plan_records[plan_id].name,generator.plan_heading.text())
            self.assertTrue(entries.get_routine_entries(plan_id))
        self.assertEqual(self.snapshot(),before)

        generator._department_scheduled({'success':False,'message':'No changes were saved.'})
        self.assertEqual(generator.selected_plan_id,generated_ids[-1])
        self.assertEqual(generator.grid.plan_id,generated_ids[-1])
        self.assertEqual(self.snapshot(),before)

    def test_failed_worker_keeps_the_dialog_open_without_emitting_a_schedule(self):
        dialog = self.dialog()
        self.select_all(dialog)
        before = self.snapshot()
        spy = QSignalSpy(dialog.scheduled)
        failure = {'success':False,'message':'Not all running batches could be scheduled. No routines were changed.'}
        with patch('department_schedule_dialog.schedule_department',return_value=failure):
            dialog.generate_button.click()
            self.wait_worker(dialog)
        self.assertTrue(dialog.isVisible())
        self.assertTrue(dialog.controls.isEnabled())
        self.assertTrue(dialog.generate_button.isEnabled())
        self.assertEqual(spy.count(),0)
        self.assertEqual(dialog.status.text(),failure['message'])
        self.assertEqual(self.snapshot(),before)

    def test_single_generated_routine_opens_without_an_extra_batch_picker(self):
        from generate_page import GeneratePage
        result = self.run_department(self.selections[:1])
        page = GeneratePage()
        self.windows.append(page)
        page.show()
        before = self.snapshot()
        page._department_scheduled(result)
        self.settle()
        self.assertEqual(page.pages.currentIndex(),1)
        self.assertEqual(page.selected_plan_id,result['plan_ids'][0])
        self.assertEqual(page.grid.plan_id,result['plan_ids'][0])
        self.assertFalse(page.department_results.isVisible())
        self.assertIn('5/5',page.selection_label.text())
        self.assertEqual(self.snapshot(),before)

    def test_narrow_dialog_large_fonts_keep_actions_reachable(self):
        from responsive_ui import install_responsive_ui
        install_responsive_ui()
        original = QFont(self.app.font())
        dialog = self.dialog()
        try:
            larger = QFont(original)
            larger.setPointSizeF(original.pointSizeF()*1.5)
            self.app.setFont(larger)
            for width,height in ((800,600),(1024,768),(1280,720),(1440,900)):
                dialog.resize(width,height)
                self.settle()
                self.assertLessEqual(dialog.height(),height)
                self.assertLessEqual(dialog.width(),width)
                self.assertTrue(dialog.rect().contains(dialog.buttons.geometry()))
                self.assertGreaterEqual(dialog.generate_button.width(),dialog.generate_button.minimumSizeHint().width())
        finally:
            self.app.setFont(original)

