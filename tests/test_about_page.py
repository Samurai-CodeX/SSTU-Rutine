"""About navigation, footer metadata, and bundled history without real DB access."""
from tests.isolated_db import IsolatedDBTestCase

import json
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import patch

from PySide6.QtCore import QCoreApplication, QEvent, Qt
from PySide6.QtGui import QColor, QFont, QImage
from PySide6.QtWidgets import QApplication, QLabel, QScrollArea, QWidget

import app_metadata
from about_page import AboutPage
from config import BASE_DIR
from firstWindow import MainWindow
from responsive_ui import install_responsive_ui
from styles import APP_STYLE
from teacher_auth import TeacherAuthManager, set_active_account
from teacher_auth_page import TeacherAuthPage


class TestAboutPage(IsolatedDBTestCase):
    def setUp(self):
        super().setUp()
        self.app = QApplication.instance() or QApplication([])
        self.font = QFont(self.app.font())
        self.qt_version = self.app.applicationVersion()
        self.app.setStyleSheet(APP_STYLE)
        install_responsive_ui()
        self.auth = TeacherAuthManager(self.db_path)
        self.admin = self.auth.setup_first_admin("ADM", "Admin", "admin@test.com", "Admin1234")
        self.windows = []

    def tearDown(self):
        for window in self.windows:
            window.close()
            window.deleteLater()
        self.app.setFont(self.font)
        self.app.setApplicationVersion(self.qt_version)
        self.settle()
        self.auth.close()
        super().tearDown()

    def settle(self):
        for window in self.windows:
            for name in ("_sidebar_anim", "_page_anim"):
                animation = getattr(window, name, None)
                if animation is not None:
                    animation.setCurrentTime(animation.duration())
        for _ in range(4):
            self.app.processEvents()
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def window(self):
        auth_page = TeacherAuthPage(self.db_path, auto_login_demo=False, session_token_path=self.token_path)
        with patch("firstWindow.create_teacher_auth_page", return_value=auth_page):
            window = MainWindow()
        self.windows.append(window)
        window.show()
        self.settle()
        return window

    def history(self, records):
        path = self.tmp_path / "release_history.json"
        path.write_text(json.dumps({"releases": records}), encoding="utf-8")
        return path

    def test_public_navigation_footer_exact_text_and_avatar_survive_collapse(self):
        window = self.window()
        window.toggle_sidebar()
        self.settle()
        button = window.nav_group.button(window.about_page_id)
        self.assertTrue(button.isVisible())
        button.click()
        self.settle()
        self.assertEqual(window.pages.currentIndex(), window.about_page_id)
        self.assertEqual(window._sidebar_credit.text(), app_metadata.DEVELOPER_CREDIT)
        self.assertEqual(window._sidebar_version.text(), f"© {app_metadata.current_year()} · v{app_metadata.APP_VERSION}")
        self.assertEqual(window.about_page.version_badge.text(), f"v{app_metadata.APP_VERSION}")
        window.teacher_auth_page._set_active_session(self.auth.login("ADM", "Admin1234"))
        avatar = window.sidebar_avatar
        image = QImage(16, 16, QImage.Format.Format_ARGB32)
        image.fill(QColor("#6860F5"))
        window._sync_profile_image(image)
        window.toggle_sidebar()
        self.settle()
        self.assertIs(window.sidebar_avatar, avatar)
        self.assertTrue(avatar.isVisible())
        self.assertEqual(avatar.image.pixelColor(0, 0), QColor("#6860F5"))
        self.assertFalse(window._sidebar_credit.isVisible())
        self.assertFalse(window._sidebar_version.isVisible())
        self.assertTrue(window._sidebar_compact_footer.isVisible())
        self.assertEqual(window._sidebar_compact_footer.toolTip(), app_metadata.footer_text())
        self.assertFalse(button.icon().isNull())
        self.assertEqual(button.text(), "")
        window.toggle_sidebar()
        self.settle()
        self.assertTrue(window._sidebar_credit.isVisible())
        self.assertEqual(button.text(), "About")
        self.assertEqual(window._sidebar_footer.geometry().bottom(), window.sidebar.height() - 1)
        footer_labels = " ".join(label.text() for label in window._sidebar_footer.findChildren(QLabel))
        self.assertNotIn("Phase", footer_labels)
        self.assertNotIn("Version history", footer_labels)

    def test_about_is_available_to_teachers_and_does_not_unlock_admin_pages(self):
        self.auth.register("T1", "Teacher", "teacher@test.com", "Teacher1234")
        window = self.window()
        window.teacher_auth_page._set_active_session(self.auth.login("T1", "Teacher1234"))
        window.nav_group.button(window.about_page_id).click()
        self.settle()
        self.assertEqual(window.pages.currentIndex(), window.about_page_id)
        self.assertFalse(window.nav_group.button(1).isVisible())
        self.assertFalse(window.nav_group.button(2).isVisible())
        window.teacher_auth_page._handle_logout()
        self.assertTrue(window.nav_group.button(window.about_page_id).isVisible())
        self.assertEqual(window.pages.currentIndex(), window.about_page_id)

    def test_canonical_version_and_year_update_every_display_on_new_window(self):
        with patch.object(app_metadata, "APP_VERSION", "2.7.0"), patch.object(app_metadata, "current_year", return_value=2031):
            window = self.window()
            self.assertEqual(window._sidebar_version.text(), "© 2031 · v2.7.0")
            self.assertEqual(window.about_page.version_badge.text(), "v2.7.0")
            self.assertEqual(window.about_page.copyright_label.text(), "© 2031 CodeNoir")
            self.assertEqual(window.about_page.credit_label.text(), "Designed & Developed by CodeNoir")
            self.assertEqual(self.app.applicationVersion(), "2.7.0")
            current = next(card for card in window.about_page.release_cards if card.is_current)
            self.assertTrue(current.toggle.isChecked())
            self.assertFalse(current.notes.isHidden())

    def test_history_numeric_order_dates_current_expansion_and_toggle(self):
        path = self.history([
            {"version":"1.2", "date":"2020-01-02", "notes":["Fixture older notes."]},
            {"version":app_metadata.APP_VERSION, "date":None, "notes":["Fixture current notes."]},
            {"version":"1.10", "date":"2020-02-02", "notes":["Fixture newer notes."]},
            {"version":"2.0.0-beta1", "date":None, "notes":["Fixture prerelease."]},
            {"version":"2.0.0", "date":"2020-03-02", "notes":["Fixture release."]},
        ])
        records = app_metadata.load_release_history(path)
        self.assertEqual([record["version"] for record in records], ["2.0.0", "2.0.0-beta1", "1.10", "1.2", app_metadata.APP_VERSION])
        self.assertEqual(records[0]["date"], "2020-03-02")
        page = AboutPage(path)
        self.windows.append(page)
        for card in page.release_cards:
            self.assertEqual(card.toggle.isChecked(), card.is_current)
            self.assertEqual(card.notes.isHidden(), not card.is_current)
        current = next(card for card in page.release_cards if card.is_current)
        current.toggle.click()
        self.assertTrue(current.notes.isHidden())
        other = page.release_cards[0]
        other.toggle.click()
        self.assertFalse(other.notes.isHidden())

    def test_missing_invalid_and_empty_history_use_exact_fallback(self):
        missing = self.tmp_path / "missing.json"
        malformed = self.tmp_path / "malformed.json"
        malformed.write_text("{", encoding="utf-8")
        for path in (missing, malformed, self.history([])):
            with self.subTest(path=path):
                page = AboutPage(path)
                self.windows.append(page)
                self.assertEqual(len(page.release_cards), 1)
                card = page.release_cards[0]
                self.assertIsNone(card.record["date"])
                self.assertEqual([label.text() for label in card.notes.findChildren(QLabel)], [app_metadata.NO_RELEASE_NOTES])
        path = self.history([{"version":app_metadata.APP_VERSION, "date":"not-a-date", "notes":None}])
        record = app_metadata.load_release_history(path)[0]
        self.assertIsNone(record["date"])
        self.assertEqual(record["notes"], [])

    def test_narrow_layout_scrolling_and_footer_remain_reachable_with_large_fonts(self):
        window = self.window()
        window.toggle_sidebar()
        self.settle()
        window.teacher_auth_page._set_active_session(self.auth.login("ADM", "Admin1234"))
        window._navigate_to(window.about_page_id)
        for scale in (1, 1.5):
            font = QFont(self.font)
            font.setPointSizeF(self.font.pointSizeF() * scale)
            self.app.setFont(font)
            for width, height in ((800, 600), (1024, 768), (1280, 720), (1440, 900)):
                with self.subTest(scale=scale, size=(width, height)):
                    window.resize(width, height)
                    self.settle()
                    footer = window._sidebar_footer
                    self.assertEqual(footer.geometry().bottom(), window.sidebar.height() - 1)
                    self.assertTrue(footer.rect().contains(window._sidebar_credit.geometry()))
                    self.assertTrue(footer.rect().contains(window._sidebar_version.geometry()))
                    scroll = window.pages.currentWidget()
                    self.assertIsInstance(scroll, QScrollArea)
                    self.assertEqual(scroll.horizontalScrollBar().maximum(), 0)
                    self.assertGreater(scroll.verticalScrollBar().maximum(), 0)
                    scroll.verticalScrollBar().setValue(scroll.verticalScrollBar().maximum())
                    self.settle()
                    current = next(card for card in window.about_page.release_cards if card.is_current)
                    position = current.notes.mapTo(scroll.viewport(), current.notes.rect().center())
                    self.assertTrue(scroll.viewport().rect().contains(position))
                    for label in window.about_page.findChildren(QLabel):
                        parent = label.parentWidget()
                        self.assertGreaterEqual(label.geometry().left(), 0)
                        self.assertLessEqual(label.geometry().right(), parent.width())

    def test_build_spec_bundles_history_and_uses_canonical_bundle_version(self):
        calls = {}

        def build_step(name):
            def capture(*args, **kwargs):
                calls[name] = kwargs
                return SimpleNamespace(pure=[], scripts=[], binaries=[], datas=[])
            return capture

        scope = {"SPECPATH": str(BASE_DIR)}
        scope.update({name: build_step(name) for name in ("Analysis", "PYZ", "EXE", "COLLECT", "BUNDLE")})
        spec = BASE_DIR / "SSTU Prohor.spec"
        with patch.object(sys, "path", list(sys.path)):
            exec(compile(spec.read_text(), str(spec), "exec"), scope)
        self.assertIn((app_metadata.HISTORY_FILENAME, "."), calls["Analysis"]["datas"])
        self.assertTrue((BASE_DIR / app_metadata.HISTORY_FILENAME).is_file())
        self.assertEqual(calls["BUNDLE"]["version"], app_metadata.APP_VERSION)
        self.assertEqual(calls["BUNDLE"]["info_plist"]["CFBundleShortVersionString"], app_metadata.APP_VERSION)
        bundled = self.tmp_path / "bundle"
        bundled.mkdir()
        (bundled / app_metadata.HISTORY_FILENAME).write_text(json.dumps({"releases":[{
            "version":app_metadata.APP_VERSION, "date":None, "notes":["Bundled fixture notes."]
        }]}), encoding="utf-8")
        with patch("about_page.BASE_DIR", bundled):
            page = AboutPage()
            self.windows.append(page)
            self.assertEqual(page.release_cards[0].record["notes"], ["Bundled fixture notes."])
