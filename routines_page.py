from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialogButtonBox,
    QFormLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)
from ui_components import AppButton as QPushButton, outline_icon
from sqlalchemy.exc import SQLAlchemyError

from responsive_ui import (
    MEDIUM,
    ResponsiveDialog as QDialog,
    ResponsiveRow,
    CardLayout,
    prepare_page,
    scroll_page,
)

from batch_service import get_batches
from department_service import get_departments
from room_service import get_rooms
from semester_service import get_semesters
from teacher_service import get_teachers
from filter_toolbar import FilterToolbar
from filter_records import PLAN_FILTERS, plan_records as plan_filter_records
from routine_entry_service import get_routine_entries
from schedule_service import DEFAULT_WORKING_DAYS, get_working_days, consecutive_teaching_times
from routine_plan_service import (
    delete_routine_plan,
    get_routine_plans,
    publish_routine_plan,
    return_routine_plan_to_draft,
    update_routine_plan,
    get_plan_teacher_ids,
)
from styles import PRIMARY_BUTTON_STYLE, SECONDARY_BUTTON_STYLE, DANGER_BUTTON_STYLE, TABLE_STYLE, TITLE_STYLE
from teacher_auth import (
    ROLE_ADMIN,
    get_active_account,
    require_admin,
    require_teacher_timetable_access,
)

INFO_STYLE = "color: #94a3b8; font-size: 13px; background: transparent;"


def semester_name(semester):
    year = semester.year_number or (semester.number + 1) // 2
    term = semester.semester_in_year or (semester.number - 1) % 2 + 1
    ordinal = {1: "1st", 2: "2nd", 3: "3rd", 4: "4th"}
    return f"{ordinal[year]} Year {ordinal[term]} Semester ({year}-{term})"


class RoutinesPage(QWidget):
    def __init__(self):
        super().__init__()
        self.plans = {}
        self.departments = {}
        self.batches = {}
        self.semesters = {}
        self.teachers = {}
        self.rooms = {}
        self._current_account = get_active_account()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        body = QWidget()
        outer.addWidget(scroll_page(body))
        layout = QVBoxLayout(body)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(20)
        self.title_label = QLabel("Saved Routines")
        self.title_label.setStyleSheet(TITLE_STYLE)
        layout.addWidget(self.title_label)
        self.note_label = QLabel(
            "Select a routine to preview, print or save a PDF. "
            "To change its classes, open the same routine from Generate."
        )
        self.note_label.setWordWrap(True)
        self.note_label.setStyleSheet(INFO_STYLE)
        layout.addWidget(self.note_label)

        # Admin timetable mode & target selector row
        mode_row = ResponsiveRow(breakpoint=MEDIUM)
        mode_row.setSpacing(10)
        self.mode_label = QLabel("View Mode:")
        self.mode_label.setStyleSheet(INFO_STYLE)
        mode_row.addWidget(self.mode_label)

        self.mode_combo = QComboBox()
        self.mode_combo.addItem(outline_icon('calendar'), "Batch / Plan Routine", "plan")
        self.mode_combo.addItem(outline_icon('users'), "Teacher-wise Timetable", "teacher")
        self.mode_combo.addItem(outline_icon('room'), "Room-wise Timetable", "room")
        self.mode_combo.currentIndexChanged.connect(self._on_mode_changed)
        mode_row.addWidget(self.mode_combo)

        self.target_combo = QComboBox()
        mode_row.addWidget(self.target_combo, 1)

        self.plan_scope_combo = QComboBox()
        mode_row.addWidget(self.plan_scope_combo)
        layout.addLayout(mode_row)
        self.filters = FilterToolbar(PLAN_FILTERS, placeholder='Search routine, department, batch or semester…')
        self.search = self.filters.search
        self.filters.changed.connect(self.render_list)
        layout.addWidget(self.filters)
        self.refresh_button = QPushButton("↻ Refresh")
        self.refresh_button.setStyleSheet(SECONDARY_BUTTON_STYLE)
        self.refresh_button.clicked.connect(self.refresh_routines)
        layout.addWidget(self.refresh_button,0,Qt.AlignmentFlag.AlignRight)
        export_scope = QLabel('PDF export uses the full selected routine or the explicit timetable scope above.')
        export_scope.setWordWrap(True)
        export_scope.setStyleSheet(INFO_STYLE)
        layout.addWidget(export_scope)
        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels([
            "ID", "Department", "Batch", "Semester", "Routine Name", "Session", "Status",
        ])
        self.table.setStyleSheet(TABLE_STYLE)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        self.table.itemSelectionChanged.connect(self.update_actions)
        self.table.cellDoubleClicked.connect(lambda _r, _c: self.open_pdf("preview"))
        layout.addWidget(self.table, 1)
        buttons = CardLayout(card_width=160)
        buttons.setSpacing(10)
        self.preview_button = QPushButton("👁 Preview")
        self.preview_button.setStyleSheet(PRIMARY_BUTTON_STYLE)
        self.print_button = QPushButton("🖨 Print")
        self.print_button.setStyleSheet(SECONDARY_BUTTON_STYLE)
        self.pdf_button = QPushButton("💾 Save PDF")
        self.pdf_button.setStyleSheet(SECONDARY_BUTTON_STYLE)
        self.edit_button = QPushButton("✏️ Edit Details")
        self.edit_button.setStyleSheet(SECONDARY_BUTTON_STYLE)
        self.delete_button = QPushButton("🗑 Delete")
        self.delete_button.setStyleSheet(DANGER_BUTTON_STYLE)
        self.preview_button.clicked.connect(lambda: self.open_pdf("preview"))
        self.print_button.clicked.connect(lambda: self.open_pdf("print"))
        self.pdf_button.clicked.connect(lambda: self.open_pdf("save"))
        self.edit_button.clicked.connect(self.edit_routine)
        self.delete_button.clicked.connect(self.delete_routine)
        for button in (self.preview_button, self.print_button, self.pdf_button,
                       self.edit_button, self.delete_button):
            buttons.addWidget(button)
        buttons.addStretch()
        layout.addLayout(buttons)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setStyleSheet(INFO_STYLE)
        layout.addWidget(self.status)
        self.filters.bind_layout(layout)
        self.set_account(self._current_account)
        prepare_page(self)

    def set_account(self, account) -> None:
        previous = self._current_account
        self._current_account = account
        if (getattr(previous,'id',None),getattr(previous,'role',None)) != (getattr(account,'id',None),getattr(account,'role',None)):
            self.filters.set_records([])
            self.filters.clear()
        is_admin = account is not None and account.role == ROLE_ADMIN
        self.mode_label.setVisible(is_admin)
        self.mode_combo.setVisible(is_admin)
        if not is_admin:
            self.mode_combo.setCurrentIndex(0)
        self._sync_mode_visibility()

        if is_admin:
            self.title_label.setText("Saved Routines & Timetables")
            self.note_label.setText(
                "View Batch/Plan routines, Teacher-wise timetables, or Room-wise timetables "
                "to preview, print, or export A4 PDFs."
            )
            self.preview_button.setText("👁 Preview")
            self.refresh_routines()
        elif account is not None:
            self.title_label.setText("My Timetable Export")
            if account.teacher_id is not None:
                self.note_label.setText(
                    f"Export your personal published weekly timetable for {account.name} ({account.teacher_code})."
                )
            else:
                self.note_label.setText(
                    "Your account is not linked to an academic teacher profile yet."
                )
            self.preview_button.setText("👁 Preview My Timetable")
            self.update_actions()
        else:
            self.title_label.setText("Saved Routines")
            self.note_label.setText("Sign in to export your timetable.")
            self.update_actions()

    def _sync_mode_visibility(self) -> None:
        is_admin = self._current_account is not None and self._current_account.role == ROLE_ADMIN
        mode = self.mode_combo.currentData() if is_admin else "plan"
        is_plan_mode = is_admin and mode == "plan"
        is_agg_mode = is_admin and mode in ("teacher", "room")

        self.filters.setVisible(is_plan_mode)
        self.refresh_button.setVisible(is_plan_mode)
        self.table.setVisible(is_plan_mode)
        self.edit_button.setVisible(is_plan_mode)
        self.delete_button.setVisible(is_plan_mode)
        self.target_combo.setVisible(is_agg_mode)
        self.plan_scope_combo.setVisible(is_agg_mode)

    def _on_mode_changed(self) -> None:
        self._sync_mode_visibility()
        self._populate_target_combos()
        self.update_actions()

    def _populate_target_combos(self) -> None:
        mode = self.mode_combo.currentData()
        previous_target = self.target_combo.currentData()
        previous_scope = self.plan_scope_combo.currentData()
        self.target_combo.blockSignals(True)
        self.target_combo.clear()
        if mode == "teacher":
            for t in self.teachers.values():
                dept = self.departments.get(t.department_id)
                d_code = dept.code if dept else ""
                self.target_combo.addItem(f"{t.code} — {t.name} ({d_code})", t.id)
        elif mode == "room":
            for r in self.rooms.values():
                self.target_combo.addItem(
                    f"{r.building_name} — {r.room_name} ({r.room_type})", r.id
                )
        self.target_combo.setCurrentIndex(max(0,self.target_combo.findData(previous_target)))
        self.target_combo.blockSignals(False)

        self.plan_scope_combo.blockSignals(True)
        self.plan_scope_combo.clear()
        self.plan_scope_combo.addItem("All Plans", "ALL")
        self.plan_scope_combo.addItem("Published Plans Only", "PUBLISHED")
        for p in self.plans.values():
            self.plan_scope_combo.addItem(f"Plan: {p.name} [{p.status}]", p.id)
        self.plan_scope_combo.setCurrentIndex(max(0,self.plan_scope_combo.findData(previous_scope)))
        self.plan_scope_combo.blockSignals(False)

    def _selected_plan_ids_for_admin(self) -> list[int] | None:
        scope = self.plan_scope_combo.currentData()
        if scope == "ALL" or scope is None:
            return None
        if scope == "PUBLISHED":
            return [p.id for p in self.plans.values() if p.status == "Published"]
        return [int(scope)]

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh_routines()

    def selected_id(self):
        row = self.table.currentRow()
        item = self.table.item(row, 0) if row >= 0 else None
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def refresh_routines(self):
        acc = self._current_account
        if acc is None or acc.role != ROLE_ADMIN:
            self.plans = {}
            self.filters.set_records([])
            self.render_list()
            return True
        try:
            departments = {item.id: item for item in get_departments()}
            batches = {item.id: item for item in get_batches()}
            semesters = {item.id: item for item in get_semesters()}
            plans = {item.id: item for item in get_routine_plans()}
            teachers = {item.id: item for item in get_teachers()}
            rooms = {item.id: item for item in get_rooms()}
            relations = get_plan_teacher_ids(plans)
        except SQLAlchemyError as error:
            self.plans = {}
            self.render_list()
            self.status.setText(f"Could not load routines: {error}")
            return False
        self.departments, self.batches = departments, batches
        self.semesters, self.plans = semesters, plans
        self.teachers, self.rooms = teachers, rooms
        rows, labels = plan_filter_records(list(plans.values()),list(departments.values()),list(batches.values()),
                                          list(semesters.values()),list(teachers.values()),relations)
        self.filters.set_records(rows,labels)
        self._populate_target_combos()
        self.render_list()
        return True

    def row_values(self, plan):
        department = self.departments.get(plan.department_id)
        semester = self.semesters.get(plan.semester_id)
        batch = self.batches.get(semester.batch_id) if semester else None
        return [str(plan.id), department.code if department else "Unknown",
                batch.name if batch else "Not assigned",
                semester_name(semester) if semester else "Not assigned",
                plan.name, plan.academic_session, plan.status]

    def render_list(self):
        selected_id = self.selected_id()
        matching = self.filters.matching_ids()
        rows = [(plan, self.row_values(plan)) for plan in self.plans.values()]
        rows = [(plan, values) for plan, values in rows if plan.id in matching]
        self.table.blockSignals(True)
        self.table.clearContents()
        self.table.setRowCount(len(rows))
        self.table.clearSelection()
        self.table.setCurrentCell(-1, -1)
        for row, (plan, values) in enumerate(rows):
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                if column == 6:
                    item.setIcon(outline_icon('check' if value == 'Published' else 'edit'))
                    from PySide6.QtGui import QColor
                    if value == "Published":
                        item.setBackground(QColor("#064e3b"))
                        item.setForeground(QColor("#6ee7b7"))
                    else:
                        item.setBackground(QColor("#292012"))
                        item.setForeground(QColor("#fbbf24"))
                item.setData(Qt.ItemDataRole.UserRole, plan.id)
                self.table.setItem(row, column, item)
            if plan.id == selected_id:
                self.table.selectRow(row)
        self.table.blockSignals(False)
        self.status.setText(f"{len(rows)} routine(s) shown. Select a row to continue.")
        self.filters.set_result_count(len(rows),len(self.filters.records),'routines')
        self.update_actions()

    def update_actions(self):
        acc = self._current_account
        is_admin = acc is not None and acc.role == ROLE_ADMIN
        if not is_admin:
            can_teacher_export = acc is not None and acc.teacher_id is not None
            for button in (self.preview_button, self.print_button, self.pdf_button):
                button.setEnabled(can_teacher_export)
            self.edit_button.setEnabled(False)
            self.delete_button.setEnabled(False)
            return

        mode = self.mode_combo.currentData()
        if mode in ("teacher", "room"):
            can_export = self.target_combo.currentData() is not None
            for button in (self.preview_button, self.print_button, self.pdf_button):
                button.setEnabled(can_export)
            self.edit_button.setEnabled(False)
            self.delete_button.setEnabled(False)
            return

        plan = self.plans.get(self.selected_id())
        can_export = plan is not None and plan.semester_id is not None
        for button in (self.preview_button, self.print_button, self.pdf_button):
            button.setEnabled(can_export)
        editable = plan is not None and plan.status == "Draft"
        self.edit_button.setEnabled(editable)
        self.delete_button.setEnabled(editable)

    def current_plan(self, draft_only=False):
        plan_id = self.selected_id()
        if plan_id is None:
            QMessageBox.information(self, "Select Routine", "Select a routine first.")
            return None
        if not self.refresh_routines():
            return None
        plan = self.plans.get(plan_id)
        if plan is None:
            QMessageBox.warning(self, "Routine Missing", "This routine no longer exists.")
            return None
        if draft_only and plan.status != "Draft":
            QMessageBox.information(self, "Final Routine", "Only Draft routines can be edited or deleted.")
            return None
        return plan

    def open_pdf(self, action):
        acc = self._current_account
        is_admin = acc is not None and acc.role == ROLE_ADMIN
        dialog = None
        try:
            if is_admin:
                mode = self.mode_combo.currentData()
                if mode == "teacher":
                    t_id = self.target_combo.currentData()
                    if t_id is None:
                        return
                    snapshot = teacher_pdf_snapshot(
                        t_id, plan_ids=self._selected_plan_ids_for_admin()
                    )
                elif mode == "room":
                    r_id = self.target_combo.currentData()
                    if r_id is None:
                        return
                    snapshot = room_pdf_snapshot(
                        r_id, plan_ids=self._selected_plan_ids_for_admin()
                    )
                else:
                    plan = self.current_plan()
                    if plan is None:
                        return
                    snapshot = routine_pdf_snapshot(plan.id)
            else:
                if acc is None or acc.teacher_id is None:
                    QMessageBox.warning(
                        self,
                        "Timetable Unavailable",
                        "Sign in with a linked teacher account to export your timetable.",
                    )
                    return
                snapshot = teacher_pdf_snapshot(acc.teacher_id)
            pdf_bytes = build_routine_pdf(snapshot)
            dialog = RoutinePdfPreview(pdf_bytes, snapshot["name"], self)
            if action == "save":
                dialog.save_pdf()
            elif action == "print":
                dialog.print_pdf()
            else:
                dialog.exec()
        except ImportError as error:
            QMessageBox.warning(self, "PDF Dependency Missing",
                "In your activated environment run:\n"
                "python -m pip install reportlab PySide6\n\n" + str(error))
        except Exception as error:
            QMessageBox.warning(self, "Cannot Open PDF", str(error))
        finally:
            if dialog is not None:
                dialog.document.close()
                dialog.buffer.close()
                dialog.deleteLater()

    def edit_routine(self):
        plan = self.current_plan(draft_only=True)
        if plan is None:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("Edit Routine Details")
        dialog.resize(560, 420)
        layout = QVBoxLayout(dialog)
        scope = QLabel(" | ".join(self.row_values(plan)[1:4]))
        scope.setTextFormat(Qt.TextFormat.PlainText)
        scope.setWordWrap(True)
        layout.addWidget(scope)
        form = QFormLayout()
        name = QLineEdit(plan.name)
        name.setMaxLength(150)
        academic_session = QLineEdit(plan.academic_session)
        academic_session.setMaxLength(9)
        form.addRow("Routine Name:", name)
        form.addRow("Academic Session:", academic_session)
        layout.addLayout(form)
        note = QLabel("Batch/Semester stays fixed. Edit class slots from Generate.")
        note.setWordWrap(True)
        layout.addWidget(note)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        try:
            while dialog.exec() == QDialog.DialogCode.Accepted:
                try:
                    update_routine_plan(plan.id, plan.department_id, name.text(),
                                        academic_session.text(), semester_id=plan.semester_id)
                except (ValueError, SQLAlchemyError) as error:
                    QMessageBox.warning(self, "Cannot Edit Routine", str(error))
                    continue
                self.refresh_routines()
                self.status.setText("Routine details saved. Existing classes preserved.")
                break
        finally:
            dialog.deleteLater()

    def delete_routine(self):
        plan = self.current_plan(draft_only=True)
        if plan is None:
            return
        try:
            count = len(get_routine_entries(plan.id))
        except SQLAlchemyError as error:
            QMessageBox.warning(self, "Cannot Read Routine", str(error))
            return
        confirmation = QMessageBox(self)
        confirmation.setIcon(QMessageBox.Icon.Warning)
        confirmation.setTextFormat(Qt.TextFormat.PlainText)
        confirmation.setWindowTitle("Delete Routine")
        confirmation.setText(f'Delete routine "{plan.name}"?')
        confirmation.setInformativeText(
            f"Routine ID: {plan.id}\n" + " | ".join(self.row_values(plan)[1:4])
            + f"\nSession: {plan.academic_session}\n\n"
            + f"The routine and its {count} occupied slot(s) will be deleted.\n"
            + "Other routines and academic data will remain. This cannot be undone."
        )
        confirmation.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel)
        confirmation.button(QMessageBox.StandardButton.Yes).setText("Delete Routine")
        confirmation.setDefaultButton(QMessageBox.StandardButton.Cancel)
        confirmation.setEscapeButton(QMessageBox.StandardButton.Cancel)
        if confirmation.exec() != QMessageBox.StandardButton.Yes:
            return
        try:
            delete_routine_plan(plan.id)
        except (ValueError, SQLAlchemyError) as error:
            QMessageBox.warning(self, "Cannot Delete Routine", str(error))
            return
        self.refresh_routines()
        self.status.setText("The selected routine was deleted.")


def create_routines_page() -> QWidget:
    return RoutinesPage()


def routine_pdf_snapshot(plan_id):
    """Read a consistent snapshot without changing routine data or status."""
    require_admin()
    from sqlalchemy import select, text
    from database import SessionLocal
    from models import (
        Batch, Course, CourseOffering, Department, Room,
        RoutineEntry, RoutinePlan, Semester, Teacher,
    )
    from routine_entry_service import _timing

    with SessionLocal() as session:
        session.execute(text("BEGIN"))
        plan = session.get(RoutinePlan, plan_id)
        if plan is None:
            raise ValueError("This routine no longer exists.")
        semester = session.get(Semester, plan.semester_id) if plan.semester_id else None
        batch = session.get(Batch, semester.batch_id) if semester else None
        department = session.get(Department, plan.department_id)
        if batch is None or department is None or batch.department_id != department.id:
            raise ValueError("Assign this routine to a valid Batch/Semester before exporting.")
        slots, short_break, lunch_start, lunch_end = _timing(session)
        working_days = get_working_days(session)
        slot_map = {slot.number: slot for slot in slots}
        entries = session.scalars(select(RoutineEntry).where(
            RoutineEntry.routine_plan_id == plan.id
        )).all()
        cells = {}
        legend = {}
        unassigned = 0
        for entry in entries:
            slot = slot_map.get(entry.slot_number)
            if entry.semester_id != plan.semester_id:
                raise ValueError("The routine contains a different Semester. Complete the migration first.")
            if (slot is None or slot.start_time != entry.start_time
                    or slot.end_time != entry.end_time or entry.day_of_week not in working_days):
                raise ValueError(
                    "Saved class times differ from Schedule Settings. Restore the original "
                    "settings before previewing or exporting this routine."
                )
            offering = session.get(CourseOffering, entry.course_offering_id)
            course = session.get(Course, offering.course_id) if offering else None
            teacher = session.get(Teacher, offering.teacher_id) if offering else None
            room = session.get(Room, entry.room_id) if entry.room_id else None
            if course is None or teacher is None or offering.semester_id != plan.semester_id:
                raise ValueError("A saved class has missing or inconsistent Course/Teacher data.")
            if entry.room_id is not None and room is None:
                raise ValueError("A saved class refers to a missing Room.")
            code = course.full_code or course.display_code
            from course_service import get_course_short_name
            short_name = get_course_short_name(course, course.title)
            room_text = f"{room.building_name} / {room.room_name}" if room else "Room not assigned"
            unassigned += room is None
            key = (entry.day_of_week, entry.slot_number)
            if key in cells:
                raise ValueError("More than one class occupies the same slot in this routine.")
            cells[key] = {
                "code": code,
                "short_name": short_name,
                "teacher": teacher.code,
                "room": room_text,
                "offering_id": entry.course_offering_id,
                "consecutive_slots": offering.consecutive_slots,
                "is_lab": course.course_category == "Lab",
            }
            legend[(course.id, teacher.id)] = (
                course.full_code, course.display_code, course.title,
                teacher.code, teacher.name, short_name,
            )
        return {
            "name": plan.name,
            "department": f"{department.code} - {department.name}",
            "batch": batch.name,
            "semester": semester_name(semester),
            "academic_session": plan.academic_session,
            "status": plan.status,
            "slots": list(slots),
            "working_days": working_days,
            "short_break": short_break,
            "lunch_start": lunch_start,
            "lunch_end": lunch_end,
            "cells": cells,
            "legend": sorted(legend.values(), key=lambda row: (row[0], row[3])),
            "unassigned": unassigned,
        }


def teacher_pdf_snapshot(teacher_id: int, plan_ids: list[int] | None = None):
    """Read a teacher's weekly timetable snapshot aggregated across permitted plans."""
    acc = require_teacher_timetable_access(teacher_id)
    from sqlalchemy import select, text
    from database import SessionLocal
    from models import (
        Batch, Course, CourseOffering, Department, Room,
        RoutineEntry, RoutinePlan, Semester, Teacher,
    )
    from routine_entry_service import _timing
    from course_service import get_course_short_name

    with SessionLocal() as session:
        session.execute(text("BEGIN"))
        teacher = session.get(Teacher, teacher_id)
        if teacher is None:
            raise ValueError(f"Teacher ID {teacher_id} was not found.")
        department = session.get(Department, teacher.department_id)
        slots, short_break, lunch_start, lunch_end = _timing(session)
        working_days = get_working_days(session)
        slot_map = {slot.number: slot for slot in slots}

        stmt = (
            select(RoutineEntry, RoutinePlan)
            .join(RoutinePlan, RoutinePlan.id == RoutineEntry.routine_plan_id)
            .join(CourseOffering,CourseOffering.id==RoutineEntry.course_offering_id)
            .where(CourseOffering.teacher_id == teacher_id)
        )
        if acc.role != ROLE_ADMIN:
            from routine_conflicts import resource_plan_ids
            stmt = stmt.where(RoutinePlan.status == "Published",RoutinePlan.id.in_(resource_plan_ids()))
        elif plan_ids is not None:
            if not plan_ids:
                stmt = stmt.where(RoutinePlan.id == -1)
            else:
                stmt = stmt.where(RoutinePlan.id.in_(plan_ids))

        rows = session.execute(stmt).all()

        cells = {}
        legend = {}
        unassigned = 0
        sessions_seen = set()
        for entry, plan in rows:
            slot = slot_map.get(entry.slot_number)
            if (
                slot is None
                or slot.start_time != entry.start_time
                or slot.end_time != entry.end_time
                or entry.day_of_week not in working_days
            ):
                raise ValueError(
                    "Saved class times differ from Schedule Settings. Restore the original "
                    "settings before previewing or exporting this timetable."
                )
            offering = session.get(CourseOffering, entry.course_offering_id)
            if offering is None or offering.semester_id!=entry.semester_id or plan.semester_id!=entry.semester_id:
                raise ValueError("A saved class uses a different-semester Course Offering. Correct its assignment before exporting.")
            course = session.get(Course, offering.course_id) if offering else None
            room = session.get(Room, entry.room_id) if entry.room_id else None
            semester = session.get(Semester, entry.semester_id)
            batch = session.get(Batch, semester.batch_id) if semester else None
            if course is None:
                continue
            sessions_seen.add(plan.academic_session)
            code = course.full_code or course.display_code
            short_name = get_course_short_name(course, course.title)
            room_base = f"{room.building_name} / {room.room_name}" if room else "Room not assigned"
            batch_tag = f"{batch.name}" if batch else plan.name
            unassigned += room is None
            key = (entry.day_of_week, entry.slot_number)
            if key in cells:
                raise ValueError(
                    f"Teacher {teacher.code} has overlapping classes on "
                    f"{entry.day_of_week} Slot {entry.slot_number}."
                )
            cells[key] = {
                "code": code,
                "short_name": short_name,
                "teacher": batch_tag,
                "room": room_base,
                "offering_id": entry.course_offering_id,
                "consecutive_slots": offering.consecutive_slots,
                "is_lab": course.course_category == "Lab",
            }
            legend[(course.id, teacher.id)] = (
                course.full_code, course.display_code, course.title,
                teacher.code, teacher.name, short_name,
            )

        session_label = (
            next(iter(sessions_seen))
            if len(sessions_seen) == 1
            else ("Multiple" if sessions_seen else "Current")
        )
        return {
            "name": f"{teacher.name} ({teacher.code}) — Timetable",
            "department": f"{department.code} - {department.name}" if department else "All Departments",
            "batch": teacher.designation or "Faculty",
            "semester": "Published Timetable" if acc.role != ROLE_ADMIN else "Teacher Timetable",
            "academic_session": session_label,
            "status": "Published" if acc.role != ROLE_ADMIN else "Active",
            "slots": list(slots),
            "working_days": working_days,
            "short_break": short_break,
            "lunch_start": lunch_start,
            "lunch_end": lunch_end,
            "cells": cells,
            "legend": sorted(legend.values(), key=lambda row: (row[0], row[3])),
            "unassigned": unassigned,
        }


def room_pdf_snapshot(room_id: int, plan_ids: list[int] | None = None):
    """Read a room's weekly timetable snapshot aggregated across selected plans."""
    require_admin()
    from sqlalchemy import select, text
    from database import SessionLocal
    from models import (
        Batch, Course, CourseOffering, Department, Room,
        RoutineEntry, RoutinePlan, Semester, Teacher,
    )
    from routine_entry_service import _timing
    from course_service import get_course_short_name

    with SessionLocal() as session:
        session.execute(text("BEGIN"))
        room = session.get(Room, room_id)
        if room is None:
            raise ValueError(f"Room ID {room_id} was not found.")
        department = (
            session.get(Department, room.department_id)
            if room.department_id is not None
            else None
        )
        slots, short_break, lunch_start, lunch_end = _timing(session)
        working_days = get_working_days(session)
        slot_map = {slot.number: slot for slot in slots}

        stmt = (
            select(RoutineEntry, RoutinePlan)
            .join(RoutinePlan, RoutinePlan.id == RoutineEntry.routine_plan_id)
            .where(RoutineEntry.room_id == room_id)
        )
        if plan_ids is not None:
            if not plan_ids:
                stmt = stmt.where(RoutinePlan.id == -1)
            else:
                stmt = stmt.where(RoutinePlan.id.in_(plan_ids))

        rows = session.execute(stmt).all()

        cells = {}
        legend = {}
        sessions_seen = set()
        for entry, plan in rows:
            slot = slot_map.get(entry.slot_number)
            if (
                slot is None
                or slot.start_time != entry.start_time
                or slot.end_time != entry.end_time
                or entry.day_of_week not in working_days
            ):
                raise ValueError(
                    "Saved class times differ from Schedule Settings. Restore the original "
                    "settings before previewing or exporting this room timetable."
                )
            offering = session.get(CourseOffering, entry.course_offering_id)
            if offering is None or offering.semester_id!=entry.semester_id or plan.semester_id!=entry.semester_id:
                raise ValueError("A saved class uses a different-semester Course Offering. Correct its assignment before exporting.")
            course = session.get(Course, offering.course_id) if offering else None
            teacher = session.get(Teacher, offering.teacher_id) if offering else None
            semester = session.get(Semester, entry.semester_id)
            batch = session.get(Batch, semester.batch_id) if semester else None
            if course is None or teacher is None:
                continue
            sessions_seen.add(plan.academic_session)
            code = course.full_code or course.display_code
            short_name = get_course_short_name(course, course.title)
            batch_tag = f"{batch.name}" if batch else plan.name
            key = (entry.day_of_week, entry.slot_number)
            if key in cells:
                raise ValueError(
                    f"Room {room.room_name} has overlapping classes on "
                    f"{entry.day_of_week} Slot {entry.slot_number}."
                )
            cells[key] = {
                "code": code,
                "short_name": short_name,
                "teacher": teacher.code,
                "room": batch_tag,
                "offering_id": entry.course_offering_id,
                "consecutive_slots": offering.consecutive_slots,
                "is_lab": course.course_category == "Lab",
            }
            legend[(course.id, teacher.id)] = (
                course.full_code, course.display_code, course.title,
                teacher.code, teacher.name, short_name,
            )

        session_label = (
            next(iter(sessions_seen))
            if len(sessions_seen) == 1
            else ("Multiple" if sessions_seen else "Current")
        )
        return {
            "name": f"{room.building_name} — {room.room_name} Timetable",
            "department": f"{department.code} - {department.name}" if department else "Shared / Central",
            "batch": room.room_type,
            "semester": "Room Weekly Timetable",
            "academic_session": session_label,
            "status": "Active",
            "slots": list(slots),
            "working_days": working_days,
            "short_break": short_break,
            "lunch_start": lunch_start,
            "lunch_end": lunch_end,
            "cells": cells,
            "legend": sorted(legend.values(), key=lambda row: (row[0], row[3])),
            "unassigned": 0,
        }


def _render_light_logo_png_bytes(size: int = 96) -> bytes | None:
    """Render the light-mode SSTU Prohor SVG logo to PNG bytes for ReportLab."""
    from config import get_logo_path

    logo_path = get_logo_path("light")
    if not logo_path.exists():
        return None
    try:
        from PySide6.QtCore import QBuffer, QByteArray, QIODevice
        from PySide6.QtGui import QImage, QPainter
        from PySide6.QtSvg import QSvgRenderer

        renderer = QSvgRenderer(str(logo_path))
        if not renderer.isValid():
            return None
        image = QImage(size, size, QImage.Format.Format_ARGB32)
        image.fill(0)
        painter = QPainter(image)
        renderer.render(painter)
        painter.end()

        byte_array = QByteArray()
        buffer = QBuffer(byte_array)
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        image.save(buffer, "PNG")
        buffer.close()
        return bytes(byte_array)
    except Exception:
        return None


def build_routine_pdf(snapshot):
    """Measure the complete vector layout, then draw exactly one readable page."""
    from io import BytesIO
    from pathlib import Path
    from xml.sax.saxutils import escape
    import reportlab
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER, TA_LEFT
    from reportlab.lib.pagesizes import A4, A3, A2, landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import (
        Image, Paragraph, Spacer, Table, TableStyle,
    )
    from config import APP_NAME
    from app_metadata import DEVELOPER_CREDIT
    from reportlab.pdfgen.canvas import Canvas

    font_dir = Path(reportlab.__file__).parent / "fonts"
    if "RoutineVera" not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont("RoutineVera", str(font_dir / "Vera.ttf")))
        pdfmetrics.registerFont(TTFont("RoutineVeraBold", str(font_dir / "VeraBd.ttf")))
        pdfmetrics.registerFontFamily(
            "RoutineVera", normal="RoutineVera", bold="RoutineVeraBold",
            italic="RoutineVera", boldItalic="RoutineVeraBold",
        )
    # Do not silently print missing-glyph squares in names or course titles.
    text_values = [APP_NAME] + [snapshot[key] for key in (
        "name", "department", "batch", "semester", "academic_session", "status"
    )]
    text_values += [
        value
        for cell in snapshot["cells"].values()
        for value in cell.values()
        if isinstance(value, str)
    ]
    text_values += [value for row in snapshot["legend"] for value in row]
    supported = pdfmetrics.getFont("RoutineVera").face.charToGlyph
    unsupported = sorted({char for value in text_values for char in str(value)
                          if not char.isspace() and ord(char) not in supported})
    if unsupported:
        raise ValueError(
            "The PDF font cannot display these characters: " + " ".join(unsupported[:12])
            + ". Use English text for this version of PDF export."
        )

    margin, top_margin, bottom_margin = 25, 18, 28
    working_days = snapshot.get("working_days", DEFAULT_WORKING_DAYS)
    columns = [(slot.start_time,"class",slot) for slot in snapshot["slots"]]
    columns.append((snapshot["lunch_start"],"lunch",None))
    columns.sort(key=lambda item:item[0])

    navy        = colors.HexColor("#12263d")
    accent      = colors.HexColor("#2563eb")   # vivid blue for accent stripe & underlines
    muted       = colors.HexColor("#52677b")
    light_muted = colors.HexColor("#8a99a8")
    border      = colors.HexColor("#ccd5df")
    border_dark = colors.HexColor("#aab8c8")   # slightly darker for day-col dividers
    day_bg      = colors.HexColor("#e9eff5")
    lunch_bg    = colors.HexColor("#dde7ef")
    row_alt     = colors.HexColor("#f4f7fa")

    light_logo_png = _render_light_logo_png_bytes()

    def make_story(content_width, density, extra_space=0):
        # Keep the original fonts and colors. Tighten only surplus row height
        # and padding; ReportLab still measures every wrapped line and lab span.
        padding,day_minimum,legend_minimum = ((4,50,22),(3,42,20),(2,34,18))[density]
        has_legend = bool(snapshot.get("legend"))
        grid_extra = extra_space*(.65 if has_legend else 1)
        day_extra = grid_extra/max(1,len(working_days))
        styles = {
            "title": ParagraphStyle(
                "title", fontName="RoutineVeraBold", fontSize=14,
                leading=17, alignment=TA_CENTER, textColor=navy, spaceAfter=1,
            ),
            "subtitle": ParagraphStyle(
                "subtitle", fontName="RoutineVera", fontSize=8,
                leading=11, alignment=TA_CENTER, textColor=muted, spaceAfter=0,
            ),
            "head": ParagraphStyle(
                "head", fontName="RoutineVeraBold", fontSize=7.5,
                leading=10, alignment=TA_CENTER, textColor=colors.white,
            ),
            "day": ParagraphStyle(
                "day", fontName="RoutineVeraBold", fontSize=8.5,
                leading=11, alignment=TA_CENTER, textColor=navy,
            ),
            "cell": ParagraphStyle(
                "cell", fontName="RoutineVeraBold", fontSize=8,
                leading=10, alignment=TA_CENTER, textColor=navy,
            ),
            "empty": ParagraphStyle(
                "empty", fontName="RoutineVera", fontSize=9,
                leading=11, alignment=TA_CENTER, textColor=light_muted,
            ),
            "lunch": ParagraphStyle(
                "lunch", fontName="RoutineVeraBold", fontSize=7,
                leading=9, alignment=TA_CENTER, textColor=muted,
            ),
            "legend_head": ParagraphStyle(
                "legend_head", fontName="RoutineVeraBold", fontSize=7.8,
                leading=10, alignment=TA_CENTER, textColor=colors.white,
            ),
            "legend_code": ParagraphStyle(
                "legend_code", fontName="RoutineVeraBold", fontSize=7.8,
                leading=10, alignment=TA_LEFT, textColor=navy,
            ),
            "legend_text": ParagraphStyle(
                "legend_text", fontName="RoutineVera", fontSize=7.5,
                leading=10, alignment=TA_LEFT, textColor=navy,
            ),
            "legend_teacher": ParagraphStyle(
                "legend_teacher", fontName="RoutineVera", fontSize=7.5,
                leading=10, alignment=TA_LEFT, textColor=muted,
            ),
        }

        def paragraph(value, style="cell"):
            return Paragraph(escape(str(value)).replace("\n", "<br/>"), styles[style])

        def clock(value):
            return value.strftime("%I:%M %p").lstrip("0")

        def interval(start, end):
            # Bold start time for better scanability
            return f"<b>{clock(start)}</b><br/>{clock(end)}"

        story = []

        # Center the logo and name as one compact heading, with no logo-only band.
        title = paragraph(snapshot["name"],"title")
        if light_logo_png is not None:
            title_width = min(content_width-30,max(pdfmetrics.stringWidth(line,"RoutineVeraBold",14)
                                                 for line in str(snapshot["name"]).split("\n"))+2)
            heading = Table([[Image(BytesIO(light_logo_png),width=22,height=22),"",title]],
                            colWidths=[22,8,title_width],hAlign="CENTER")
            title_height = title.wrap(title_width,10**9)[1]
            heading.setStyle(TableStyle([
                ("VALIGN",(0,0),(-1,-1),"MIDDLE" if title_height<=22 else "TOP"),
                ("LEFTPADDING",(0,0),(-1,-1),0),("RIGHTPADDING",(0,0),(-1,-1),0),
                ("TOPPADDING",(0,0),(-1,-1),0),("BOTTOMPADDING",(0,0),(-1,-1),0),
            ]))
            story.append(heading)
        else:
            story.append(title)
        story.append(Spacer(1,3))
        meta_line = (
            f"<b>Dept:</b> {escape(snapshot['department'])}"
            f"  &nbsp;|&nbsp;  <b>Batch:</b> {escape(snapshot['batch'])}"
            f"  &nbsp;|&nbsp;  <b>Semester:</b> {escape(snapshot['semester'])}"
            f"  &nbsp;|&nbsp;  <b>Session:</b> {escape(snapshot['academic_session'])}"
        )
        story.append(Paragraph(meta_line, styles["subtitle"]))
        story.append(Spacer(1, 6))

        # 2. Main Routine Timetable (Single Table, Large and Prominent)

        header = [paragraph("DAY / TIME", "head")]
        for _, kind, slot in columns:
            label = (
                interval(snapshot["lunch_start"], snapshot["lunch_end"])
                if kind == "lunch" else interval(slot.start_time, slot.end_time)
            )
            header.append(Paragraph(label, styles["head"]))
        rows = [header]

        for day in working_days:
            row = [paragraph(day[:3].upper(), "day")]
            for _, kind, slot in columns:
                if kind == "lunch":
                    row.append(Paragraph("LUNCH<br/>BREAK", styles["lunch"]))
                    continue
                cell = snapshot["cells"].get((day, slot.number))
                if cell:
                    short = cell.get("short_name", "")
                    if short:
                        code_part = f"<b>{escape(cell['code'])}</b> &nbsp;<font color='#2563eb' size='7'><b>({escape(short)})</b></font>"
                    else:
                        code_part = f"<b>{escape(cell['code'])}</b>"
                    parts = [code_part]
                    if cell.get("teacher"):
                        parts.append(f'<font color="#52677b">{escape(cell["teacher"])}</font>')
                    room = cell.get("room", "")
                    if room and room != "Room not assigned":
                        parts.append(f'<font size="7" color="#6b7f93"><i>{escape(room)}</i></font>')
                    row.append(Paragraph("<br/>".join(parts), styles["cell"]))
                else:
                    row.append(paragraph("\u2014", "empty"))
            rows.append(row)

        day_col_width = 46
        lunch_columns = [i + 1 for i, (_, kind, _) in enumerate(columns) if kind == "lunch"]
        lunch_width = 50
        class_count = len(columns) - len(lunch_columns)
        available = content_width
        class_width = (available - day_col_width - lunch_width * len(lunch_columns)) / max(class_count, 1)
        col_widths = [day_col_width] + [lunch_width if kind == "lunch" else class_width for _, kind, _ in columns]

        routine_table = Table(
            rows,
            colWidths=col_widths,
            repeatRows=1,
            hAlign="CENTER",
            minRowHeights=[28] + [day_minimum+day_extra] * len(working_days),
        )
        table_commands = [
            # Header
            ("BACKGROUND",    (0, 0), (-1, 0), navy),
            ("LINEBELOW",     (0, 0), (-1, 0), 2.0, accent),        # vivid accent underline
            # Grid
            ("GRID",          (0, 0), (-1, -1), 0.4, border),
            # Day column: coloured background + thicker right border
            ("BACKGROUND",    (0, 1), (0, -1), day_bg),
            ("LINEAFTER",     (0, 0), (0, -1), 1.0, border_dark),
            # Alignment & padding
            ("VALIGN",        (0, 0), (-1, -1), "MIDDLE"),
            ("LEFTPADDING",   (0, 0), (-1, -1), 5),
            ("RIGHTPADDING",  (0, 0), (-1, -1), 5),
            ("TOPPADDING",    (0, 0), (-1, -1), padding),
            ("BOTTOMPADDING", (0, 0), (-1, -1), padding),
            ("TOPPADDING",    (0, 1), (-1, -1), padding+day_extra/2),
            ("BOTTOMPADDING", (0, 1), (-1, -1), padding+day_extra/2),
            # Alternating row colours
            ("ROWBACKGROUNDS",(0, 1), (-1, -1), [colors.white, row_alt]),
        ]
        for column in lunch_columns:
            table_commands += [
                ("BACKGROUND", (column, 1), (column, -1), lunch_bg),
                ("LINEBEFORE", (column, 0), (column, -1), 0.8, border_dark),
                ("LINEAFTER",  (column, 0), (column, -1), 0.8, border_dark),
            ]

        # Track whole sessions across the teaching clock, including lunch.
        # Draw each side separately so the lunch column stays visible, without
        # accidentally joining the second half to the next repeated session.
        lab_blocks = {}
        for day in working_days:
            previous, count, block_id = None, 0, 0
            for slot in snapshot['slots']:
                cell = snapshot['cells'].get((day,slot.number))
                if not cell or not cell.get('is_lab') or cell.get('offering_id') is None:
                    previous = None
                    continue
                length = cell.get('consecutive_slots',len(columns))
                continues = (previous is not None and count < length
                    and slot.number == previous[0].number + 1
                    and cell.get('offering_id') == previous[1].get('offering_id')
                    and cell.get('teacher') == previous[1].get('teacher')
                    and cell.get('room') == previous[1].get('room')
                    and consecutive_teaching_times(previous[0].end_time,slot.start_time,
                        snapshot['short_break'],snapshot['lunch_start'],snapshot['lunch_end']))
                if not continues:
                    count, block_id = 0, block_id + 1
                lab_blocks[day,slot.number] = block_id
                count += 1
                previous = slot,cell

        # Merge only the visible teaching cells belonging to the same session.
        lab_bg = colors.HexColor("#e0f2fe")
        for row_idx, day in enumerate(working_days, start=1):
            col_idx = 1
            while col_idx <= len(columns):
                _, kind, slot = columns[col_idx - 1]
                if kind == "lunch" or slot is None:
                    col_idx += 1
                    continue
                cell = snapshot["cells"].get((day, slot.number))
                if cell and cell.get("is_lab") and cell.get("offering_id") is not None:
                    span_end = col_idx
                    while (span_end + 1 <= len(columns)
                           and span_end - col_idx + 1 < cell.get("consecutive_slots", len(columns))):
                        _, next_kind, next_slot = columns[span_end]
                        if next_kind == "lunch" or next_slot is None:
                            break
                        next_cell = snapshot["cells"].get((day, next_slot.number))
                        if (
                            next_cell
                            and next_cell.get("is_lab")
                            and next_cell.get("offering_id") == cell.get("offering_id")
                            and lab_blocks.get((day,next_slot.number)) == lab_blocks.get((day,slot.number))
                        ):
                            span_end += 1
                        else:
                            break
                    table_commands.append(("BACKGROUND", (col_idx, row_idx), (span_end, row_idx), lab_bg))
                    if span_end > col_idx:
                        table_commands.append(("SPAN", (col_idx, row_idx), (span_end, row_idx)))
                    col_idx = span_end + 1
                else:
                    col_idx += 1

        routine_table.setStyle(TableStyle(table_commands))
        story.append(routine_table)

        # 3. Course–Teacher Legend (2 columns, compact)
        legend_entries = snapshot.get("legend", [])
        if legend_entries:
            story.append(Spacer(1, 8 if density==0 else 5))
            half = (len(legend_entries) + 1) // 2
            legend_extra = (extra_space-grid_extra)/half
            legend_header = [
                paragraph("COURSE CODE", "legend_head"),
                paragraph("COURSE TITLE", "legend_head"),
                paragraph("TEACHER", "legend_head"),
                "",
                paragraph("COURSE CODE", "legend_head"),
                paragraph("COURSE TITLE", "legend_head"),
                paragraph("TEACHER", "legend_head"),
            ]
            legend_rows = [legend_header]
            for i in range(half):
                left = legend_entries[i]
                # left[0] is full_code, left[1] is display_code
                left_code    = left[0] or left[1]
                left_title   = left[2]
                left_teacher = f"{left[3]} \u2014 {left[4]}" if left[3] and left[4] else (left[3] or left[4] or "")
                left_short   = left[5] if len(left) > 5 else ""
                left_title_esc = escape(str(left_title))
                if left_short and f"({left_short})" not in left_title_esc:
                    left_title_html = f"{left_title_esc} <b><font color='#2563eb'>({escape(left_short)})</font></b>"
                else:
                    left_title_html = left_title_esc

                if i + half < len(legend_entries):
                    right = legend_entries[i + half]
                    right_code    = right[0] or right[1]
                    right_title   = right[2]
                    right_teacher = f"{right[3]} \u2014 {right[4]}" if right[3] and right[4] else (right[3] or right[4] or "")
                    right_short   = right[5] if len(right) > 5 else ""
                    right_title_esc = escape(str(right_title))
                    if right_short and f"({right_short})" not in right_title_esc:
                        right_title_html = f"{right_title_esc} <b><font color='#2563eb'>({escape(right_short)})</font></b>"
                    else:
                        right_title_html = right_title_esc
                else:
                    right_code, right_title_html, right_teacher = "", "", ""

                legend_rows.append([
                    Paragraph(escape(str(left_code)),    styles["legend_code"]),
                    Paragraph(left_title_html,            styles["legend_text"]),
                    Paragraph(escape(str(left_teacher)), styles["legend_teacher"]),
                    "",
                    Paragraph(escape(str(right_code)),    styles["legend_code"])    if right_code    else "",
                    Paragraph(right_title_html,           styles["legend_text"])   if right_code    else "",
                    Paragraph(escape(str(right_teacher)), styles["legend_teacher"]) if right_teacher else "",
                ])

            legend_half = (content_width-10)/2
            legend_group = [legend_half*.21,legend_half*.49,legend_half*.30]
            legend_col_widths = [*legend_group,10,*legend_group]
            legend_table = Table(
                legend_rows,
                colWidths=legend_col_widths,
                repeatRows=1,
                hAlign="CENTER",
                minRowHeights=[20] + [legend_minimum+legend_extra] * half,
            )
            legend_commands = [
                ("BACKGROUND",    (0, 0), (2, 0), navy),
                ("BACKGROUND",    (4, 0), (6, 0), navy),
                ("LINEBELOW",     (0, 0), (2, 0), 1.5, accent),
                ("LINEBELOW",     (4, 0), (6, 0), 1.5, accent),
                ("GRID",          (0, 0), (2, -1), 0.4, border),
                ("GRID",          (4, 0), (6, -1), 0.4, border),
                ("LINEAFTER",     (0, 0), (0, -1), 0.7, border_dark),
                ("LINEAFTER",     (4, 0), (4, -1), 0.7, border_dark),
                ("VALIGN",        (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING",   (0, 0), (-1, -1), 6),
                ("RIGHTPADDING",  (0, 0), (-1, -1), 6),
                ("TOPPADDING",    (0, 0), (-1, -1), padding),
                ("BOTTOMPADDING", (0, 0), (-1, -1), padding),
                ("TOPPADDING",    (0, 1), (-1, -1), padding+legend_extra/2),
                ("BOTTOMPADDING", (0, 1), (-1, -1), padding+legend_extra/2),
                ("ROWBACKGROUNDS",(0, 1), (2, -1), [colors.white, row_alt]),
                ("ROWBACKGROUNDS",(4, 1), (6, -1), [colors.white, row_alt]),
            ]
            legend_table.setStyle(TableStyle(legend_commands))
            story.append(legend_table)

        return story

    def measure(story, content_width):
        measured = []
        for item in story:
            item_width,item_height = item.wrap(content_width,10**9)
            measured.append((item,item_width,item_height,item.getSpaceBefore(),item.getSpaceAfter()))
        return measured,sum(h+before+after for _,_,h,before,after in measured)

    minimum_width = 46+50+72*len(snapshot["slots"])
    measured = None
    selected_density = 0
    for paper in (A4,A3,A2):
        width,height = landscape(paper)
        content_width = width-2*margin
        if content_width<minimum_width:
            continue
        for density in range(3):
            candidate,needed = measure(make_story(content_width,density),content_width)
            if needed<=height-top_margin-bottom_margin and all(w<=content_width+.01 for _,w,*_ in candidate):
                measured = candidate
                selected_density = density
                break
        if measured is not None:
            break
    if measured is None:
        # Very large aggregated timetables remain one vector page with readable
        # type, rather than silently spilling, dropping rows or shrinking text.
        low = max(landscape(A2)[0],minimum_width+2*margin)
        _,needed = measure(make_story(low-2*margin,0),low-2*margin)
        high = max(low,(needed+top_margin+bottom_margin)*2**.5)
        # Retain the familiar landscape-paper proportions as wrapping changes.
        for _ in range(8):
            candidate_width = (low+high)/2
            _,needed = measure(make_story(candidate_width-2*margin,0),candidate_width-2*margin)
            if needed+top_margin+bottom_margin<=candidate_width/2**.5:
                high = candidate_width
            else:
                low = candidate_width
        width = high
        measured,needed = measure(make_story(width-2*margin,0),width-2*margin)
        height = max(width/2**.5,needed+top_margin+bottom_margin)

    # Give the recovered heading space to both data sections. Keep generous
    # but bounded row spacing, and remeasure before accepting the adjustment.
    used_height = sum(h+before+after for _,_,h,before,after in measured)
    available_height = height-top_margin-bottom_margin
    extra_space = min(28,max(0,available_height-used_height))
    if extra_space:
        candidate,needed = measure(make_story(width-2*margin,selected_density,extra_space),width-2*margin)
        if needed<=available_height+.01:
            measured = candidate

    output = BytesIO()
    canvas = Canvas(output,pagesize=(width,height),pageCompression=1)
    canvas.setTitle(str(snapshot["name"]))
    canvas.setAuthor(APP_NAME)

    def draw_decoration(canvas):
        canvas.saveState()

        # Dual-tone accent stripe at the very top of the page
        canvas.setFillColor(navy)
        canvas.rect(0, height - 6, width, 6, stroke=0, fill=1)
        canvas.setFillColor(accent)
        canvas.rect(0, height - 10, width, 4, stroke=0, fill=1)

        # Footer rule + text
        canvas.setStrokeColor(border)
        canvas.setLineWidth(0.5)
        canvas.line(25, 18, width - 25, 18)
        canvas.setFont("RoutineVera", 7)
        canvas.setFillColor(muted)
        page_number = "Page 1"
        credit_text = DEVELOPER_CREDIT
        page_left = width-margin-pdfmetrics.stringWidth(page_number,"RoutineVera",7)
        credit_right = page_left-18
        credit_left = credit_right-pdfmetrics.stringWidth(credit_text,"RoutineVera",7)
        label = f"{APP_NAME} | {snapshot['name']}".replace("\n"," ")
        label_width = max(0,credit_left-margin-18)
        if pdfmetrics.stringWidth(label,"RoutineVera",7)>label_width:
            while label and pdfmetrics.stringWidth(label+"…","RoutineVera",7)>label_width:
                label = label[:-1]
            label += "…"
        canvas.drawString(margin,9,label)
        canvas.drawRightString(credit_right,9,credit_text)
        canvas.drawRightString(width-margin,9,page_number)

        canvas.restoreState()

    canvas.setFillColor(colors.white)
    canvas.rect(0,0,width,height,stroke=0,fill=1)
    draw_decoration(canvas)
    y = height-top_margin
    for item,item_width,item_height,before,after in measured:
        y -= before+item_height
        item.drawOn(canvas,margin+(width-2*margin-item_width)/2,y)
        y -= after
    canvas.showPage()
    canvas.save()
    return output.getvalue()


def _pdf_paper_size(size):
    """Qt matches standard paper IDs using portrait dimensions."""
    from PySide6.QtCore import QSizeF
    from PySide6.QtGui import QPageSize
    return QPageSize(QSizeF(min(size.width(),size.height()),max(size.width(),size.height())),QPageSize.Unit.Point)


class RoutinePdfPreview(QDialog):
    scroll_body = False

    def __init__(self, pdf_bytes, routine_name, parent=None):
        super().__init__(parent)
        from PySide6.QtCore import QBuffer, QIODevice
        from PySide6.QtPdf import QPdfDocument
        from PySide6.QtPdfWidgets import QPdfView

        self.pdf_bytes = pdf_bytes
        self.routine_name = routine_name
        self.setWindowTitle("Routine Preview & PDF Export")
        self.resize(1150, 780)
        layout = QVBoxLayout(self)
        toolbar = QVBoxLayout()
        controls = CardLayout(card_width=130, max_columns=4)
        label = QLabel("Single-page routine | Save PDF exports exactly this preview.")
        label.setWordWrap(True)
        toolbar.addWidget(label)
        toolbar.addLayout(controls)
        zoom = QComboBox()
        zoom.addItems(["Fit page", "Fit width", "100%", "125%", "150%"])
        controls.addWidget(zoom)
        save_button = QPushButton("Save PDF")
        save_button.setStyleSheet(PRIMARY_BUTTON_STYLE)
        save_button.clicked.connect(self.save_pdf)
        controls.addWidget(save_button)
        print_button = QPushButton("Print")
        print_button.clicked.connect(self.print_pdf)
        controls.addWidget(print_button)
        close_button = QPushButton("Close")
        close_button.clicked.connect(self.reject)
        controls.addWidget(close_button)
        layout.addLayout(toolbar)

        self.buffer = QBuffer(self)
        self.buffer.setData(pdf_bytes)
        self.buffer.open(QIODevice.OpenModeFlag.ReadOnly)
        self.document = QPdfDocument(self)
        self.document.load(self.buffer)
        if self.document.status() != QPdfDocument.Status.Ready:
            raise ValueError("The PDF preview could not be loaded.")
        self.view = QPdfView(self)
        self.view.setDocument(self.document)
        self.view.setPageMode(QPdfView.PageMode.SinglePage if self.document.pageCount()==1 else QPdfView.PageMode.MultiPage)
        self.view.setZoomMode(QPdfView.ZoomMode.FitInView)
        layout.addWidget(self.view, 1)
        page_size = self.document.pagePointSize(0)
        from PySide6.QtGui import QPageSize
        paper = _pdf_paper_size(page_size)
        paper_name = paper.name() if paper.id()!=QPageSize.PageSizeId.Custom else f"{page_size.width()*25.4/72:.0f} × {page_size.height()*25.4/72:.0f} mm"
        label.setText(f"{paper_name} landscape | Save PDF exports exactly this preview.")
        self.message = QLabel("1 page | Complete routine and course list." if self.document.pageCount()==1
                             else f"{self.document.pageCount()} page(s) | Scroll to view all pages.")
        self.message.setWordWrap(True)
        self.message.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.message)

        def change_zoom(index):
            if index < 2:
                mode = QPdfView.ZoomMode.FitInView if index == 0 else QPdfView.ZoomMode.FitToWidth
                self.view.setZoomMode(mode)
            else:
                self.view.setZoomMode(QPdfView.ZoomMode.Custom)
                self.view.setZoomFactor([1.0, 1.25, 1.5][index - 2])
        zoom.currentIndexChanged.connect(change_zoom)

    def save_pdf(self):
        import re
        from pathlib import Path
        from PySide6.QtCore import QIODevice, QSaveFile
        from PySide6.QtWidgets import QFileDialog

        filename = re.sub(r'[^\w .-]', '_', self.routine_name).strip(' .')[:100] or "routine"
        picker = QFileDialog(self, "Save Routine PDF")
        picker.setAcceptMode(QFileDialog.AcceptMode.AcceptSave)
        picker.setFileMode(QFileDialog.FileMode.AnyFile)
        picker.setNameFilter("PDF files (*.pdf)")
        picker.setDefaultSuffix("pdf")
        picker.selectFile(str(Path.home() / f"{filename}.pdf"))
        if picker.exec() != QDialog.DialogCode.Accepted:
            return
        path = Path(picker.selectedFiles()[0])
        if path.suffix.lower() != ".pdf":
            path = Path(str(path) + ".pdf")
            if path.exists():
                answer = QMessageBox.question(
                    self, "Replace PDF", f"Replace the existing file?\n{path}",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
                    QMessageBox.StandardButton.Cancel,
                )
                if answer != QMessageBox.StandardButton.Yes:
                    return
        target = QSaveFile(str(path))
        if not target.open(QIODevice.OpenModeFlag.WriteOnly):
            QMessageBox.warning(self, "Cannot Save PDF", target.errorString())
            return
        if target.write(self.pdf_bytes) != len(self.pdf_bytes):
            error = target.errorString()
            target.cancelWriting()
            QMessageBox.warning(self, "Cannot Save PDF", error)
            return
        if not target.commit():
            QMessageBox.warning(self, "Cannot Save PDF", target.errorString())
            return
        self.message.setText(f"PDF saved: {path}")
        QMessageBox.information(self, "PDF Saved", f"Routine PDF saved successfully.\n{path}")

    def print_pdf(self):
        from PySide6.QtGui import QPageLayout, QPageSize
        from PySide6.QtPrintSupport import QPrinter, QPrintDialog, QAbstractPrintDialog

        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        printer.setResolution(300)
        printer.setDocName(self.routine_name)
        printer.setPageSize(_pdf_paper_size(self.document.pagePointSize(0)))
        printer.setPageOrientation(QPageLayout.Orientation.Landscape)
        printer.setColorMode(QPrinter.ColorMode.Color)
        dialog = QPrintDialog(printer, self)
        dialog.setWindowTitle("Print Routine")
        dialog.setMinMax(1, self.document.pageCount())
        dialog.setFromTo(1, self.document.pageCount())
        dialog.setOption(QAbstractPrintDialog.PrintDialogOption.PrintPageRange, True)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            paint_pdf_to_printer(self.document, printer)
        except Exception as error:
            QMessageBox.warning(self, "Cannot Print Routine", str(error))
            return
        self.message.setText("Routine sent to the selected printer.")


def paint_pdf_to_printer(document, printer):
    """Print selected PDF pages at 300 DPI, preserving page proportions."""
    from PySide6.QtCore import QSize, QRectF
    from PySide6.QtGui import QPainter
    from PySide6.QtPrintSupport import QPrinter

    count = document.pageCount()
    if not count:
        raise ValueError("The PDF contains no pages.")
    if printer.printRange() == QPrinter.PrintRange.PageRange:
        first = max(1, printer.fromPage())
        last = min(count, printer.toPage() or count)
    else:
        first, last = 1, count
    pages = list(range(first - 1, last))
    if not pages:
        raise ValueError("Choose a valid page range.")
    if printer.pageOrder() == QPrinter.PageOrder.LastPageFirst:
        pages.reverse()
    copies = 1 if printer.supportsMultipleCopies() else max(1, printer.copyCount())
    if copies > 1:
        pages = pages * copies if printer.collateCopies() else [page for page in pages for _ in range(copies)]
    painter = QPainter()
    if not painter.begin(printer):
        raise RuntimeError("The selected printer could not start the print job.")
    try:
        for index, page in enumerate(pages):
            if index and not printer.newPage():
                raise RuntimeError("The printer could not create the next page.")
            viewport = painter.viewport()
            page_size = document.pagePointSize(page)
            scale = min(viewport.width() / page_size.width(), viewport.height() / page_size.height())
            pixel_width = max(1, round(page_size.width() * scale))
            pixel_height = max(1, round(page_size.height() * scale))
            # Large single-page canvases must not allocate gigabyte bitmaps.
            # Keep the print destination unchanged while bounding raster memory.
            render_scale = min(1.0,(24_000_000/(pixel_width*pixel_height))**.5)
            image = document.render(page,QSize(max(1,int(pixel_width*render_scale)),
                                               max(1,int(pixel_height*render_scale))))
            if image.isNull():
                raise RuntimeError(f"PDF page {page + 1} could not be rendered.")
            rect = QRectF((viewport.width() - pixel_width) / 2,
                          (viewport.height() - pixel_height) / 2, pixel_width, pixel_height)
            painter.fillRect(rect, Qt.GlobalColor.white)
            painter.drawImage(rect, image)
    finally:
        painter.end()
    if printer.printerState() in (QPrinter.PrinterState.Error, QPrinter.PrinterState.Aborted):
        raise RuntimeError("The printer reported an error or the job was cancelled.")
