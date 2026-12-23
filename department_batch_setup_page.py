import sys
from datetime import date
from sqlalchemy.exc import SQLAlchemyError
from academic_hierarchy import AcademicHierarchy

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QComboBox,
    QFrame,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)
from ui_components import AppButton as QPushButton

from responsive_ui import ResponsiveRow, CardLayout, ContentStack, prepare_page

from batch_service import (
    create_batch,
    delete_batch,
    get_batches,
    update_batch,
)
from department_service import (
    create_department,
    delete_department,
    get_departments,
    update_department,
)
from semester_service import (
    SEMESTER_NAMES,
    YEAR_NAMES,
    create_semester,
    delete_semester,
    get_semesters,
    update_semester,
)
from styles import (
    CANCEL_BUTTON_STYLE,
    DANGER_BUTTON_STYLE,
    PRIMARY_BUTTON_STYLE,
    SECONDARY_BUTTON_STYLE,
    TABLE_STYLE,
)

# ──────────────────────────────────────────────────────────────────────────────
# Sleek Tailwind-inspired Tokens
# ──────────────────────────────────────────────────────────────────────────────

CARD_CONTAINER_STYLE = """
    QFrame#setupCard {
        background-color: #1e293b;
        border: 1px solid #334155;
        border-radius: 12px;
    }
"""

MODE_PILL_ACTIVE = """
    QPushButton {
        background-color: #4f46e5;
        color: #ffffff;
        border: 1px solid #6366f1;
        border-radius: 8px;
        padding: 7px 16px;
        font-size: 12px;
        font-weight: bold;
    }
"""

MODE_PILL_INACTIVE = """
    QPushButton {
        background-color: #0f172a;
        color: #94a3b8;
        border: 1px solid #334155;
        border-radius: 8px;
        padding: 7px 16px;
        font-size: 12px;
        font-weight: 500;
    }
    QPushButton:hover {
        background-color: #1e293b;
        color: #f1f5f9;
        border-color: #475569;
    }
"""

VIEW_PILL_ACTIVE = """
    QPushButton {
        background-color: #312e81;
        color: #e0e7ff;
        border: 1px solid #4f46e5;
        border-radius: 7px;
        padding: 5px 13px;
        font-size: 12px;
        font-weight: bold;
    }
"""

VIEW_PILL_INACTIVE = """
    QPushButton {
        background-color: #1e293b;
        color: #94a3b8;
        border: 1px solid #334155;
        border-radius: 7px;
        padding: 5px 13px;
        font-size: 12px;
    }
    QPushButton:hover {
        background-color: #273549;
        color: #f1f5f9;
        border-color: #475569;
    }
"""

PREVIEW_BADGE_STYLE = (
    "background-color: #1e1b4b; color: #a5b4fc; border: 1px solid #4338ca;"
    " padding: 5px 12px; border-radius: 6px; font-weight: bold; font-size: 13px;"
)

STATS_BADGE_STYLE = (
    "background-color: #0f172a; color: #cbd5e1; border: 1px solid #334155;"
    " padding: 5px 12px; border-radius: 8px; font-weight: 600; font-size: 11px;"
)

CONTEXT_BADGE_STYLE = (
    "background-color: #1e293b; color: #94a3b8; border: 1px solid #334155;"
    " padding: 5px 12px; border-radius: 6px; font-size: 12px;"
)


class DepartmentBatchSetupPage(QWidget):
    """Unified setup page for Departments, Batches, and Semesters.

    Top: Unified setup/input card with linked selection (Dept -> Batch -> Semester).
    Bottom: Full-width combined table showing the academic hierarchy.
    """

    structure_changed = Signal()

    def __init__(self):
        super().__init__()

        self.editing_dept_id: int | None = None
        self.editing_batch_id: int | None = None
        self.editing_sem_id: int | None = None

        self.department_records: dict[int, object] = {}
        self.batch_records: dict[int, object] = {}
        self.semester_records: dict[int, object] = {}

        self.table_view_mode = 0  # 0 = Combined, 1 = Batches, 2 = Departments
        self._guard = False

        self._setup_ui()
        self.load_all_data()

    def showEvent(self, event):
        super().showEvent(event)
        self.load_all_data()

    # ──────────────────────────────────────────────────────────────────────────
    # UI Setup
    # ──────────────────────────────────────────────────────────────────────────

    def _setup_ui(self):
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(16, 12, 16, 16)
        root_layout.setSpacing(12)

        # ── TOP: Unified Setup Card ───────────────────────────────────────────
        card = QFrame()
        card.setObjectName("setupCard")
        card.setStyleSheet(CARD_CONTAINER_STYLE)
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(18, 16, 18, 16)
        card_layout.setSpacing(12)

        # Card Header: Mode Pills + Stats Badge
        top_bar = ResponsiveRow()
        top_bar.setSpacing(8)

        card_title = QLabel("Academic Setup:")
        card_title.setStyleSheet(
            "color: #f1f5f9; font-size: 13px; font-weight: bold; background: transparent;"
        )
        top_bar.addWidget(card_title)

        self.mode_group = QButtonGroup(self)
        self.mode_group.setExclusive(True)

        self.pill_sem = QPushButton("📚 Semester Setup")
        self.pill_sem.setCheckable(True)
        self.pill_sem.setChecked(True)
        self.mode_group.addButton(self.pill_sem, 0)
        top_bar.addWidget(self.pill_sem)

        self.pill_batch = QPushButton("🎓 Batch Setup")
        self.pill_batch.setCheckable(True)
        self.mode_group.addButton(self.pill_batch, 1)
        top_bar.addWidget(self.pill_batch)

        self.pill_dept = QPushButton("🏢 Department Setup")
        self.pill_dept.setCheckable(True)
        self.mode_group.addButton(self.pill_dept, 2)
        top_bar.addWidget(self.pill_dept)

        top_bar.addStretch()

        self.stats_badge = QLabel("0 Depts · 0 Batches · 0 Semesters")
        self.stats_badge.setStyleSheet(STATS_BADGE_STYLE)
        top_bar.addWidget(self.stats_badge)

        card_layout.addLayout(top_bar)
        self._update_mode_pill_styles(0)

        # Subtle divider
        divider = QFrame()
        divider.setFrameShape(QFrame.Shape.HLine)
        divider.setFrameShadow(QFrame.Shadow.Plain)
        divider.setFixedHeight(1)
        divider.setStyleSheet("background-color: #334155; border: none;")
        card_layout.addWidget(divider)

        # Stacked Forms Container
        self.form_stack = ContentStack()
        self.form_stack.addWidget(self._build_semester_form())   # Index 0
        self.form_stack.addWidget(self._build_batch_form())      # Index 1
        self.form_stack.addWidget(self._build_department_form()) # Index 2

        self.mode_group.idClicked.connect(self._switch_form_mode)
        card_layout.addWidget(self.form_stack)

        root_layout.addWidget(card)

        # ── BOTTOM: Full-Width Table & Controls ───────────────────────────────
        table_container = QWidget()
        t_layout = QVBoxLayout(table_container)
        t_layout.setContentsMargins(0, 0, 0, 0)
        t_layout.setSpacing(10)

        # Table Control Bar
        filter_bar = ResponsiveRow()
        filter_bar.setSpacing(8)

        view_lbl = QLabel("View Table:")
        view_lbl.setStyleSheet(
            "color: #cbd5e1; font-weight: bold; font-size: 12px; background: transparent;"
        )
        filter_bar.addWidget(view_lbl)

        self.view_group = QButtonGroup(self)
        self.view_group.setExclusive(True)

        self.btn_view_combined = QPushButton("📋 Full Structure")
        self.btn_view_combined.setCheckable(True)
        self.btn_view_combined.setChecked(True)
        self.view_group.addButton(self.btn_view_combined, 0)
        filter_bar.addWidget(self.btn_view_combined)

        self.btn_view_batches = QPushButton("🎓 Batches Only")
        self.btn_view_batches.setCheckable(True)
        self.view_group.addButton(self.btn_view_batches, 1)
        filter_bar.addWidget(self.btn_view_batches)

        self.btn_view_depts = QPushButton("🏢 Departments Only")
        self.btn_view_depts.setCheckable(True)
        self.view_group.addButton(self.btn_view_depts, 2)
        filter_bar.addWidget(self.btn_view_depts)

        self._update_view_pill_styles(0)
        self.view_group.idClicked.connect(self._switch_view_mode)

        filter_bar.addSpacing(14)

        # Filter Dropdowns
        dept_filter_lbl = QLabel("Dept:")
        dept_filter_lbl.setStyleSheet("color: #94a3b8; font-size: 12px;")
        filter_bar.addWidget(dept_filter_lbl)

        self.filter_dept_combo = QComboBox()
        self.filter_dept_combo.currentIndexChanged.connect(self._on_filter_dept_changed)
        filter_bar.addWidget(self.filter_dept_combo)

        batch_filter_lbl = QLabel("Batch:")
        batch_filter_lbl.setStyleSheet("color: #94a3b8; font-size: 12px;")
        filter_bar.addWidget(batch_filter_lbl)

        self.filter_batch_combo = QComboBox()
        self.filter_batch_combo.currentIndexChanged.connect(self._on_filter_batch_changed)
        filter_bar.addWidget(self.filter_batch_combo)

        filter_bar.addStretch()

        t_layout.addLayout(filter_bar)

        # Table
        self.table = QTableWidget()
        self.table.setStyleSheet(TABLE_STYLE)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(38)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.doubleClicked.connect(self.edit_selected_item)
        self.table.itemSelectionChanged.connect(self._on_table_selection_changed)

        t_layout.addWidget(self.table, 1)

        # Bottom Action Bar
        btn_bar = ResponsiveRow()
        btn_bar.setSpacing(10)

        self.btn_edit_selected = QPushButton("✏️  Edit Selected")
        self.btn_edit_selected.setStyleSheet(SECONDARY_BUTTON_STYLE)
        self.btn_edit_selected.clicked.connect(self.edit_selected_item)
        btn_bar.addWidget(self.btn_edit_selected)

        self.btn_delete_selected = QPushButton("🗑️  Delete Selected")
        self.btn_delete_selected.setStyleSheet(DANGER_BUTTON_STYLE)
        self.btn_delete_selected.clicked.connect(self.delete_selected_item)
        btn_bar.addWidget(self.btn_delete_selected)

        self.btn_refresh = QPushButton("🔄  Reload")
        self.btn_refresh.setStyleSheet(SECONDARY_BUTTON_STYLE)
        self.btn_refresh.clicked.connect(self.load_all_data)
        btn_bar.addWidget(self.btn_refresh)

        btn_bar.addStretch()

        self.selection_status_label = QLabel("Tip: Double-click any row to edit its record.")
        self.selection_status_label.setStyleSheet(CONTEXT_BADGE_STYLE)
        btn_bar.addWidget(self.selection_status_label)

        t_layout.addLayout(btn_bar)

        root_layout.addWidget(table_container, 1)
        AcademicHierarchy(self, card, table_container)
        prepare_page(self)

    # ──────────────────────────────────────────────────────────────────────────
    # Form Builders
    # ──────────────────────────────────────────────────────────────────────────

    def _build_semester_form(self) -> QWidget:
        widget = QWidget()
        vbox = QVBoxLayout(widget)
        vbox.setContentsMargins(0, 2, 0, 2)
        vbox.setSpacing(10)

        # Row 1: Inputs
        row1 = CardLayout(card_width=200)
        row1.setSpacing(14)

        # Department
        dept_box = QVBoxLayout()
        dept_box.setSpacing(4)
        dept_lbl = QLabel("Department:")
        dept_lbl.setStyleSheet("color: #94a3b8; font-size: 11px; font-weight: bold;")
        self.sem_form_dept_combo = QComboBox()
        self.sem_form_dept_combo.currentIndexChanged.connect(self._on_sem_form_dept_changed)
        dept_box.addWidget(dept_lbl)
        dept_box.addWidget(self.sem_form_dept_combo)
        row1.addLayout(dept_box, 3)

        # Batch (linked)
        batch_box = QVBoxLayout()
        batch_box.setSpacing(4)
        batch_lbl = QLabel("Batch:")
        batch_lbl.setStyleSheet("color: #94a3b8; font-size: 11px; font-weight: bold;")
        self.sem_form_batch_combo = QComboBox()
        batch_box.addWidget(batch_lbl)
        batch_box.addWidget(self.sem_form_batch_combo)
        row1.addLayout(batch_box, 3)

        # Year
        year_box = QVBoxLayout()
        year_box.setSpacing(4)
        year_lbl = QLabel("Academic Year:")
        year_lbl.setStyleSheet("color: #94a3b8; font-size: 11px; font-weight: bold;")
        self.year_combo = QComboBox()
        for y_num, y_txt in YEAR_NAMES.items():
            self.year_combo.addItem(f"{y_txt} Year", y_num)
        self.year_combo.currentIndexChanged.connect(self._update_sem_preview)
        year_box.addWidget(year_lbl)
        year_box.addWidget(self.year_combo)
        row1.addLayout(year_box, 2)

        # Semester
        sem_box = QVBoxLayout()
        sem_box.setSpacing(4)
        sem_lbl = QLabel("Semester:")
        sem_lbl.setStyleSheet("color: #94a3b8; font-size: 11px; font-weight: bold;")
        self.sem_in_year_combo = QComboBox()
        for s_num, s_txt in SEMESTER_NAMES.items():
            self.sem_in_year_combo.addItem(f"{s_txt} Semester", s_num)
        self.sem_in_year_combo.currentIndexChanged.connect(self._update_sem_preview)
        sem_box.addWidget(sem_lbl)
        sem_box.addWidget(self.sem_in_year_combo)
        row1.addLayout(sem_box, 2)

        vbox.addLayout(row1)

        # Row 2: Preview & Buttons
        row2 = ResponsiveRow()
        row2.setSpacing(12)

        prev_title = QLabel("Semester Preview:")
        prev_title.setStyleSheet("color: #94a3b8; font-size: 12px; font-weight: bold;")
        row2.addWidget(prev_title)

        self.sem_preview_label = QLabel("1-1 · 1st Year 1st Semester")
        self.sem_preview_label.setStyleSheet(PREVIEW_BADGE_STYLE)
        row2.addWidget(self.sem_preview_label)

        row2.addStretch()

        self.save_sem_btn = QPushButton("Save Semester")
        self.save_sem_btn.setStyleSheet(PRIMARY_BUTTON_STYLE)
        self.save_sem_btn.clicked.connect(self.save_semester)
        row2.addWidget(self.save_sem_btn)

        self.cancel_sem_btn = QPushButton("Cancel Edit")
        self.cancel_sem_btn.setStyleSheet(CANCEL_BUTTON_STYLE)
        self.cancel_sem_btn.setVisible(False)
        self.cancel_sem_btn.clicked.connect(self.reset_semester_form)
        row2.addWidget(self.cancel_sem_btn)

        vbox.addLayout(row2)
        return widget

    def _build_batch_form(self) -> QWidget:
        widget = QWidget()
        vbox = QVBoxLayout(widget)
        vbox.setContentsMargins(0, 2, 0, 2)
        vbox.setSpacing(10)

        # Row 1: Inputs
        row1 = CardLayout(card_width=200)
        row1.setSpacing(14)

        # Department
        dept_box = QVBoxLayout()
        dept_box.setSpacing(4)
        dept_lbl = QLabel("Department:")
        dept_lbl.setStyleSheet("color: #94a3b8; font-size: 11px; font-weight: bold;")
        self.batch_form_dept_combo = QComboBox()
        dept_box.addWidget(dept_lbl)
        dept_box.addWidget(self.batch_form_dept_combo)
        row1.addLayout(dept_box, 3)

        # Batch Name
        name_box = QVBoxLayout()
        name_box.setSpacing(4)
        name_lbl = QLabel("Batch Name:")
        name_lbl.setStyleSheet("color: #94a3b8; font-size: 11px; font-weight: bold;")
        self.batch_name_input = QLineEdit()
        self.batch_name_input.setPlaceholderText("e.g. 18th Batch")
        name_box.addWidget(name_lbl)
        name_box.addWidget(self.batch_name_input)
        row1.addLayout(name_box, 3)

        # Admission Year
        cur_year = date.today().year
        adm_box = QVBoxLayout()
        adm_box.setSpacing(4)
        adm_lbl = QLabel("Admission Year:")
        adm_lbl.setStyleSheet("color: #94a3b8; font-size: 11px; font-weight: bold;")
        self.batch_adm_input = QSpinBox()
        self.batch_adm_input.setRange(1900, cur_year + 1)
        self.batch_adm_input.setValue(cur_year)
        adm_box.addWidget(adm_lbl)
        adm_box.addWidget(self.batch_adm_input)
        row1.addLayout(adm_box, 2)

        # Session Start Year
        sess_box = QVBoxLayout()
        sess_box.setSpacing(4)
        sess_lbl = QLabel("Session Start:")
        sess_lbl.setStyleSheet("color: #94a3b8; font-size: 11px; font-weight: bold;")
        self.batch_sess_input = QSpinBox()
        self.batch_sess_input.setRange(1900, cur_year + 1)
        self.batch_sess_input.setValue(cur_year)
        self.batch_sess_input.valueChanged.connect(self._update_batch_preview)
        sess_box.addWidget(sess_lbl)
        sess_box.addWidget(self.batch_sess_input)
        row1.addLayout(sess_box, 2)

        vbox.addLayout(row1)

        # Row 2: Preview & Buttons
        row2 = ResponsiveRow()
        row2.setSpacing(12)

        prev_title = QLabel("Session Preview:")
        prev_title.setStyleSheet("color: #94a3b8; font-size: 12px; font-weight: bold;")
        row2.addWidget(prev_title)

        self.batch_preview_label = QLabel(f"{cur_year}-{cur_year + 1}")
        self.batch_preview_label.setStyleSheet(PREVIEW_BADGE_STYLE)
        row2.addWidget(self.batch_preview_label)

        row2.addStretch()

        self.save_batch_btn = QPushButton("Save Batch")
        self.save_batch_btn.setStyleSheet(PRIMARY_BUTTON_STYLE)
        self.save_batch_btn.clicked.connect(self.save_batch)
        row2.addWidget(self.save_batch_btn)

        self.cancel_batch_btn = QPushButton("Cancel Edit")
        self.cancel_batch_btn.setStyleSheet(CANCEL_BUTTON_STYLE)
        self.cancel_batch_btn.setVisible(False)
        self.cancel_batch_btn.clicked.connect(self.reset_batch_form)
        row2.addWidget(self.cancel_batch_btn)

        vbox.addLayout(row2)
        return widget

    def _build_department_form(self) -> QWidget:
        widget = QWidget()
        vbox = QVBoxLayout(widget)
        vbox.setContentsMargins(0, 2, 0, 2)
        vbox.setSpacing(10)

        # Row 1: Inputs
        row1 = CardLayout(card_width=200)
        row1.setSpacing(14)

        name_box = QVBoxLayout()
        name_box.setSpacing(4)
        name_lbl = QLabel("Department Full Name:")
        name_lbl.setStyleSheet("color: #94a3b8; font-size: 11px; font-weight: bold;")
        self.dept_name_input = QLineEdit()
        self.dept_name_input.setPlaceholderText("e.g. Computer Science and Engineering")
        name_box.addWidget(name_lbl)
        name_box.addWidget(self.dept_name_input)
        row1.addLayout(name_box, 4)

        code_box = QVBoxLayout()
        code_box.setSpacing(4)
        code_lbl = QLabel("Department Code:")
        code_lbl.setStyleSheet("color: #94a3b8; font-size: 11px; font-weight: bold;")
        self.dept_code_input = QLineEdit()
        self.dept_code_input.setPlaceholderText("e.g. CSE")
        self.dept_code_input.setMaxLength(20)
        code_box.addWidget(code_lbl)
        code_box.addWidget(self.dept_code_input)
        row1.addLayout(code_box, 2)

        vbox.addLayout(row1)

        # Row 2: Actions
        row2 = ResponsiveRow()
        row2.setSpacing(12)
        row2.addStretch()

        self.save_dept_btn = QPushButton("Save Department")
        self.save_dept_btn.setStyleSheet(PRIMARY_BUTTON_STYLE)
        self.save_dept_btn.clicked.connect(self.save_department)
        row2.addWidget(self.save_dept_btn)

        self.cancel_dept_btn = QPushButton("Cancel Edit")
        self.cancel_dept_btn.setStyleSheet(CANCEL_BUTTON_STYLE)
        self.cancel_dept_btn.setVisible(False)
        self.cancel_dept_btn.clicked.connect(self.reset_department_form)
        row2.addWidget(self.cancel_dept_btn)

        vbox.addLayout(row2)
        return widget

    # ──────────────────────────────────────────────────────────────────────────
    # UI Mode & Pill Switchers
    # ──────────────────────────────────────────────────────────────────────────

    def _switch_form_mode(self, mode_id: int):
        self.form_stack.setCurrentIndex(mode_id)
        self._update_mode_pill_styles(mode_id)

    def _update_mode_pill_styles(self, active_id: int):
        self.pill_sem.setStyleSheet(MODE_PILL_ACTIVE if active_id == 0 else MODE_PILL_INACTIVE)
        self.pill_batch.setStyleSheet(MODE_PILL_ACTIVE if active_id == 1 else MODE_PILL_INACTIVE)
        self.pill_dept.setStyleSheet(MODE_PILL_ACTIVE if active_id == 2 else MODE_PILL_INACTIVE)

    def _switch_view_mode(self, view_id: int):
        self.table_view_mode = view_id
        self._update_view_pill_styles(view_id)
        self._populate_table()
        if hasattr(self, 'hierarchy'):
            self.hierarchy.apply_filter()

    def _update_view_pill_styles(self, active_id: int):
        self.btn_view_combined.setStyleSheet(VIEW_PILL_ACTIVE if active_id == 0 else VIEW_PILL_INACTIVE)
        self.btn_view_batches.setStyleSheet(VIEW_PILL_ACTIVE if active_id == 1 else VIEW_PILL_INACTIVE)
        self.btn_view_depts.setStyleSheet(VIEW_PILL_ACTIVE if active_id == 2 else VIEW_PILL_INACTIVE)

    def _update_sem_preview(self):
        y = self.year_combo.currentData() or 1
        s = self.sem_in_year_combo.currentData() or 1
        y_txt = YEAR_NAMES.get(y, f"{y}th Year")
        s_txt = SEMESTER_NAMES.get(s, f"{s}th Semester")
        self.sem_preview_label.setText(f"{y}-{s}")
        self.sem_preview_label.setToolTip(f"{y_txt} Year {s_txt} Semester")

    def _update_batch_preview(self):
        start = self.batch_sess_input.value()
        self.batch_preview_label.setText(f"{start}-{start + 1}")

    # ──────────────────────────────────────────────────────────────────────────
    # Data Loading & Linked Selection
    # ──────────────────────────────────────────────────────────────────────────

    def load_all_data(self):
        self._guard = True
        self.filter_dept_combo.blockSignals(True)
        self.filter_batch_combo.blockSignals(True)
        try:
            departments = get_departments()
            batches = get_batches()
            semesters = get_semesters()

            self.department_records = {d.id: d for d in departments}
            self.batch_records = {b.id: b for b in batches}
            self.semester_records = {s.id: s for s in semesters}

            self.stats_badge.setText(
                f"{len(departments)} Depts · {len(batches)} Batches · {len(semesters)} Semesters"
            )

            # Department Dropdowns
            prev_sem_dept = self.sem_form_dept_combo.currentData()
            prev_batch_dept = self.batch_form_dept_combo.currentData()
            prev_filter_dept = self.filter_dept_combo.currentData()

            self.sem_form_dept_combo.clear()
            self.batch_form_dept_combo.clear()
            self.filter_dept_combo.clear()

            self.filter_dept_combo.addItem("All Departments", None)

            for d in departments:
                label = f"{d.code} - {d.name}"
                self.sem_form_dept_combo.addItem(label, d.id)
                self.batch_form_dept_combo.addItem(label, d.id)
                self.filter_dept_combo.addItem(label, d.id)

            if prev_sem_dept:
                idx = self.sem_form_dept_combo.findData(prev_sem_dept)
                if idx >= 0:
                    self.sem_form_dept_combo.setCurrentIndex(idx)
            if prev_batch_dept:
                idx = self.batch_form_dept_combo.findData(prev_batch_dept)
                if idx >= 0:
                    self.batch_form_dept_combo.setCurrentIndex(idx)
            if prev_filter_dept:
                idx = self.filter_dept_combo.findData(prev_filter_dept)
                if idx >= 0:
                    self.filter_dept_combo.setCurrentIndex(idx)

            # Refresh linked batch dropdown
            self._refresh_sem_form_batches()

            # Refresh filter batch dropdown
            self._refresh_filter_batches()

        finally:
            self._guard = False
            self.filter_dept_combo.blockSignals(False)
            self.filter_batch_combo.blockSignals(False)

        self._populate_table()
        if hasattr(self, 'hierarchy'):
            self.hierarchy.refresh()

    def _on_sem_form_dept_changed(self):
        if self._guard:
            return
        self._refresh_sem_form_batches()

    def _refresh_sem_form_batches(self):
        dept_id = self.sem_form_dept_combo.currentData()
        prev_batch = self.sem_form_batch_combo.currentData()

        self.sem_form_batch_combo.clear()
        if dept_id is None:
            self.sem_form_batch_combo.addItem("No department selected", None)
            self.save_sem_btn.setEnabled(False)
            return

        dept_batches = [b for b in self.batch_records.values() if b.department_id == dept_id]
        if not dept_batches:
            self.sem_form_batch_combo.addItem("No batches in this department", None)
            self.save_sem_btn.setEnabled(False)
            return

        self.save_sem_btn.setEnabled(True)
        for b in dept_batches:
            self.sem_form_batch_combo.addItem(b.name, b.id)

        if prev_batch:
            idx = self.sem_form_batch_combo.findData(prev_batch)
            if idx >= 0:
                self.sem_form_batch_combo.setCurrentIndex(idx)

    def _on_filter_dept_changed(self):
        if self._guard:
            return
        self._refresh_filter_batches()
        self._populate_table()
        if hasattr(self, 'hierarchy'):
            self.hierarchy.apply_filter()

    def _refresh_filter_batches(self):
        dept_id = self.filter_dept_combo.currentData()
        prev_batch = self.filter_batch_combo.currentData()

        self.filter_batch_combo.clear()
        self.filter_batch_combo.addItem("All Batches", None)

        if dept_id is None:
            batches = list(self.batch_records.values())
        else:
            batches = [b for b in self.batch_records.values() if b.department_id == dept_id]

        for b in batches:
            self.filter_batch_combo.addItem(b.name, b.id)

        if prev_batch:
            idx = self.filter_batch_combo.findData(prev_batch)
            if idx >= 0:
                self.filter_batch_combo.setCurrentIndex(idx)

    def _on_filter_batch_changed(self):
        if self._guard:
            return
        self._populate_table()

    def _on_table_selection_changed(self):
        selected_rows = self.table.selectionModel().selectedRows()
        if not selected_rows:
            self.selection_status_label.setText("Tip: Double-click any row to edit its record.")
            return

        row = selected_rows[0].row()
        item = self.table.item(row, 0)
        if not item:
            return

        r_data = item.data(Qt.ItemDataRole.UserRole)
        if not r_data:
            return

        item_type = r_data.get("type")
        if item_type == "semester":
            sem = self.semester_records.get(r_data["sem_id"])
            batch = self.batch_records.get(r_data["batch_id"])
            dept = self.department_records.get(r_data["dept_id"])
            d_code = dept.code if dept else "?"
            b_name = batch.name if batch else "?"
            s_name = sem.name if sem else "?"
            self.selection_status_label.setText(f"Selected: 🏢 {d_code}  ›  🎓 {b_name}  ›  📚 {s_name}")
        elif item_type == "batch":
            batch = self.batch_records.get(r_data["batch_id"])
            dept = self.department_records.get(r_data["dept_id"])
            d_code = dept.code if dept else "?"
            b_name = batch.name if batch else "?"
            self.selection_status_label.setText(f"Selected: 🏢 {d_code}  ›  🎓 {b_name}")
        elif item_type == "department":
            dept = self.department_records.get(r_data["dept_id"])
            d_name = dept.name if dept else "?"
            self.selection_status_label.setText(f"Selected: 🏢 {d_name}")

    # ──────────────────────────────────────────────────────────────────────────
    # Table Population
    # ──────────────────────────────────────────────────────────────────────────

    def _populate_table(self):
        selected = None
        if self.table.currentRow() >= 0 and self.table.selectionModel().selectedRows():
            item = self.table.item(self.table.currentRow(), 0)
            selected = item.data(Qt.ItemDataRole.UserRole) if item else None
        scroll = self.table.verticalScrollBar().value()
        # The shared hierarchy toolbar filters the complete model snapshot.
        # Keep all detailed rows available so Clear never depends on rendered rows.
        filter_dept_id = None if hasattr(self,'hierarchy') else self.filter_dept_combo.currentData()
        filter_batch_id = None if hasattr(self,'hierarchy') else self.filter_batch_combo.currentData()

        if self.table_view_mode == 0:
            # COMBINED VIEW
            self.table.setColumnCount(8)
            self.table.setHorizontalHeaderLabels([
                "ID", "Dept Code", "Department Name", "Batch Name",
                "Admission", "Session", "Sem Code", "Full Semester Name"
            ])
            hdr = self.table.horizontalHeader()
            hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
            hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
            hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
            hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
            hdr.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
            hdr.setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)
            hdr.setSectionResizeMode(6, QHeaderView.ResizeMode.ResizeToContents)
            hdr.setSectionResizeMode(7, QHeaderView.ResizeMode.Stretch)

            rows = []
            for sem in self.semester_records.values():
                batch = self.batch_records.get(sem.batch_id)
                if not batch:
                    continue
                if filter_dept_id and batch.department_id != filter_dept_id:
                    continue
                if filter_batch_id and batch.id != filter_batch_id:
                    continue

                dept = self.department_records.get(batch.department_id)
                dept_code = dept.code if dept else "—"
                dept_name = dept.name if dept else "—"

                y_num = sem.year_number or (((sem.number - 1) // 2) + 1)
                s_num = sem.semester_in_year or (((sem.number - 1) % 2) + 1)
                sem_code = f"{y_num}-{s_num}"
                session_text = f"{batch.session_start_year}-{batch.session_start_year + 1}" if batch.session_start_year else "—"

                rows.append({
                    "type": "semester",
                    "id": sem.id,
                    "dept_id": batch.department_id,
                    "batch_id": batch.id,
                    "sem_id": sem.id,
                    "cols": [
                        str(sem.id), dept_code, dept_name, batch.name,
                        str(batch.admission_year), session_text, sem_code, sem.name
                    ]
                })

            if not filter_batch_id:
                for batch in self.batch_records.values():
                    if filter_dept_id and batch.department_id != filter_dept_id:
                        continue
                    has_sem = any(s.batch_id == batch.id for s in self.semester_records.values())
                    if not has_sem:
                        dept = self.department_records.get(batch.department_id)
                        dept_code = dept.code if dept else "—"
                        dept_name = dept.name if dept else "—"
                        session_text = f"{batch.session_start_year}-{batch.session_start_year + 1}" if batch.session_start_year else "—"
                        rows.append({
                            "type": "batch",
                            "id": batch.id,
                            "dept_id": batch.department_id,
                            "batch_id": batch.id,
                            "sem_id": None,
                            "cols": [
                                f"B-{batch.id}", dept_code, dept_name, batch.name,
                                str(batch.admission_year), session_text, "—", "(No Semesters Added)"
                            ]
                        })

            if not filter_dept_id and not filter_batch_id:
                for dept in self.department_records.values():
                    has_batch = any(b.department_id == dept.id for b in self.batch_records.values())
                    if not has_batch:
                        rows.append({
                            "type": "department",
                            "id": dept.id,
                            "dept_id": dept.id,
                            "batch_id": None,
                            "sem_id": None,
                            "cols": [
                                f"D-{dept.id}", dept.code, dept.name, "(No Batches Added)",
                                "—", "—", "—", "—"
                            ]
                        })

            self.table.setRowCount(len(rows))
            for r_idx, r_data in enumerate(rows):
                for c_idx, val in enumerate(r_data["cols"]):
                    item = QTableWidgetItem(val)
                    item.setData(Qt.ItemDataRole.UserRole, r_data)

                    # Highlight code badges
                    if c_idx == 1:
                        item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    elif c_idx == 6 and val != "—":
                        item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)

                    self.table.setItem(r_idx, c_idx, item)

        elif self.table_view_mode == 1:
            # BATCHES ONLY
            self.table.setColumnCount(6)
            self.table.setHorizontalHeaderLabels([
                "ID", "Dept Code", "Department Name", "Batch Name", "Admission Year", "Session"
            ])
            hdr = self.table.horizontalHeader()
            hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
            hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
            hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
            hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
            hdr.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
            hdr.setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)

            batches = [
                b for b in self.batch_records.values()
                if (filter_dept_id is None or b.department_id == filter_dept_id)
                and (filter_batch_id is None or b.id == filter_batch_id)
            ]
            self.table.setRowCount(len(batches))

            for r_idx, batch in enumerate(batches):
                dept = self.department_records.get(batch.department_id)
                dept_code = dept.code if dept else "—"
                dept_name = dept.name if dept else "—"
                session_text = f"{batch.session_start_year}-{batch.session_start_year + 1}" if batch.session_start_year else "Not set"

                cols = [str(batch.id), dept_code, dept_name, batch.name, str(batch.admission_year), session_text]
                r_data = {"type": "batch", "id": batch.id, "batch_id": batch.id, "dept_id": batch.department_id}

                for c_idx, val in enumerate(cols):
                    item = QTableWidgetItem(val)
                    item.setData(Qt.ItemDataRole.UserRole, r_data)
                    self.table.setItem(r_idx, c_idx, item)

        elif self.table_view_mode == 2:
            # DEPARTMENTS ONLY
            self.table.setColumnCount(4)
            self.table.setHorizontalHeaderLabels(["ID", "Code", "Department Full Name", "Batches Enrolled"])
            hdr = self.table.horizontalHeader()
            hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
            hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
            hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
            hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)

            depts = [
                d for d in self.department_records.values()
                if filter_dept_id is None or d.id == filter_dept_id
            ]
            self.table.setRowCount(len(depts))

            for r_idx, dept in enumerate(depts):
                b_count = sum(1 for b in self.batch_records.values() if b.department_id == dept.id)
                cols = [str(dept.id), dept.code, dept.name, f"{b_count} batches"]
                r_data = {"type": "department", "id": dept.id, "dept_id": dept.id}

                for c_idx, val in enumerate(cols):
                    item = QTableWidgetItem(val)
                    item.setData(Qt.ItemDataRole.UserRole, r_data)
                    self.table.setItem(r_idx, c_idx, item)

        if selected:
            for row in range(self.table.rowCount()):
                data = self.table.item(row, 0).data(Qt.ItemDataRole.UserRole)
                if data and (data.get('type'), data.get('id')) == (selected.get('type'), selected.get('id')):
                    self.table.selectRow(row)
                    break
        self.table.verticalScrollBar().setValue(scroll)
        if hasattr(self,'hierarchy'):
            self.hierarchy.apply_filter()

    # ──────────────────────────────────────────────────────────────────────────
    # Edit / Delete Selected
    # ──────────────────────────────────────────────────────────────────────────

    def edit_selected_item(self):
        selected_rows = self.table.selectionModel().selectedRows()
        if not selected_rows:
            QMessageBox.warning(self, "No Row Selected", "Please select a row from the table first.")
            return

        row = selected_rows[0].row()
        item = self.table.item(row, 0)
        if not item:
            return

        r_data = item.data(Qt.ItemDataRole.UserRole)
        if not r_data:
            return

        item_type = r_data.get("type")

        if item_type == "semester":
            sem_id = r_data["sem_id"]
            sem = self.semester_records.get(sem_id)
            if not sem:
                return

            self._switch_form_mode(0)
            self.editing_sem_id = sem.id

            batch = self.batch_records.get(sem.batch_id)
            if batch:
                dept_idx = self.sem_form_dept_combo.findData(batch.department_id)
                if dept_idx >= 0:
                    self.sem_form_dept_combo.setCurrentIndex(dept_idx)
                batch_idx = self.sem_form_batch_combo.findData(batch.id)
                if batch_idx >= 0:
                    self.sem_form_batch_combo.setCurrentIndex(batch_idx)

            y_idx = self.year_combo.findData(sem.year_number)
            if y_idx >= 0:
                self.year_combo.setCurrentIndex(y_idx)

            s_idx = self.sem_in_year_combo.findData(sem.semester_in_year)
            if s_idx >= 0:
                self.sem_in_year_combo.setCurrentIndex(s_idx)

            self.save_sem_btn.setText("Update Semester")
            self.cancel_sem_btn.setVisible(True)

        elif item_type == "batch":
            batch_id = r_data["batch_id"]
            batch = self.batch_records.get(batch_id)
            if not batch:
                return

            self._switch_form_mode(1)
            self.editing_batch_id = batch.id

            dept_idx = self.batch_form_dept_combo.findData(batch.department_id)
            if dept_idx >= 0:
                self.batch_form_dept_combo.setCurrentIndex(dept_idx)

            self.batch_name_input.setText(batch.name)
            self.batch_adm_input.setValue(batch.admission_year)
            self.batch_sess_input.setValue(
                batch.session_start_year if batch.session_start_year is not None else batch.admission_year
            )

            self.save_batch_btn.setText("Update Batch")
            self.cancel_batch_btn.setVisible(True)
            self.batch_name_input.setFocus()

        elif item_type == "department":
            dept_id = r_data["dept_id"]
            dept = self.department_records.get(dept_id)
            if not dept:
                return

            self._switch_form_mode(2)
            self.editing_dept_id = dept.id
            self.dept_name_input.setText(dept.name)
            self.dept_code_input.setText(dept.code)

            self.save_dept_btn.setText("Update Department")
            self.cancel_dept_btn.setVisible(True)
            self.dept_name_input.setFocus()

        if hasattr(self, 'hierarchy'):
            # Detailed-table editing reuses the same contextual inline editor.
            self.hierarchy.active_editor = None
            parent_id = r_data.get('batch_id') if item_type == 'semester' else r_data.get('dept_id')
            key = r_data.get({'semester':'sem_id','batch':'batch_id','department':'dept_id'}[item_type])
            self.hierarchy.open_editor(item_type, key, parent_id)

    def delete_context(self, kind, key):
        records = {'department':self.department_records, 'batch':self.batch_records, 'semester':self.semester_records}[kind]
        record = records.get(key)
        if record is None:
            return
        if QMessageBox.question(self, f'Delete {kind}', f'Delete {kind} "{record.name}"?',
                               QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                               QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        try:
            {'department':delete_department,'batch':delete_batch,'semester':delete_semester}[kind](key)
        except (ValueError, SQLAlchemyError) as error:
            QMessageBox.warning(self, f'Cannot delete {kind}', str(error))
            return
        if hasattr(self, 'hierarchy') and self.hierarchy.selected_key == (kind,key):
            self.hierarchy.close_editor()
        self.load_all_data()
        self.structure_changed.emit()

    def delete_selected_item(self):
        selected_rows = self.table.selectionModel().selectedRows()
        if not selected_rows:
            QMessageBox.warning(self, "No Row Selected", "Please select a row from the table first.")
            return

        row = selected_rows[0].row()
        item = self.table.item(row, 0)
        if not item:
            return

        r_data = item.data(Qt.ItemDataRole.UserRole)
        if not r_data:
            return

        item_type = r_data.get("type")

        if item_type == "semester":
            sem_id = r_data["sem_id"]
            sem = self.semester_records.get(sem_id)
            if not sem:
                return

            ans = QMessageBox.question(
                self,
                "Delete Semester",
                f"Delete semester '{sem.name}'?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if ans != QMessageBox.StandardButton.Yes:
                return

            try:
                delete_semester(sem_id)
            except ValueError as e:
                QMessageBox.warning(self, "Cannot Delete Semester", str(e))
                return

            if self.editing_sem_id == sem_id:
                self.reset_semester_form()

            self.load_all_data()
            self.structure_changed.emit()
            QMessageBox.information(self, "Deleted", "Semester deleted successfully.")

        elif item_type == "batch":
            batch_id = r_data["batch_id"]
            batch = self.batch_records.get(batch_id)
            if not batch:
                return

            ans = QMessageBox.question(
                self,
                "Delete Batch",
                f"Delete batch '{batch.name}'?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if ans != QMessageBox.StandardButton.Yes:
                return

            try:
                delete_batch(batch_id)
            except ValueError as e:
                QMessageBox.warning(self, "Cannot Delete Batch", str(e))
                return

            if self.editing_batch_id == batch_id:
                self.reset_batch_form()

            self.load_all_data()
            self.structure_changed.emit()
            QMessageBox.information(self, "Deleted", f"Batch '{batch.name}' deleted successfully.")

        elif item_type == "department":
            dept_id = r_data["dept_id"]
            dept = self.department_records.get(dept_id)
            if not dept:
                return

            ans = QMessageBox.question(
                self,
                "Delete Department",
                f"Delete department '{dept.code}'?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if ans != QMessageBox.StandardButton.Yes:
                return

            try:
                delete_department(dept_id)
            except (ValueError, Exception) as e:
                msg = str(e)
                if "IntegrityError" in type(e).__name__ or "FOREIGN KEY" in msg.upper():
                    msg = "This department is being used by batches or other academic records and cannot be deleted."
                QMessageBox.warning(self, "Cannot Delete Department", msg)
                return

            if self.editing_dept_id == dept_id:
                self.reset_department_form()

            self.load_all_data()
            self.structure_changed.emit()
            QMessageBox.information(self, "Deleted", f"Department '{dept.code}' deleted successfully.")

    # ──────────────────────────────────────────────────────────────────────────
    # Save & Reset Operations
    # ──────────────────────────────────────────────────────────────────────────

    def save_semester(self):
        batch_id = self.sem_form_batch_combo.currentData()
        if batch_id is None:
            QMessageBox.warning(self, "Cannot Save Semester", "Please select a valid batch.")
            return

        year_number = self.year_combo.currentData()
        sem_number = self.sem_in_year_combo.currentData()

        try:
            if self.editing_sem_id is None:
                sem_id = create_semester(
                    batch_id=batch_id,
                    year_number=year_number,
                    semester_in_year=sem_number,
                )
                msg = f"Semester saved successfully.\nID: {sem_id}"
            else:
                sem_id = self.editing_sem_id
                update_semester(
                    semester_id=sem_id,
                    batch_id=batch_id,
                    year_number=year_number,
                    semester_in_year=sem_number,
                )
                msg = "Semester updated successfully."
        except ValueError as e:
            QMessageBox.warning(self, "Cannot Save Semester", str(e))
            return

        QMessageBox.information(self, "Success", msg)
        self.reset_semester_form()
        self.load_all_data()
        self.structure_changed.emit()

    def reset_semester_form(self):
        self.editing_sem_id = None
        self.year_combo.setCurrentIndex(0)
        self.sem_in_year_combo.setCurrentIndex(0)
        self.save_sem_btn.setText("Save Semester")
        self.cancel_sem_btn.setVisible(False)
        self._update_sem_preview()
        if hasattr(self, 'hierarchy'):
            self.hierarchy.close_editor()

    def save_batch(self):
        dept_id = self.batch_form_dept_combo.currentData()
        if dept_id is None:
            QMessageBox.warning(self, "Cannot Save Batch", "Please select a valid department.")
            return

        name = self.batch_name_input.text()
        admission = self.batch_adm_input.value()
        session_start = self.batch_sess_input.value()

        try:
            if self.editing_batch_id is None:
                batch_id = create_batch(
                    department_id=dept_id,
                    name=name,
                    admission_year=admission,
                    session_start_year=session_start,
                )
                msg = f"Batch saved successfully.\nID: {batch_id}"
            else:
                batch_id = self.editing_batch_id
                update_batch(
                    batch_id=batch_id,
                    department_id=dept_id,
                    name=name,
                    admission_year=admission,
                    session_start_year=session_start,
                )
                msg = "Batch updated successfully."
        except ValueError as e:
            QMessageBox.warning(self, "Cannot Save Batch", str(e))
            return

        QMessageBox.information(self, "Success", msg)
        self.reset_batch_form()
        self.load_all_data()
        self.structure_changed.emit()

    def reset_batch_form(self):
        self.editing_batch_id = None
        self.batch_name_input.clear()
        cur_year = date.today().year
        self.batch_adm_input.setValue(cur_year)
        self.batch_sess_input.setValue(cur_year)
        self.save_batch_btn.setText("Save Batch")
        self.cancel_batch_btn.setVisible(False)
        self.batch_name_input.setFocus()
        if hasattr(self, 'hierarchy'):
            self.hierarchy.close_editor()

    def save_department(self):
        name = self.dept_name_input.text()
        code = self.dept_code_input.text()

        try:
            if self.editing_dept_id is None:
                dept_id = create_department(name, code)
                msg = f"Department saved successfully.\nID: {dept_id}"
            else:
                dept_id = self.editing_dept_id
                update_department(dept_id, name, code)
                msg = "Department updated successfully."
        except ValueError as e:
            QMessageBox.warning(self, "Cannot Save Department", str(e))
            return

        QMessageBox.information(self, "Success", msg)
        self.reset_department_form()
        self.load_all_data()
        self.structure_changed.emit()

    def reset_department_form(self):
        self.editing_dept_id = None
        self.dept_name_input.clear()
        self.dept_code_input.clear()
        self.save_dept_btn.setText("Save Department")
        self.cancel_dept_btn.setVisible(False)
        self.dept_name_input.setFocus()
        if hasattr(self, 'hierarchy'):
            self.hierarchy.close_editor()


def create_department_batch_setup_page() -> QWidget:
    return DepartmentBatchSetupPage()
