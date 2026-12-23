"""Three cohorts sharing three rooms and teachers; temporary SQLite only."""
from tests.isolated_db import IsolatedDBTestCase

from unittest.mock import patch
from sqlalchemy import select

import auto_schedule_service as scheduler
import batch_service as batches
import course_offering_service as offerings
import course_service as courses
import database
import department_service as departments
import room_service as rooms
import routine_entry_service as entries
import routine_plan_service as plans
import semester_service as semesters
import teacher_service as teachers
from models import RoutineEntry
from teacher_auth import TeacherAuthManager, set_active_account


class TestMultiBatchScheduling(IsolatedDBTestCase):
    def setUp(self):
        super().setUp()
        self.auth = TeacherAuthManager(self.db_path)
        set_active_account(self.auth.setup_first_admin('ADM','Admin','admin@test.com','Admin1234'))
        self.dept = departments.create_department('Computing','CSE')
        self.teachers = [teachers.create_teacher(self.dept,f'Teacher {i}',f'T{i}') for i in range(3)]
        self.rooms = [rooms.create_room(None,'Shared Building',str(101+i),'Classroom') for i in range(3)]
        self.java = courses.create_course(self.dept,'CSE-2201','CSE 2201','Java',3,'Core Course','Theory','JAVA')
        self.other = courses.create_course(self.dept,'CSE-2203','CSE 2203','Systems',3,'Core Course','Theory','SYS')
        self.batches, self.semesters, self.plans, self.offerings = [],[],[],[]
        for i in range(3):
            batch = batches.create_batch(self.dept,f'Batch {i+1}',2024+i,2024+i)
            semester = semesters.create_semester(batch,1,1)
            plan = plans.create_routine_plan(self.dept,f'Routine {i+1}',f'{2024+i}-{2025+i}',semester)
            shared = offerings.create_course_offering(semester,self.java,self.teachers[0],2,1)
            other = offerings.create_course_offering(semester,self.other,self.teachers[1+(i%2)],2,1)
            self.batches.append(batch)
            self.semesters.append(semester)
            self.plans.append(plan)
            self.offerings.append((shared,other))

    def tearDown(self):
        self.auth.close()
        super().tearDown()

    def place(self, batch, offering, room, day, slot):
        return entries.place_course_offering(self.plans[batch],self.semesters[batch],
                                            self.offerings[batch][offering],self.rooms[room],day,slot)

    def snapshot(self):
        with database.SessionLocal() as session:
            return [tuple(getattr(e,k) for k in ('id','routine_plan_id','course_offering_id','teacher_id',
                                               'room_id','day_of_week','slot_number','start_time','end_time'))
                    for e in session.scalars(select(RoutineEntry).order_by(RoutineEntry.id)).all()]

    def test_three_cohorts_generate_with_real_rooms_and_no_collisions(self):
        for plan in self.plans:
            before = self.snapshot()
            result = scheduler.auto_schedule_routine_plan(plan)
            self.assertEqual((result['placed_sessions'],result['total_sessions']),(4,4),result)
            self.assertTrue(all(row in self.snapshot() for row in before))
        all_entries = [e for plan in self.plans for e in entries.get_routine_entries(plan)]
        self.assertEqual(len(all_entries),12)
        self.assertTrue(all(e.room_id in self.rooms for e in all_entries))
        for index,a in enumerate(all_entries):
            for b in all_entries[index+1:]:
                if a.day_of_week==b.day_of_week and a.start_time<b.end_time and a.end_time>b.start_time:
                    self.assertNotEqual(a.routine_plan_id,b.routine_plan_id)
                    self.assertNotEqual(a.teacher_id,b.teacher_id)
                    self.assertNotEqual(a.room_id,b.room_id)
        self.engine.dispose()
        self.assertEqual(len(self.snapshot()),12)

    def test_teacher_only_and_room_only_conflicts_across_different_cohort_sessions(self):
        self.place(0,0,0,'Sunday',1)
        before = self.snapshot()
        with self.assertRaisesRegex(ValueError,'Teacher T0'):
            self.place(1,0,1,'Sunday',1)
        with self.assertRaisesRegex(ValueError,'Room 101'):
            self.place(1,1,0,'Sunday',1)
        self.assertEqual(self.snapshot(),before)
        # Same course and time is fine with independent teacher and room.
        offerings.update_course_offering(self.offerings[2][0],self.semesters[2],self.java,self.teachers[2],2,1)
        self.place(2,0,2,'Sunday',1)
        self.assertEqual(len(self.snapshot()),2)

    def test_alternative_same_batch_plan_does_not_block_placement_moves_or_publication(self):
        alternate = plans.create_routine_plan(self.dept,'Alternative layout','2024-2025',self.semesters[0])
        entries.place_course_offering(alternate,self.semesters[0],self.offerings[0][0],self.rooms[0],'Sunday',1)
        plans.publish_routine_plan(alternate)
        entries.drop_course_offering(self.plans[0],self.offerings[0][0],'Sunday',1)
        self.place(0,0,0,'Monday',1)
        options = entries.get_offering_drop_options(self.plans[0],self.offerings[0][0],'Tuesday',1)
        self.assertTrue(options['valid'],options['reason'])
        entries.drop_course_offering(self.plans[0],self.offerings[0][0],'Tuesday',1,options['sessions'][1]['entry_id'])
        entries.move_routine_session(self.plans[0],'Tuesday',1,'Sunday',2)
        entries.move_routine_session(self.plans[0],'Sunday',1,'Sunday',2)
        self.assertEqual(len(entries.get_routine_entries(self.plans[0])),2)
        self.assertEqual(len(entries.get_routine_entries(alternate)),1)
        plans.publish_routine_plan(self.plans[0])

    def test_swap_checks_both_destinations_and_failure_keeps_both_classes(self):
        self.place(0,0,0,'Sunday',1)
        self.place(0,1,0,'Sunday',2)
        # T1 is free at slot 1 in Batch 1, but teaches Batch 3 there.
        offerings.update_course_offering(self.offerings[2][1],self.semesters[2],self.other,self.teachers[1],2,1)
        self.place(2,1,1,'Sunday',1)
        before = self.snapshot()
        with self.assertRaisesRegex(ValueError,'Teacher T1'):
            entries.move_routine_session(self.plans[0],'Sunday',1,'Sunday',2)
        self.assertEqual(self.snapshot(),before)

    def test_partial_time_overlap_is_a_conflict_even_with_different_slot_numbers(self):
        from datetime import time
        self.place(0,0,0,'Sunday',1)
        with database.SessionLocal() as session:
            entry = session.scalar(select(RoutineEntry))
            entry.slot_number = 99
            entry.start_time, entry.end_time = time(9,25),time(10,15)
            session.commit()
        before = self.snapshot()
        with self.assertRaisesRegex(ValueError,'Teacher T0'):
            self.place(1,0,1,'Sunday',2)
        self.assertEqual(self.snapshot(),before)

    def test_fill_remaining_keeps_manual_placements_and_never_duplicates_sessions(self):
        self.place(0,0,0,'Sunday',1)
        before = self.snapshot()
        result = scheduler.auto_schedule_routine_plan(self.plans[0],clear_existing=False)
        self.assertEqual((result['placed_sessions'],result['total_sessions']),(4,4))
        self.assertTrue(all(row in self.snapshot() for row in before))
        complete = self.snapshot()
        again = scheduler.auto_schedule_routine_plan(self.plans[0],clear_existing=False)
        self.assertEqual((again['placed_sessions'],again['total_sessions']),(4,4))
        self.assertEqual(self.snapshot(),complete)

    def test_teacher_gets_adjacent_classes_when_a_compact_choice_is_available(self):
        self.place(1,0,1,'Sunday',3)
        offerings.update_course_offering(self.offerings[0][0],self.semesters[0],self.java,self.teachers[0],1,1)
        offerings.delete_course_offering(self.offerings[0][1])
        with patch('auto_schedule_service.get_working_days',return_value=['Sunday']):
            result = scheduler.auto_schedule_routine_plan(self.plans[0])
        self.assertEqual(result['placed_sessions'],1)
        # Slot 2 sits immediately before this teacher's existing slot 3 class;
        # slot 1 would give an unnecessary free period between the two batches.
        self.assertEqual(entries.get_routine_entries(self.plans[0])[0].slot_number,2)

    def test_room_exhaustion_keeps_sessions_pending_instead_of_assigning_no_room(self):
        self.place(1,1,1,'Monday',1)
        # The only eligible teaching slot has all three rooms booked by Batch 1
        # layouts; Batch 2 must treat all those saved resource reservations as busy.
        for i in range(3):
            p = plans.create_routine_plan(self.dept,f'Booked room {i}','2024-2025',self.semesters[0])
            entries.place_course_offering(p,self.semesters[0],self.offerings[0][0],self.rooms[i],'Sunday',1)
        with database.SessionLocal() as session:
            slots,short_break,lunch_start,lunch_end = entries._timing(session)
        before = self.snapshot()
        with patch('auto_schedule_service.get_working_days',return_value=['Sunday']), \
             patch('auto_schedule_service._timing',return_value=(slots[:1],short_break,lunch_start,lunch_end)):
            result = scheduler.auto_schedule_routine_plan(self.plans[1])
        self.assertEqual(result['placed_sessions'],0)
        self.assertFalse(result['success'])
        self.assertEqual(len(result['unassigned']),4)
        self.assertIn('left unchanged',result['message'])
        self.assertEqual(self.snapshot(),before)

    def test_publish_checks_teacher_clashes_between_different_admission_sessions(self):
        self.place(0,0,0,'Sunday',1)
        self.place(1,0,1,'Monday',1)
        plans.publish_routine_plan(self.plans[0])
        # Emulate a legacy conflict that predates authoritative placement checks.
        with database.SessionLocal() as session:
            entry = session.scalar(select(RoutineEntry).where(RoutineEntry.routine_plan_id==self.plans[1]))
            entry.day_of_week='Sunday'
            session.commit()
        before = self.snapshot()
        with self.assertRaisesRegex(ValueError,'Teacher T0'):
            plans.publish_routine_plan(self.plans[1])
        self.assertEqual(self.snapshot(),before)
