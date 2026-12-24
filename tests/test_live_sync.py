"""Commit-driven and native file-driven sync with polling disabled."""
from tests.isolated_db import IsolatedDBTestCase

import sqlite3
import subprocess
import sys
from threading import Thread

from PySide6.QtCore import QCoreApplication, QEvent, QThread
from PySide6.QtTest import QSignalSpy, QTest
from PySide6.QtWidgets import QApplication
from sqlalchemy import create_engine, inspect, text

import database
from data_sync import AcademicDataWatcher
from models import Department


class TestLiveSync(IsolatedDBTestCase):
    def setUp(self):
        super().setUp()
        self.app = QApplication.instance() or QApplication([])
        with self.engine.begin() as connection:
            database.migrate_academic_change_tracking(connection, inspect(connection))
        with database.SessionLocal() as session:
            row = Department(name='Computing', code='CSE')
            session.add(row)
            session.commit()
            self.department = row.id
        self.watchers = []

    def tearDown(self):
        for watcher in self.watchers:
            watcher.close()
            watcher.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        super().tearDown()

    def watcher(self, *, file_events=True, path=None):
        watcher = AcademicDataWatcher(database_path=path or self.db_path, interval=60000)
        watcher.timer.stop()
        watcher._files.blockSignals(not file_events)
        self.watchers.append(watcher)
        return watcher

    def wait_change(self, spy):
        for _ in range(100):
            if spy.count():
                return
            QTest.qWait(10)
        self.fail('No commit/file notification arrived with fallback polling disabled.')

    def update(self, name):
        with database.SessionLocal() as session:
            session.get(Department, self.department).name = name
            session.commit()

    def test_one_commit_notifies_every_watcher_without_polling_or_file_events(self):
        watchers = [self.watcher(file_events=False) for _ in range(2)]
        spies = [QSignalSpy(watcher.changed) for watcher in watchers]
        self.update('New name')
        for spy in spies:
            self.wait_change(spy)
            self.assertEqual(spy.count(), 1)

    def test_worker_commit_is_delivered_on_the_gui_thread(self):
        watcher = self.watcher(file_events=False)
        spy = QSignalSpy(watcher.changed)
        threads = []
        watcher.changed.connect(lambda: threads.append(QThread.currentThread()))
        worker = Thread(target=self.update, args=('From worker',))
        worker.start()
        worker.join(timeout=3)
        self.assertFalse(worker.is_alive())
        self.wait_change(spy)
        self.assertEqual(threads, [self.app.thread()])

    def test_department_scope_changes_are_seen_without_an_academic_revision_change(self):
        from models import DepartmentScheduleConfig
        watcher = self.watcher(file_events=False)
        spy = QSignalSpy(watcher.changed)
        previous_revision = watcher.capture_token()[2]
        with database.SessionLocal() as session:
            session.add(DepartmentScheduleConfig(department_id=self.department,
                                                  academic_session='2026-2027'))
            session.commit()
        self.wait_change(spy)
        self.assertEqual(watcher.capture_token()[2], previous_revision)

    def test_rollbacks_savepoints_and_read_only_commits_do_not_refresh(self):
        watcher = self.watcher(file_events=False)
        spy = QSignalSpy(watcher.changed)
        with database.SessionLocal() as session:
            session.execute(text('BEGIN IMMEDIATE'))
            with session.begin_nested():
                session.get(Department, self.department).name = 'Uncommitted'
            QTest.qWait(30)
            self.assertEqual(spy.count(), 0)
            session.rollback()
        with database.SessionLocal() as session:
            session.get(Department, self.department)
            session.commit()
        QTest.qWait(30)
        self.assertEqual(spy.count(), 0)

    def test_external_process_commit_is_detected_without_polling(self):
        watcher = self.watcher()
        spy = QSignalSpy(watcher.changed)
        script = ('import sqlite3,sys; c=sqlite3.connect(sys.argv[1]); '
                  'c.execute("UPDATE departments SET name=?", ("External process",)); '
                  'c.commit(); c.close()')
        subprocess.run([sys.executable, '-B', '-c', script, str(self.db_path)],
                       check=True, capture_output=True, timeout=5)
        self.wait_change(spy)
        self.assertEqual(spy.count(), 1)

    def test_wal_commits_are_detected_before_checkpoint_without_polling(self):
        with sqlite3.connect(self.db_path) as connection:
            connection.execute('PRAGMA journal_mode=WAL')
        connection = sqlite3.connect(self.db_path)
        self.addCleanup(connection.close)
        watcher = self.watcher()
        spy = QSignalSpy(watcher.changed)
        for name in ('First WAL commit', 'Second WAL commit'):
            before = spy.count()
            connection.execute('UPDATE departments SET name=?', (name,))
            connection.commit()
            for _ in range(100):
                if spy.count() > before:
                    break
                QTest.qWait(10)
            self.assertEqual(spy.count(), before + 1)

    def test_uncommitted_external_writes_never_refresh(self):
        watcher = self.watcher()
        spy = QSignalSpy(watcher.changed)
        with sqlite3.connect(self.db_path) as connection:
            connection.execute('UPDATE departments SET name=?', ('Uncommitted',))
            QTest.qWait(50)
            self.assertEqual(spy.count(), 0)
            connection.rollback()
        QTest.qWait(30)
        self.assertEqual(spy.count(), 0)

    def test_local_acknowledgement_coalesces_commit_and_file_notifications(self):
        watcher = self.watcher()
        spy = QSignalSpy(watcher.changed)
        self.update('Already refreshed locally')
        watcher.acknowledge(watcher.capture_token())
        QTest.qWait(50)
        self.assertEqual(spy.count(), 0)

    def test_other_database_commits_and_closed_watchers_are_ignored(self):
        watcher = self.watcher(file_events=False)
        spy = QSignalSpy(watcher.changed)
        other = create_engine(f'sqlite:///{self.tmp_path / "other.db"}')
        try:
            from models import Base
            Base.metadata.create_all(other)
            with database.SessionLocal(bind=other) as session:
                session.add(Department(name='Another database', code='OTHER'))
                session.commit()
            QTest.qWait(30)
            self.assertEqual(spy.count(), 0)
        finally:
            other.dispose()
        watcher.close()
        self.update('After close')
        watcher.poll()
        QTest.qWait(30)
        self.assertEqual(spy.count(), 0)
        self.assertFalse(watcher._files.files())
        self.assertFalse(watcher._files.directories())
