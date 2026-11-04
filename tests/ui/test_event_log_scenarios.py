import os
import sqlite3
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6 import QtCore, QtGui, QtWidgets

from modbus_live_scan.app.application import ProjectController
from modbus_live_scan.capture.live_capture import LiveCaptureService
from modbus_live_scan.protocol.crc import crc_bytes
from modbus_live_scan.ui.main_window import MainWindow


@pytest.fixture
def app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def view(window, kind):
    widget = window.findChild(QtWidgets.QTableView, f"{kind}_event_log_view")
    assert widget is not None, f"{kind} must be a table"
    return widget


def wait(app, predicate):
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        app.processEvents()
        if predicate():
            return
        time.sleep(0.01)
    assert predicate()


class Serial:
    def __init__(self):
        self.chunks = [bytes.fromhex(h) for h in ["1103006B0002", "110304000A0102", "010203"]]

    def read(self, size):
        time.sleep(0.02)
        if self.chunks:
            chunk = self.chunks.pop(0)
            return chunk + crc_bytes(chunk) if len(chunk) > 3 else chunk
        return b""

    def close(self):
        pass


def test_u10_live_event_tables_are_bounded_and_receive_worker_rows(app, tmp_path):
    services = []

    def factory(conn, request):
        service = LiveCaptureService(
            database=conn, project_id=request.project_id, serial=Serial(), retain_events=False
        )
        services.append(service)
        return service

    window = MainWindow(
        ProjectController(),
        port_provider=lambda: [{"device": "COM7"}],
        capture_service_factory=factory,
    )
    try:
        window.create_project(tmp_path / "p.sqlite")
        views = [
            view(window, name)
            for name in ["raw", "decoded", "transactions", "map_updates", "diagnostics"]
        ]
        for widget in views:
            assert widget.accessibleName() and widget.toolTip()
            widget.model().max_rows = 2
        window.findChild(QtGui.QAction, "refresh_ports_action").trigger()
        window.findChild(QtWidgets.QComboBox, "port_selector").setCurrentIndex(1)
        window.findChild(QtGui.QAction, "connect_action").trigger()
        wait(app, lambda: all(widget.model().rowCount() for widget in views))
        tabs = window.findChild(QtWidgets.QTabWidget, "event_log_tabs")
        for index, widget in enumerate(views):
            tabs.setCurrentIndex(index)
            assert 0 < widget.model().rowCount() <= 2
            headers = [
                widget.model().headerData(c, QtCore.Qt.Orientation.Horizontal)
                for c in range(widget.model().columnCount())
            ]
            assert {"Timestamp", "Slave", "Function", "Status", "Confidence", "Summary"} <= set(
                headers
            )
        assert services[0].result().decoded_frames == ()
        assert services[0].result().transactions == ()
    finally:
        window.close()


def seed(path):
    with sqlite3.connect(path) as conn:
        conn.execute(
            "INSERT INTO capture_sessions VALUES (1,1,1,'2026-01-01','2026-01-01','stopped')"
        )
        conn.execute(
            "INSERT INTO capture_sessions VALUES (2,1,1,'2026-01-02','2026-01-02','stopped')"
        )
        for ident, session in [(1, 1), (2, 2), (3, 2)]:
            conn.execute(
                "INSERT INTO frame_events VALUES (?,?,'now','now',"
                " '110304000A01020000',9,'complete','invalid_crc')",
                (ident, session),
            )
        conn.execute("INSERT INTO decoded_frames VALUES (1,3,17,3,'response','decoded','{}')")
        conn.execute(
            "INSERT INTO transactions VALUES (1,2,17,3,2,3,'timeout','unpaired',"
            "'holding_registers',107,2,NULL)"
        )
        conn.execute(
            "INSERT INTO map_updates VALUES (1,2,1,17,'holding_registers',107,10,"
            "16,'confirmed',3,'now')"
        )
        conn.execute("INSERT INTO slave_maps VALUES (1,1,17,'now','now')")
        conn.execute("INSERT INTO slave_maps VALUES (2,1,18,'now','now')")
        conn.execute(
            "INSERT INTO map_cells (slave_map_id,table_name,address,value_width_bits,"
            "confidence,last_seen) VALUES (2,'holding_registers',1,16,'inferred','now')"
        )
        conn.execute(
            "INSERT INTO map_cells (slave_map_id,table_name,address,raw_value,"
            "value_width_bits,confidence,source_frame_id,last_seen) VALUES (1,"
            "'holding_registers',107,10,16,'confirmed',3,'now')"
        )
        conn.execute(
            "INSERT INTO map_cells (slave_map_id,table_name,address,raw_value,"
            "value_width_bits,confidence,source_frame_id,last_seen) VALUES (1,"
            "'holding_registers',108,258,16,'confirmed',3,'now')"
        )


def test_u11_open_latest_session_tables_and_close_clears(app, tmp_path):
    path = tmp_path / "p.sqlite"
    window = MainWindow(ProjectController())
    try:
        window.create_project(path)
        seed(path)
        window.close_project()
        window.open_project(path)
        assert [
            view(window, name).model().rowCount()
            for name in ["raw", "decoded", "transactions", "map_updates", "diagnostics"]
        ] == [2, 1, 1, 1, 3]
        window.close_project()
        assert all(
            view(window, name).model().rowCount() == 0
            for name in ["raw", "decoded", "transactions", "map_updates", "diagnostics"]
        )
    finally:
        window.close()


@pytest.mark.parametrize(
    "kind,addresses", [("transactions", ["107", "108"]), ("map_updates", ["107"])]
)
def test_u12_select_event_navigates_related_map_rows(app, tmp_path, kind, addresses):
    path = tmp_path / "p.sqlite"
    window = MainWindow(ProjectController())
    try:
        window.create_project(path)
        seed(path)
        window.close_project()
        window.open_project(path)
        slave_list = window.findChild(QtWidgets.QListView, "slave_list")
        # Start from another slave and table to prove all three navigation changes.
        slave_list.setCurrentIndex(slave_list.model().index(1, 0))
        assert "Slave 18 |" in slave_list.currentIndex().data()
        window.findChild(QtWidgets.QTabWidget, "table_type_tabs").setCurrentIndex(0)
        log = view(window, kind)
        log.setCurrentIndex(log.model().index(0, 0))
        map_view = window.findChild(QtWidgets.QTableView, "holding_registers_table")
        assert window.findChild(QtWidgets.QTabWidget, "table_type_tabs").currentWidget() is map_view
        assert [index.data() for index in map_view.selectionModel().selectedRows()] == addresses
        assert (
            "Slave 17 |"
            in window.findChild(QtWidgets.QListView, "slave_list").currentIndex().data()
        )
    finally:
        window.close()


def test_u11_old_diagnostics_and_write_mismatch_survive_recent_valid_frames(app, tmp_path):
    import json

    path = tmp_path / "p.sqlite"
    window = MainWindow(ProjectController())
    try:
        window.create_project(path)
        seed(path)
        with sqlite3.connect(path) as conn:
            conn.execute("UPDATE transactions SET status='orphan_response' WHERE id=1")
            payload = json.dumps(
                {"fields_json": "{}", "diagnostics_json": '["write_echo_mismatch"]'}
            )
            conn.execute("UPDATE decoded_frames SET fields_json=?", (payload,))
            conn.executemany(
                "INSERT INTO frame_events VALUES (?,2,'later','later',"
                "'1103000000010000',8,'complete','valid')",
                ((index,) for index in range(4, 5006)),
            )
        window.close_project()
        window.open_project(path)
        assert view(window, "raw").model().rowCount() == 5000
        diagnostics = view(window, "diagnostics").model().rows
        assert any("write_echo_mismatch" in row.summary for row in diagnostics)
        assert any("CRC error" in row.summary for row in diagnostics)
    finally:
        window.close()
