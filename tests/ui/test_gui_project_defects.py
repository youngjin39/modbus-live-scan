import csv
import json
import os
import sqlite3
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtGui = pytest.importorskip("PySide6.QtGui")
QtWidgets = pytest.importorskip("PySide6.QtWidgets")

from modbus_live_scan.app.application import ProjectController  # noqa: E402
from modbus_live_scan.capture.live_capture import LiveCaptureService  # noqa: E402
from modbus_live_scan.capture.serial_profiles import SUPPORTED_BAUD_RATES  # noqa: E402
from modbus_live_scan.storage.map_repository import MapRepository  # noqa: E402
from modbus_live_scan.ui.main_window import MainWindow  # noqa: E402


@pytest.fixture
def app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def combo(window, name):
    return window.findChild(QtWidgets.QComboBox, name + '_selector')


def action(window, name):
    result = window.findChild(QtGui.QAction, name + '_action')
    assert result is not None, name
    return result


def wait(app, condition):
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        app.processEvents()
        if condition():
            return
        time.sleep(.01)
    assert condition()


class Serial:
    def read(self, size):
        time.sleep(.01)
        return b''

    def close(self):
        pass


def capture_window(path, requests):
    def factory(conn, request):
        requests.append(request)
        profile = MapRepository(conn).ensure_serial_profile(
            name=request.profile.name, baud_rate=request.profile.baud_rate,
            data_bits=request.profile.data_bits, parity=request.profile.parity,
            stop_bits=request.profile.stop_bits)
        return LiveCaptureService(database=conn, project_id=request.project_id,
                                  serial_profile_id=profile.id,
                                  profile=request.profile, serial=Serial())
    window = MainWindow(ProjectController(), port_provider=lambda: [{'device': 'COM7'}],
                        capture_service_factory=factory)
    window.create_project(path)
    action(window, 'refresh_ports').trigger()
    combo(window, 'port').setCurrentIndex(1)
    return window


@pytest.mark.parametrize('baud,typed', [(115200, False), (57600, True)])
def test_g1_supported_baud_reaches_capture_request(app, tmp_path, baud, typed):
    requests = []
    window = capture_window(tmp_path / 'p.sqlite', requests)
    try:
        selector = combo(window, 'baud')
        assert selector.isEditable()
        assert [selector.itemText(i) for i in range(selector.count())] == [
            str(rate) for rate in SUPPORTED_BAUD_RATES]
        assert selector.currentText() == '9600'
        if typed:
            selector.setEditText(str(baud))
        else:
            selector.setCurrentText(str(baud))
        combo(window, 'stop_bits').setCurrentText('1.5')
        action(window, 'connect').trigger()
        wait(app, lambda: bool(requests))
        assert requests[0].profile.baud_rate == baud
        assert requests[0].profile.stop_bits == 1.5
    finally:
        window.close()
        app.processEvents()


@pytest.mark.parametrize('text', ['12345', '', 'abc', '9' * 5000])
def test_g1_invalid_baud_refused_by_connect_slot(app, tmp_path, text):
    requests = []
    window = capture_window(tmp_path / 'p.sqlite', requests)
    try:
        combo(window, 'baud').setEditText(text)
        # Call the real slot directly so Python exceptions cannot be swallowed by Qt.
        window._handle_connect()
        assert window.statusBar().currentMessage().startswith(
            'Serial settings are not supported:')
        assert requests == []
    finally:
        window.close()


def test_g3_reopen_restores_last_capture_profile(app, tmp_path):
    path = tmp_path / 'p.sqlite'
    requests = []
    window = capture_window(path, requests)
    try:
        for name, value in [('baud', '38400'), ('parity', 'N'), ('stop_bits', '2')]:
            combo(window, name).setCurrentText(value)
        action(window, 'connect').trigger()
        wait(app, lambda: bool(requests))
        window.close()
        app.processEvents()
        window.close_project()
        reopened = MainWindow(ProjectController())
        try:
            reopened.open_project(path)
            assert [combo(reopened, name).currentText() for name in
                    ['baud', 'data_bits', 'parity', 'stop_bits']] == ['38400', '8', 'N', '2']
        finally:
            reopened.close()
    finally:
        window.close()


class Dialogs:
    def __init__(self, path, choice='default'):
        self.path = path
        self.choice = choice
        self.pickers = []
        self.saved_names = []
        self.on_save = lambda: None

    def choose_item(self, parent, title, label, items, default_index):
        self.pickers.append((title, label, items, default_index))
        if self.choice == 'default':
            return default_index
        if isinstance(self.choice, str):
            return items.index(self.choice)
        return self.choice

    def raw_jsonl_export_path(self, parent, default_name='raw-events.jsonl'):
        self.on_save()
        self.saved_names.append(default_name)
        return self.path

    def jsonl_export_path(self, parent, title, default_name):
        self.on_save()
        self.saved_names.append(default_name)
        return self.path

    def map_csv_export_path(self, parent):
        self.on_save()
        self.saved_names.append('map.csv')
        return self.path


def seed_logs(path, failed=True):
    with sqlite3.connect(path) as conn:
        conn.execute('PRAGMA foreign_keys = ON')
        conn.execute("""INSERT INTO capture_sessions
            (id, project_id, serial_profile_id, started_at, ended_at, status)
            VALUES (1, 1, 1, '2026-11-04T00:00:00Z', '2026-11-04T01:00:00Z', 'stopped')""")
        for frame_id, hex_value in [(1, '1103006B0002C69B'), (2, '110304000A010265F8')]:
            conn.execute("""INSERT INTO frame_events VALUES
                (?, 1, '2026-11-04T00:00:00Z', '2026-11-04T00:00:00Z',
                 ?, ?, 'complete', 'valid')""", (frame_id, hex_value, len(hex_value)//2))
        conn.execute("""INSERT INTO decoded_frames
            (frame_id, slave_address, function_code, direction_inference,
             decode_status, fields_json)
            VALUES (2, 17, 3, 'response', 'valid', '{"registers":[10,258]}')""")
        conn.execute("""INSERT INTO transactions VALUES
            (1, 1, 17, 3, 1, 2, 'confirmed', 'confirmed', 'holding_registers', 107, 2, NULL)""")
        conn.execute("""INSERT INTO map_updates VALUES
            (1, 1, 1, 17, 'holding_registers', 107, 10, 16, 'confirmed', 2,
             '2026-11-04T00:00:00Z')""")
        if failed:
            conn.execute("""INSERT INTO capture_sessions VALUES
                (2, 1, 1, '2026-11-04T02:00:00Z', '2026-11-04T02:00:00Z', 'failed')""")


def export_window(tmp_path, dialogs):
    window = MainWindow(ProjectController(), file_dialogs=dialogs)
    path = tmp_path / 'p.sqlite'
    window.create_project(path)
    return window, path


def test_g4_raw_picker_defaults_to_session_with_frames(app, tmp_path):
    output = tmp_path / 'raw.jsonl'
    dialogs = Dialogs(output)
    window, path = export_window(tmp_path, dialogs)
    try:
        seed_logs(path)
        action(window, 'raw_jsonl_export').trigger()
        assert dialogs.pickers[0][2:] == ([
            'Session 2 | 2026-11-04T02:00:00Z | failed | 0 frames',
            'Session 1 | 2026-11-04T00:00:00Z | stopped | 2 frames'], 1)
        records = [json.loads(line) for line in output.read_text().splitlines()]
        assert [r['frame_id'] for r in records] == [1, 2]
        assert dialogs.saved_names == ['session-1-raw.jsonl']
    finally:
        window.close()


def test_g4_picker_cancel_writes_nothing(app, tmp_path):
    output = tmp_path / 'raw.jsonl'
    dialogs = Dialogs(output, choice=None)
    window, path = export_window(tmp_path, dialogs)
    try:
        seed_logs(path)
        action(window, 'raw_jsonl_export').trigger()
        assert not output.exists()
        assert dialogs.saved_names == []
        assert window.statusBar().currentMessage() == 'Raw JSONL export cancelled.'
    finally:
        window.close()


@pytest.mark.parametrize('name,kind,file_suffix', [
    ('raw', 'raw_frame', 'raw'), ('decoded', 'decoded_frame', 'decoded'),
    ('transactions', 'transaction', 'transactions'), ('map_updates', 'map_update', 'map-updates')])
def test_g5_each_jsonl_action_exports_chosen_session(app, tmp_path, name, kind, file_suffix):
    output = tmp_path / 'events.jsonl'
    dialogs = Dialogs(output, choice=1)
    window, path = export_window(tmp_path, dialogs)
    try:
        seed_logs(path)
        export = action(window, name + '_jsonl_export')
        assert export.isEnabled() and export.toolTip()
        export.trigger()
        records = [json.loads(line) for line in output.read_text().splitlines()]
        assert records and all(r['type'] == kind and r['session_id'] == 1 for r in records)
        assert dialogs.saved_names == [f'session-1-{file_suffix}.jsonl']
    finally:
        window.close()


@pytest.mark.parametrize('name', ['raw', 'decoded', 'transactions', 'map_updates'])
def test_g5_empty_project_exports_empty_jsonl_without_picker(app, tmp_path, name):
    output = tmp_path / 'events.jsonl'
    dialogs = Dialogs(output)
    window, _ = export_window(tmp_path, dialogs)
    try:
        action(window, name + '_jsonl_export').trigger()
        assert output.read_bytes() == b''
        assert not dialogs.pickers
        assert window.statusBar().currentMessage().startswith('Exported ')
    finally:
        window.close()


@pytest.mark.parametrize('name', ['decoded', 'transactions', 'map_updates'])
def test_g5_picker_cancel_writes_nothing(app, tmp_path, name):
    output = tmp_path / 'events.jsonl'
    dialogs = Dialogs(output, choice=None)
    window, path = export_window(tmp_path, dialogs)
    try:
        seed_logs(path)
        action(window, name + '_jsonl_export').trigger()
        assert not output.exists() and not dialogs.saved_names
        assert window.statusBar().currentMessage().endswith('export cancelled.')
    finally:
        window.close()


@pytest.mark.parametrize('name', ['map_csv', 'raw_jsonl', 'decoded_jsonl',
                                  'transactions_jsonl', 'map_updates_jsonl'])
@pytest.mark.parametrize(
    'target_kind', ['database', '-journal', '-wal', '-shm', '.lock', 'hardlink', 'case_alias'])
def test_g6_export_refuses_database_and_sidecars(app, tmp_path, name, target_kind):
    path = tmp_path / 'p.sqlite'
    target = path if target_kind == 'database' else tmp_path / ('p.sqlite' + target_kind)
    if target_kind == 'case_alias':
        target = path.with_name('P.SQLITE')
    dialogs = Dialogs(target)
    window, path = export_window(tmp_path, dialogs)
    try:
        if target_kind == 'hardlink':
            os.link(path, target)
        elif target_kind not in ['database', 'case_alias', '.lock']:
            # Create the sentinel when the save dialog returns: opening SQLite to list
            # sessions can legitimately clean up invalid journal/WAL fixtures.
            dialogs.on_save = lambda: target.write_bytes(b'protected-sidecar')
            dialogs.on_save()
        before = path.read_bytes()
        target_before = target.read_bytes() if target_kind != '.lock' else None
        action(window, name + '_export').trigger()
        assert path.read_bytes() == before
        if target_kind != '.lock':
            assert target.read_bytes() == target_before
        assert window.statusBar().currentMessage() == (
            f'Export refused: {target} is the open project database.')
        if target_kind in ['database', 'hardlink', 'case_alias']:
            # Release this window's project lock first; a second open is refused (U19).
            window.close_project()
            assert ProjectController().open_project(path).is_project_open
    finally:
        window.close()


def seed_maps(path):
    with sqlite3.connect(path) as conn:
        for slave in [17, 18]:
            map_id = conn.execute("""INSERT INTO slave_maps
                (project_id, slave_address, created_at, updated_at) VALUES
                (1, ?, '2026-11-04T00:00:00Z', '2026-11-04T00:00:00Z')""",
                (slave,)).lastrowid
            for table in ['coils', 'holding_registers']:
                conn.execute("""INSERT INTO map_cells
                    (slave_map_id, table_name, address, raw_value, value_width_bits,
                     last_seen, confidence) VALUES (?, ?, 0, 1, ?,
                     '2026-11-04T00:00:00Z', 'confirmed')""",
                    (map_id, table, 1 if table == 'coils' else 16))


@pytest.mark.parametrize('choice,expected', [
    ('Slave 17 | Holding Registers', [('17', 'holding_registers')]),
    ('Slave 17 | all tables', [('17', 'coils'), ('17', 'holding_registers')]),
    ('All slaves', [('17', 'coils'), ('17', 'holding_registers'),
                    ('18', 'coils'), ('18', 'holding_registers')]),
])
def test_g7_map_scope_picker_filters_export(app, tmp_path, choice, expected):
    output = tmp_path / 'map.csv'
    dialogs = Dialogs(output, choice=choice)
    window, path = export_window(tmp_path, dialogs)
    try:
        seed_maps(path)
        action(window, 'map_csv_export').trigger()
        assert dialogs.pickers[0][2:] == ([
            'All slaves', 'Slave 17 | all tables', 'Slave 17 | Coils',
            'Slave 17 | Holding Registers', 'Slave 18 | all tables',
            'Slave 18 | Coils', 'Slave 18 | Holding Registers'], 0)
        with output.open(newline='') as stream:
            rows = list(csv.DictReader(stream))
        assert sorted((r['slave_address'], r['table_name']) for r in rows) == sorted(expected)
    finally:
        window.close()


def test_g7_scope_cancel_writes_nothing(app, tmp_path):
    output = tmp_path / 'map.csv'
    dialogs = Dialogs(output, choice=None)
    window, path = export_window(tmp_path, dialogs)
    try:
        seed_maps(path)
        action(window, 'map_csv_export').trigger()
        assert not output.exists() and not dialogs.saved_names
        assert window.statusBar().currentMessage() == 'Map CSV export cancelled.'
    finally:
        window.close()


def test_g3_new_project_uses_default_and_open_state_does_not_reset_active_capture(app, tmp_path):
    requests = []
    window = capture_window(tmp_path / 'p.sqlite', requests)
    try:
        assert [combo(window, name).currentText() for name in
                ['baud', 'data_bits', 'parity', 'stop_bits']] == ['9600', '8', 'E', '1']
        combo(window, 'baud').setCurrentText('57600')
        action(window, 'connect').trigger()
        wait(app, lambda: bool(requests))
        window.set_project_state(window._project_controller.state)
        assert combo(window, 'baud').currentText() == '57600'
        assert not combo(window, 'baud').isEnabled()
    finally:
        window.close()


def test_g4_empty_sessions_default_to_newest_and_allow_selecting_failed_session(app, tmp_path):
    output = tmp_path / 'empty.jsonl'
    dialogs = Dialogs(output)
    window, path = export_window(tmp_path, dialogs)
    try:
        with sqlite3.connect(path) as conn:
            for session_id in [1, 2]:
                conn.execute("""INSERT INTO capture_sessions
                    (id, project_id, started_at, status)
                    VALUES (?, 1, '2026-11-04T00:00:00Z', 'failed')""", (session_id,))
        action(window, 'raw_jsonl_export').trigger()
        assert dialogs.pickers[0][3] == 0
        assert dialogs.saved_names == ['session-2-raw.jsonl']
        assert output.read_bytes() == b''
    finally:
        window.close()


@pytest.mark.parametrize('failure', ['corrupt_json', sqlite3.OperationalError, KeyError, TypeError])
def test_c6_open_project_keeps_controls_and_empty_logs_on_snapshot_error(
        app, tmp_path, monkeypatch, failure):
    path = tmp_path / 'p.sqlite'

    class OpenDialogs:
        def open_project_path(self, parent):
            return path

    window = MainWindow(ProjectController(), file_dialogs=OpenDialogs(),
                        port_provider=lambda: [{'device': 'COM7'}])
    try:
        window.create_project(path)
        seed_logs(path, failed=False)
        window.close_project()
        if failure == 'corrupt_json':
            with sqlite3.connect(path) as conn:
                conn.execute("UPDATE decoded_frames SET fields_json = '{broken'")
        else:
            def broken_snapshot(*args, **kwargs):
                raise failure('broken snapshot')
            monkeypatch.setattr(
                'modbus_live_scan.ui.main_window.load_latest_event_rows', broken_snapshot)
        window._handle_refresh_ports()
        combo(window, 'port').setCurrentIndex(1)
        window._handle_open_project()
        assert window._project_controller.state.is_project_open
        assert action(window, 'connect').isEnabled()
        assert combo(window, 'baud').isEnabled()
        for kind in ['raw', 'decoded', 'transactions', 'map_updates', 'diagnostics']:
            view = window.findChild(QtWidgets.QTableView, f'{kind}_event_log_view')
            assert view.model().rowCount() == 0
        message = window.statusBar().currentMessage()
        assert 'open' in message and 'Event logs unavailable:' in message
    finally:
        window.close()
