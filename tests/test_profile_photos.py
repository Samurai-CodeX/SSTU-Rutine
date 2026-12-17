"""Profile-photo migration, authorization, image processing, and UI regression tests."""

from tests.isolated_db import IsolatedDBTestCase

import sqlite3
import struct
import zlib
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from PySide6.QtCore import QBuffer, QCoreApplication, QEvent, QIODevice, QPoint, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QScrollArea

import database
from firstWindow import MainWindow
from profile_images import (
    MAX_IMAGE_BYTES, ImageValidationError, decode_profile_image, encode_profile_png,
    load_profile_image, normalize_profile_image,
)
from profile_photo_widgets import CircularAvatar, ProfilePhotoCropDialog
from responsive_ui import install_responsive_ui
from styles import APP_STYLE
from teacher_auth import (
    AuthenticationError, TeacherAuthManager, ValidationError, hash_password,
    save_remembered_token, set_active_account,
)
from teacher_auth_page import TeacherAuthPage


def image_bytes(color="red", size=(800, 600), format="PNG", metadata=False):
    image = QImage(*size, QImage.Format.Format_RGB32)
    image.fill(QColor(color))
    if metadata:
        image.setText("Author", "Private original image metadata")
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    assert image.save(buffer, format)
    return bytes(buffer.data())


class TestProfilePhotos(IsolatedDBTestCase):
    def setUp(self):
        super().setUp()
        self.app = QApplication.instance() or QApplication([])
        self.font = QFont(self.app.font())
        self.app.setStyleSheet(APP_STYLE)
        install_responsive_ui()
        self.widgets = []

    def tearDown(self):
        for widget in self.widgets:
            widget.close()
            widget.deleteLater()
        self.app.setFont(self.font)
        self.settle()
        super().tearDown()

    def settle(self):
        for _ in range(4):
            self.app.processEvents()
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def accounts(self):
        auth = TeacherAuthManager(self.db_path)
        admin = auth.setup_first_admin("ADM", "Admin One", "admin@test.com", "Admin1234")
        teacher = auth.register("T1", "Teacher One", "teacher@test.com", "Teacher1234")
        return auth, admin, teacher, auth.login("ADM", "Admin1234"), auth.login("T1", "Teacher1234")

    def test_legacy_migration_and_reruns_keep_accounts_working(self):
        password_hash = hash_password("Legacy1234")
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""CREATE TABLE teacher_accounts (
                id INTEGER PRIMARY KEY, teacher_code TEXT UNIQUE NOT NULL,
                name TEXT NOT NULL, email TEXT UNIQUE NOT NULL,
                department_code TEXT NOT NULL DEFAULT '', designation TEXT NOT NULL DEFAULT '',
                password_hash TEXT NOT NULL, is_active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL, last_login_at TEXT)""")
            conn.execute("""INSERT INTO teacher_accounts
                (teacher_code, name, email, password_hash, created_at) VALUES (?, ?, ?, ?, ?)""",
                ("OLD", "Existing Teacher", "old@test.com", password_hash, datetime.now(timezone.utc).isoformat()))
        # Exercise the application's SQLAlchemy migration entry point as well as auth startup.
        database.migrate_database()
        database.migrate_database()
        for _ in range(2):
            auth = TeacherAuthManager(self.db_path)
            session = auth.login("OLD", "Legacy1234")
            self.assertIsNone(auth.get_profile_image(session.token))
            self.assertEqual(session.teacher.name, "Existing Teacher")
        with sqlite3.connect(self.db_path) as conn:
            columns = [row[1] for row in conn.execute("PRAGMA table_info(teacher_accounts)")]
            self.assertEqual(columns.count("profile_image"), 1)
            self.assertEqual(conn.execute("SELECT password_hash FROM teacher_accounts").fetchone()[0], password_hash)

    def test_upload_change_remove_persistence_and_account_isolation(self):
        auth, admin, teacher, first, second = self.accounts()
        self.assertIsNone(auth.get_profile_image(first.token))
        # Even a different global active account cannot change token-derived ownership.
        set_active_account(teacher)
        auth.update_profile_image(first.token, image_bytes("red", metadata=True))
        original = auth.get_profile_image(first.token)
        self.assertTrue(original.startswith(b"\x89PNG"))
        decoded = decode_profile_image(original)
        self.assertEqual(decoded.size().toTuple(), (512, 512))
        self.assertEqual(decoded.textKeys(), [])
        self.assertNotIn(b"Private original image metadata", original)
        self.assertIsNone(auth.get_profile_image(second.token))
        auth.update_profile_image(second.token, image_bytes("blue", format="JPEG"))
        auth.update_profile_image(first.token, image_bytes("green"))
        saved = auth.get_profile_image(first.token)
        self.assertEqual(decode_profile_image(saved).pixelColor(200, 200), QColor("green"))
        self.assertGreater(decode_profile_image(auth.get_profile_image(second.token)).pixelColor(200, 200).blue(), 245)
        with sqlite3.connect(self.db_path) as conn:
            self.assertEqual(conn.execute("SELECT typeof(profile_image) FROM teacher_accounts WHERE id=?", (admin.id,)).fetchone()[0], "blob")
        auth.close()
        reopened = TeacherAuthManager(self.db_path)
        fresh = reopened.login("ADM", "Admin1234")
        self.assertEqual(reopened.get_profile_image(fresh.token), saved)
        reopened.logout(fresh.token)
        fresh = reopened.login("ADM", "Admin1234")
        self.assertEqual(reopened.get_profile_image(fresh.token), saved)
        reopened.remove_profile_image(fresh.token)
        reopened.remove_profile_image(fresh.token)
        self.assertIsNone(reopened.get_profile_image(fresh.token))
        self.assertIsNotNone(reopened.get_profile_image(second.token))

    def test_validation_failure_expiry_and_revocation_preserve_blob(self):
        auth, admin, _, session, _ = self.accounts()
        auth.update_profile_image(session.token, image_bytes())
        original = auth.get_profile_image(session.token)
        for invalid in (b"not an image", image_bytes(format="BMP"), b"x" * (MAX_IMAGE_BYTES + 1)):
            with self.assertRaises(ValidationError):
                auth.update_profile_image(session.token, invalid)
            self.assertEqual(auth.get_profile_image(session.token), original)
        for token in (None, admin.id, "", "invalid' OR 1=1 --"):
            for method, args in ((auth.get_profile_image, (token,)),
                                 (auth.remove_profile_image, (token,)),
                                 (auth.update_profile_image, (token, image_bytes()))):
                with self.assertRaises(AuthenticationError):
                    method(*args)
        # Revocation while the image is being decoded must prevent the final write.
        def revoke_during_decode(data):
            normalized = normalize_profile_image(data)
            auth.logout(session.token)
            return normalized
        with patch("profile_images.normalize_profile_image", side_effect=revoke_during_decode):
            with self.assertRaises(AuthenticationError):
                auth.update_profile_image(session.token, image_bytes("blue"))
        valid = auth.login("ADM", "Admin1234")
        self.assertEqual(auth.get_profile_image(valid.token), original)
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("UPDATE teacher_sessions SET expires_at=? WHERE token=?",
                         ((datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat(), valid.token))
        for method, args in ((auth.get_profile_image, (valid.token,)),
                             (auth.remove_profile_image, (valid.token,)),
                             (auth.update_profile_image, (valid.token, image_bytes()))):
            with self.assertRaises(AuthenticationError):
                method(*args)
        valid = auth.login("ADM", "Admin1234")
        auth.deactivate_account(admin.id)
        with self.assertRaises(AuthenticationError):
            auth.get_profile_image(valid.token)

    def test_normal_queries_exclude_images_and_backups_include_them(self):
        auth, admin, _, session, _ = self.accounts()
        auth.update_profile_image(session.token, image_bytes())
        saved = auth.get_profile_image(session.token)
        connect = auth._connect
        def without_blob_reads():
            conn = connect()
            conn.set_authorizer(lambda action, table, column, *_:
                sqlite3.SQLITE_DENY if action == sqlite3.SQLITE_READ and table == "teacher_accounts"
                and column == "profile_image" else sqlite3.SQLITE_OK)
            return conn
        with patch.object(auth, "_connect", side_effect=without_blob_reads):
            auth.login("ADM", "Admin1234")
            auth.get_session(session.token)
            self.assertFalse(hasattr(auth.get_teacher(admin.id), "profile_image"))
            updated = auth.update_profile(admin.id, "ADM", "Updated Admin", "admin@test.com")
            auth.change_password(admin.id, "Admin1234", "Changed1234")
        session = auth.login("ADM", "Changed1234")
        self.assertEqual(auth.get_profile_image(session.token), saved)
        set_active_account(updated)
        backup = self.tmp_path / "photos-backup.db"
        database.backup_database(backup, source_path=self.db_path)
        with sqlite3.connect(backup) as conn:
            self.assertEqual(conn.execute("SELECT profile_image FROM teacher_accounts WHERE id=?", (admin.id,)).fetchone()[0], saved)
        auth.remove_profile_image(session.token)
        database.restore_database(backup, target_path=self.db_path, auth_manager=auth)
        self.assertIsNone(auth.get_session(session.token))
        self.assertEqual(auth.get_profile_image(auth.login("ADM", "Changed1234").token), saved)

    def test_decoding_limits_orientation_and_crop_metadata(self):
        path = self.tmp_path / "selected.jpg"
        path.write_bytes(image_bytes("red", size=(80, 40), format="JPEG"))
        # Standard EXIF orientation=6 (90 degrees clockwise), using no extra dependencies.
        exif = (b"Exif\x00\x00II\x2a\x00\x08\x00\x00\x00\x01\x00"
                + struct.pack("<HHI", 0x0112, 3, 1) + struct.pack("<H", 6) + b"\x00" * 6)
        jpeg = path.read_bytes()
        path.write_bytes(jpeg[:2] + b"\xff\xe1" + struct.pack(">H", len(exif) + 2) + exif + jpeg[2:])
        self.assertEqual(load_profile_image(path).size().toTuple(), (40, 80))
        path.write_bytes(b"fake image")
        with self.assertRaises(ImageValidationError):
            load_profile_image(path)
        path.write_bytes(b"x" * (MAX_IMAGE_BYTES + 1))
        with self.assertRaisesRegex(ImageValidationError, "5 MB"):
            load_profile_image(path)
        for width, height in ((8193, 1), (5000, 4000)):
            data = bytearray(image_bytes(size=(1, 1)))
            data[16:24] = struct.pack(">II", width, height)
            data[29:33] = struct.pack(">I", zlib.crc32(data[12:29]))
            with self.assertRaisesRegex(ImageValidationError, "too large"):
                decode_profile_image(data)
        image = QImage(80, 40, QImage.Format.Format_RGB32)
        image.fill(QColor("blue"))
        for x in range(40):
            for y in range(40):
                image.setPixelColor(x, y, QColor("red"))
        crop = decode_profile_image(encode_profile_png(image, QRectF(0, 0, 40, 40)))
        self.assertEqual(crop.pixelColor(400, 400), QColor("red"))
        with self.assertRaises(ImageValidationError):
            encode_profile_png(image, QRectF(-1, 0, 40, 40))

    def make_window(self, auth):
        page = TeacherAuthPage(db_path=self.db_path, auto_login_demo=False, session_token_path=self.token_path)
        with patch("firstWindow.create_teacher_auth_page", return_value=page):
            win = MainWindow()
        self.widgets.append(win)
        win.show()
        self.settle()
        return win, page

    def test_ui_upload_change_cancel_remove_refreshes_all_avatars(self):
        auth, _, _, session, _ = self.accounts()
        win, page = self.make_window(auth)
        page._set_active_session(session)
        win._navigate_to(4)
        page.edit_name.setText("Unsaved profile input")
        path = self.tmp_path / "chosen.png"
        path.write_bytes(image_bytes("red"))
        avatars = (page.avatar_badge, page.photo_avatar, win.overview_page.dash_avatar, win.sidebar_avatar)
        def accept_crop(dialog):
            dialog.zoom_slider.setValue(150)
            dialog.accept()
            return QDialog.DialogCode.Accepted
        with patch("teacher_auth_page.QFileDialog.getOpenFileName", return_value=(str(path), "")), \
             patch.object(ProfilePhotoCropDialog, "exec", new=accept_crop):
            page.upload_photo_btn.click()
        saved = auth.get_profile_image(session.token)
        self.assertTrue(page.remove_photo_btn.isEnabled())
        self.assertEqual(page.upload_photo_btn.text(), "Change Photo")
        for avatar in avatars:
            self.assertEqual(avatar.image.pixelColor(100, 100), QColor("red"))
        self.assertEqual(page.edit_name.text(), "Unsaved profile input")
        with patch("teacher_auth_page.QFileDialog.getOpenFileName", return_value=("", "")):
            page.upload_photo_btn.click()
        with patch("teacher_auth_page.QFileDialog.getOpenFileName", return_value=(str(path), "")), \
             patch.object(ProfilePhotoCropDialog, "exec", return_value=QDialog.DialogCode.Rejected):
            page.upload_photo_btn.click()
        self.assertEqual(auth.get_profile_image(session.token), saved)
        path.write_bytes(b"invalid PNG")
        with patch("teacher_auth_page.QFileDialog.getOpenFileName", return_value=(str(path), "")):
            page.upload_photo_btn.click()
        self.assertTrue(page.photo_banner.isVisible())
        self.assertEqual(auth.get_profile_image(session.token), saved)
        path.write_bytes(image_bytes("green"))
        with patch("teacher_auth_page.QFileDialog.getOpenFileName", return_value=(str(path), "")), \
             patch.object(ProfilePhotoCropDialog, "exec", new=accept_crop):
            page.upload_photo_btn.click()
        for avatar in avatars:
            self.assertEqual(avatar.image.pixelColor(100, 100), QColor("green"))
        page._set_active_session(auth.login("T1", "Teacher1234"))
        for avatar in avatars:
            self.assertIsNone(avatar.image)
        page._set_active_session(session)
        for avatar in avatars:
            self.assertEqual(avatar.image.pixelColor(100, 100), QColor("green"))
        # Restoring a remembered session refreshes even avatars connected after page construction.
        save_remembered_token(session.token, self.token_path)
        other_win, restored = self.make_window(auth)
        self.assertIsNotNone(restored.current_session)
        self.assertIsNotNone(other_win.sidebar_avatar.image)
        page._handle_logout()
        for avatar in avatars:
            self.assertIsNone(avatar.image)
        page._set_active_session(auth.login("ADM", "Admin1234"))
        self.assertIsNotNone(page.photo_avatar.image)
        page.remove_photo_btn.click()
        for avatar in avatars:
            self.assertIsNone(avatar.image)
        self.assertFalse(page.remove_photo_btn.isEnabled())
        self.assertEqual(page.upload_photo_btn.text(), "Upload Photo")
        self.assertEqual(page.edit_name.text(), "Admin One")

    def test_corrupt_blob_fallback_and_photo_session_switch(self):
        auth, admin, _, first, second = self.accounts()
        win, page = self.make_window(auth)
        page._set_active_session(first)
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("UPDATE teacher_accounts SET profile_image=? WHERE id=?", (b"broken", admin.id))
        page._refresh_profile_photo()
        self.assertIsNone(page.photo_avatar.image)
        self.assertIsNone(win.overview_page.dash_avatar.image)
        self.assertTrue(page.remove_photo_btn.isEnabled())
        path = self.tmp_path / "switch.png"
        path.write_bytes(image_bytes())
        def switch_account(dialog):
            dialog.accept()
            page._set_active_session(second)
            return QDialog.DialogCode.Accepted
        with patch("teacher_auth_page.QFileDialog.getOpenFileName", return_value=(str(path), "")), \
             patch.object(ProfilePhotoCropDialog, "exec", new=switch_account):
            page._handle_upload_photo()
        self.assertIsNone(auth.get_profile_image(second.token))
        self.assertEqual(auth.get_profile_image(first.token), b"broken")
        page._set_active_session(first)
        page.remove_photo_btn.click()
        self.assertIsNone(auth.get_profile_image(first.token))

    def test_crop_preview_controls_resize_and_small_dialog(self):
        dialog = ProfilePhotoCropDialog(decode_profile_image(image_bytes(size=(1200, 600))))
        self.widgets.append(dialog)
        dialog.show()
        self.settle()
        self.assertTrue(dialog.findChild(QScrollArea).widget().isAncestorOf(dialog.canvas))
        self.assertTrue(dialog.findChild(QScrollArea).widget().isAncestorOf(dialog.avatar_preview))
        dialog.zoom_slider.setValue(200)
        center_x = dialog.canvas.center.x()
        QTest.keyClick(dialog.canvas, Qt.Key.Key_Right)
        self.assertGreater(dialog.canvas.center.x(), center_x)
        center_x = dialog.canvas.center.x()
        QTest.mousePress(dialog.canvas, Qt.MouseButton.LeftButton, pos=QPoint(80, 80))
        QTest.mouseMove(dialog.canvas, QPoint(130, 80))
        QTest.mouseRelease(dialog.canvas, Qt.MouseButton.LeftButton, pos=QPoint(130, 80))
        self.assertLess(dialog.canvas.center.x(), center_x)
        # Fractional zoom at a clamped source edge must still produce a valid crop.
        edge_image = QImage(1201, 601, QImage.Format.Format_RGB32)
        edge_image.fill(QColor("blue"))
        side = 601 / 3.41
        self.assertTrue(encode_profile_png(edge_image, QRectF(1201 - side / 2 - side / 2,
                                                            601 - side, side, side)))
        crop = dialog.canvas.crop_rect()
        for size in ((760, 560), (500, 480), (1100, 700)):
            dialog.resize(*size)
            self.settle()
            self.assertEqual(dialog.canvas.crop_rect(), crop)
            self.assertTrue(dialog.buttons.isVisible())
            self.assertLessEqual(dialog.buttons.geometry().bottom(), dialog.height())
            for button in dialog.buttons.buttons():
                self.assertGreaterEqual(button.width(), button.minimumSizeHint().width())
        font = QFont(self.font)
        font.setPointSizeF(font.pointSizeF() * 1.5)
        self.app.setFont(font)
        dialog.resize(500, 480)
        self.settle()
        self.assertTrue(dialog.screen().availableGeometry().contains(dialog.geometry()))
        self.assertGreater(dialog.findChild(QScrollArea).verticalScrollBar().maximum(), 0)
        self.assertIsNotNone(dialog.avatar_preview.image)
        dialog.accept()
        self.assertEqual(decode_profile_image(dialog.result_png).size().toTuple(), (512, 512))
        avatar = CircularAvatar(96)
        self.widgets.append(avatar)
        avatar.set_image(dialog.avatar_preview.image)
        avatar.show()
        self.settle()
        rendered = avatar.grab().toImage()
        self.assertNotEqual(rendered.pixelColor(0, 0), rendered.pixelColor(rendered.width() // 2, rendered.height() // 2))
