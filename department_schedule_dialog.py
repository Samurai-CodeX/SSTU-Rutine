"""Native department scheduling controls; one explicit semester per running batch."""
from datetime import date
import logging

from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialogButtonBox, QFormLayout, QGroupBox, QLabel,
    QLineEdit, QVBoxLayout, QWidget,
)

from department_service import get_departments
from config import ASSETS_DIR
from department_schedule_service import get_department_schedule_options, schedule_department
from responsive_ui import ResponsiveDialog, ResponsiveRow, prepare_page, scroll_page
from styles import ACCENT, BG_INSET, BORDER, CARD_STYLE, DESCRIPTION_STYLE, PRIMARY_BUTTON_STYLE, SECTION_TITLE_STYLE
from teacher_auth import AuthError, require_admin
from ui_components import AppButton


class DepartmentScheduleWorker(QThread):
    outcome = Signal(object)

    def __init__(self, department_id, academic_session, selections, parent=None):
        super().__init__(parent)
        self.arguments = department_id, academic_session, selections

    def run(self):
        try:
            result = schedule_department(*self.arguments)
        except (ValueError,AuthError) as error:
            result = {'success':False,'message':str(error)}
        except Exception as error:
            logging.getLogger(__name__).exception('Department scheduling failed')
            result = {'success':False,'message':str(error)}
        self.outcome.emit(result)


class DepartmentScheduleDialog(ResponsiveDialog):
    scheduled = Signal(object)

    def __init__(self, department_id=None, academic_session=None, parent=None):
        require_admin()
        super().__init__(parent)
        self.setWindowTitle('Department Auto-Schedule')
        self.resize(820,700)
        self.worker = None
        self.outcome = None
        self.rows = []
        QApplication.instance().aboutToQuit.connect(self._wait_for_worker)
        self.scroll_body = False
        outer = QVBoxLayout(self)
        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0,0,0,0)
        outer.addWidget(scroll_page(body),1)
        heading = QLabel('Schedule running batches together')
        heading.setStyleSheet(SECTION_TITLE_STYLE)
        heading.setWordWrap(True)
        layout.addWidget(heading)
        note = QLabel('Select the running batches and their current semesters once. '
                      'Their saved course offerings and assigned teachers are scheduled together. '
                      'Lab sessions can continue after lunch; Classrooms and Lab rooms are available for labs.')
        note.setWordWrap(True)
        note.setStyleSheet(DESCRIPTION_STYLE)
        layout.addWidget(note)
        self.controls = QWidget()
        controls = QVBoxLayout(self.controls)
        controls.setContentsMargins(0,0,0,0)
        form = QFormLayout()
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self.department_input = QComboBox()
        for department in get_departments():
            self.department_input.addItem(f'{department.code} — {department.name}',department.id)
        if department_id is not None:
            self.department_input.setCurrentIndex(self.department_input.findData(department_id))
        self.session_input = QLineEdit(academic_session or f'{date.today().year}-{date.today().year+1}')
        self.session_input.setMaxLength(9)
        self.session_input.setPlaceholderText('2026-2027')
        form.addRow('Department',self.department_input)
        form.addRow('Academic session',self.session_input)
        controls.addLayout(form)
        self.batch_container = QWidget()
        self.batch_layout = QVBoxLayout(self.batch_container)
        self.batch_layout.setContentsMargins(0,0,0,0)
        controls.addWidget(self.batch_container)
        layout.addWidget(self.controls)
        protection = QLabel('Selected existing Drafts will be re-optimized; choose “New Draft” to keep their layout. '
                            'The checked batches and chosen routines become this department’s current schedules for conflict checks. '
                            'Unchecked batches and older routines remain saved as history. Published plans are never rewritten. '
                            'Other departments’ active bookings stay protected. All selected batches must fit before anything is saved.')
        protection.setWordWrap(True)
        protection.setStyleSheet(DESCRIPTION_STYLE)
        layout.addWidget(protection)
        self.status = QLabel()
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.generate_button = AppButton('Generate Department Drafts')
        self.generate_button.setStyleSheet(PRIMARY_BUTTON_STYLE)
        self.buttons.addButton(self.generate_button,QDialogButtonBox.ButtonRole.ActionRole)
        outer.addWidget(self.buttons)
        self.buttons.rejected.connect(self.reject)
        self.generate_button.clicked.connect(self.start_generation)
        self.department_input.currentIndexChanged.connect(self.load_department)
        self.session_input.textChanged.connect(self.refresh_plan_choices)
        self.load_department()
        if academic_session is not None:
            self.session_input.setText(academic_session)
        prepare_page(self)

    def load_department(self):
        for row in self.rows:
            row['card'].hide()
            self.batch_layout.removeWidget(row['card'])
            row['card'].deleteLater()
        self.rows = []
        department_id = self.department_input.currentData()
        if department_id is None:
            self.generate_button.setEnabled(False)
            self.status.setText('Add a department and its batches in Academic Data first.')
            return
        self.options = get_department_schedule_options(department_id)
        self.status.clear()
        if self.options['config']:
            self.session_input.setText(self.options['config'].academic_session)
        for batch in self.options['batches']:
            card = QGroupBox(batch.name)
            card.setStyleSheet(CARD_STYLE)
            body = QVBoxLayout(card)
            include = QCheckBox('Schedule this batch')
            check_path = (ASSETS_DIR/'checkmark-white.svg').as_posix().replace('"','\\"')
            include.setStyleSheet(f'''
                QCheckBox {{ spacing: 8px; padding: 4px; border: 1px solid transparent; border-radius: 6px; }}
                QCheckBox:focus {{ border-color: {ACCENT}; }}
                QCheckBox::indicator {{ width: 18px; height: 18px; border: 1px solid {BORDER};
                    border-radius: 4px; background: {BG_INSET}; }}
                QCheckBox::indicator:hover {{ border-color: {ACCENT}; }}
                QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT};
                    image: url("{check_path}"); }}
            ''')
            body.addWidget(include)
            fields = ResponsiveRow()
            semester = QComboBox()
            semester.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            semester.setMinimumContentsLength(16)
            semester.addItem('Choose current semester…',None)
            for item in self.options['semesters']:
                if item.batch_id==batch.id:
                    semester.addItem(f'{item.name} ({item.year_number}-{item.semester_in_year})',item.id)
            plan_input = QComboBox()
            plan_input.setMinimumContentsLength(16)
            plan_input.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            fields.addWidget(semester,1)
            fields.addWidget(plan_input,1)
            body.addLayout(fields)
            summary = QLabel()
            summary.setWordWrap(True)
            summary.setStyleSheet(DESCRIPTION_STYLE)
            body.addWidget(summary)
            target = self.options['targets'].get(batch.id)
            if target:
                semester.setCurrentIndex(semester.findData(target.semester_id))
                include.setChecked(True)
            row = {'batch_id':batch.id,'card':card,'include':include,'semester':semester,
                   'plan':plan_input,'summary':summary,'saved_plan_id':target.routine_plan_id if target else None,
                   'plan_initialized':False}
            self.rows.append(row)
            semester.currentIndexChanged.connect(self.refresh_plan_choices)
            include.toggled.connect(self.update_validation)
            self.batch_layout.addWidget(card)
        self.refresh_plan_choices()
        prepare_page(self)

    def refresh_plan_choices(self):
        for row in self.rows:
            semester_id = row['semester'].currentData()
            current_id = row['plan'].currentData() if row['plan_initialized'] else row['saved_plan_id']
            row['plan_initialized'] = True
            row['plan'].clear()
            row['plan'].addItem('New Draft — keep existing routines',None)
            for plan in self.options['plans']:
                if (plan.semester_id==semester_id and plan.status=='Draft'
                        and plan.academic_session==self.session_input.text().strip()):
                    row['plan'].addItem(f'Re-optimize Draft: {plan.name}',plan.id)
            if current_id is not None:
                index = row['plan'].findData(current_id)
                if index>=0:
                    row['plan'].setCurrentIndex(index)
            counts = self.options['counts'].get(semester_id)
            row['summary'].setText(f"{counts['courses']} courses · {counts['teachers']} teachers · {counts['sessions']} sessions/week"
                                   if counts else 'Choose this batch’s current semester. No semester is assumed automatically.')
        self.update_validation()

    def update_validation(self):
        selected = [row for row in self.rows if row['include'].isChecked()]
        valid = bool(selected) and all(row['semester'].currentData() is not None and
            self.options['counts'][row['semester'].currentData()]['courses']>0 for row in selected)
        self.generate_button.setEnabled(valid and self.worker is None)

    def start_generation(self):
        if self.worker is not None:
            return
        selections = [{'batch_id':row['batch_id'],'semester_id':row['semester'].currentData(),
                       'plan_id':row['plan'].currentData()} for row in self.rows if row['include'].isChecked()]
        self.outcome = None
        self.controls.setEnabled(False)
        self.buttons.setEnabled(False)
        self.status.setText('Scheduling all selected batches together… This may take up to 15 seconds. '
                            'Please keep this window open until the result is saved or rejected.')
        self.worker = DepartmentScheduleWorker(self.department_input.currentData(),self.session_input.text(),selections,self)
        self.worker.outcome.connect(self._store_outcome)
        self.worker.finished.connect(self._finish_generation)
        self.worker.start()

    def _store_outcome(self,result):
        self.outcome = result

    def _finish_generation(self):
        worker, self.worker = self.worker, None
        worker.deleteLater()
        result = self.outcome or {'success':False,'message':'Scheduling ended without a result. No changes were saved.'}
        self.controls.setEnabled(True)
        self.buttons.setEnabled(True)
        details = '\n'.join(f"{row.get('batch_name',row['name'])} · {row.get('semester_name','')}: "
                            f"{row['placed_sessions']}/{row['total_sessions']} sessions"
                            for row in result.get('per_plan',[]))
        self.status.setText(result['message']+('\n\n'+details if details else ''))
        self.update_validation()
        if result['success']:
            self.scheduled.emit(result)
            self.accept()

    def reject(self):
        if self.worker is None:
            super().reject()

    def _wait_for_worker(self):
        # Keep Qt from destroying a running worker during application shutdown.
        # Its bounded solve/transaction finishes atomically before exit.
        if self.worker is not None:
            self.worker.wait()

    def closeEvent(self,event):
        if self.worker is not None:
            event.ignore()
        else:
            super().closeEvent(event)
