import os
import sqlite3
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6 import QtGui, QtWidgets

from modbus_live_scan.app.application import ProjectController
from modbus_live_scan.capture.live_capture import LiveCaptureService
from modbus_live_scan.storage.map_repository import MapRepository
from modbus_live_scan.ui.main_window import MainWindow


class IdleSerial:
    def read(self, size):
        time.sleep(.01)
        return b""

    def close(self):
        pass


def test_u5_timeout_reaches_capture_is_locked_and_restored(tmp_path):
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    requests = []

    def factory(conn, request):
        requests.append(request)
        stored = MapRepository(conn).ensure_serial_profile(**{
            key: value for key, value in request.profile.to_storage_fields().items()
            if key != "is_default"
        })
        return LiveCaptureService(database=conn, project_id=request.project_id,
                                  serial_profile_id=stored.id, serial=IdleSerial(),
                                  profile=request.profile)

    path = tmp_path / "timeout.sqlite"
    window = MainWindow(ProjectController(), port_provider=lambda: [{"device": "COM7"}],
                        capture_service_factory=factory)
    try:
        window.create_project(path)
        selector = window.findChild(QtWidgets.QSpinBox, "response_timeout_selector")
        assert selector is not None
        assert (selector.minimum(), selector.maximum(), selector.value(), selector.suffix()) == (
            10, 60000, 1000, " ms")
        assert selector.accessibleName() == "Response timeout"
        assert selector.toolTip() == "Set below the master's retry interval"
        # Invalid typed values are refused by the real editor, not silently used by Connect.
        assert selector.validate("9 ms", 1)[0] != QtGui.QValidator.State.Acceptable
        assert selector.validate("60001 ms", 5)[0] != QtGui.QValidator.State.Acceptable
        selector.setValue(200)
        window.findChild(QtGui.QAction, "refresh_ports_action").trigger()
        window.findChild(QtWidgets.QComboBox, "port_selector").setCurrentIndex(1)
        window.findChild(QtWidgets.QPushButton, "connect_button").click()
        deadline = time.monotonic() + 5
        while not requests and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(.01)
        assert requests and requests[0].profile.response_timeout_seconds == .2
        assert "200 ms" in requests[0].profile.name
        assert not selector.isEnabled()
        window.close()
        app.processEvents()
        window.close_project()
        with sqlite3.connect(path) as conn:
            assert conn.execute("SELECT response_timeout_ms FROM serial_profiles "
                                "WHERE name LIKE '%200 ms%'").fetchone() == (200,)
        window.open_project(path)
        assert selector.value() == 200
        assert selector.isEnabled()
    finally:
        window.close()
