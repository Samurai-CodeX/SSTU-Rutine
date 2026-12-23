"""Offering ownership, legacy correction and conflict checks on temp SQLite."""
from tests.isolated_db import IsolatedDBTestCase

from copy import deepcopy
from unittest.mock import patch

from PySide6.QtCore import QCoreApplication, QEvent, Qt
from PySide6.QtWidgets import QApplication, QMessageBox
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

import auto_schedule_service as scheduler
import batch_service as batches
import course_service as courses
import course_offering_service as offerings
import database
import department_service as departments
import room_service as rooms
import routine_entry_service as entries
import routine_plan_service as plans
import semester_service as semesters
import teacher_service as teachers
from firstWindow import MainWindow
from models import CourseOffering, RoutineEntry, RoutinePlan
from offering_assignment_service import sync_plan_teachers
from routines_page import routine_pdf_snapshot, teacher_pdf_snapshot, room_pdf_snapshot
from teacher_auth import AuthorizationError, TeacherAuthManager, set_active_account
from teacher_auth_page import TeacherAuthPage


class TestOfferingTeacherIntegrity(IsolatedDBTestCase):
    def setUp(self):
        super().setUp()
        self.app = QApplication.instance() or QApplication([])
        self.auth = TeacherAuthManager(self.db_path)
        self.admin = self.auth.setup_first_admin('ADM','Admin','admin@test.com','Admin1234')
        set_active_account(self.admin)
        self.dept = departments.create_department('Computer Science and Engineering','CSE')
        self.wadud = teachers.create_teacher(self.dept,'Md. Anwar Hossein Wadud','AHW',email='wadud@sstu.ac.bd')
        self.munna = teachers.create_teacher(self.dept,'Munna Sir','MNA',email='munna@sstu.ac.bd')
        self.wadud_account = self.auth.register('AHW','Md. Anwar Hossein Wadud','wadud@sstu.ac.bd','Teacher1234')
        self.munna_account = self.auth.register('MNA','Munna Sir','munna@sstu.ac.bd','Teacher1234')
        self.batch = batches.create_batch(self.dept,'2nd Batch',2026,2026)
        self.sem = semesters.create_semester(self.batch,2,1)
        other_batch = batches.create_batch(self.dept,'Other Batch',2025,2025)
        self.other_sem = semesters.create_semester(other_batch,2,1)
        self.java = courses.create_course(self.dept,'0613 04 CSE 2201','CSE 2201','Visual Programming and Advanced Concepts',3,'Core Course','Theory','JAVA')
        self.lab = courses.create_course(self.dept,'0613 04 CSE 2202','CSE 2202','Visual Programming Lab',1.5,'Core Course','Lab','JAVA-Lab')
        self.unoffered = courses.create_course(self.dept,'CSE-2203','CSE 2203','Unoffered Theory',3,'Core Course','Theory')
        self.off = offerings.create_course_offering(self.sem,self.java,self.wadud,2,1)
        self.other_off = offerings.create_course_offering(self.other_sem,self.java,self.munna,1,1)
        self.room = rooms.create_room(self.dept,'Academic Building','401','Classroom')
        self.room2 = rooms.create_room(self.dept,'Academic Building','402','Classroom')
        self.lab_room = rooms.create_room(self.dept,'Academic Building','Lab','Lab')
        self.plan = plans.create_routine_plan(self.dept,'2-1 Final Routine','2026-2027',self.sem)
        self.other_plan = plans.create_routine_plan(self.dept,'Other Routine','2026-2027',self.other_sem)
        self.windows = []

    def tearDown(self):
        for window in self.windows:
            window.close();window.deleteLater()
        self.settle()
        self.auth.close()
        super().tearDown()

    def settle(self):
        for window in self.windows:
            for name in ('_page_anim','_sidebar_anim'):
                animation = getattr(window,name,None)
                if animation:
                    animation.setCurrentTime(animation.duration())
        for _ in range(5):
            self.app.processEvents()
            QCoreApplication.sendPostedEvents(None,QEvent.Type.DeferredDelete)

    def raw_entries(self):
        with database.SessionLocal() as session:
            return [tuple(getattr(e,key) for key in ('id','routine_plan_id','course_offering_id','teacher_id','room_id','day_of_week','slot_number','start_time','end_time'))
                    for e in session.scalars(select(RoutineEntry).order_by(RoutineEntry.id)).all()]

    def legacy_mismatch(self, *, published=False):
        ids = entries.place_course_offering(self.plan,self.sem,self.off,self.room,'Sunday',1)
        with database.SessionLocal() as session:
            # Model a database produced by the old version, before guard migration.
            session.get(RoutineEntry,ids[0]).teacher_id = self.munna
            if published:
                session.get(RoutinePlan,self.plan).status = 'Published'
            session.commit()
        return ids[0]

    def window(self):
        portal = TeacherAuthPage(self.db_path,auto_login_demo=False,session_token_path=self.token_path)
        with patch('firstWindow.create_teacher_auth_page',return_value=portal):
            window = MainWindow()
        self.windows.append(window)
        portal._set_active_session(self.auth.login('ADM','Admin1234'))
        window.show();self.settle()
        return window

    def test_generator_never_invents_copies_or_reassigns_offerings(self):
        before = [(o.id,o.semester_id,o.course_id,o.teacher_id,o.weekly_sessions,o.consecutive_slots) for o in offerings.get_course_offerings()]
        result = scheduler.auto_schedule_routine_plan(self.plan)
        self.assertTrue(result['success'])
        placed = entries.get_routine_entries(self.plan)
        self.assertEqual(len(placed),2)  # Explicit weekly override, not the 3-credit default.
        self.assertEqual({e.course_offering_id for e in placed},{self.off})
        self.assertEqual({e.teacher_id for e in placed},{self.wadud})
        self.assertEqual([(o.id,o.semester_id,o.course_id,o.teacher_id,o.weekly_sessions,o.consecutive_slots)
                          for o in offerings.get_course_offerings()],before)
        empty_sem = semesters.create_semester(self.batch,2,2)
        empty_plan = plans.create_routine_plan(self.dept,'Empty Plan','2026-2027',empty_sem)
        self.assertFalse(scheduler.auto_schedule_routine_plan(empty_plan)['success'])
        self.assertFalse(entries.get_routine_entries(empty_plan))

    def test_single_slot_lab_override_survives_migrations_generation_and_relocation(self):
        off = offerings.create_course_offering(self.sem,self.lab,self.wadud,2,1)
        for _ in range(2):
            database.migrate_database()
        self.engine.dispose()
        self.assertEqual(next(o.consecutive_slots for o in offerings.get_course_offerings() if o.id==off),1)
        result = scheduler.auto_schedule_routine_plan(self.plan)
        self.assertTrue(result['success'],result)
        placed = [e for e in entries.get_routine_entries(self.plan) if e.course_offering_id==off]
        self.assertEqual(len(placed),2)
        target = next((day,7) for day in entries.WORKING_DAYS
                      if entries.get_offering_drop_options(self.plan,off,day,7)['valid'])
        entries.drop_course_offering(self.plan,off,*target,placed[0].id)
        stats = next(s for s in entries.get_semester_offering_stats(self.plan,self.sem) if s['offering_id']==off)
        self.assertEqual((stats['consecutive_slots'],stats['scheduled_sessions'],stats['remaining_sessions']),(1,2,0))

    def test_lab_override_edit_reopens_as_one_and_sync_does_not_reset_it(self):
        off = offerings.create_course_offering(self.sem,self.lab,self.wadud,1,2)
        window = self.window()
        page = window.academic_data_page.tabs.widget(3).widget()
        page.directory.select_id(str(off))
        page.edit_selected_offering()
        page.consecutive_slots_input.setValue(1)
        with patch.object(QMessageBox,'information'),patch.object(QMessageBox,'warning') as warning:
            page.save_offering()
        warning.assert_not_called()
        self.settle()
        self.assertEqual(next(o.consecutive_slots for o in offerings.get_course_offerings() if o.id==off),1)
        page.directory.select_id(str(off))
        page.edit_selected_offering()
        self.assertEqual(page.consecutive_slots_input.value(),1)
        window.academic_data_page.data_changed.emit('rooms')
        self.settle()
        self.assertEqual(page.consecutive_slots_input.value(),1)

    def test_add_form_defaults_lab_two_theory_one_and_retains_manual_choices(self):
        window = self.window()
        page = window.academic_data_page.tabs.widget(3).widget()
        for course_id, default, custom in ((self.lab,2,1),(self.unoffered,1,2)):
            with self.subTest(course=course_id):
                page.directory.add()
                page.semester_input.setCurrentIndex(page.semester_input.findData(self.sem))
                page.course_input.setCurrentIndex(page.course_input.findData(course_id))
                self.assertEqual(page.consecutive_slots_input.value(),default)
                page.consecutive_slots_input.setValue(custom)
                with patch.object(QMessageBox,'information'),patch.object(QMessageBox,'warning') as warning:
                    page.save_offering()
                warning.assert_not_called()
                saved = next(o for o in offerings.get_course_offerings()
                             if o.semester_id==self.sem and o.course_id==course_id)
                self.assertEqual(saved.consecutive_slots,custom)
                database.migrate_database()
                page.load_offerings()
                page.directory.select_id(str(saved.id))
                page.edit_selected_offering()
                self.assertEqual(page.consecutive_slots_input.value(),custom)
                page.reset_form()

    def test_placed_lab_length_change_applies_without_manual_unscheduling(self):
        off = offerings.create_course_offering(self.sem,self.lab,self.wadud,1,2)
        entries.place_course_offering(self.plan,self.sem,off,self.lab_room,'Sunday',1)
        before = self.raw_entries()
        result = offerings.update_course_offering(off,self.sem,self.lab,self.wadud,1,1)
        after = self.raw_entries()
        self.assertEqual(result['adjusted_sessions'],1)
        self.assertEqual(len(after),1)
        self.assertEqual(after[0],before[0])
        self.assertEqual(next(o.consecutive_slots for o in offerings.get_course_offerings() if o.id==off),1)

    def test_growing_a_saved_offering_pushes_following_classes_atomically(self):
        off = offerings.create_course_offering(self.sem,self.lab,self.wadud,1,1)
        lab_id = entries.place_course_offering(self.plan,self.sem,off,self.lab_room,'Monday',1)[0]
        theory_id = entries.place_course_offering(self.plan,self.sem,self.off,self.room,'Monday',2)[0]
        database.migrate_database()  # Exercise the installed write guards too.
        result = offerings.update_course_offering(off,self.sem,self.lab,self.wadud,1,2)
        self.assertEqual((result['adjusted_sessions'],result['pending_sessions']),(1,0))
        placed = entries.get_routine_entries(self.plan)
        self.assertEqual({e.slot_number for e in placed if e.course_offering_id==off},{1,2})
        self.assertEqual(next(e.slot_number for e in placed if e.id==theory_id),3)
        self.assertIn(lab_id,{e.id for e in placed})

    def test_authoritative_resize_updates_each_draft_and_keeps_session_counts(self):
        off = offerings.create_course_offering(self.sem,self.lab,self.wadud,2,2)
        alternate = plans.create_routine_plan(self.dept,'Alternative Draft','2026-2027',self.sem)
        for plan,day in ((self.plan,'Sunday'),(self.plan,'Monday'),(alternate,'Tuesday')):
            entries.place_course_offering(plan,self.sem,off,self.lab_room,day,1)
        result = offerings.update_course_offering(off,self.sem,self.lab,self.wadud,2,1)
        self.assertEqual(result['adjusted_sessions'],3)
        self.assertEqual(len(entries.get_routine_entries(self.plan)),2)
        self.assertEqual(len(entries.get_routine_entries(alternate)),1)
        self.engine.dispose()
        database.migrate_database()
        self.assertEqual(next(o.consecutive_slots for o in offerings.get_course_offerings() if o.id==off),1)

    def test_authoritative_growth_continues_after_lunch_as_a_complete_block(self):
        off = offerings.create_course_offering(self.sem,self.lab,self.wadud,1,1)
        entries.place_course_offering(self.plan,self.sem,off,self.lab_room,'Monday',4)
        theory_id = entries.place_course_offering(self.plan,self.sem,self.off,self.room,'Monday',5)[0]
        offerings.update_course_offering(off,self.sem,self.lab,self.wadud,1,2)
        placed = entries.get_routine_entries(self.plan)
        self.assertEqual({e.slot_number for e in placed if e.course_offering_id==off},{4,5})
        self.assertEqual(next(e.slot_number for e in placed if e.id==theory_id),6)

    def test_resize_without_day_capacity_saves_requirement_and_marks_only_that_offering_pending(self):
        off = offerings.create_course_offering(self.sem,self.lab,self.wadud,1,1)
        entries.place_course_offering(self.plan,self.sem,off,self.lab_room,'Tuesday',7)
        keep = entries.place_course_offering(self.plan,self.sem,self.off,self.room,'Monday',1)[0]
        original = next(row for row in self.raw_entries() if row[0]==keep)
        result = offerings.update_course_offering(off,self.sem,self.lab,self.wadud,1,2)
        self.assertEqual(result['pending_sessions'],1)
        self.assertIn('day ends',' '.join(result['notes']))
        self.assertEqual(self.raw_entries(),[original])
        self.assertEqual(next(o.consecutive_slots for o in offerings.get_course_offerings() if o.id==off),2)
        stats = next(s for s in entries.get_semester_offering_stats(self.plan,self.sem) if s['offering_id']==off)
        self.assertEqual(stats['remaining_sessions'],1)

    def test_resize_conflict_preserves_other_courses_and_other_batch(self):
        off = offerings.create_course_offering(self.sem,self.lab,self.wadud,1,1)
        entries.place_course_offering(self.plan,self.sem,off,self.lab_room,'Monday',1)
        keep = entries.place_course_offering(self.plan,self.sem,self.off,self.room,'Monday',2)[0]
        offerings.update_course_offering(self.other_off,self.other_sem,self.java,self.wadud,1,1)
        entries.place_course_offering(self.other_plan,self.other_sem,self.other_off,self.room2,'Monday',3)
        preserved = [row for row in self.raw_entries() if row[0]==keep or row[1]==self.other_plan]
        result = offerings.update_course_offering(off,self.sem,self.lab,self.wadud,1,2)
        self.assertEqual(result['pending_sessions'],1)
        self.assertIn('Teacher AHW',' '.join(result['notes']))
        self.assertEqual(self.raw_entries(),preserved)

    def test_lower_weekly_requirement_removes_only_complete_excess_sessions(self):
        off = offerings.create_course_offering(self.sem,self.lab,self.wadud,2,2)
        sunday_ids = entries.place_course_offering(self.plan,self.sem,off,self.lab_room,'Sunday',1)
        entries.place_course_offering(self.plan,self.sem,off,self.lab_room,'Monday',1)
        result = offerings.update_course_offering(off,self.sem,self.lab,self.wadud,1,2)
        self.assertEqual(result['removed_sessions'],1)
        self.assertEqual({e.id for e in entries.get_routine_entries(self.plan)},set(sunday_ids))

    def test_course_and_semester_edits_do_not_leave_old_scope_placements(self):
        entry_id = entries.place_course_offering(self.plan,self.sem,self.off,self.room,'Sunday',1)[0]
        offerings.update_course_offering(self.off,self.sem,self.lab,self.wadud,2,1)
        placed = entries.get_routine_entries(self.plan)[0]
        # Classroom is valid for the newly selected Lab too; retain the user's
        # existing room rather than silently relocating it to a dedicated lab.
        self.assertEqual((placed.id,placed.room_id),(entry_id,self.room))
        self.assertTrue(routine_pdf_snapshot(self.plan)['cells']['Sunday',1]['is_lab'])
        result = offerings.update_course_offering(self.off,self.other_sem,self.lab,self.wadud,2,1)
        self.assertEqual(result['removed_sessions'],1)
        self.assertFalse(entries.get_routine_entries(self.plan))
        self.assertFalse(entries.get_routine_entries(self.other_plan))

    def test_duplicate_scope_edit_rolls_back_both_offering_and_placements(self):
        entries.place_course_offering(self.plan,self.sem,self.off,self.room,'Sunday',1)
        before = self.raw_entries()
        with self.assertRaisesRegex(ValueError,'already has an Offering'):
            offerings.update_course_offering(self.off,self.other_sem,self.java,self.wadud,2,1)
        self.assertEqual(self.raw_entries(),before)
        saved = next(o for o in offerings.get_course_offerings() if o.id==self.off)
        self.assertEqual(saved.semester_id,self.sem)

    def test_resize_write_failure_rolls_back_offering_and_shrunk_rows(self):
        from sqlalchemy import event
        from sqlalchemy.orm import Session
        off = offerings.create_course_offering(self.sem,self.lab,self.wadud,1,2)
        entries.place_course_offering(self.plan,self.sem,off,self.lab_room,'Sunday',1)
        before = self.raw_entries()
        def fail_final(session,*_):
            if any(isinstance(e,RoutineEntry) and e.slot_number<10000 for e in session.dirty):
                raise RuntimeError('Simulated resize write failure')
        event.listen(Session,'before_flush',fail_final)
        try:
            with self.assertRaisesRegex(RuntimeError,'Simulated'):
                offerings.update_course_offering(off,self.sem,self.lab,self.wadud,1,1)
        finally:
            event.remove(Session,'before_flush',fail_final)
        self.assertEqual(self.raw_entries(),before)
        self.assertEqual(next(o.consecutive_slots for o in offerings.get_course_offerings() if o.id==off),2)

    def test_editing_a_placed_block_syncs_the_grid_and_reports_pending_when_it_cannot_grow(self):
        off = offerings.create_course_offering(self.sem,self.lab,self.wadud,1,2)
        entries.place_course_offering(self.plan,self.sem,off,self.lab_room,'Sunday',1)
        window = self.window()
        builder = window.generate_page
        builder.selected_plan_id = self.plan
        builder.pages.setCurrentIndex(1)
        builder.load_selected_grid()
        page = window.academic_data_page.tabs.widget(3).widget()
        page.directory.select_id(str(off))
        page.edit_selected_offering()
        page.consecutive_slots_input.setValue(1)
        with patch.object(QMessageBox,'information'),patch.object(QMessageBox,'warning') as warning:
            page.save_offering()
        warning.assert_not_called()
        self.settle()
        self.assertEqual(builder.shelf.cards_by_id[off].offering_data['consecutive_slots'],1)
        cell = builder.grid.table.item(0,1)
        self.assertFalse(cell and (cell.data(Qt.ItemDataRole.UserRole) or {}).get('is_occupied'))
        entries.move_routine_session(self.plan,'Sunday',1,'Sunday',7)
        page.directory.select_id(str(off))
        page.edit_selected_offering()
        page.consecutive_slots_input.setValue(2)
        with patch.object(QMessageBox,'information') as info,patch.object(QMessageBox,'warning') as warning:
            page.save_offering()
        warning.assert_not_called()
        self.settle()
        self.assertIn('pending',info.call_args.args[2])
        self.assertEqual(builder.shelf.cards_by_id[off].offering_data['remaining_sessions'],1)
        self.assertFalse(entries.get_routine_entries(self.plan))

    def test_pdf_keeps_adjacent_single_slot_lab_sessions_separate(self):
        from reportlab.platypus import Table
        from routines_page import build_routine_pdf
        off = offerings.create_course_offering(self.sem,self.lab,self.wadud,2,1)
        for slot in (1,2):
            entries.place_course_offering(self.plan,self.sem,off,self.lab_room,'Sunday',slot)
        snapshot = routine_pdf_snapshot(self.plan)
        self.assertEqual(snapshot['cells']['Sunday',1]['consecutive_slots'],1)
        commands = []
        original = Table.setStyle
        def record(table,style):
            commands.extend(style.getCommands())
            return original(table,style)
        with patch.object(Table,'setStyle',record):
            pdf = build_routine_pdf(snapshot)
        self.assertTrue(pdf.startswith(b'%PDF-'))
        self.assertNotIn(('SPAN',(1,1),(2,1)),commands)

    def test_shelf_rejects_another_semester_instead_of_showing_its_teacher(self):
        self.assertEqual(entries.get_semester_offering_stats(self.plan,self.sem)[0]['teacher_code'],'AHW')
        self.assertEqual(entries.get_semester_offering_stats(self.other_plan,self.other_sem)[0]['teacher_code'],'MNA')
        with self.assertRaisesRegex(ValueError,'batch semester'):
            entries.get_semester_offering_stats(self.plan,self.other_sem)

    def test_course_and_teacher_edits_refresh_offering_labels_without_changing_ownership(self):
        entries.place_course_offering(self.plan,self.sem,self.off,self.room,'Sunday',1)
        window = self.window()
        builder = window.generate_page
        builder.selected_plan_id = self.plan
        builder.pages.setCurrentIndex(1)
        builder.load_selected_grid()
        window._navigate_to(2)
        self.settle()
        self.assertIn('2nd Batch',builder.shelf.context_label.text())
        self.assertIn('2-1',builder.shelf.context_label.text())
        course_page = window.academic_data_page.tabs.widget(2).widget()
        course_page.directory.select_id(str(self.java))
        course_page.edit_selected_course()
        course_page.title_input.setText('Updated Java Course')
        with patch.object(QMessageBox,'information'):
            course_page.save_course()
        teacher_page = window.academic_data_page.tabs.widget(1).widget()
        teacher_page.directory.select_id(str(self.wadud))
        teacher_page.edit_selected_teacher()
        teacher_page.teacher_name_input.setText('Updated Wadud Name')
        teacher_page.teacher_code_input.setText('AW')
        with patch.object(QMessageBox,'information'):
            teacher_page.save_teacher()
        self.settle()
        offering_page = window.academic_data_page.tabs.widget(3).widget()
        row = next(row for row in range(offering_page.offering_table.rowCount())
                   if offering_page.offering_table.item(row,0).text()==str(self.off))
        self.assertIn('Updated Java Course',offering_page.offering_table.item(row,4).text())
        self.assertIn('AW • Updated Wadud Name',offering_page.offering_table.item(row,5).text())
        card = builder.shelf.cards_by_id[self.off]
        self.assertEqual(card.offering_data['course_title'],'Updated Java Course')
        self.assertEqual(card.offering_data['teacher_code'],'AW')
        self.assertEqual(card.offering_data['teacher_id'],self.wadud)
        self.assertEqual(routine_pdf_snapshot(self.plan)['cells']['Sunday',1]['teacher'],'AW')
        other = next(o for o in offerings.get_course_offerings() if o.id==self.other_off)
        self.assertEqual(other.teacher_id,self.munna)
        self.assertEqual(len(offerings.get_course_offerings()),2)

    def test_reassignment_updates_all_drafts_and_marks_conflicting_placements_pending(self):
        entries.place_course_offering(self.plan,self.sem,self.off,self.room,'Sunday',1)
        clone = plans.create_routine_plan(self.dept,'Second Draft','2026-2027',self.sem)
        entries.place_course_offering(clone,self.sem,self.off,self.room,'Monday',1)
        originals = self.raw_entries()
        database.migrate_database()  # Includes entry/teacher integrity guards.
        offerings.update_course_offering(self.off,self.sem,self.java,self.munna,2,1)
        self.assertEqual({row[3] for row in self.raw_entries()},{self.munna})
        self.assertEqual([row[:3]+row[4:] for row in self.raw_entries()],[row[:3]+row[4:] for row in originals])
        # Academic Data stays authoritative: a conflicting plan becomes pending,
        # while the other Draft can retain its valid placement.
        other_wadud = offerings.create_course_offering(self.other_sem,self.lab,self.wadud,1,2)
        entries.place_course_offering(self.other_plan,self.other_sem,other_wadud,self.lab_room,'Sunday',1)
        before = self.raw_entries()
        result = offerings.update_course_offering(self.off,self.sem,self.java,self.wadud,2,1)
        self.assertEqual(result['pending_sessions'],1)
        self.assertFalse(entries.get_routine_entries(self.plan))
        self.assertEqual(entries.get_routine_entries(clone)[0].teacher_id,self.wadud)
        self.assertEqual([r for r in self.raw_entries() if r[1]==self.other_plan],
                         [r for r in before if r[1]==self.other_plan])
        self.assertEqual(next(o for o in offerings.get_course_offerings() if o.id==self.off).teacher_id,self.wadud)

    def test_published_offering_is_locked_and_teacher_update_requires_return_to_draft(self):
        entries.place_course_offering(self.plan,self.sem,self.off,self.room,'Sunday',1)
        plans.publish_routine_plan(self.plan)
        before = self.raw_entries()
        with self.assertRaisesRegex(ValueError,'Published'):
            offerings.update_course_offering(self.off,self.sem,self.java,self.munna,2,1)
        self.assertEqual(self.raw_entries(),before)
        plans.return_routine_plan_to_draft(self.plan)
        offerings.update_course_offering(self.off,self.sem,self.java,self.munna,2,1)
        self.assertEqual(entries.get_routine_entries(self.plan)[0].teacher_id,self.munna)

    def test_legacy_grid_pdf_filters_and_account_ownership_use_offering_teacher(self):
        self.legacy_mismatch(published=True)
        before = self.raw_entries()
        snapshot = routine_pdf_snapshot(self.plan)
        self.assertEqual(snapshot['cells']['Sunday',1]['teacher'],'AHW')
        self.assertEqual(snapshot['legend'][0][3:5],('AHW','Md. Anwar Hossein Wadud'))
        self.assertEqual(room_pdf_snapshot(self.room)['cells']['Sunday',1]['teacher'],'AHW')
        self.assertEqual(plans.get_plan_teacher_ids([self.plan]),{self.plan:{self.wadud}})
        projected = entries.get_routine_entries(self.plan)[0]
        self.assertEqual((projected.teacher_id,projected.stored_teacher_id),(self.wadud,self.munna))
        set_active_account(self.wadud_account)
        self.assertIn(('Sunday',1),teacher_pdf_snapshot(self.wadud)['cells'])
        with self.assertRaises(AuthorizationError):
            teacher_pdf_snapshot(self.munna)
        set_active_account(self.munna_account)
        self.assertFalse(teacher_pdf_snapshot(self.munna)['cells'])
        self.assertEqual(self.raw_entries(),before)  # Reads never rewrite Published data.

    def test_legacy_sync_conflicts_and_publish_protection(self):
        self.legacy_mismatch()
        before = self.raw_entries()
        with self.assertRaisesRegex(ValueError,'Sync teachers'):
            plans.publish_routine_plan(self.plan)
        self.assertEqual(sync_plan_teachers(self.plan),1)
        self.assertEqual(sync_plan_teachers(self.plan),0)
        self.assertEqual(self.raw_entries()[0][3],self.wadud)
        plans.publish_routine_plan(self.plan)
        with self.assertRaisesRegex(ValueError,'Draft'):
            sync_plan_teachers(self.plan)
        self.assertEqual([row[:3]+row[4:] for row in self.raw_entries()],[row[:3]+row[4:] for row in before])

    def test_legacy_canonical_teacher_blocks_manual_auto_and_moves(self):
        self.legacy_mismatch()
        off = offerings.create_course_offering(self.other_sem,self.lab,self.wadud,1,2)
        with self.assertRaisesRegex(ValueError,'AHW'):
            entries.place_course_offering(self.other_plan,self.other_sem,off,self.lab_room,'Sunday',1)
        entries.place_course_offering(self.other_plan,self.other_sem,off,self.lab_room,'Monday',1)
        before = self.raw_entries()
        with self.assertRaisesRegex(ValueError,'AHW'):
            entries.move_routine_session(self.other_plan,'Monday',1,'Sunday',1)
        self.assertEqual(self.raw_entries(),before)
        result = scheduler.auto_schedule_routine_plan(self.other_plan)
        self.assertTrue(result['success'])
        for entry in entries.get_routine_entries(self.other_plan):
            if entry.teacher_id==self.wadud:
                self.assertFalse(entry.day_of_week=='Sunday' and entry.slot_number==1)

    def test_migration_reruns_guard_writes_and_keep_explicit_requirements(self):
        lab_off = offerings.create_course_offering(self.sem,self.lab,self.wadud,2,3)
        for _ in range(2):
            database.migrate_database()
        saved = next(o for o in offerings.get_course_offerings() if o.id==lab_off)
        self.assertEqual((saved.weekly_sessions,saved.consecutive_slots,saved.teacher_id),(2,3,self.wadud))
        slot = entries.get_current_slots()[0][0]
        with self.assertRaises(IntegrityError):
            with database.engine.begin() as connection:
                connection.execute(text('''INSERT INTO routine_entries
                    (routine_plan_id,semester_id,course_offering_id,teacher_id,room_id,day_of_week,slot_number,start_time,end_time)
                    VALUES (:p,:s,:o,:t,:r,'Sunday',1,:a,:b)'''),
                    dict(p=self.plan,s=self.sem,o=self.off,t=self.munna,r=self.room,a=slot.start_time.isoformat(),b=slot.end_time.isoformat()))
        self.assertFalse(self.raw_entries())
        entries.place_course_offering(self.plan,self.sem,self.off,self.room,'Sunday',1)
        with self.assertRaises(IntegrityError):
            with database.engine.begin() as connection:
                connection.execute(text('UPDATE routine_entries SET teacher_id=:teacher'),dict(teacher=self.munna))

    def test_grid_sync_and_offering_change_refresh_labels_immediately(self):
        self.legacy_mismatch()
        window = self.window()
        window._navigate_to(2)
        page = window.generate_page
        page.selected_plan_id=self.plan
        page.pages.setCurrentIndex(1)
        page.load_selected_grid();self.settle()
        row = page.grid.working_days.index('Sunday')
        cell = page.grid.table.item(row,0)
        self.assertIn('AHW',cell.text())
        self.assertIn('Md. Anwar Hossein Wadud',cell.toolTip())
        self.assertNotIn('MNA',cell.text())
        self.assertTrue(page.assignment_notice.isVisible())
        window.resize(800,600);self.settle()
        page.sync_teachers_button.click();self.settle()
        self.assertFalse(page.assignment_notice.isVisible())
        self.assertEqual(self.raw_entries()[0][3],self.wadud)
        offerings.update_course_offering(self.off,self.sem,self.java,self.munna,2,1)
        window.academic_data_page.tabs.widget(3).widget().offerings_changed.emit();self.settle()
        self.assertIn('MNA',page.grid.table.item(row,0).text())
        self.assertNotIn('AHW',page.grid.table.item(row,0).text())

    def test_lab_reassignment_preserves_whole_block_and_explicit_generation_length(self):
        lab_off = offerings.create_course_offering(self.sem,self.lab,self.wadud,2,3)
        scheduler.auto_schedule_routine_plan(self.plan)
        before = self.raw_entries()
        lab_entries = [row for row in before if row[2]==lab_off]
        self.assertEqual(len(lab_entries),6)
        offerings.update_course_offering(lab_off,self.sem,self.lab,self.munna,2,3)
        after = self.raw_entries()
        self.assertEqual([row[:3]+row[4:] for row in after],[row[:3]+row[4:] for row in before])
        self.assertEqual({row[3] for row in after if row[2]==lab_off},{self.munna})
        self.assertEqual({row[3] for row in after if row[2]==self.off},{self.wadud})

    def test_cascade_leaves_an_unmoved_legacy_teacher_cache_unchanged(self):
        lab_off = offerings.create_course_offering(self.sem,self.lab,self.wadud,1,2)
        entries.place_course_offering(self.plan,self.sem,lab_off,self.lab_room,'Monday',1)
        entries.place_course_offering(self.plan,self.sem,self.off,self.room,'Tuesday',1)
        untouched_id = entries.place_course_offering(self.plan,self.sem,self.off,self.room,'Tuesday',5)[0]
        with database.SessionLocal() as session:
            session.get(RoutineEntry,untouched_id).teacher_id = self.munna
            session.commit()
        untouched = next(row for row in self.raw_entries() if row[0]==untouched_id)
        entries.move_routine_session(self.plan,'Monday',1,'Tuesday',1)
        self.assertEqual(next(row for row in self.raw_entries() if row[0]==untouched_id),untouched)
        self.assertEqual(next(e.teacher_id for e in entries.get_routine_entries(self.plan) if e.id==untouched_id),self.wadud)

    def test_sync_conflict_is_atomic_and_normal_teachers_cannot_change_assignments(self):
        self.legacy_mismatch()
        other_wadud = offerings.create_course_offering(self.other_sem,self.lab,self.wadud,1,2)
        # Simulate a historical overlap using the stored, wrong teacher ID.
        slot = entries.get_current_slots()[0][0]
        with database.SessionLocal() as session:
            session.add(RoutineEntry(routine_plan_id=self.other_plan,semester_id=self.other_sem,
                course_offering_id=other_wadud,teacher_id=self.wadud,room_id=self.lab_room,
                day_of_week='Sunday',slot_number=1,start_time=slot.start_time,end_time=slot.end_time))
            session.commit()
        before = self.raw_entries()
        with self.assertRaisesRegex(ValueError,'AHW.*already assigned'):
            sync_plan_teachers(self.plan)
        self.assertEqual(self.raw_entries(),before)
        set_active_account(self.wadud_account)
        with self.assertRaises(AuthorizationError):
            sync_plan_teachers(self.plan)
        with self.assertRaises(AuthorizationError):
            offerings.update_course_offering(self.off,self.sem,self.java,self.munna,2,1)
        self.assertEqual(self.raw_entries(),before)

    def test_reassignment_still_checks_conflicts_when_legacy_cache_already_has_target_teacher(self):
        self.legacy_mismatch()
        entries.place_course_offering(self.other_plan,self.other_sem,self.other_off,self.room2,'Sunday',1)
        before = self.raw_entries()
        result = offerings.update_course_offering(self.off,self.sem,self.java,self.munna,2,1)
        self.assertEqual(result['pending_sessions'],1)
        self.assertEqual(self.raw_entries(),[r for r in before if r[1]==self.other_plan])
        self.assertEqual(next(o for o in offerings.get_course_offerings() if o.id==self.off).teacher_id,self.munna)

    def test_reassignment_checks_other_batch_even_when_its_admission_session_differs(self):
        entries.place_course_offering(self.plan,self.sem,self.off,self.room,'Sunday',1)
        entries.place_course_offering(self.other_plan,self.other_sem,self.other_off,self.room2,'Sunday',1)
        plans.update_routine_plan(self.other_plan,self.dept,'Historical Routine','2025-2026')
        plans.publish_routine_plan(self.other_plan)
        before = [row for row in self.raw_entries() if row[1]==self.other_plan]
        result = offerings.update_course_offering(self.off,self.sem,self.java,self.munna,2,1)
        self.assertEqual(result['pending_sessions'],1)
        self.assertFalse(entries.get_routine_entries(self.plan))
        self.assertEqual([row for row in self.raw_entries() if row[1]==self.other_plan],before)

    def test_legacy_slot_numbers_cannot_hide_the_offering_teachers_actual_time_conflict(self):
        entry_id = self.legacy_mismatch()
        with database.SessionLocal() as session:
            session.get(RoutineEntry,entry_id).slot_number = 99
            session.commit()
        lab_off = offerings.create_course_offering(self.other_sem,self.lab,self.wadud,1,2)
        entries.place_course_offering(self.other_plan,self.other_sem,lab_off,self.lab_room,'Monday',1)
        before = self.raw_entries()
        with self.assertRaisesRegex(ValueError,'AHW'):
            entries.move_routine_session(self.other_plan,'Monday',1,'Sunday',1)
        self.assertEqual(self.raw_entries(),before)
        scheduler.auto_schedule_routine_plan(self.other_plan)
        self.assertFalse(any(e.day_of_week=='Sunday' and e.slot_number==1 and e.teacher_id==self.wadud
                             for e in entries.get_routine_entries(self.other_plan)))

    def test_different_semester_legacy_records_are_not_misattributed_in_exports(self):
        ids = entries.place_course_offering(self.plan,self.sem,self.off,self.room,'Sunday',1)
        with database.SessionLocal() as session:
            session.get(RoutineEntry,ids[0]).semester_id=self.other_sem
            session.get(RoutinePlan,self.plan).status='Published'
            session.commit()
        with self.assertRaisesRegex(ValueError,'different-semester'):
            teacher_pdf_snapshot(self.wadud)
        with self.assertRaisesRegex(ValueError,'different-semester'):
            room_pdf_snapshot(self.room)
        with self.assertRaises(ValueError):
            entries.get_routine_entries(self.plan)
