import csv
import io
import os
import queue
import sqlite3
import time
from dataclasses import replace

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6 import QtWidgets  # noqa: E402

from modbus_live_scan.app.application import ProjectController  # noqa: E402
from modbus_live_scan.capture.live_capture import LiveCaptureService  # noqa: E402
from modbus_live_scan.export.csv_maps import (  # noqa: E402
    MapExportSelection,
    export_selected_maps_csv,
)
from modbus_live_scan.protocol.crc import crc_bytes  # noqa: E402
from modbus_live_scan.storage.map_repository import MapRepository  # noqa: E402
from modbus_live_scan.storage.map_snapshot import load_project_slave_maps  # noqa: E402
from modbus_live_scan.ui.main_window import MainWindow  # noqa: E402


@pytest.fixture
def app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def widget(window, cls, name):
    value = window.findChild(cls, name)
    assert value is not None, name
    return value


def setup_window(path, factory=None):
    window = MainWindow(ProjectController(), port_provider=lambda: [{'device': 'COM7'}],
                        capture_service_factory=factory)
    window.create_project(path)
    with sqlite3.connect(path) as conn:
        conn.execute("INSERT INTO slave_maps VALUES (1, 1, 17, 'now', 'now')")
        conn.execute("""INSERT INTO map_cells
            (slave_map_id, table_name, address, raw_value, value_width_bits,
             last_seen, confidence, status, error_reason)
            VALUES (1, 'holding_registers', 107, 258, 16, 'now', 'confirmed',
                    'error', 'timeout')""")
    window.set_project_state(window._project_controller.state)
    view = widget(window, QtWidgets.QTableView, 'holding_registers_table')
    widget(window, QtWidgets.QTabWidget, 'table_type_tabs').setCurrentWidget(view)
    view.setCurrentIndex(view.model().index(0, 0))
    return window


def test_u13_selection_populates_details_and_clear_has_empty_state(app, tmp_path):
    window = setup_window(tmp_path / 'p.sqlite')
    try:
        pane = widget(window, QtWidgets.QWidget, 'cell_details_pane')
        text = '\n'.join(label.text() for label in pane.findChildren(QtWidgets.QLabel))
        for expected in ['107', '400108', '258', 'confirmed', 'now', 'timeout']:
            assert expected in text
        for cls, name in [(QtWidgets.QComboBox, 'format_mode_selector'),
                          (QtWidgets.QTableWidget, 'bit_label_table'),
                          (QtWidgets.QPlainTextEdit, 'cell_note_editor'),
                          (QtWidgets.QPushButton, 'save_cell_details_button'),
                          (QtWidgets.QPushButton, 'revert_cell_details_button')]:
            control = widget(window, cls, name)
            assert control.accessibleName() and control.toolTip()
        window.close_project()
        assert 'Select a map cell' in '\n'.join(
            label.text() for label in pane.findChildren(QtWidgets.QLabel))
    finally:
        window.close()


def edit_bits(window, rows):
    selector = widget(window, QtWidgets.QComboBox, 'format_mode_selector')
    selector.setCurrentIndex(selector.findData('bit_list'))
    table = widget(window, QtWidgets.QTableWidget, 'bit_label_table')
    table.setRowCount(len(rows))
    for row, values in enumerate(rows):
        for col, value in enumerate(values):
            table.setItem(row, col, QtWidgets.QTableWidgetItem(str(value)))
    return table


class Serial:
    def __init__(self):
        self.frames = queue.Queue()
        self.reads = 0

    def read(self, _size):
        self.reads += 1
        try:
            return self.frames.get(timeout=.01)
        except queue.Empty:
            return b''

    def close(self):
        pass


def wait(app, condition):
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        app.processEvents()
        if condition():
            return
        time.sleep(.01)
    assert condition()


def test_u14_save_persists_rule_labels_note_during_capture_and_later_poll(app, tmp_path):
    serial = Serial()
    def factory(conn, request):
        return LiveCaptureService(database=conn, project_id=request.project_id,
                                  serial=serial, profile=request.profile)
    path = tmp_path / 'p.sqlite'
    window = setup_window(path, factory)
    try:
        selector = widget(window, QtWidgets.QComboBox, 'format_mode_selector')
        selector.setCurrentIndex(selector.findData('hexadecimal'))
        widget(window, QtWidgets.QPushButton, 'save_cell_details_button').click()
        with sqlite3.connect(path) as conn:
            old_rule = conn.execute('SELECT format_rule_id FROM map_cells').fetchone()[0]
        assert old_rule is not None
        widget(window, QtWidgets.QPushButton, 'refresh_ports_button').click()
        widget(window, QtWidgets.QComboBox, 'port_selector').setCurrentIndex(1)
        widget(window, QtWidgets.QPushButton, 'connect_button').click()
        wait(app, lambda: serial.reads > 2)
        edit_bits(window, [(1, 'Run', 'Off', 'On')])
        widget(window, QtWidgets.QPlainTextEdit, 'cell_note_editor').setPlainText('Motor note')
        save = widget(window, QtWidgets.QPushButton, 'save_cell_details_button')
        assert save.isEnabled()
        save.click()
        with sqlite3.connect(path) as conn:
            cell = load_project_slave_maps(conn, project_id=1)[0].cells[0]
            new_rule = cell.display.format_rule_id
            assert new_rule is not None and new_rule != str(old_rule)
            assert cell.raw_value.value == 258
            assert cell.annotation.note == 'Motor note'
            assert cell.display.rule.bit_labels[0].label == 'Run'
        widget(window, QtWidgets.QPlainTextEdit, 'cell_note_editor').setPlainText('unsaved')
        for payload in ['1103006B0001', '1103020003']:
            data = bytes.fromhex(payload)
            serial.frames.put(data + crc_bytes(data))
        def updated():
            with sqlite3.connect(path) as conn:
                return conn.execute('SELECT raw_value FROM map_cells').fetchone()[0] == 3
        wait(app, updated)
        with sqlite3.connect(path) as conn:
            cell = load_project_slave_maps(conn, project_id=1)[0].cells[0]
            assert cell.display.format_rule_id == new_rule
            assert cell.raw_value.value == 3
            assert cell.annotation.note == 'Motor note'
        view = widget(window, QtWidgets.QTableView, 'holding_registers_table')
        wait(app, lambda: 'Run' in str(view.model().index(0, 4).data()))
        assert view.model().index(0, 10).data() == 'note'
        edit_status = widget(window, QtWidgets.QLabel, 'cell_details_edit_status')
        assert edit_status.text() == 'Unsaved changes'
        note = widget(window, QtWidgets.QPlainTextEdit, 'cell_note_editor')
        assert note.toPlainText() == 'unsaved'
        widget(window, QtWidgets.QPushButton, 'revert_cell_details_button').click()
        note = widget(window, QtWidgets.QPlainTextEdit, 'cell_note_editor')
        assert note.toPlainText() == 'Motor note'
    finally:
        window.close()


@pytest.mark.parametrize('rows', [[(16, 'Bad', '', '')], [(-1, 'Bad', '', '')],
                                 [(1, '', '', '')], [(1, 'A', '', ''), (1, 'B', '', '')]])
def test_u15_invalid_labels_refused_without_any_write(app, tmp_path, rows):
    path = tmp_path / 'p.sqlite'
    window = setup_window(path)
    try:
        edit_bits(window, rows)
        widget(window, QtWidgets.QPlainTextEdit, 'cell_note_editor').setPlainText('must not write')
        widget(window, QtWidgets.QPushButton, 'save_cell_details_button').click()
        assert 'Invalid' in window.statusBar().currentMessage()
        with sqlite3.connect(path) as conn:
            assert conn.execute('SELECT count(*) FROM format_rules').fetchone()[0] == 0
            assert conn.execute('SELECT count(*) FROM annotations').fetchone()[0] == 0
    finally:
        window.close()


def test_u14_new_address_keeps_selected_cell_and_unsaved_details(app, tmp_path):
    window = setup_window(tmp_path / 'p.sqlite')
    try:
        note = widget(window, QtWidgets.QPlainTextEdit, 'cell_note_editor')
        note.setPlainText('keep editing')
        before = window._slave_maps[0]
        grown = before.with_cell(replace(before.cells[0], address=108))
        window._apply_slave_maps((grown,))
        view = widget(window, QtWidgets.QTableView, 'holding_registers_table')
        assert view.currentIndex().isValid()
        assert view.model().index(view.currentIndex().row(), 0).data() == '107'
        assert note.toPlainText() == 'keep editing'
        assert widget(window, QtWidgets.QPushButton, 'save_cell_details_button').isEnabled()
    finally:
        window.close()


@pytest.mark.parametrize('blank', ['', ' \t '])
def test_c4_save_blank_bit_meanings_uses_defaults_in_csv(app, tmp_path, blank):
    path = tmp_path / 'p.sqlite'
    window = setup_window(path)
    try:
        edit_bits(window, [(0, 'Alarm', blank, blank)])
        widget(window, QtWidgets.QPushButton, 'save_cell_details_button').click()
        with sqlite3.connect(path) as conn:
            cell = load_project_slave_maps(conn, project_id=1)[0].cells[0]
            label = cell.display.rule.bit_labels[0]
            content = export_selected_maps_csv(
                MapRepository(conn), project_id=1,
                selections=(MapExportSelection(17, 'holding_registers'),))
        assert label.zero_text is None and label.one_text is None
        assert list(csv.DictReader(io.StringIO(content)))[0]['bit_labels'] == '0:Alarm'
    finally:
        window.close()
