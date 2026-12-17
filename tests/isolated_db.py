"""Shared temporary-database isolation helpers for regression tests."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

# Redirect config paths BEFORE importing database/services so the real DB is never touched.
_BOOTSTRAP_DIR = tempfile.TemporaryDirectory(prefix="sstu_prohor_boot_")
import config  # noqa: E402

config.DATABASE_PATH = Path(_BOOTSTRAP_DIR.name) / "boot.db"
config.REMEMBER_TOKEN_PATH = Path(_BOOTSTRAP_DIR.name) / "boot.token"
config.AUTO_LOGIN_DEMO = False
# MainWindow's storage probe must use temporary storage as well as its database.
config.get_data_dir = lambda: Path(_BOOTSTRAP_DIR.name)

from sqlalchemy import create_engine, event  # noqa: E402
import database  # noqa: E402
import models  # noqa: E402
from teacher_auth import set_active_account  # noqa: E402


def _attach_fk_pragma(eng) -> None:
    @event.listens_for(eng, "connect")
    def _enable_fk(dbapi_conn, _record):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()


class IsolatedDBTestCase(unittest.TestCase):
    """Base TestCase providing a fresh temporary SQLite DB and token path per test."""

    def setUp(self) -> None:
        super().setUp()
        self._tmp_dir = tempfile.TemporaryDirectory(prefix="sstu_prohor_test_")
        self.tmp_path = Path(self._tmp_dir.name)
        self.db_path = self.tmp_path / "test.db"
        self.token_path = self.tmp_path / "session.token"

        config.DATABASE_PATH = self.db_path
        config.REMEMBER_TOKEN_PATH = self.token_path
        config.AUTO_LOGIN_DEMO = False
        database.DATABASE_PATH = self.db_path

        database.engine.dispose()
        self.engine = create_engine(f"sqlite:///{self.db_path}")
        _attach_fk_pragma(self.engine)
        database.engine = self.engine
        database.SessionLocal.configure(bind=self.engine)
        models.Base.metadata.create_all(self.engine)
        set_active_account(None)

    def tearDown(self) -> None:
        set_active_account(None)
        database.engine.dispose()
        self.engine.dispose()
        self._tmp_dir.cleanup()
        super().tearDown()
