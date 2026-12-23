"""View-only, permission-scoped catalog facets shared by all browsing pages."""
from PySide6.QtCore import QTimer, Qt, Signal
from PySide6.QtWidgets import QComboBox, QLineEdit, QScrollArea, QVBoxLayout, QWidget

from responsive_ui import ResponsiveRow, WrappingLabel, prepare_page
from styles import DESCRIPTION_STYLE
from ui_components import action_button, outline_icon
from filter_widgets import ActiveFilters, FacetSection, FilterResults, make_filter_drawer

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
        self.records, self.labels, self.combos, self.specs = [],{},{},{}
        self.sections, self._selected = {},{}
        self._updating = False
        self._results_host = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0,0,0,0)
        layout.setSpacing(8)
        row = ResponsiveRow()
        self.search = QLineEdit()
        self.search.setPlaceholderText(placeholder)
        self.search.setAccessibleName(placeholder)
        self.search.addAction(outline_icon('search'),QLineEdit.ActionPosition.LeadingPosition)
        row.addWidget(self.search,1)
        self.clear_button = action_button('Clear All','close')
        self.clear_button.clicked.connect(self.clear)
        row.addWidget(self.clear_button)
        self.filter_button = action_button('Filters','settings')
        self.filter_button.setCheckable(True)
        self.filter_button.setAccessibleName('Open filters')
        self.filter_button.clicked.connect(self._toggle_panel)
        row.addWidget(self.filter_button)
        layout.addLayout(row)
        self.summary = WrappingLabel('Showing 0 of 0')
        self.summary.setStyleSheet(DESCRIPTION_STYLE)
        layout.addWidget(self.summary)
        self.active = ActiveFilters()
        self.active.hide()
        layout.addWidget(self.active)
        self.empty = WrappingLabel()
        self.empty.setStyleSheet(DESCRIPTION_STYLE)
        self.empty.hide()
        layout.addWidget(self.empty)
        self.panel = QScrollArea()
        self.panel.setWidgetResizable(True)
        self.panel.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.panel.setMinimumWidth(0)
        self.panel.setAccessibleName('Filter options')
        panel_body = QWidget()
        panel_body.setMinimumWidth(0)
        self.fields = QVBoxLayout(panel_body)
        self.fields.setContentsMargins(0,0,8,0)
        self.fields.setSpacing(10)
        self.panel.setWidget(panel_body)
        self.drawer = make_filter_drawer(self)
        self.drawer_body.addWidget(self.panel,1)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(250)
        self.timer.timeout.connect(self._emit_change)
        self.search.textChanged.connect(lambda:self.timer.start())
        for spec in specs:
            self.add_filter(*spec)
        QWidget.setTabOrder(self.search,self.clear_button)
        QWidget.setTabOrder(self.clear_button,self.filter_button)
        prepare_page(self)

    def add_filter(self, key, caption, all_text=None, parents=(), *, combo=None, static=()):
        if not static:
            static = {'type':('Theory','Lab') if caption=='Course type' else (),
                      'status':('Draft','Published'),
                      'placement':('Pending','Partially scheduled','Fully scheduled')}.get(key,())
        # Retain native selection adapters for existing page integrations; only
        # checkbox facets are presented. Scheduling/form combos are independent.
        combo = combo or QComboBox()
        combo.setParent(self)
        combo.hide()
        combo.setMinimumWidth(0)
        combo.setAccessibleName(f'Filter by {caption.lower()}')
        self.combos[key] = combo
        self.specs[key] = (caption,all_text or f'All {caption.lower()}',tuple(parents),tuple(static))
        self._selected[key] = set()
        combo.blockSignals(True)
        combo.clear()
        combo.addItem(self.specs[key][1],None)
        combo.blockSignals(False)
        combo.currentIndexChanged.connect(lambda *_:self._combo_changed(key))
        section = FacetSection(key,caption,self._toggle_value,expanded=len(self.sections)<2)
        self.sections[key] = section
        self.fields.addWidget(section)
        return combo

    def bind_layout(self, layout):
        """Place existing result widgets beside facets without recreating them."""
        index = layout.indexOf(self)
        if index<0:
            raise ValueError('The filter toolbar must belong to this layout.')
        content = QWidget()
        body = QVBoxLayout(content)
        body.setContentsMargins(0,0,0,0)
        body.setSpacing(layout.spacing())
        while layout.count()>index+1:
            stretch = layout.stretch(index+1)
            item = layout.takeAt(index+1)
            if item.widget():
                body.addWidget(item.widget(),stretch,item.alignment())
            elif item.layout():
                item.layout().setParent(None)
                body.addLayout(item.layout(),stretch)
            else:
                body.addItem(item)
        host = FilterResults(self,content)
        layout.addWidget(host,1)
        return host

    def _toggle_panel(self):
        host = self._results_host
        if host and host._wide:
            self.panel.setVisible(self.filter_button.isChecked())
            self.filter_button.setAccessibleName('Hide filters' if self.filter_button.isChecked() else 'Show filters')
        else:
            self.drawer_summary.setText(self.summary.text())
            self.drawer.open()
            self.filter_button.setChecked(True)
            self.drawer_done.setFocus(Qt.FocusReason.OtherFocusReason)

    def hideEvent(self, event):
        self.drawer.hide()
        if self._results_host:
            QTimer.singleShot(0,self._results_host.sync)
        super().hideEvent(event)

    def showEvent(self, event):
        if self._results_host:
            QTimer.singleShot(0,self._results_host.sync)
        super().showEvent(event)

    def selected_values(self, key):
        return frozenset(self._selected[key])

    def set_selected(self, key, selected):
        self._selected[key] = set(selected)
        self._emit_change()

    def _combo_changed(self, key):
        if not self._updating:
            value = self.combos[key].currentData()
            self.set_selected(key,() if value is None else (value,))

    def _toggle_value(self, key, value, checked):
        if checked:
            self._selected[key].add(value)
        else:
            self._selected[key].discard(value)
        self._emit_change()

    def set_records(self, records, labels=None):
        self.records = list({record['id']:record for record in records}.values())
        self.labels = labels or {}
        self._emit_change()

    def _refresh_options(self):
        options_by_key = {}
        for key,combo in self.combos.items():
            _,all_text,parents,static = self.specs[key]
            scoped = [record for record in self.records if all(
                not self._selected[parent] or self._selected[parent] & values(record,parent)
                for parent in parents)]
            choices = set(static)
            for record in scoped:
                choices.update(values(record,key))
            self._selected[key].intersection_update(choices)
            names = self.labels.get(key,{})
            options = [(value,str(names.get(value,'Unassigned' if value==UNASSIGNED else value)))
                       for value in sorted(choices,key=lambda v:str(names.get(v,v)).casefold())]
            options_by_key[key] = options
            adapter = [(None,all_text),*options]
            combo.blockSignals(True)
            if [(combo.itemData(i),combo.itemText(i)) for i in range(combo.count())]!=adapter:
                combo.clear()
                for value,caption in adapter:
                    combo.addItem(caption,value)
            # Single-value consumers retain their old contract. Multi-value UI
            # reads selected_values(), never this projection.
            first = next((value for value,_ in options if value in self._selected[key]),None)
            combo.setCurrentIndex(max(0,combo.findData(first)))
            combo.setToolTip(combo.currentText())
            combo.blockSignals(False)
        for key,options in options_by_key.items():
            # A selected child must not disable changing its parent. Parent
            # choices show counts before dependent selections are reapplied.
            excluded = {key}
            for _ in self.specs:
                excluded.update(child for child,spec in self.specs.items() if excluded.intersection(spec[2]))
            counts = {}
            for record in self.records:
                if self._matches(record,excluding=excluded):
                    for value in values(record,key):
                        counts[value] = counts.get(value,0)+1
            self.sections[key].update_options(options,self._selected[key],counts)

    def _emit_change(self, *_):
        if self._updating:
            return
        self.timer.stop()
        self._updating = True
        try:
            self._refresh_options()
            self.set_result_count(len(self.matching_records()),len(self.records))
        finally:
            self._updating = False
        self.changed.emit()

    def _matches(self, record, *, excluding=None):
        excluded = {excluding} if isinstance(excluding,str) else excluding or set()
        query = self.search.text().strip().casefold()
        searchable = record.get('search','')
        fields = [searchable] if isinstance(searchable,str) else searchable
        return (not query or any(query in str(value or '').casefold() for value in fields)) and all(
            key in excluded or not selected or bool(selected & values(record,key))
            for key,selected in self._selected.items())

    def matches(self, record):
        return self._matches(record)

    def matching_records(self):
        return [record for record in self.records if self.matches(record)]

    def matching_ids(self):
        return {record['id'] for record in self.matching_records()}

    def is_active(self):
        return bool(self.search.text().strip() or any(self._selected.values()))

    def set_result_count(self, shown, total, unit=''):
        self.summary.setText(f'Showing {shown} of {total}'+(f' {unit}' if unit else ''))
        chips = []
        if self.search.text().strip():
            chips.append(('search',f'Search: {self.search.text().strip()}',self._clear_search))
        for key,selected in self._selected.items():
            if selected:
                names = self.labels.get(key,{})
                caption = self.specs[key][0]+': '+', '.join(str(names.get(value,'Unassigned' if value==UNASSIGNED else value))
                                                          for value in sorted(selected,key=str))
                chips.append((key,caption,lambda _=False,k=key:self.set_selected(k,())))
        self.active.update_filters(chips)
        count = sum(len(selected) for selected in self._selected.values())
        self.filter_button.setText(f'Filters ({count})' if count else 'Filters')
        self.drawer_summary.setText(self.summary.text())
        self.empty.setText('No matching records — use Clear All to reset.' if total else 'No records yet.')
        self.empty.setVisible(shown==0)

    def _clear_search(self):
        self.search.blockSignals(True)
        self.search.clear()
        self.search.blockSignals(False)
        self._emit_change()

    def clear(self):
        self.timer.stop()
        self.search.blockSignals(True)
        self.search.clear()
        self.search.blockSignals(False)
        for selected in self._selected.values():
            selected.clear()
        for section in self.sections.values():
            section.search.clear()
        self._emit_change()
