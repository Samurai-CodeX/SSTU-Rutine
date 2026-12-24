"""Preserve native browsing state while existing views reload saved records."""
import sqlite3
import weakref
from pathlib import Path
from PySide6.QtCore import QFileSystemWatcher, QItemSelectionModel, QObject, QTimer, Qt, Signal
from PySide6.QtWidgets import QAbstractScrollArea, QTableWidget


class AcademicDataWatcher(QObject):
    """Observe commits and file events without reading uncommitted changes."""
    changed = Signal()
    _committed = Signal(str)

    def __init__(self, parent=None, *, database_path=None, interval=250):
        super().__init__(parent)
        if database_path is None:
            from config import DATABASE_PATH
            database_path = DATABASE_PATH
        self.path = Path(database_path).resolve()
        self._connection = None
        self._identity = None
        self._closed = False
        self._last_token = self.capture_token()
        self._change_timer = QTimer(self)
        self._change_timer.setSingleShot(True)
        self._change_timer.timeout.connect(self.poll)
        self._files = QFileSystemWatcher(self)
        self._files.fileChanged.connect(self._queue_poll)
        self._files.directoryChanged.connect(self._queue_poll)
        self._refresh_file_watches()
        self._committed.connect(self._on_committed, Qt.ConnectionType.QueuedConnection)
        # A worker may commit on another thread. Emit only a queued signal here;
        # SQLite reads and all view updates stay on this watcher's Qt thread.
        from sqlalchemy import event
        from database import SessionLocal
        reference = weakref.ref(self)

        def committed(session):
            watcher = reference()
            if watcher is None or watcher._closed or session.in_nested_transaction():
                return
            bind = session.get_bind()
            url = bind.engine.url
            if url.get_backend_name() == 'sqlite' and url.database not in (None, ':memory:'):
                watcher._committed.emit(url.database)

        event.listen(SessionLocal, 'after_commit', committed)
        self._unsubscribe = weakref.finalize(self, event.remove, SessionLocal, 'after_commit', committed)
        unsubscribe = self._unsubscribe
        self.destroyed.connect(lambda *_: unsubscribe())
        self.timer = QTimer(self)
        self.timer.setInterval(interval)
        self.timer.timeout.connect(self.poll)
        self.timer.start()

    def _on_committed(self, database_path):
        if Path(database_path).resolve() == self.path:
            self._queue_poll()

    def _queue_poll(self):
        if not self._closed and not self._change_timer.isActive():
            self._change_timer.start(0)

    def _refresh_file_watches(self):
        paths = {str(path) for path in (self.path.parent, self.path, Path(str(self.path) + '-wal'))
                 if path.exists()}
        watched = set(self._files.files()) | set(self._files.directories())
        if watched - paths:
            self._files.removePaths(sorted(watched - paths))
        if paths - watched:
            self._files.addPaths(sorted(paths - watched))

    def capture_token(self):
        if self._closed:
            return None
        try:
            stat = self.path.stat()
            identity = (stat.st_dev,stat.st_ino)
            if self._connection is None or identity != self._identity:
                if self._connection is not None:
                    self._connection.close()
                self._connection = sqlite3.connect(self.path.as_uri()+'?mode=ro',uri=True,
                                                   timeout=.05,isolation_level=None)
                self._identity = identity
            try:
                row = self._connection.execute('SELECT revision FROM app_data_revision WHERE id=1').fetchone()
                if row is not None:
                    version = self._connection.execute('PRAGMA data_version').fetchone()[0]
                    return identity, 'academic', row[0], version
            except sqlite3.OperationalError:
                pass  # Backups from an older version still get read-only detection.
            return identity, 'legacy', self._connection.execute('PRAGMA data_version').fetchone()[0]
        except (OSError,sqlite3.Error):
            return None

    def acknowledge(self, token):
        if token is not None:
            self._last_token = token

    def poll(self):
        if self._closed:
            return
        self._refresh_file_watches()
        token = self.capture_token()
        if token is not None and token != self._last_token:
            self._last_token = token
            self.changed.emit()

    def close(self):
        self._closed = True
        self.timer.stop()
        self._change_timer.stop()
        self._unsubscribe()
        paths = self._files.files() + self._files.directories()
        if paths:
            self._files.removePaths(paths)
        if self._connection is not None:
            self._connection.close()
            self._connection = None


def capture_view_state(root):
    scrollbars = [(bar, bar.value()) for area in root.findChildren(QAbstractScrollArea)
                  for bar in (area.horizontalScrollBar(), area.verticalScrollBar())]
    tables = []
    for table in root.findChildren(QTableWidget):
        def key(row, view=table):
            item = view.item(row, 0) if row >= 0 else None
            return item.text() if item and item.text().isdecimal() else None
        current = key(table.currentRow())
        selected = {key(index.row()) for index in table.selectionModel().selectedRows()}
        selected.discard(None)
        records = any(key(row) is not None for row in range(table.rowCount()))
        tables.append((table, records, current, selected, table.currentRow(), table.currentColumn()))

    def restore():
        for table, records, current, selected, row, column in tables:
            try:
                if records:
                    table.clearSelection()
                    table.setCurrentCell(-1, -1)
                    for index in range(table.rowCount()):
                        if table.isRowHidden(index):
                            continue
                        item = table.item(index, 0)
                        if item and item.text() == current:
                            table.setCurrentCell(index, column, QItemSelectionModel.SelectionFlag.NoUpdate)
                        if item and item.text() in selected:
                            table.selectionModel().select(table.model().index(index, 0),
                                QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows)
                elif 0 <= row < table.rowCount() and 0 <= column < table.columnCount():
                    table.setCurrentCell(row, column)
            except RuntimeError:
                pass  # A closed temporary dialog may already have been deleted.
        for bar, value in scrollbars:
            try:
                bar.setValue(value)
            except RuntimeError:
                pass
    return restore
