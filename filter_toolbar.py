"""Shared, view-only filters over complete, permission-scoped record snapshots."""
from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import QComboBox, QLabel, QLineEdit, QVBoxLayout, QWidget

from responsive_ui import CardLayout, ResponsiveRow, WrappingLabel, prepare_page
from styles import DESCRIPTION_STYLE, SECONDARY
from ui_components import action_button, outline_icon

UNASSIGNED = '__unassigned__'


def values(record, key):
    value = record.get(key)
    if isinstance(value, (set, frozenset, tuple, list)):
        return set(value) or {UNASSIGNED}
    return {UNASSIGNED if value is None or value == '' else value}


class FilterToolbar(QWidget):
    changed = Signal()

    def __init__(self, specs=(), *, placeholder='Search records…', parent=None):
        super().__init__(parent)
        self.records = []
        self.labels = {}
        self.combos = {}
        self.specs = {}
        self._updating = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        row = ResponsiveRow()
        self.search = QLineEdit()
        self.search.setPlaceholderText(placeholder)
        self.search.setAccessibleName(placeholder)
        self.search.addAction(outline_icon('search'), QLineEdit.ActionPosition.LeadingPosition)
        row.addWidget(self.search, 1)
        self.clear_button = action_button('Clear filters', 'close')
        self.clear_button.clicked.connect(self.clear)
        row.addWidget(self.clear_button)
        layout.addLayout(row)
        self.fields = CardLayout(card_width=170, max_columns=4)
        self.fields.setSpacing(10)
        self.summary = WrappingLabel('Showing 0 of 0')
        self.summary.setStyleSheet(DESCRIPTION_STYLE)
        layout.addWidget(self.summary)
        self.active = WrappingLabel()
        self.active.setStyleSheet(f'color: {SECONDARY}; font-size: 12px; background: transparent;')
        self.active.hide()
        layout.addWidget(self.active)
        # Keep the count and active selections above wrapping secondary fields.
        layout.addLayout(self.fields)
        self.empty = WrappingLabel()
        self.empty.setStyleSheet(DESCRIPTION_STYLE)
        self.empty.hide()
        layout.addWidget(self.empty)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(250)
        self.timer.timeout.connect(self._emit_change)
        self.search.textChanged.connect(lambda: self.timer.start())
        for spec in specs:
            self.add_filter(*spec)
        prepare_page(self)

    def add_filter(self, key, caption, all_text=None, parents=(), *, combo=None, static=()):
        if not static:
            static = {'type': ('Theory','Lab') if caption=='Course type' else (),
                      'status': ('Draft','Published'),
                      'placement': ('Pending','Partially scheduled','Fully scheduled')}.get(key,())
        combo = combo or QComboBox()
        combo.setAccessibleName(f'Filter by {caption.lower()}')
        combo.setMinimumWidth(0)
        pair = QVBoxLayout()
        pair.setSpacing(4)
        label = QLabel(caption)
        label.setStyleSheet(DESCRIPTION_STYLE)
        label.setBuddy(combo)
        pair.addWidget(label)
        pair.addWidget(combo)
        self.fields.addLayout(pair, 1)
        self.combos[key] = combo
        self.specs[key] = (caption, all_text or f'All {caption.lower()}', tuple(parents), tuple(static))
        combo.addItem(self.specs[key][1], None)
        combo.currentIndexChanged.connect(self._emit_change)
        return combo

    def set_records(self, records, labels=None):
        # IDs, rather than rendered rows or display names, identify records.
        self.records = list({record['id']: record for record in records}.values())
        self.labels = labels or {}
        self._emit_change()

    def _refresh_options(self):
        for key, combo in self.combos.items():
            _, all_text, parents, static = self.specs[key]
            previous = combo.currentData()
            scoped = [r for r in self.records if all(
                self.combos[p].currentData() is None or self.combos[p].currentData() in values(r, p)
                for p in parents)]
            choices = set(static)
            for record in scoped:
                choices.update(values(record, key))
            names = self.labels.get(key, {})
            options = [(None,all_text)] + [(value,str(names.get(value, 'Unassigned' if value == UNASSIGNED else value)))
                       for value in sorted(choices,key=lambda v:str(names.get(v,v)).casefold())]
            if [(combo.itemData(i),combo.itemText(i)) for i in range(combo.count())] == options:
                combo.setToolTip(combo.currentText())
                continue
            combo.blockSignals(True)
            combo.clear()
            for value,caption in options:
                combo.addItem(caption,value)
            combo.setCurrentIndex(max(0, combo.findData(previous)))
            combo.setToolTip(combo.currentText())
            combo.blockSignals(False)

    def _emit_change(self, *_):
        if self._updating:
            return
        self.timer.stop()
        self._updating = True
        try:
            self._refresh_options()
            self.set_result_count(len(self.matching_records()), len(self.records))
        finally:
            self._updating = False
        self.changed.emit()

    def matches(self, record):
        query = self.search.text().strip().casefold()
        searchable = record.get('search', '')
        fields = [searchable] if isinstance(searchable,str) else searchable
        return (not query or any(query in str(value or '').casefold() for value in fields)) and all(
            combo.currentData() is None or combo.currentData() in values(record, key)
            for key, combo in self.combos.items())

    def matching_records(self):
        return [record for record in self.records if self.matches(record)]

    def matching_ids(self):
        return {record['id'] for record in self.matching_records()}

    def is_active(self):
        return bool(self.search.text().strip() or any(c.currentData() is not None for c in self.combos.values()))

    def set_result_count(self, shown, total, unit=''):
        self.summary.setText(f'Showing {shown} of {total}' + (f' {unit}' if unit else ''))
        selected = [f'{self.specs[key][0]}: {combo.currentText()}' for key, combo in self.combos.items()
                    if combo.currentData() is not None]
        if self.search.text().strip():
            selected.insert(0, f'Search: {self.search.text().strip()}')
        self.active.setText('Active filters · ' + ' · '.join(selected))
        self.active.setVisible(bool(selected))
        self.empty.setText('No matching records — use Clear filters to reset.' if total else 'No records yet.')
        self.empty.setVisible(shown == 0)

    def clear(self):
        self.timer.stop()
        self._updating = True
        self.search.blockSignals(True)
        self.search.clear()
        self.search.blockSignals(False)
        for combo in self.combos.values():
            combo.blockSignals(True)
            combo.setCurrentIndex(0)
            combo.blockSignals(False)
        self._updating = False
        self._emit_change()
