"""Department/batch hierarchy and contextual editors over the existing setup page."""
from ui_components import IconLabel
from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QLineEdit, QMenu, QSizePolicy, QTabBar, QVBoxLayout, QWidget,
)

from responsive_ui import CardLayout, ContentStack, ResponsiveRow, WrappingLabel, prepare_page
from styles import (
    ACCENT, BORDER, DESCRIPTION_STYLE, SECTION_TITLE_STYLE,
    PRIMARY_BUTTON_STYLE, SECONDARY_BUTTON_STYLE, SECONDARY, TEXT,
)
from ui_components import action_button, badge, icon_button, outline_icon
from filter_toolbar import FilterToolbar
from filter_records import DEPARTMENT, BATCH, SEMESTER, structure_records


SURFACE = '#172A40'
INSET = '#122438'
EDGE = '#3D556E'
SEGMENTED_STYLE = f'''
QTabBar {{ background: transparent; }}
QTabBar::tab {{ background: {INSET}; color: {TEXT}; border: 1px solid {EDGE};
    border-radius: 8px; padding: 8px 18px; font-size: 16px; margin: 0 8px 0 0; }}
QTabBar::tab:last {{ margin-right: 0; }}
QTabBar::tab:selected {{ background: {ACCENT}; border-color: {ACCENT}; font-weight: 600; }}
QTabBar::tab:hover:!selected {{ background: #233750; }}
QTabBar::tab:focus {{ border-color: {TEXT}; }}
QTabBar QToolButton {{ background: {INSET}; border: 1px solid {EDGE}; padding: 0; min-width: 0; min-height: 0; }}
'''


def structure_badge(text, *, code=False, semester=False):
    widget = badge(text)
    background = '#34426D' if code else '#343C68' if semester else '#293D55'
    widget.setStyleSheet(f'background: {background}; color: {TEXT}; border: 1px solid {EDGE if semester else background}; '
                        f'border-radius: 7px; padding: 4px 11px; font-size: {17 if code else 15}px; '
                        f'font-weight: {600 if code or semester else 400};')
    return widget


def row_icon(name, size=24):
    widget = IconLabel(name, size, '#C2D1E5')
    widget.setFixedSize(size + 2, size + 2)
    return widget


def row_action(name, tooltip, callback):
    widget = icon_button(name, tooltip, callback)
    widget.setFixedSize(36, 36)
    widget.setIconSize(QSize(20, 20))
    widget.setStyleSheet(f'''QToolButton {{ background: {INSET}; border: 1px solid {EDGE};
        border-radius: 8px; padding: 0; min-height: 0; min-width: 0; }}
        QToolButton:hover {{ background: #283D57; border-color: {SECONDARY}; }}
        QToolButton:focus {{ border-color: {ACCENT}; }}''')
    return widget


def vertical_divider():
    widget = QFrame()
    widget.setFixedSize(1, 28)
    widget.setStyleSheet(f'background: {EDGE}; border: none;')
    return widget


class StructureHeading(WrappingLabel):
    def sizeHint(self):
        # Prefer one line when the row has room, while retaining native wrapping.
        return QSize(self.fontMetrics().horizontalAdvance(self.text()) + 4,
                     self.fontMetrics().height())


class RowHeader(QFrame):
    def __init__(self, toggle, parent=None):
        super().__init__(parent)
        self.toggle = toggle
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.toggle()
            event.accept()
        else:
            super().mouseReleaseEvent(event)


class ExpandableRow(QFrame):
    def __init__(self, title, *, expanded=False, nested=False):
        super().__init__()
        self.expanded = expanded
        self.forced = False
        self.setObjectName('structureRow')
        self.setSizePolicy(QSizePolicy.Policy.Expanding,QSizePolicy.Policy.Preferred)
        self.setStyleSheet(f'QFrame#structureRow {{ background: {INSET if nested else SURFACE}; border: 1px solid {EDGE}; border-radius: 10px; }} QFrame#structureRow[editing="true"] {{ background: #1D294B; border: 2px solid {ACCENT}; }}')
        self.outer = QVBoxLayout(self)
        self.outer.setContentsMargins(12 if nested else 16,8 if nested else 12,12 if nested else 16,8 if nested else 12)
        self.outer.setSpacing(10)
        self.header = RowHeader(self.toggle, self)
        self.header_layout = ResponsiveRow(self.header, breakpoint=600)
        self.header_layout.setSpacing(12)
        self.identity = QHBoxLayout()
        self.identity.setContentsMargins(0,0,0,0)
        self.identity.setSpacing(12)
        self.chevron = icon_button('chevron-right',f'Expand {title}',self.toggle)
        self.identity.addWidget(self.chevron)
        self.heading = StructureHeading(title)
        self.heading.setStyleSheet(f'font-size: {18 if nested else 20}px; font-weight: 600; color: {TEXT}; background: transparent;')
        self.header_layout.addLayout(self.identity,1)
        self.outer.addWidget(self.header)
        self.editor_slot = QVBoxLayout()
        self.editor_slot.setContentsMargins(0,0,0,0)
        self.outer.addLayout(self.editor_slot)
        self.body = QWidget()
        self.body.setStyleSheet('background: transparent;')
        self.body_layout = QVBoxLayout(self.body)
        self.body_layout.setContentsMargins(0 if nested else 6,0,0,0)
        self.body_layout.setSpacing(10)
        self.outer.addWidget(self.body)
        self.set_expanded(expanded)

    def toggle(self, *_):
        if not self.forced:
            self.set_expanded(not self.expanded)

    def set_expanded(self, expanded):
        self.expanded = expanded
        self._update_expansion()

    def force_expanded(self, forced):
        self.forced = forced
        self._update_expansion()

    def _update_expansion(self):
        shown = self.expanded or self.forced
        self.body.setVisible(shown and not self.property('inlineSemesterEditor'))
        self.chevron.setIcon(outline_icon('chevron-down' if shown else 'chevron-right'))
        self.chevron.setToolTip('Collapse row' if shown else 'Expand row')
        self.chevron.setEnabled(not self.forced)


class AcademicHierarchy(QWidget):
    def __init__(self, page, editor_card, detailed_table):
        super().__init__(page)
        self.page, self.editor_card = page, editor_card
        self.department_rows, self.batch_rows = {}, {}
        self.active_editor = None
        self._opening = False
        self.selected_key = None
        root = page.layout()
        while root.count():
            item = root.takeAt(0)
            if item.widget():
                item.widget().hide()
        root.setContentsMargins(0,16,0,0)
        root.setSpacing(20)
        root.addWidget(self)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0,0,0,0)
        layout.setSpacing(16)
        self.tabs = QTabBar()
        self.tabs.setStyleSheet(SEGMENTED_STYLE)
        self.tabs.setDrawBase(False)
        self.tabs.setIconSize(QSize(24,24))
        self.tabs.setExpanding(False)
        self.tabs.setUsesScrollButtons(True)
        for text,icon in [('Departments','department'),('Batches','users'),('Semesters','calendar'),('Detailed table','file')]:
            self.tabs.addTab(outline_icon(icon),text)
        # Keep the detailed view available without making it a fourth segment.
        self.tabs.setTabVisible(3,False)
        view_row = ResponsiveRow(breakpoint=600)
        view_row.addWidget(self.tabs,1,Qt.AlignmentFlag.AlignLeft)
        self.detailed_button = action_button('Detailed table','file')
        self.detailed_button.setStyleSheet(SECONDARY_BUTTON_STYLE.replace('font-size: 13px','font-size: 14px'))
        self.detailed_button.setCheckable(True)
        self.detailed_button.clicked.connect(lambda:self.tabs.setCurrentIndex(3))
        self.detailed_button.setToolTip('Open the detailed academic data table')
        view_row.addWidget(self.detailed_button)
        layout.addLayout(view_row)
        page.filter_dept_combo.currentIndexChanged.disconnect()
        page.filter_batch_combo.currentIndexChanged.disconnect()
        self.filters = FilterToolbar(placeholder='Search department, batch or semester…')
        self.filters.add_filter(*DEPARTMENT, combo=page.filter_dept_combo)
        self.filters.add_filter(*BATCH, combo=page.filter_batch_combo)
        self.filters.add_filter(*SEMESTER)
        self.filters.add_filter('session','Session','All sessions',('department','batch'))
        self.filters.add_filter('year','Academic year','All years',('department','batch'))
        self.search = self.filters.search
        layout.addWidget(self.filters)
        self.add_department = action_button('+ Department', primary=True)
        self.search.setStyleSheet(f'font-size: 16px; background: {INSET}; border: 1px solid {EDGE}; border-radius: 8px; padding: 9px 12px;')
        self.search.setMinimumHeight(42)
        page.filter_dept_combo.setStyleSheet(f'font-size: 16px; background: {INSET}; border: 1px solid {EDGE}; border-radius: 8px; padding: 9px 12px;')
        self.add_department.setStyleSheet(PRIMARY_BUTTON_STYLE.replace('font-size: 13px','font-size: 16px'))
        self.add_department.setMinimumHeight(42)
        self.add_department.clicked.connect(lambda:self.open_editor('department'))
        layout.addWidget(self.add_department,0,Qt.AlignmentFlag.AlignRight)
        section = QHBoxLayout()
        section_icon = row_icon('department',28)
        section.addWidget(section_icon)
        self.section_title = QLabel('Departments & batches')
        self.section_title.setStyleSheet(f'font-size: 24px; font-weight: 600; color: {TEXT}; background: transparent;')
        self.section_title.setWordWrap(True)
        section.addWidget(self.section_title)
        section.setSpacing(16)
        separator = QFrame()
        separator.setFrameShape(QFrame.Shape.HLine)
        separator.setStyleSheet(f'background: {BORDER}; border: none;')
        separator.setFixedHeight(1)
        section.addWidget(separator,1)
        layout.addLayout(section)
        self.editor_home = QVBoxLayout()
        self.editor_home.setContentsMargins(0,0,0,0)
        layout.addLayout(self.editor_home)
        self.editor_home.addWidget(editor_card)
        editor_card.setSizePolicy(QSizePolicy.Policy.Expanding,QSizePolicy.Policy.Preferred)
        page.form_stack.setSizePolicy(QSizePolicy.Policy.Expanding,QSizePolicy.Policy.Preferred)
        # Keep the old forms, fields and save handlers; discard only their redundant mode chrome.
        top = editor_card.layout().itemAt(0).layout()
        for index in range(top.count()):
            widget = top.itemAt(index).widget()
            if widget:
                widget.hide()
        editor_card.layout().removeItem(top)
        top.setParent(None)
        self._old_mode_layout = top
        divider = editor_card.layout().itemAt(0).widget()
        divider.hide()
        editor_card.layout().removeWidget(divider)
        self.editor_title = WrappingLabel('Add department')
        self.editor_title.setStyleSheet(SECTION_TITLE_STYLE)
        editor_card.layout().insertWidget(0,self.editor_title)
        editor_card.setStyleSheet(f'QFrame#setupCard {{ background: {SURFACE}; border: 1px solid #5A718D; border-radius: 9px; }}')
        self.editor_notice = QLabel()
        self.editor_notice.setWordWrap(True)
        self.editor_notice.setStyleSheet(DESCRIPTION_STYLE)
        self.editor_notice.hide()
        editor_card.layout().addWidget(self.editor_notice)
        # A compact contextual semester editor: year, term, preview, then footer.
        semester_form = page.form_stack.widget(0).layout()
        field_row = semester_form.itemAt(0).layout()
        field_row.card_width = 140
        preview_pair = QVBoxLayout()
        preview_label = QLabel('Preview')
        preview_label.setStyleSheet(DESCRIPTION_STYLE)
        preview_pair.addWidget(preview_label)
        preview_pair.addWidget(page.sem_preview_label,0,Qt.AlignmentFlag.AlignLeft)
        field_row.addLayout(preview_pair)
        for index in range(field_row.count()):
            pair = field_row.itemAt(index).layout()
            if pair:
                for item_index in range(pair.count()):
                    widget = pair.itemAt(item_index).widget()
                    if isinstance(widget,QLabel) and widget is not page.sem_preview_label:
                        widget.setStyleSheet(f'font-size: 14px; color: {SECONDARY}; background: transparent;')
        page.sem_preview_label.setProperty('badge',True)
        page.sem_preview_label.setStyleSheet(f'background: #343C68; color: {TEXT}; border: 1px solid {ACCENT}; border-radius: 7px; padding: 5px 16px; font-size: 18px; font-weight: 600;')
        for combo in (page.year_combo,page.sem_in_year_combo):
            combo.setStyleSheet(f'font-size: 16px; background: {INSET}; border: 1px solid #657D97; border-radius: 7px; padding: 8px 12px;')
        page.save_sem_btn.setStyleSheet(PRIMARY_BUTTON_STYLE.replace('font-size: 13px','font-size: 16px'))
        page.cancel_sem_btn.setStyleSheet(SECONDARY_BUTTON_STYLE.replace('font-size: 13px','font-size: 16px'))
        old_actions = semester_form.itemAt(1).layout()
        for i in range(old_actions.count()):
            widget = old_actions.itemAt(i).widget()
            if isinstance(widget,QLabel):
                widget.hide()
        semester_form.removeItem(old_actions)
        footer = QHBoxLayout()
        footer.addStretch()
        footer.addWidget(page.save_sem_btn)
        footer.addWidget(page.cancel_sem_btn)
        semester_form.removeItem(field_row)
        field_row.setParent(None)
        compact_row = ResponsiveRow(breakpoint=840)
        self.semester_caption = WrappingLabel('+ Add semester')
        self.semester_caption.setStyleSheet(f'font-size: 18px; font-weight: 600; color: {TEXT}; background: transparent;')
        caption_cell = QWidget()
        caption_cell.setSizePolicy(QSizePolicy.Policy.Preferred,QSizePolicy.Policy.Expanding)
        caption_layout = QVBoxLayout(caption_cell)
        caption_layout.setContentsMargins(0,0,0,0)
        caption_layout.addStretch()
        caption_layout.addWidget(self.semester_caption)
        caption_layout.addStretch()
        compact_row.addWidget(caption_cell)
        compact_row.addLayout(field_row, 1)
        compact_row.addLayout(footer)
        semester_form.addLayout(compact_row)
        QWidget.setTabOrder(page.year_combo, page.sem_in_year_combo)
        QWidget.setTabOrder(page.sem_in_year_combo, page.save_sem_btn)
        QWidget.setTabOrder(page.save_sem_btn, page.cancel_sem_btn)
        editor_card.hide()
        self.stack = ContentStack()
        self.list_content = QWidget()
        self.list_content.setStyleSheet('background: transparent;')
        self.list_layout = QVBoxLayout(self.list_content)
        self.list_layout.setContentsMargins(0,0,0,0)
        self.list_layout.setSpacing(12)
        self.stack.addWidget(self.list_content)
        self.stack.addWidget(detailed_table)
        layout.addWidget(self.stack,1)
        self.empty = QFrame()
        empty_layout = QVBoxLayout(self.empty)
        empty_layout.setContentsMargins(20,24,20,24)
        self.empty_text = WrappingLabel('No departments yet. Add a department to start your academic structure.')
        self.empty_text.setStyleSheet(DESCRIPTION_STYLE)
        empty_layout.addWidget(self.empty_text)
        self.empty_add = action_button('+ Department',primary=True)
        self.empty_add.clicked.connect(lambda:self.open_editor('department'))
        empty_layout.addWidget(self.empty_add,0,Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(self.empty)
        footer = QHBoxLayout()
        footer.addWidget(row_icon('layers'))
        footer.addWidget(page.stats_badge,1)
        footer_divider = QFrame()
        footer_divider.setFixedHeight(1)
        footer_divider.setStyleSheet(f'background: {EDGE}; border: none;')
        layout.addWidget(footer_divider)
        layout.addLayout(footer)
        page.stats_badge.setStyleSheet(f'font-size: 16px; color: {SECONDARY}; background: transparent;')
        page.stats_badge.show()
        for label in detailed_table.findChildren(QLabel):
            if label.text() in ('Dept:','Batch:'):
                label.hide()
        self.filters.changed.connect(self.apply_filter)
        self.tabs.currentChanged.connect(self.set_view)
        for button in (page.cancel_sem_btn,page.cancel_batch_btn,page.cancel_dept_btn):
            button.clicked.connect(self.close_editor)
        page.hierarchy = self
        self.filters.bind_layout(layout)
        self.set_view(0)

    def set_view(self, index):
        self.stack.setCurrentIndex(1 if index == 3 else 0)
        self.detailed_button.setChecked(index==3)
        self.section_title.setText(['Departments & batches','Batches','Semesters','Detailed academic data'][index])
        self.apply_filter()

    def _remember_state(self):
        return ({key:row.expanded for key,row in self.department_rows.items()},
                {key:row.expanded for key,row in self.batch_rows.items()})

    def refresh(self):
        department_state,batch_state = self._remember_state()
        active = self.active_editor
        if active:
            self.editor_home.addWidget(self.editor_card)
            self.editor_card.hide()
        while self.list_layout.count():
            widget = self.list_layout.takeAt(0).widget()
            if widget:
                widget.hide()
                widget.deleteLater()
        self.department_rows, self.batch_rows = {}, {}
        departments = self.page.department_records
        batches = self.page.batch_records
        semesters = self.page.semester_records
        self.page.stats_badge.setText(f'{len(departments)} departments · {len(batches)} batches')
        self.page.stats_badge.setToolTip(f'{len(semesters)} semesters')
        for dept in departments.values():
            row = ExpandableRow(dept.name,expanded=department_state.get(dept.id,False))
            icon = row_icon('department',26)
            row.identity.addWidget(icon)
            row.identity.addWidget(structure_badge(dept.code,code=True))
            row.identity.addWidget(vertical_divider())
            row.identity.addWidget(row.heading)
            group = [batch for batch in batches.values() if batch.department_id==dept.id]
            row.batch_count = structure_badge(f'{len(group)} batch' + ('es' if len(group)!=1 else ''))
            row.identity.addWidget(row.batch_count)
            row.identity.addStretch(1)
            department_actions = QHBoxLayout()
            add = action_button('+ Batch',primary=True)
            add.setStyleSheet(PRIMARY_BUTTON_STYLE.replace('font-size: 13px','font-size: 16px'))
            add.clicked.connect(lambda _=False,key=dept.id:self.open_editor('batch',parent_id=key))
            department_actions.addWidget(add)
            department_actions.addWidget(row_action('more','Department actions',lambda _=False,key=dept.id:self.department_menu(key)))
            row.header_layout.addLayout(department_actions)
            row.batches = {}
            self.department_rows[dept.id] = row
            self.list_layout.addWidget(row)
            for batch in group:
                child = ExpandableRow(batch.name,expanded=batch_state.get(batch.id,False),nested=True)
                batch_icon = row_icon('users',24)
                child.identity.addWidget(batch_icon)
                child.identity.addWidget(child.heading,1)
                session = batch.session_start_year or batch.admission_year
                session_label = QLabel(f'Session: {session}–{session+1}')
                session_label.setToolTip(f'Admission: {batch.admission_year}')
                session_label.setWordWrap(True)
                session_label.setStyleSheet(f'font-size: 15px; color: {SECONDARY}; background: transparent;')
                metadata = ResponsiveRow(breakpoint=0)
                session_row = QHBoxLayout()
                session_row.addWidget(vertical_divider())
                session_row.addWidget(row_icon('calendar',22))
                session_row.addWidget(session_label,1)
                metadata.addLayout(session_row,1)
                terms = [sem for sem in semesters.values() if sem.batch_id==batch.id]
                chips = ResponsiveRow(breakpoint=0)
                child.term_chips = {}
                for sem in terms:
                    chip = structure_badge(self.semester_code(sem),semester=True)
                    chips.addWidget(chip)
                    child.term_chips[sem.id] = chip
                term_group = QHBoxLayout()
                term_label = QLabel('Semesters:')
                term_label.setStyleSheet(f'font-size: 15px; color: {SECONDARY}; background: transparent;')
                term_group.addWidget(term_label)
                term_group.addLayout(chips)
                metadata.addLayout(term_group)
                actions = QHBoxLayout()
                actions.setSpacing(6)
                actions.addWidget(row_action('edit','Edit batch',lambda _=False,key=batch.id:self.open_editor('batch',key)))
                actions.addWidget(row_action('trash','Delete batch',lambda _=False,key=batch.id:self.page.delete_context('batch',key)))
                child.header_layout.setStretch(0,0)
                child.header_layout.addLayout(metadata,1)
                child.header_layout.addLayout(actions)
                child.term_rows = {}
                for sem in terms:
                    term_cell = QWidget()
                    term_row = ResponsiveRow(term_cell)
                    label = WrappingLabel(f'{self.semester_code(sem)}  ·  {sem.name}')
                    label.setStyleSheet(DESCRIPTION_STYLE)
                    term_row.addWidget(label,1)
                    term_actions = QHBoxLayout()
                    term_actions.setSpacing(6)
                    term_actions.addWidget(icon_button('edit','Edit semester',lambda _=False,key=sem.id:self.open_editor('semester',key)))
                    term_actions.addWidget(icon_button('trash','Delete semester',lambda _=False,key=sem.id:self.page.delete_context('semester',key)))
                    term_row.addLayout(term_actions)
                    child.body_layout.addWidget(term_cell)
                    child.term_rows[sem.id] = term_cell
                add_sem = action_button('+ Semester','plus')
                add_sem.clicked.connect(lambda _=False,key=batch.id:self.open_editor('semester',parent_id=key))
                child.body_layout.addWidget(add_sem,0,Qt.AlignmentFlag.AlignLeft)
                row.body_layout.addWidget(child)
                row.batches[batch.id] = child
                self.batch_rows[batch.id] = child
            if not group:
                text = QLabel('No batches in this department. Add a batch to continue.')
                text.setWordWrap(True)
                text.setStyleSheet(DESCRIPTION_STYLE)
                row.body_layout.addWidget(text)
        if active:
            self._place_editor(*active)
        self.list_layout.addStretch()
        records, labels = structure_records(list(departments.values()), list(batches.values()), list(semesters.values()))
        self.filters.set_records(records, labels)
        prepare_page(self)
        self.apply_filter()

    @staticmethod
    def semester_code(semester):
        year = semester.year_number or (semester.number+1)//2
        term = semester.semester_in_year or (semester.number-1)%2+1
        return f'{year}-{term}'

    def apply_filter(self, *_):
        # Combo boxes emit while load_all_data replaces the records. Filter
        # once the existing refresh guard releases, with the rebuilt rows.
        if self.page._guard:
            return
        records = self.filters.matching_records()
        departments = {r['department'] for r in records}
        batches = {r['batch'] for r in records}
        semesters = {r['semester'] for r in records}
        active = self.filters.is_active()
        mode = self.tabs.currentIndex()
        visible = 0
        for key,row in self.department_rows.items():
            matches = 0
            for batch_id,child in row.batches.items():
                match = batch_id in batches
                child.setVisible(match)
                child.force_expanded(bool(active and match) or mode==2)
                for sem_id, term in getattr(child,'term_rows',{}).items():
                    term.setVisible(sem_id in semesters)
                for sem_id, chip in child.term_chips.items():
                    chip.setVisible(sem_id in semesters)
                matches += int(match)
            show = key in departments
            row.setVisible(show)
            row.force_expanded(bool(active and matches) or mode in (1,2))
            row.batch_count.setText(f'{matches} of {len(row.batches)} batches' if active else
                                    f'{len(row.batches)} batch' + ('es' if len(row.batches)!=1 else ''))
            visible += int(show)
        empty = visible==0 and mode!=3
        self.empty.setVisible(empty)
        self.empty_add.setVisible(not self.page.department_records)
        self.empty_text.setText('No departments yet. Add a department to start your academic structure.' if not self.page.department_records else 'No matching records. Use Clear All to reset.')
        for table_row in range(self.page.table.rowCount()):
            item = self.page.table.item(table_row,0)
            data = item.data(Qt.ItemDataRole.UserRole) if item else None
            match = data is not None and any(
                r['department']==data.get('dept_id') and
                (data.get('batch_id') is None or r['batch']==data['batch_id']) and
                (data.get('sem_id') is None or r['semester']==data['sem_id']) for r in records)
            self.page.table.setRowHidden(table_row,not match)
        if mode in (1,2):
            dimension = 'batch' if mode==1 else 'semester'
            selected = {r[dimension] for r in records if r[dimension] is not None}
            total = {r[dimension] for r in self.filters.records if r[dimension] is not None}
            self.filters.set_result_count(len(selected),len(total),'batches' if mode==1 else 'semesters')
        elif mode==3:
            self.filters.set_result_count(sum(not self.page.table.isRowHidden(i) for i in range(self.page.table.rowCount())),
                                          self.page.table.rowCount(),'records')
        else:
            self.filters.set_result_count(visible,len({r['department'] for r in self.filters.records}),'departments')
        if mode!=3:
            self.filters.empty.hide()  # The hierarchy's contextual empty card provides this message.

    def department_menu(self, key):
        menu = QMenu(self)
        menu.addAction(outline_icon('edit'),'Edit department',lambda:self.open_editor('department',key))
        menu.addAction(outline_icon('trash'),'Delete department',lambda:self.page.delete_context('department',key))
        menu.exec(QCursor.pos())
        menu.deleteLater()

    def open_editor(self, kind, key=None, parent_id=None):
        mode = {'semester':0,'batch':1,'department':2}[kind]
        if self.active_editor is not None:
            self.editor_notice.setText('Save or cancel the current editor before opening another record.')
            self.editor_notice.show()
            return
        self._opening = True
        reset = getattr(self.page,f'reset_{kind}_form')
        reset()
        self.page._switch_form_mode(mode)
        if kind=='department':
            if key is not None:
                record = self.page.department_records[key]
                self.page.editing_dept_id = key
                self.page.dept_name_input.setText(record.name)
                self.page.dept_code_input.setText(record.code)
        elif kind=='batch':
            record = self.page.batch_records.get(key)
            if record:
                self.page.editing_batch_id = key
                parent_id = record.department_id
                self.page.batch_name_input.setText(record.name)
                self.page.batch_adm_input.setValue(record.admission_year)
                self.page.batch_sess_input.setValue(record.session_start_year or record.admission_year)
            self.page.batch_form_dept_combo.setCurrentIndex(self.page.batch_form_dept_combo.findData(parent_id))
            self._hide_pair(self.page.batch_form_dept_combo, hidden=key is None)
        else:
            record = self.page.semester_records.get(key)
            if record:
                self.page.editing_sem_id = key
                parent_id = record.batch_id
                self.page.year_combo.setCurrentIndex(self.page.year_combo.findData(record.year_number or (record.number+1)//2))
                self.page.sem_in_year_combo.setCurrentIndex(self.page.sem_in_year_combo.findData(record.semester_in_year or (record.number-1)%2+1))
            batch = self.page.batch_records[parent_id]
            self.page.sem_form_dept_combo.setCurrentIndex(self.page.sem_form_dept_combo.findData(batch.department_id))
            self.page._refresh_sem_form_batches()
            self.page.sem_form_batch_combo.setCurrentIndex(self.page.sem_form_batch_combo.findData(parent_id))
            self._hide_pair(self.page.sem_form_dept_combo)
            self._hide_pair(self.page.sem_form_batch_combo)
        self._opening = False
        self.active_editor = (kind,key,parent_id)
        self.selected_key = (kind,key)
        self.editor_title.setText(f'{"Edit" if key is not None else "Add"} {kind}')
        self.editor_title.setVisible(kind!='semester')
        self.semester_caption.setText(f'+ {"Edit" if key is not None else "Add"} semester')
        self.editor_notice.setText('')
        self.editor_notice.hide()
        getattr(self.page,{'department':'save_dept_btn','batch':'save_batch_btn','semester':'save_sem_btn'}[kind]).setText('Save')
        cancel = getattr(self.page,{'department':'cancel_dept_btn','batch':'cancel_batch_btn','semester':'cancel_sem_btn'}[kind])
        cancel.setText('Cancel')
        cancel.setVisible(True)
        self._place_editor(kind,key,parent_id)

    def _hide_pair(self, combo, hidden=True):
        parent = combo.parentWidget()
        if parent is None:
            return
        # The existing field-pair layouts let us hide context labels without replacing fields.
        for layout in parent.findChildren(QVBoxLayout):
            if any(layout.itemAt(i).widget() is combo for i in range(layout.count())):
                for i in range(layout.count()):
                    widget = layout.itemAt(i).widget()
                    if widget:
                        widget.setVisible(not hidden)
                break

    def _place_editor(self, kind, key, parent_id):
        target = None
        if kind=='semester':
            target = self.batch_rows.get(parent_id)
            if target:
                for row in self.department_rows.values():
                    if parent_id in row.batches:
                        row.set_expanded(True)
                target.set_expanded(True)
        elif kind=='batch':
            target = self.batch_rows.get(key) if key is not None else self.department_rows.get(parent_id)
            if key is None and target:
                target.set_expanded(True)
        elif key is not None:
            target = self.department_rows.get(key)
        (target.editor_slot if target else self.editor_home).addWidget(self.editor_card)
        if target:
            target.setProperty('editing',True)
            target.setProperty('inlineSemesterEditor',kind=='semester')
            target._update_expansion()
            target.style().unpolish(target)
            target.style().polish(target)
        self.editor_card.show()
        self.editor_card.setFocus()
        ancestor = self.parentWidget()
        from PySide6.QtWidgets import QScrollArea
        while ancestor:
            if isinstance(ancestor,QScrollArea):
                ancestor.ensureWidgetVisible(self.editor_card,16,16)
                break
            ancestor = ancestor.parentWidget()

    def close_editor(self, *_):
        if self._opening:
            return
        self.editor_card.hide()
        for row in [*self.department_rows.values(),*self.batch_rows.values()]:
            row.setProperty('editing',False)
            row.setProperty('inlineSemesterEditor',False)
            row._update_expansion()
            row.style().unpolish(row)
            row.style().polish(row)
        self.editor_home.addWidget(self.editor_card)
        self.active_editor = None
        self.editor_notice.setText('')
