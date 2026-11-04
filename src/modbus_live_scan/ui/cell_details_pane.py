"""Selected-cell evidence and transactional display-only editors."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from PySide6 import QtCore, QtWidgets

from modbus_live_scan.domain.format_rules import DisplayMode, DisplayRule
from modbus_live_scan.domain.map import MapCell
from modbus_live_scan.storage.map_repository import (
    AnnotationRecord,
    BitLabelRecord,
    FormatRuleRecord,
    MapRepository,
)
from modbus_live_scan.storage.map_snapshot import load_project_slave_maps
from modbus_live_scan.ui.cell_detail_model import CellDetailModel


class CellDetailsPane(QtWidgets.QWidget):
    saved = QtCore.Signal()
    message = QtCore.Signal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        _identify(self, 'cell_details_pane', 'Cell details',
                  'Inspect cell evidence and edit its display')
        self._path: Path | None = None
        self._project_id: int | None = None
        self._cell: MapCell | None = None
        self._dirty = False
        self._loading = False
        layout = QtWidgets.QVBoxLayout(self)
        layout.addWidget(QtWidgets.QLabel('Details'))
        self._empty = QtWidgets.QLabel('Select a map cell')
        self._empty.setObjectName('cell_details_empty_label')
        layout.addWidget(self._empty)
        self._summary: dict[str, QtWidgets.QLabel] = {}
        form = QtWidgets.QFormLayout()
        for key, title in [('address', 'Address'), ('reference', 'Reference'),
                           ('raw_value', 'Raw'), ('display_value', 'Display value'),
                           ('status', 'Status'), ('confidence', 'Confidence'),
                           ('source_frame', 'Source frame'), ('last_seen', 'Last seen')]:
            label = QtWidgets.QLabel()
            label.setObjectName('cell_details_' + key)
            label.setWordWrap(True)
            label.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)
            self._summary[key] = label
            form.addRow(title, label)
        self.format_selector = QtWidgets.QComboBox()
        _identify(self.format_selector, 'format_mode_selector', 'Format mode',
                  'Set the display mode for this cell')
        for mode in DisplayMode:
            self.format_selector.addItem(mode.value.replace('_', ' ').title(), mode.value)
        form.addRow('Format', self.format_selector)
        layout.addLayout(form)
        self.bit_table = QtWidgets.QTableWidget(0, 4)
        _identify(self.bit_table, 'bit_label_table', 'Bit labels',
                  'Edit bit index, label, zero text and one text')
        self.bit_table.setHorizontalHeaderLabels(['Bit', 'Label', '0 text', '1 text'])
        self.bit_table.horizontalHeader().setSectionResizeMode(
            QtWidgets.QHeaderView.ResizeMode.Stretch)
        self.bit_table.setMaximumHeight(150)
        layout.addWidget(self.bit_table)
        self._bit_buttons = QtWidgets.QWidget()
        buttons = QtWidgets.QHBoxLayout(self._bit_buttons)
        buttons.setContentsMargins(0, 0, 0, 0)
        self.add_button = QtWidgets.QPushButton('Add')
        _identify(self.add_button, 'add_bit_label_button', 'Add bit label', 'Add a bit label row')
        self.remove_button = QtWidgets.QPushButton('Remove')
        _identify(self.remove_button, 'remove_bit_label_button', 'Remove bit label',
                  'Remove the selected bit label row')
        buttons.addWidget(self.add_button)
        buttons.addWidget(self.remove_button)
        layout.addWidget(self._bit_buttons)
        layout.addWidget(QtWidgets.QLabel('Note'))
        self.note_editor = QtWidgets.QPlainTextEdit()
        _identify(self.note_editor, 'cell_note_editor', 'Cell note', 'Edit the note for this cell')
        self.note_editor.setMaximumHeight(90)
        layout.addWidget(self.note_editor)
        self._unsaved = QtWidgets.QLabel()
        self._unsaved.setObjectName('cell_details_edit_status')
        layout.addWidget(self._unsaved)
        actions = QtWidgets.QHBoxLayout()
        self.save_button = QtWidgets.QPushButton('Save')
        _identify(self.save_button, 'save_cell_details_button', 'Save cell details',
                  'Save display rule, bit labels and note for this cell')
        self.revert_button = QtWidgets.QPushButton('Revert')
        _identify(self.revert_button, 'revert_cell_details_button', 'Revert cell details',
                  'Reload saved display settings and note')
        actions.addWidget(self.save_button)
        actions.addWidget(self.revert_button)
        layout.addLayout(actions)
        layout.addStretch()
        self.format_selector.currentIndexChanged.connect(self._mode_changed)
        self.note_editor.textChanged.connect(self._mark_dirty)
        self.bit_table.cellChanged.connect(self._mark_dirty)
        self.add_button.clicked.connect(self._add_bit)
        self.remove_button.clicked.connect(self._remove_bit)
        self.save_button.clicked.connect(self.save)
        self.revert_button.clicked.connect(self.revert)
        self.set_context(None, None, None)

    def set_context(self, database_path, project_id: int | None, cell: MapCell | None) -> None:
        same = (self._path == database_path and self._project_id == project_id
                and self._cell is not None and cell is not None
                and self._cell.identity == cell.identity)
        self._path = Path(database_path) if database_path is not None else None
        self._project_id = project_id
        self._cell = cell
        self._empty.setVisible(cell is None)
        for control in [self.format_selector, self.bit_table, self.note_editor,
                        self.save_button, self.revert_button, self.add_button, self.remove_button]:
            control.setEnabled(cell is not None)
        state = CellDetailModel(cell).state
        for key, label in self._summary.items():
            label.setText(getattr(state, key))
        if same and self._dirty:
            return
        self._load_editors()

    def _load_editors(self) -> None:
        self._loading = True
        try:
            cell = self._cell
            rule = cell.display.rule if cell is not None else None
            rule = rule or DisplayRule()
            self.format_selector.setCurrentIndex(self.format_selector.findData(rule.mode.value))
            self.bit_table.setRowCount(len(rule.bit_labels))
            for row, label in enumerate(rule.bit_labels):
                for col, value in enumerate((label.bit, label.label,
                                             label.zero_text or '', label.one_text or '')):
                    self.bit_table.setItem(row, col, QtWidgets.QTableWidgetItem(str(value)))
            self.note_editor.setPlainText((cell.annotation.note or '') if cell else '')
        finally:
            self._loading = False
        self._dirty = False
        self._unsaved.setText('')
        self._show_bits()

    def _show_bits(self) -> None:
        visible = self.format_selector.currentData() == DisplayMode.BIT_LIST.value
        self.bit_table.setVisible(visible)
        self._bit_buttons.setVisible(visible)

    def _mode_changed(self) -> None:
        self._show_bits()
        self._mark_dirty()

    def _mark_dirty(self, *_args) -> None:
        if not self._loading:
            self._dirty = True
            self._unsaved.setText('Unsaved changes')

    def _add_bit(self) -> None:
        row = self.bit_table.rowCount()
        self.bit_table.insertRow(row)
        for col, value in enumerate((str(row), '', '', '')):
            self.bit_table.setItem(row, col, QtWidgets.QTableWidgetItem(value))
        self.bit_table.setCurrentCell(row, 1)
        self._mark_dirty()

    def _remove_bit(self) -> None:
        row = self.bit_table.currentRow()
        if row >= 0:
            self.bit_table.removeRow(row)
            self._mark_dirty()

    def _labels(self) -> list[tuple[int, str, str | None, str | None]]:
        assert self._cell is not None
        width = self._cell.raw_value.value_width if self._cell.raw_value is not None else (
            1 if self._cell.table.value in ('coils', 'discrete_inputs') else 16)
        labels = []
        seen = set()
        for row in range(self.bit_table.rowCount()):
            values = [self.bit_table.item(row, col).text().strip()
                      if self.bit_table.item(row, col) else '' for col in range(4)]
            try:
                bit = int(values[0])
            except ValueError as exc:
                raise ValueError('bit index must be an integer') from exc
            if bit < 0 or bit >= width:
                raise ValueError(f'bit index must be between 0 and {width - 1}')
            if bit in seen:
                raise ValueError('duplicate bit index')
            if not values[1]:
                raise ValueError('bit label must not be empty')
            seen.add(bit)
            labels.append((bit, values[1], values[2] or None, values[3] or None))
        return labels

    def save(self) -> None:
        cell = self._cell
        if cell is None or self._path is None or self._project_id is None:
            return
        try:
            labels = self._labels()
        except ValueError as exc:
            self.message.emit(f'Invalid cell details: {exc}')
            return
        target = f'slave={cell.slave_address};table={cell.table.value};address={cell.address}'
        now = datetime.now(UTC).isoformat()
        try:
            # This connection belongs exclusively to the GUI thread. All edits commit together.
            with closing(sqlite3.connect(self._path)) as conn, conn:
                repo = MapRepository(conn)
                conn.execute('BEGIN IMMEDIATE')
                rule = repo.create_format_rule(FormatRuleRecord(
                    id=0, project_id=self._project_id, scope_type='cell', scope_ref=target,
                    display_mode=self.format_selector.currentData(),
                    width_bits=cell.raw_value.value_width if cell.raw_value else None,
                    byte_order=None, word_order=None, scale=None, offset=None, unit=None,
                ))
                for bit, label, zero, one in labels:
                    repo.create_bit_label(BitLabelRecord(0, rule.id, bit, label, zero, one))
                repo.attach_cell_format_rule(
                    project_id=self._project_id, slave_address=cell.slave_address,
                    table_name=cell.table.value, address=cell.address, format_rule_id=rule.id,
                )
                repo.upsert_annotation(AnnotationRecord(
                    0, self._project_id, 'cell', target, self.note_editor.toPlainText(), now, now,
                ))
        except (sqlite3.Error, RuntimeError, ValueError) as exc:
            self.message.emit(f'Cell details save failed: {exc}')
            return
        self._dirty = False
        self.revert()
        self.saved.emit()
        self.message.emit('Cell details saved.')

    def revert(self) -> None:
        if self._path is None or self._project_id is None or self._cell is None:
            return
        try:
            with closing(sqlite3.connect(self._path)) as conn:
                maps = load_project_slave_maps(conn, project_id=self._project_id)
            cell = next((item for slave in maps for item in slave.cells
                         if item.identity == self._cell.identity), None)
        except (sqlite3.Error, RuntimeError, ValueError) as exc:
            self.message.emit(f'Cell details reload failed: {exc}')
            return
        self._dirty = False
        self.set_context(self._path, self._project_id, cell)


def _identify(widget, name: str, accessible: str, tooltip: str) -> None:
    widget.setObjectName(name)
    widget.setAccessibleName(accessible)
    widget.setToolTip(tooltip)
