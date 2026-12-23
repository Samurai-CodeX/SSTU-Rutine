"""Appearance switching with isolated SQLite, preferences, images and UI state."""
from tests.isolated_db import IsolatedDBTestCase

import json
import sqlite3
import subprocess
import sys
from unittest.mock import patch

from PySide6.QtCore import QCoreApplication, QEvent, QPoint, QSettings, QSize, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPalette, QIcon
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QAbstractScrollArea, QPushButton, QTableWidget, QTableWidgetItem, QWidget, QToolTip

import styles
import batch_service
import course_offering_service
import course_service
import department_service
import room_service
import routine_plan_service
import semester_service
import teacher_service
from config import get_logo_path
from firstWindow import MainWindow
from generate_page import DraggableOfferingCard
from profile_photo_widgets import CircularAvatar, PhotoCropCanvas
from responsive_ui import prepare_page
from teacher_auth import TeacherAuthManager, set_active_account
from teacher_auth_page import TeacherAuthPage
from theme_manager import install_theme
from ui_components import action_button, icon_button, icon_source


class TestThemes(IsolatedDBTestCase):
    def setUp(self):
        super().setUp()
        self.app = QApplication.instance() or QApplication([])
        self.font = QFont(self.app.font())
        self.manager = install_theme()
        self.previous_settings = self.manager.settings
        self.preferences = self.tmp_path/'appearance.ini'
        self.manager.settings = QSettings(str(self.preferences),QSettings.Format.IniFormat)
        self.manager.set_theme('dark',persist=False)
        self.auth = TeacherAuthManager(self.db_path)
        self.admin = self.auth.setup_first_admin('ADM','Administrator','admin@test.com','Admin1234')
        self.teacher = self.auth.register('T1','Normal Teacher','teacher@test.com','Teacher1234')
        set_active_account(self.admin)
        dept = department_service.create_department('Computer Science and Engineering with a long name','CSE')
        teacher = teacher_service.create_teacher(dept,'Normal Teacher','T1')
        batch = batch_service.create_batch(dept,'1st Batch',2026,2026)
        sem = semester_service.create_semester(batch,1,1)
        course = course_service.create_course(dept,'CSE-1101','CSE 1101','Introduction to Programming',3,'Core Course','Theory')
        self.offering = course_offering_service.create_course_offering(sem,course,teacher,3,1)
        room_service.create_room(dept,'Academic Building','101','Classroom')
        self.plan = routine_plan_service.create_routine_plan(dept,'Draft Routine','2026-2027',sem)
        set_active_account(None)
        portal = TeacherAuthPage(self.db_path,auto_login_demo=False,session_token_path=self.token_path)
        with patch('firstWindow.create_teacher_auth_page',return_value=portal):
            self.win = MainWindow()
        self.extras = []
        self.win.show()
        self.settle()

    def tearDown(self):
        for window in self.extras+[self.win]:
            window.close()
            window.deleteLater()
        self.app.setFont(self.font)
        self.settle()
        self.manager.set_theme('dark',persist=False)
        self.manager.settings = self.previous_settings
        self.auth.close()
        super().tearDown()

    def settle(self):
        for name in ('_page_anim','_sidebar_anim'):
            animation = getattr(self.win,name,None)
            if animation:
                animation.setCurrentTime(animation.duration())
        for _ in range(5):
            self.app.processEvents()
            QCoreApplication.sendPostedEvents(None,QEvent.Type.DeferredDelete)

    def snapshot(self):
        connection = sqlite3.connect(self.db_path)
        try:
            return list(connection.iterdump())
        finally:
            connection.close()

    def login(self, teacher=False):
        identifier,password = ('T1','Teacher1234') if teacher else ('ADM','Admin1234')
        self.win.teacher_auth_page._set_active_session(self.auth.login(identifier,password))
        self.settle()

    def test_public_keyboard_button_preference_restart_and_role_boundaries(self):
        before = self.snapshot()
        button = self.win.theme_button
        self.assertTrue(button.isVisible())
        self.assertEqual(button.text(),'')
        button.setFocus()
        QTest.keyClick(button,Qt.Key.Key_Space)
        self.settle()
        self.assertEqual(styles.theme_name(),'light')
        self.assertIn('dark mode',button.toolTip())
        self.assertEqual(self.snapshot(),before)
        self.win.toggle_sidebar()
        self.settle()
        self.assertEqual(button.text(),'Dark mode')
        self.assertIn('light_mode',get_logo_path().name)
        script = """from tests import isolated_db
from PySide6.QtWidgets import QApplication
from theme_manager import install_theme
from config import get_logo_path
import json, sys
app=QApplication([])
m=install_theme(settings_path=sys.argv[1])
from firstWindow import MainWindow
window=MainWindow()
window.show()
app.processEvents()
print(json.dumps([m.name,get_logo_path().name,window.theme_button.toolTip(),window.overview_page.timeline_legend_lbl.text()]))
"""
        result = subprocess.run([sys.executable,'-B','-c',script,str(self.preferences)],capture_output=True,text=True,check=True)
        restarted = json.loads(result.stdout.splitlines()[-1])
        self.assertEqual(restarted[:3],['light','SSTU_Prohor_light_mode.svg','Switch to dark mode'])
        self.assertNotIn('#6366f1',restarted[3])
        self.login(teacher=True)
        self.assertFalse(self.win.nav_group.button(1).isVisible())
        self.assertTrue(button.isVisible())
        button.click()
        self.settle()
        self.assertEqual(styles.theme_name(),'dark')
        self.assertEqual(self.win.pages.currentIndex(),0)
        self.assertIn('dark_mode',get_logo_path().name)
        self.assertEqual(QSettings(str(self.preferences),QSettings.Format.IniFormat).value('appearance/theme'),'dark')

    def test_native_tooltips_follow_light_dark_switches_including_existing_popup(self):
        button = icon_button('edit','Edit offering')
        button.setParent(self.win)
        button.move(100,100)
        button.show()
        self.extras.append(button)
        before = self.snapshot()
        try:
            for index,mode in enumerate(('light','dark','light')):
                self.manager.set_theme(mode,persist=False)
                self.settle()
                expected_bg = styles.themed_color(styles.BG_CARD,'surface').name()
                expected_fg = styles.themed_color(styles.TEXT,'text').name()
                for group in (QPalette.ColorGroup.Active,QPalette.ColorGroup.Inactive):
                    self.assertEqual(QToolTip.palette().color(group,QPalette.ColorRole.ToolTipBase).name(),expected_bg)
                    self.assertEqual(QToolTip.palette().color(group,QPalette.ColorRole.ToolTipText).name(),expected_fg)
                QTest.mouseMove(button,button.rect().center())
                QToolTip.showText(button.mapToGlobal(QPoint(0,button.height()+4)),f'Edit offering {index}',button)
                QTest.qWait(30)
                self.settle()
                popups = [w for w in self.app.topLevelWidgets() if w.windowType()==Qt.WindowType.ToolTip and w.isVisible()]
                self.assertTrue(popups,'A real native tooltip must be visible')
                tip = popups[0]
                self.assertEqual(tip.palette().color(tip.foregroundRole()).name(),expected_fg)
                image = tip.grab().toImage()
                self.assertEqual(image.pixelColor(image.width()//2,image.height()-5).name(),expected_bg)
                if index<2:
                    self.manager.set_theme('dark' if mode=='light' else 'light',persist=False)
                    self.settle()
                    image = tip.grab().toImage()
                    self.assertEqual(image.pixelColor(image.width()//2,image.height()-5).name(),styles.themed_color(styles.BG_CARD,'surface').name())
                    self.assertEqual(QToolTip.palette().color(QPalette.ColorGroup.Inactive,QPalette.ColorRole.ToolTipText).name(),styles.themed_color(styles.TEXT,'text').name())
            font = QFont(self.font)
            font.setPointSizeF(font.pointSizeF()*1.5)
            self.app.setFont(font)
            self.settle()
            self.assertAlmostEqual(QToolTip.font().pointSizeF(),self.app.font().pointSizeF())
            QToolTip.showText(button.mapToGlobal(QPoint(0,button.height()+4)),'Edit offering with enlarged text',button)
            QTest.qWait(30)
            self.settle()
            popups = [w for w in self.app.topLevelWidgets() if w.windowType()==Qt.WindowType.ToolTip and w.isVisible()]
            self.assertTrue(popups)
            self.assertGreaterEqual(popups[0].height(),popups[0].fontMetrics().height()+8)
            self.assertEqual(self.snapshot(),before)
        finally:
            QToolTip.hideText()

    def test_update_caption_keeps_primary_icons_white_without_a_theme_toggle(self):
        self.login()
        before = self.snapshot()
        page = self.win.academic_data_page.tabs.widget(3).widget()
        secondary = action_button('Save note','save')
        self.extras.append(secondary)
        for theme in ('light','dark','light'):
            self.manager.set_theme(theme,persist=False)
            page.directory.select_id(str(self.offering))
            page.edit_selected_offering()
            # Verify immediately: caption changes do not emit StyleChange.
            self.assertEqual(page.save_button.text(),'Update Course Offering')
            self.assertEqual(icon_source(page.save_button.icon())[:2],('save','#FFFFFF'))
            for caption in ('Save Course Offering','Update Course Offering'):
                page.save_button.setText(caption)
                self.assertEqual(icon_source(page.save_button.icon())[1],'#FFFFFF')
                for mode in (QIcon.Mode.Normal,QIcon.Mode.Active):
                    pixels = page.save_button.icon().pixmap(QSize(24,24),mode).toImage()
                    strokes = [pixels.pixelColor(x,y) for y in range(pixels.height()) for x in range(pixels.width())
                               if pixels.pixelColor(x,y).alpha()>150]
                    self.assertTrue(strokes)
                    self.assertTrue(all(c.red()==255 and c.green()==255 and c.blue()==255 for c in strokes))
            secondary.setText('Update note')
            self.assertEqual(icon_source(secondary.icon())[1],styles.theme_color(styles.SECONDARY,'icon'))
        self.assertEqual(self.snapshot(),before)

    def test_switch_preserves_inputs_selection_scroll_grid_and_shelf_identity(self):
        self.login()
        self.win._navigate_to(2)
        page = self.win.generate_page
        page.plan_name_input.setText('Unsaved draft input')
        page.plans_table.selectRow(0)
        page.selected_plan_id = self.plan
        page.pages.setCurrentIndex(1)
        page.load_selected_grid()
        self.settle()
        table = page.grid.table
        table.setCurrentCell(1,2)
        table.drag_start_pos = QPoint(10,10)
        table.drag_cell_data = {'day':'Sunday','slot_number':1}
        cards = page.shelf.findChildren(DraggableOfferingCard)
        self.assertTrue(cards)
        before = self.snapshot()
        selected = page.plans_table.item(0,0).data(Qt.ItemDataRole.UserRole)
        scroll = table.horizontalScrollBar()
        scroll.setValue(scroll.maximum())
        position = scroll.value()
        for mode in ('light','dark','light'):
            self.manager.set_theme(mode,persist=False)
            self.settle()
            self.assertEqual(self.snapshot(),before)
            self.assertEqual(page.plan_name_input.text(),'Unsaved draft input')
            self.assertEqual(page.plans_table.item(0,0).data(Qt.ItemDataRole.UserRole),selected)
            self.assertEqual(page.shelf.findChildren(DraggableOfferingCard),cards)
            self.assertEqual(table.currentRow(),1)
            self.assertEqual(table.currentColumn(),2)
            self.assertEqual(table.drag_cell_data,{'day':'Sunday','slot_number':1})
            self.assertEqual(scroll.value(),position)

    def test_table_colors_state_rules_icons_and_dynamic_rows_restore(self):
        table = QTableWidget(1,1)
        item = QTableWidgetItem('Published')
        item.setBackground(QColor(styles.SUCCESS_DIM))
        item.setForeground(QColor(styles.SUCCESS_TEXT))
        table.setItem(0,0,item)
        table.show()
        self.extras.append(table)
        self.manager.track_table(table)
        self.manager.set_theme('light',persist=False)
        self.settle()
        rendered_table = styles.theme_stylesheet(styles.TABLE_STYLE)
        self.assertIn('alternate-background-color: #FFFFFF',rendered_table)
        self.assertIn('gridline-color: '+styles.LIGHT['border'],rendered_table)
        self.assertEqual(item.background().color().name().upper(),styles.LIGHT['success_dim'])
        self.assertEqual(item.foreground().color().name().upper(),styles.LIGHT['success_text'])
        row = QTableWidgetItem('Draft')
        row.setBackground(QColor('#292012'))
        row.setForeground(QColor('#fbbf24'))
        table.insertRow(1)
        table.setItem(1,0,row)
        self.settle()
        self.assertEqual(row.background().color().name().upper(),'#FFF2D9')
        self.assertEqual(row.foreground().color().name().upper(),'#885B10')
        self.login()
        hierarchy = self.win.academic_data_page.tabs.widget(0).widget().hierarchy
        self.assertIn('color: #FFFFFF',hierarchy.tabs.styleSheet())
        hierarchy.tabs.setCurrentIndex(1)
        self.settle()
        self.assertEqual(icon_source(hierarchy.tabs.tabIcon(1))[1],'#FFFFFF')
        self.assertNotEqual(icon_source(hierarchy.tabs.tabIcon(0))[1],'#FFFFFF')
        button = action_button('Save','save',primary=True)
        prepare_page(button)
        self.extras.append(button)
        self.assertEqual(icon_source(button.icon())[1],'#FFFFFF')
        self.manager.set_theme('dark',persist=False)
        self.settle()
        self.assertEqual(item.background().color().name().upper(),styles.SUCCESS_DIM)
        self.assertEqual(item.foreground().color().name().upper(),styles.SUCCESS_TEXT)
        self.assertEqual(row.background().color().name(),'#292012')
        self.assertEqual(row.foreground().color().name(),'#fbbf24')

    def assert_bounds(self):
        for widget in self.win.findChildren(QWidget):
            parent = widget.parentWidget()
            if not widget.isVisible() or widget.isWindow() or parent is None or isinstance(parent,QAbstractScrollArea):
                continue
            if parent.objectName()=='qt_scrollarea_viewport' or widget.objectName().startswith('qt_'):
                continue
            rect = widget.geometry()
            description = f'{type(widget).__name__}: {getattr(widget,"text",lambda: "")()}'
            self.assertGreaterEqual(rect.left(),-1,description)
            self.assertGreaterEqual(rect.top(),-1,description)
            self.assertLessEqual(rect.right(),parent.width()+1,description)
            self.assertLessEqual(rect.bottom(),parent.height()+1,description)
            if isinstance(widget,QPushButton):
                self.assertGreaterEqual(widget.width()+2,widget.minimumSizeHint().width(),description)

    def test_light_all_pages_sizes_sidebar_large_fonts_and_working_day_colors(self):
        self.manager.set_theme('light',persist=False)
        self.login()
        for factor in (1,1.5):
            font = QFont(self.font)
            font.setPointSizeF(font.pointSizeF()*factor)
            self.app.setFont(font)
            for size in ((800,600),(1024,768),(1280,720),(1440,900)):
                self.win.resize(*size)
                for page in (0,1,2,3,4,self.win.about_page_id):
                    self.win._navigate_to(page)
                    self.settle()
                    self.assert_bounds()
                    if page==1:
                        tabs = self.win.academic_data_page.tabs
                        for index in range(tabs.count()):
                            tabs.setCurrentIndex(index)
                            self.settle()
                            self.assert_bounds()
                self.win.toggle_sidebar()
                self.settle()
                self.assert_bounds()
        days = self.win.academic_data_page.schedule_settings_page.day_buttons
        for selected in (False,True):
            days['Sunday'].setChecked(selected)
            self.settle()
            color = styles.LIGHT['success_dim'] if selected else styles.LIGHT['danger_dim']
            button = days['Sunday']
            self.assertEqual(button.isChecked(),selected)
            pixmap = button.grab()
            ratio = pixmap.devicePixelRatioF()
            self.assertEqual(pixmap.toImage().pixelColor(round(5*ratio),round(button.height()/2*ratio)).name().upper(),color)

    def test_contrast_and_photo_pixels_are_preserved(self):
        def luminance(value):
            color = QColor(value)
            rgb = (color.redF(),color.greenF(),color.blueF())
            components = [x/12.92 if x<=.04045 else ((x+.055)/1.055)**2.4 for x in rgb]
            return sum(a*b for a,b in zip(components,(.2126,.7152,.0722)))
        for foreground,background in ((styles.LIGHT['text'],styles.LIGHT['base']),
                (styles.LIGHT['secondary'],'#FFFFFF'),(styles.LIGHT['muted'],styles.LIGHT['sidebar']),
                ('#FFFFFF',styles.LIGHT['accent']),
                (styles.LIGHT['success_text'],styles.LIGHT['success_dim']),
                (styles.LIGHT['danger'],styles.LIGHT['danger_dim'])):
            high,low = sorted((luminance(foreground),luminance(background)),reverse=True)
            self.assertGreaterEqual((high+.05)/(low+.05),4.5)
        image = QImage(64,64,QImage.Format.Format_ARGB32)
        image.fill(QColor('#016837'))
        avatar = CircularAvatar()
        avatar.set_image(image)
        canvas = PhotoCropCanvas(image)
        self.extras.extend((avatar,canvas))
        for mode in ('light','dark'):
            self.manager.set_theme(mode,persist=False)
            self.assertEqual(avatar.image,image)
            self.assertEqual(canvas.source,image)
            self.assertEqual(canvas.zoom,1)
