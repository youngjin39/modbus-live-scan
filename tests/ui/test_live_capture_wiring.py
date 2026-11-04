import os
import sqlite3
import threading
import time

import pytest

from modbus_live_scan.capture.live_capture import LiveCaptureService
from modbus_live_scan.protocol.crc import crc_bytes

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
qt_core = pytest.importorskip("PySide6.QtCore")
qt_gui = pytest.importorskip("PySide6.QtGui")
qt_widgets = pytest.importorskip("PySide6.QtWidgets")

from modbus_live_scan.app.application import ProjectController  # noqa: E402
from modbus_live_scan.ui.main_window import MainWindow  # noqa: E402

_REQUEST = bytes.fromhex("1103006B0002")
_RESPONSE = bytes.fromhex("110304000A0102")


def test_connect_requires_an_open_project_and_a_selected_port(tmp_path):
    app = _app()
    window = _window(lambda conn, request: None)
    try:
        before_project = _connect_button(window).isEnabled()
        window.create_project(tmp_path / "line.sqlite")
        without_port = _connect_button(window).isEnabled()
        _select_port(window)
        with_port = _connect_button(window).isEnabled()
        app.processEvents()

        assert (before_project, without_port, with_port) == (False, False, True)
    finally:
        window.close()


def test_connect_captures_off_gui_thread_and_updates_workspace_until_stop(tmp_path):
    app = _app()
    serial = _ScriptedSerial([_frame(_REQUEST), _frame(_RESPONSE)])
    gui_thread = threading.get_ident()

    def factory(conn, request):
        serial.factory_thread = threading.get_ident()
        return LiveCaptureService(
            database=conn,
            project_id=request.project_id,
            serial=serial,
            profile=request.profile,
        )

    db_path = tmp_path / "line.sqlite"
    window = _window(factory)
    try:
        window.create_project(db_path)
        _select_port(window)
        _connect_button(window).click()
        _wait_until(app, lambda: _slave_rows(window) == ["17"])

        while_capturing = (
            _connect_button(window).text(),
            _action(window, "stop_action").isEnabled(),
            _widget(window, qt_widgets.QComboBox, "port_selector").isEnabled(),
            _widget(window, qt_widgets.QComboBox, "baud_selector").isEnabled(),
            _action(window, "new_project_action").isEnabled(),
            _action(window, "open_project_action").isEnabled(),
            _action(window, "close_project_action").isEnabled(),
        )
        _select_slave(window, 0)
        holding = _widget(window, qt_widgets.QTableView, "holding_registers_table").model()
        raw_model = _widget(window, qt_widgets.QTableView, "raw_event_log_view").model()
        raw_log = " ".join(row.raw_hex for row in raw_model.rows)
        diagnostics = _widget(window, qt_widgets.QPlainTextEdit, "diagnostics_summary")

        _action(window, "stop_action").trigger()
        _wait_until(app, lambda: _connect_button(window).text() == "Connect")

        with sqlite3.connect(db_path) as conn:
            session_status = conn.execute("SELECT status FROM capture_sessions").fetchone()[0]
        conn.close()

        assert (
            serial.factory_thread != gui_thread,
            while_capturing,
            holding.rowCount(),
            holding.index(0, 3).data(),
            _frame(_REQUEST).hex().upper() in raw_log,
            "Valid: 2" in diagnostics.toPlainText(),
            session_status,
            window.statusBar().currentMessage().startswith("Capture stopped"),
            _widget(window, qt_widgets.QComboBox, "port_selector").isEnabled(),
            _action(window, "close_project_action").isEnabled(),
            serial.write_calls,
        ) == (
            True,
            ("Stop", True, False, False, False, False, False),
            2,
            "10",
            True,
            True,
            "stopped",
            True,
            True,
            True,
            0,
        )
    finally:
        window.close()


def test_port_open_failure_reports_error_and_allows_reconnect(tmp_path):
    app = _app()

    def failing_serial_factory(**_kwargs):
        raise OSError("port COM7 is busy")

    def factory(conn, request):
        return LiveCaptureService(
            database=conn,
            project_id=request.project_id,
            serial_factory=failing_serial_factory,
            port=request.port,
            profile=request.profile,
        )

    db_path = tmp_path / "line.sqlite"
    window = _window(factory)
    try:
        window.create_project(db_path)
        _select_port(window)
        _connect_button(window).click()
        _wait_until(app, lambda: "busy" in window.statusBar().currentMessage())

        with sqlite3.connect(db_path) as conn:
            session_status = conn.execute("SELECT status FROM capture_sessions").fetchone()[0]
        conn.close()
        assert (
            session_status,
            _connect_button(window).text(),
            _connect_button(window).isEnabled(),
            "COM7" in window.statusBar().currentMessage(),
        ) == ("failed", "Connect", True, True)
    finally:
        window.close()


def test_serial_read_error_ends_capture_with_error_and_allows_reconnect(tmp_path):
    app = _app()

    def factory(conn, request):
        return LiveCaptureService(
            database=conn,
            project_id=request.project_id,
            serial=_UnpluggedSerial(),
            profile=request.profile,
        )

    db_path = tmp_path / "line.sqlite"
    window = _window(factory)
    try:
        window.create_project(db_path)
        _select_port(window)
        _connect_button(window).click()
        _wait_until(app, lambda: "device disconnected" in window.statusBar().currentMessage())
        _wait_until(app, lambda: _connect_button(window).text() == "Connect")

        with sqlite3.connect(db_path) as conn:
            session_status = conn.execute("SELECT status FROM capture_sessions").fetchone()[0]
        conn.close()
        assert (session_status, _connect_button(window).isEnabled()) == ("error", True)
    finally:
        window.close()


def test_closing_window_during_capture_stops_and_closes_session(tmp_path):
    app = _app()
    serial = _ScriptedSerial([_frame(_REQUEST)])

    def factory(conn, request):
        return LiveCaptureService(
            database=conn,
            project_id=request.project_id,
            serial=serial,
            profile=request.profile,
        )

    db_path = tmp_path / "line.sqlite"
    window = _window(factory)
    window.create_project(db_path)
    _select_port(window)
    _connect_button(window).click()
    _wait_until(app, lambda: serial.reads > 1)

    window.close()

    with sqlite3.connect(db_path) as conn:
        row = conn.execute("SELECT status, ended_at IS NOT NULL FROM capture_sessions").fetchone()
        transactions = conn.execute("SELECT status FROM transactions").fetchall()
    conn.close()
    assert (row, transactions, serial.closed) == (("stopped", 1), [("timeout",)], True)


def _app():
    return qt_widgets.QApplication.instance() or qt_widgets.QApplication([])


def _window(factory):
    return MainWindow(
        ProjectController(clock=lambda: "2026-11-04T00:00:00.000Z"),
        port_provider=lambda: [{"device": "COM7", "description": "Loopback"}],
        capture_service_factory=factory,
    )


def _frame(payload_before_crc: bytes) -> bytes:
    return payload_before_crc + crc_bytes(payload_before_crc)


def _select_port(window) -> None:
    _action(window, "refresh_ports_action").trigger()
    _widget(window, qt_widgets.QComboBox, "port_selector").setCurrentIndex(1)


def _connect_button(window):
    return _widget(window, qt_widgets.QPushButton, "connect_button")


def _slave_rows(window) -> list[str]:
    view = _widget(window, qt_widgets.QListView, "slave_list")
    model = view.model()
    return [
        str(model.index(row, 0).data()).split(" ", 2)[1]
        for row in range(model.rowCount())
    ]


def _select_slave(window, row: int) -> None:
    view = _widget(window, qt_widgets.QListView, "slave_list")
    view.setCurrentIndex(view.model().index(row, 0))


def _widget(window, widget_type, object_name):
    widget = window.findChild(widget_type, object_name)
    assert widget is not None, object_name
    return widget


def _action(window, object_name):
    return _widget(window, qt_gui.QAction, object_name)


def _wait_until(app, condition, timeout_seconds: float = 5.0) -> None:
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        app.processEvents()
        if condition():
            return
        time.sleep(0.01)
    raise AssertionError("condition was not reached before timeout")


class _ScriptedSerial:
    def __init__(self, reads: list[bytes]) -> None:
        self._reads = list(reads)
        self.reads = 0
        self.closed = False
        self.write_calls = 0
        self.factory_thread = None

    def read(self, _size: int) -> bytes:
        self.reads += 1
        if self._reads:
            return self._reads.pop(0)
        time.sleep(0.01)
        return b""

    def close(self) -> None:
        self.closed = True

    def write(self, _payload: bytes) -> None:
        self.write_calls += 1
        raise AssertionError("capture must stay RX-only")


class _UnpluggedSerial:
    def read(self, _size: int) -> bytes:
        raise OSError("device disconnected")

    def close(self) -> None:
        pass



def test_window_stays_open_when_capture_does_not_stop_in_time(tmp_path):
    app = _app()
    serial = _ScriptedSerial([])

    def factory(conn, request):
        return LiveCaptureService(
            database=conn,
            project_id=request.project_id,
            serial=serial,
            profile=request.profile,
        )

    window = _window(factory)
    window.show()
    window.create_project(tmp_path / "line.sqlite")
    _select_port(window)
    _connect_button(window).click()
    _wait_until(app, lambda: serial.reads > 1)
    runner = window._capture_runner
    real_stop_and_wait = runner.stop_and_wait
    runner.stop_and_wait = lambda timeout_ms=10_000: False
    try:
        closed = window.close()
        still_visible = window.isVisible()
        message = window.statusBar().currentMessage()
    finally:
        runner.stop_and_wait = real_stop_and_wait
        window.close()

    assert (closed, still_visible, "still stopping" in message.lower()) == (False, True, True)


def test_second_close_succeeds_after_a_slow_stop_finishes(tmp_path):
    app = _app()
    serial = _BlockingSerial()

    def factory(conn, request):
        return LiveCaptureService(
            database=conn,
            project_id=request.project_id,
            serial=serial,
            profile=request.profile,
        )

    db_path = tmp_path / "line.sqlite"
    window = _window(factory)
    window.show()
    window.create_project(db_path)
    _select_port(window)
    _connect_button(window).click()
    _wait_until(app, serial.entered.is_set)

    first_stop = window._capture_runner.stop_and_wait(timeout_ms=50)
    serial.release.set()
    _wait_until(app, lambda: _connect_button(window).text() == "Connect")
    closed = window.close()

    with sqlite3.connect(db_path) as conn:
        status = conn.execute("SELECT status FROM capture_sessions").fetchone()[0]
    conn.close()
    assert (first_stop, closed, status) == (False, True, "stopped")


class _BlockingSerial:
    def __init__(self) -> None:
        self.entered = threading.Event()
        self.release = threading.Event()

    def read(self, _size: int) -> bytes:
        self.entered.set()
        self.release.wait(5.0)
        return b""

    def close(self) -> None:
        pass
