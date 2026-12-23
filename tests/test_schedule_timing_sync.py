"""Clock changes must preserve whole sessions, ownership and atomicity."""
from tests.isolated_db import IsolatedDBTestCase

from datetime import time
from pathlib import Path
from unittest.mock import patch

from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

import batch_service
import course_offering_service
import course_service
import database
import department_service
import room_service
import routine_entry_service as entries
import routine_plan_service
import schedule_service as schedule
import semester_service
import teacher_service
from models import CourseOffering, RoutineEntry, RoutinePlan, ScheduleSettings
from sync_database import repair_timing
from teacher_auth import TeacherAuthManager, set_active_account


TIMING = dict(day_start=time(9), day_end=time(17), class_duration_minutes=50,
              short_break_minutes=10, lunch_start=time(13), lunch_end=time(13, 30))
NEW_TIMING = {**TIMING, 'class_duration_minutes': 45, 'short_break_minutes': 5}


class TestScheduleTimingSync(IsolatedDBTestCase):
    def setUp(self):
        super().setUp()
        self.auth = TeacherAuthManager(self.db_path)
        set_active_account(self.auth.setup_first_admin('ADM', 'Admin', 'admin@test.com', 'Admin1234'))
        self.department = department_service.create_department('Computing', 'CSE')
        self.teacher = teacher_service.create_teacher(self.department, 'Wadud', 'AHW')
        self.lab_teacher = teacher_service.create_teacher(self.department, 'Lab Teacher', 'LT')
        course = course_service.create_course(self.department, 'CSE-2201', 'CSE 2201', 'Java', 3, 'Core Course', 'Theory')
        lab = course_service.create_course(self.department, 'CSE-2202', 'CSE 2202', 'Java Lab', 1.5, 'Core Course', 'Lab')
        self.batch = batch_service.create_batch(self.department, 'Batch 2', 2026, 2026)
        self.semester = semester_service.create_semester(self.batch, 2, 2)
        self.theory = course_offering_service.create_course_offering(self.semester, course, self.teacher, 3, 1)
        self.lab = course_offering_service.create_course_offering(self.semester, lab, self.lab_teacher, 2, 2)
        self.room = room_service.create_room(self.department, 'AB', '401', 'Classroom')
        self.lab_room = room_service.create_room(self.department, 'AB', 'Lab', 'Lab')
        self.plan = routine_plan_service.create_routine_plan(self.department, 'Final Routine', '2026-2027', self.semester)

    def tearDown(self):
        self.auth.close()
        super().tearDown()

    def snapshot(self):
        with database.SessionLocal() as session:
            return [tuple(getattr(row, field) for field in ('id', 'routine_plan_id', 'semester_id',
                    'course_offering_id', 'teacher_id', 'room_id', 'day_of_week', 'slot_number', 'start_time', 'end_time'))
                    for row in session.scalars(select(RoutineEntry).order_by(RoutineEntry.id)).all()]

    def place(self, offering, day, slot):
        return entries.place_course_offering(self.plan, self.semester, offering,
                    self.lab_room if offering == self.lab else self.room, day, slot)

    def stale_clock(self):
        # Reproduce the old bug: only the settings row was updated.
        schedule.save_schedule_settings(**TIMING)
        with database.SessionLocal() as session:
            settings = session.get(ScheduleSettings, 1)
            settings.class_duration_minutes = 45
            settings.short_break_minutes = 5
            session.commit()

    def assert_clock_matches(self):
        slots, _ = entries.get_current_slots()
        slots = {slot.number: slot for slot in slots}
        for row in self.snapshot():
            self.assertEqual(row[-2:], (slots[row[7]].start_time, slots[row[7]].end_time))

    def test_only_lunch_can_pause_adjacent_slots_without_allowing_missing_or_overlapping_slots(self):
        from dataclasses import replace
        slots,_ = entries.get_current_slots()
        valid = lambda block: schedule.valid_session_slots(block,10,time(13),time(13,30))
        self.assertTrue(valid(slots[3:5]))
        self.assertTrue(valid(slots[3:6]))
        self.assertFalse(valid([slots[2],slots[4]]))
        self.assertFalse(valid([slots[-1],None]))
        self.assertFalse(valid([slots[3],replace(slots[4],start_time=time(13,10))]))
        self.assertFalse(valid([slots[1],replace(slots[2],start_time=time(11,10))]))

    def test_lunch_session_is_one_picker_option_moves_swaps_and_deletes_as_a_whole(self):
        first = set(self.place(self.lab,'Sunday',4))
        second = set(self.place(self.lab,'Monday',1))
        self.place(self.theory,'Wednesday',4)
        before = self.snapshot()
        options = entries.get_offering_drop_options(self.plan,self.lab,'Thursday',4)
        self.assertTrue(options['valid'],options['reason'])
        self.assertEqual((options['mode'],len(options['sessions'])),('move',2))
        self.assertEqual(self.snapshot(),before)
        chosen = next(block['entry_id'] for block in options['sessions'] if block['entry_id'] in second)
        entries.drop_course_offering(self.plan,self.lab,'Thursday',4,chosen)
        self.assertEqual({row[6:8] for row in self.snapshot() if row[0] in second},
                         {('Thursday',4),('Thursday',5)})
        entries.move_routine_session(self.plan,'Thursday',5,'Tuesday',4)
        entries.swap_routine_sessions(self.plan,'Tuesday',4,'Wednesday',4)
        self.assertEqual({row[0] for row in self.snapshot()},{row[0] for row in before})
        self.assertEqual({row[6:8] for row in self.snapshot() if row[0] in second},
                         {('Wednesday',4),('Wednesday',5)})
        self.assertTrue(all(row in self.snapshot() for row in before if row[0] in first))
        # Selecting/removing the post-lunch half removes exactly that session.
        entries.delete_routine_entry(next(row[0] for row in self.snapshot() if row[0] in second and row[7]==5))
        self.assertEqual({row[0] for row in self.snapshot()},{row[0] for row in before}-second)

    def test_second_half_room_conflict_rolls_back_the_complete_grid_move(self):
        self.place(self.lab,'Sunday',4)
        batch = batch_service.create_batch(self.department,'Other',2025,2025)
        semester = semester_service.create_semester(batch,1,1)
        with database.SessionLocal() as session:
            lab_course = session.get(CourseOffering,self.lab).course_id
        offering = course_offering_service.create_course_offering(semester,lab_course,self.teacher,1,1)
        plan = routine_plan_service.create_routine_plan(self.department,'Other','2025-2026',semester)
        entries.place_course_offering(plan,semester,offering,self.lab_room,'Tuesday',5)
        before = self.snapshot()
        with self.assertRaisesRegex(ValueError,'Room'):
            entries.move_routine_session(self.plan,'Sunday',4,'Tuesday',4)
        self.assertEqual(self.snapshot(),before)

    def test_generator_can_use_the_only_complete_window_across_lunch_and_publish_it(self):
        import auto_schedule_service
        course_offering_service.delete_course_offering(self.theory)
        schedule.save_schedule_settings(**TIMING,working_days=['Sunday'])
        with database.SessionLocal() as session:
            session.get(CourseOffering,self.lab).weekly_sessions = 1
            session.commit()
            slots,pause,la,lb = entries._timing(session)
        # Restrict the available teaching window to the last morning slot and
        # first afternoon slot; the old solver rejected this only valid block.
        with patch('auto_schedule_service._timing',return_value=(slots[3:5],pause,la,lb)):
            result = auto_schedule_service.auto_schedule_routine_plan(self.plan)
        lab = [row for row in self.snapshot() if row[3]==self.lab]
        self.assertEqual({row[7] for row in lab},{4,5},result)
        self.assertTrue(all(row[6]=='Sunday' for row in lab))
        self.assertEqual(lab[0][-1],time(12,50))
        self.assertEqual(lab[1][-2],time(13,30))
        routine_plan_service.publish_routine_plan(self.plan)
        self.engine.dispose()
        self.assertEqual([row for row in self.snapshot() if row[3]==self.lab],lab)

    def test_labs_auto_schedule_in_shared_classrooms_without_a_dedicated_lab(self):
        import auto_schedule_service
        room_service.delete_room(self.lab_room)
        result = auto_schedule_service.auto_schedule_routine_plan(self.plan)
        self.assertEqual(result['placed_sessions'],result['total_sessions'])
        self.assertFalse(result['unassigned'])
        lab = [row for row in self.snapshot() if row[3]==self.lab]
        self.assertEqual(len(lab),4)
        self.assertTrue(all(row[5]==self.room for row in lab))
        self.engine.dispose()
        self.assertEqual([row for row in self.snapshot() if row[3]==self.lab],lab)

    def test_unsuitable_rooms_report_the_actual_cause_and_schedule_after_classroom_configuration(self):
        import auto_schedule_service
        room_service.delete_room(self.lab_room)
        room_service.update_room(self.room,self.department,'AB','401','Seminar Room')
        result = auto_schedule_service.auto_schedule_routine_plan(self.plan)
        pending = [item for item in result['unassigned'] if item['offering_id']==self.lab]
        self.assertEqual(len(pending),2)
        self.assertTrue(all('No Classroom or Lab room is configured' in item['reason'] for item in pending))
        self.assertIn('Java Lab: 2 pending',result['message'])
        self.assertIn('Academic Data → Rooms',result['message'])
        self.assertFalse(any(row[3]==self.lab for row in self.snapshot()))
        lab_room = room_service.create_room(self.department,'AB','Shared Classroom','Classroom')
        result = auto_schedule_service.auto_schedule_routine_plan(self.plan,clear_existing=False)
        self.assertEqual(result['placed_sessions'],result['total_sessions'])
        lab = [row for row in self.snapshot() if row[3]==self.lab]
        self.assertEqual(len(lab),4)
        self.assertTrue(all(row[5]==lab_room for row in lab))

    def test_only_labs_with_no_room_explain_the_cause_and_preserve_existing_saved_classes(self):
        import auto_schedule_service
        course_offering_service.delete_course_offering(self.theory)
        self.place(self.lab,'Sunday',4)
        room_service.update_room(self.lab_room,self.department,'AB','Lab','Seminar Room')
        room_service.update_room(self.room,self.department,'AB','401','Seminar Room')
        before = self.snapshot()
        result = auto_schedule_service.auto_schedule_routine_plan(self.plan)
        self.assertFalse(result['success'])
        self.assertEqual(result['placed_sessions'],0)
        self.assertIn('No Classroom or Lab room is configured',result['message'])
        self.assertIn('left unchanged',result['message'])
        self.assertEqual(self.snapshot(),before)

    def test_manual_lab_placement_and_offering_resize_keep_the_selected_classroom(self):
        ids = entries.place_course_offering(self.plan,self.semester,self.lab,self.room,'Sunday',4)
        with database.SessionLocal() as session:
            course_id = session.get(CourseOffering,self.lab).course_id
        result = course_offering_service.update_course_offering(
            self.lab,self.semester,course_id,self.lab_teacher,2,3)
        self.assertEqual((result['adjusted_sessions'],result['pending_sessions']),(1,0))
        lab = [row for row in self.snapshot() if row[3]==self.lab]
        self.assertEqual({row[7] for row in lab},{4,5,6})
        self.assertTrue(all(row[5]==self.room for row in lab))
        self.assertTrue(set(ids)<={row[0] for row in lab})

    def test_busy_dedicated_lab_uses_a_free_classroom_but_never_double_books_it(self):
        import auto_schedule_service
        course_offering_service.delete_course_offering(self.theory)
        with database.SessionLocal() as session:
            offering = session.get(CourseOffering,self.lab)
            offering.weekly_sessions = 1
            course_id = offering.course_id
            session.commit()
            slots,pause,la,lb = entries._timing(session)
        batch = batch_service.create_batch(self.department,'Other',2025,2025)
        semester = semester_service.create_semester(batch,1,1)
        off = course_offering_service.create_course_offering(semester,course_id,self.teacher,1,2)
        plan = routine_plan_service.create_routine_plan(self.department,'Other','2025-2026',semester)
        entries.place_course_offering(plan,semester,off,self.lab_room,'Sunday',4)
        with patch('auto_schedule_service.get_working_days',return_value=['Sunday']), \
             patch('auto_schedule_service._timing',return_value=(slots[3:5],pause,la,lb)):
            result = auto_schedule_service.auto_schedule_routine_plan(self.plan)
        self.assertEqual(result['placed_sessions'],1,result)
        lab = [row for row in self.snapshot() if row[1]==self.plan]
        self.assertEqual({row[7] for row in lab},{4,5})
        self.assertTrue(all(row[5]==self.room for row in lab))
        # Once the same classroom is booked by another batch, no roomless or
        # double-booked fallback can turn a room conflict into false success.
        with database.SessionLocal() as session:
            for row in session.scalars(select(RoutineEntry).where(RoutineEntry.routine_plan_id==plan)):
                row.room_id = self.room
            session.commit()
        # Remove the now-free dedicated lab to leave only the occupied classroom.
        room_service.delete_room(self.lab_room)
        before = self.snapshot()
        with patch('auto_schedule_service.get_working_days',return_value=['Sunday']), \
             patch('auto_schedule_service._timing',return_value=(slots[3:5],pause,la,lb)):
            result = auto_schedule_service.auto_schedule_routine_plan(self.plan)
        self.assertFalse(result['success'])
        self.assertEqual(self.snapshot(),before)

    def test_pdf_keeps_lunch_visible_and_does_not_join_half_a_lab_to_the_next_session(self):
        from PySide6.QtWidgets import QApplication
        from reportlab.platypus import Table
        from routines_page import routine_pdf_snapshot, build_routine_pdf
        from tests.test_pdf_single_page import load_pdf
        self.app = QApplication.instance() or QApplication([])
        self.place(self.lab,'Sunday',4)
        self.place(self.lab,'Sunday',6)
        snapshot = routine_pdf_snapshot(self.plan)
        commands = []
        original = Table.setStyle
        def record(table,style):
            commands.extend(style.getCommands())
            return original(table,style)
        with patch.object(Table,'setStyle',record):
            data = build_routine_pdf(snapshot)
        # Columns: day, slots1–4, lunch, slots5–7. The second session is 6–7.
        self.assertNotIn(('SPAN',(6,1),(7,1)),commands)
        self.assertIn(('SPAN',(7,1),(8,1)),commands)
        self.assertFalse(any(cmd[0]=='SPAN' and cmd[1][1]==1 and cmd[1][0]<=5<cmd[2][0]
                             for cmd in commands))
        document,buffer = load_pdf(data)
        try:
            self.assertEqual(document.pageCount(),1)
            self.assertIn('LUNCH',document.getAllText(0).text())
        finally:
            document.close()
            buffer.close()

    def test_save_updates_all_times_preserving_ids_ownership_and_adjacent_lab_sessions(self):
        self.place(self.lab, 'Sunday', 1)
        self.place(self.lab, 'Sunday', 3)
        self.place(self.theory, 'Tuesday', 7)
        before = self.snapshot()
        schedule.save_schedule_settings(**NEW_TIMING)
        self.assertEqual([row[:-2] for row in self.snapshot()], [row[:-2] for row in before])
        self.assert_clock_matches()
        options = entries.get_offering_drop_options(self.plan, self.lab, 'Monday', 1)
        self.assertTrue(options['valid'], options['reason'])
        self.assertEqual((options['mode'], len(options['sessions'])), ('move', 2))
        entries.drop_course_offering(self.plan, self.lab, 'Monday', 1, options['sessions'][1]['entry_id'])
        after = self.snapshot()
        self.assertEqual({row[0] for row in before}, {row[0] for row in after})
        self.assertEqual(sum(row[3] == self.lab for row in after), 4)
        self.assert_clock_matches()
        self.engine.dispose()
        self.assertEqual(self.snapshot(), after)

    def test_grid_and_shelf_swaps_still_work_after_clock_change(self):
        self.place(self.lab, 'Sunday', 5)
        self.place(self.theory, 'Monday', 1)
        before = self.snapshot()
        schedule.save_schedule_settings(**NEW_TIMING)
        entries.move_routine_session(self.plan, 'Sunday', 5, 'Monday', 1)
        self.assertEqual({row[0] for row in self.snapshot()}, {row[0] for row in before})
        entries.drop_course_offering(self.plan, self.lab, 'Wednesday', 5)
        self.assert_clock_matches()

    def test_removed_occupied_slot_rolls_back_settings_days_and_all_entries(self):
        schedule.save_schedule_settings(**TIMING)
        self.place(self.theory, 'Sunday', 7)
        before = self.snapshot()
        with self.assertRaisesRegex(ValueError, 'slot 7'):
            schedule.save_schedule_settings(**{**TIMING, 'class_duration_minutes': 90}, working_days=['Sunday'])
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(schedule.get_schedule_settings().class_duration_minutes, 50)
        self.assertEqual(schedule.get_working_days(), list(schedule.DEFAULT_WORKING_DAYS))

    def test_new_lunch_boundary_can_pause_a_complete_lab_without_changing_its_slots(self):
        self.place(self.lab, 'Sunday', 2)
        before = self.snapshot()
        schedule.save_schedule_settings(**{**TIMING, 'lunch_start': time(11), 'lunch_end': time(11, 30)})
        self.assertEqual([r[:-2] for r in self.snapshot()],[r[:-2] for r in before])
        self.assert_clock_matches()
        with database.SessionLocal() as session:
            _,pause,la,lb = entries._timing(session)
            row = session.get(RoutineEntry,before[-1][0])
            self.assertEqual({e.id for e in entries._class_entries(session,row,pause,la,lb)},
                             {r[0] for r in before})

    def test_published_clock_is_protected_but_unaffected_day_changes_are_allowed(self):
        self.place(self.theory, 'Sunday', 1)
        routine_plan_service.publish_routine_plan(self.plan)
        before = self.snapshot()
        with self.assertRaisesRegex(ValueError, 'Return .* to Draft'):
            schedule.save_schedule_settings(**NEW_TIMING)
        self.assertEqual(self.snapshot(), before)
        self.assertIsNone(schedule.get_schedule_settings())
        schedule.save_schedule_settings(**TIMING, working_days=['Sunday', 'Friday'])
        self.assertEqual(self.snapshot(), before)
        with database.SessionLocal() as session:
            self.assertEqual(session.get(RoutinePlan, self.plan).status, 'Published')

    def test_sql_failure_rolls_back_the_clock_and_every_entry(self):
        schedule.save_schedule_settings(**TIMING)
        self.place(self.lab, 'Sunday', 5)
        before = self.snapshot()
        with self.engine.begin() as connection:
            connection.exec_driver_sql(f'''CREATE TRIGGER fail_clock BEFORE UPDATE OF end_time ON routine_entries
                WHEN NEW.id={before[-1][0]} BEGIN SELECT RAISE(ABORT, 'test failure'); END''')
        with self.assertRaises(IntegrityError):
            schedule.save_schedule_settings(**NEW_TIMING)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(schedule.get_schedule_settings().class_duration_minutes, 50)

    def test_legacy_mixed_clock_repair_keeps_every_record_and_is_idempotent(self):
        self.place(self.lab, 'Wednesday', 5)
        self.place(self.theory, 'Thursday', 1)
        self.stale_clock()
        # One class has already been moved under the newer settings.
        with database.SessionLocal() as session:
            row = session.scalar(select(RoutineEntry).where(RoutineEntry.course_offering_id == self.theory))
            row.end_time = time(9, 45)
            session.commit()
        before = self.snapshot()
        with self.assertRaisesRegex(ValueError, 'incomplete or ambiguous'):
            entries.get_offering_drop_options(self.plan, self.lab, 'Thursday', 5)
        first = repair_timing(self.db_path, 50, 10)
        self.assertTrue(Path(first['backup']).is_file())
        self.assertEqual(first['retimed_entries'], 2)
        self.assertEqual([row[:-2] for row in self.snapshot()], [row[:-2] for row in before])
        self.assert_clock_matches()
        self.assertTrue(entries.get_offering_drop_options(self.plan, self.lab, 'Thursday', 5)['valid'])
        self.assertEqual(repair_timing(self.db_path, 50, 10, backup=False)['retimed_entries'], 0)

    def test_repair_rejects_unknown_original_times_and_incomplete_blocks_without_writes(self):
        self.place(self.lab, 'Wednesday', 5)
        self.stale_clock()
        before = self.snapshot()
        with self.assertRaisesRegex(ValueError, 'previous timing'):
            repair_timing(self.db_path, 55, 10, backup=False)
        self.assertEqual(self.snapshot(), before)
        with database.SessionLocal() as session:
            session.delete(session.get(RoutineEntry, before[-1][0]))
            session.commit()
        before = self.snapshot()
        with self.assertRaisesRegex(ValueError, 'incomplete'):
            repair_timing(self.db_path, 50, 10, backup=False)
        self.assertEqual(self.snapshot(), before)

    def test_new_cross_batch_teacher_and_room_clashes_roll_back_timing_change(self):
        self.place(self.theory, 'Sunday', 1)
        other_batch = batch_service.create_batch(self.department, 'Other batch', 2025, 2025)
        semester = semester_service.create_semester(other_batch, 1, 1)
        with database.SessionLocal() as session:
            from models import CourseOffering
            course = session.get(CourseOffering, self.theory).course_id
        offering = course_offering_service.create_course_offering(semester, course, self.teacher, 1, 1)
        plan = routine_plan_service.create_routine_plan(self.department, 'Other', '2025-2026', semester)
        # A partially shifted old database must not acquire a new reservation
        # collision when its remaining old clock is synchronized.
        with database.SessionLocal() as session:
            session.add(RoutineEntry(routine_plan_id=plan, semester_id=semester, course_offering_id=offering,
                        teacher_id=self.teacher, room_id=None, day_of_week='Sunday', slot_number=1,
                        start_time=time(10), end_time=time(10, 50)))
            session.commit()
        before = self.snapshot()
        later = {**TIMING, 'day_start': time(10), 'day_end': time(18)}
        with self.assertRaisesRegex(ValueError, 'Teacher clash'):
            schedule.save_schedule_settings(**later)
        self.assertEqual(self.snapshot(), before)
        self.assertIsNone(schedule.get_schedule_settings())
        with database.SessionLocal() as session:
            from models import CourseOffering
            session.get(CourseOffering, offering).teacher_id = self.lab_teacher
            row = session.scalar(select(RoutineEntry).where(RoutineEntry.routine_plan_id == plan))
            row.teacher_id = self.lab_teacher
            row.room_id = self.room
            session.commit()
        before = self.snapshot()
        with self.assertRaisesRegex(ValueError, 'Room clash'):
            schedule.save_schedule_settings(**later)
        self.assertEqual(self.snapshot(), before)
        self.assertIsNone(schedule.get_schedule_settings())

