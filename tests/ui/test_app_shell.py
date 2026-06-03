import ast
import inspect
import os
import sqlite3

import pytest


def test_project_controller_create_project_applies_migration_and_default_profile(tmp_path):
    from modbus_live_scan.app.application import ProjectController
    from modbus_live_scan.storage.migration import LATEST_SCHEMA_VERSION, schema_version

    db_path = tmp_path / "line_a.sqlite"
    controller = ProjectController(clock=lambda: "2026-06-03T00:00:00.000Z")

    state = controller.create_project(db_path)

    with sqlite3.connect(db_path) as conn:
        assert (
            state.is_project_open,
            state.project_path,
            state.project_name,
            state.schema_version,
            state.capture_controls_available,
            state.rx_only_text,
            state.diagnostic,
            schema_version(conn),
            conn.execute("SELECT name FROM projects").fetchone()[0],
            conn.execute(
                """
                SELECT baud_rate, data_bits, parity, stop_bits, is_default
                FROM serial_profiles
                WHERE is_default = 1
                """
            ).fetchone(),
        ) == (
            True,
            db_path,
            "line_a",
            LATEST_SCHEMA_VERSION,
            True,
            "RX-only",
            "",
            LATEST_SCHEMA_VERSION,
            "line_a",
            (9600, 8, "E", 1.0, 1),
        )


def test_project_controller_open_project_reuses_existing_project_row(tmp_path):
    from modbus_live_scan.app.application import ProjectController
    from modbus_live_scan.storage.migration import LATEST_SCHEMA_VERSION, migrate_database

    db_path = tmp_path / "existing.sqlite"
    migrate_database(db_path)
    with sqlite3.connect(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO projects(name, created_at, updated_at)
            VALUES ('Existing Plant', '2026-06-03T00:00:00.000Z', '2026-06-03T00:00:00.000Z')
            """
        )
        conn.commit()
        project_id = cursor.lastrowid

    state = ProjectController().open_project(db_path)

    assert (
        state.is_project_open,
        state.project_id,
        state.project_name,
        state.schema_version,
        state.diagnostic,
    ) == (True, project_id, "Existing Plant", LATEST_SCHEMA_VERSION, "")


def test_project_controller_invalid_database_path_reports_diagnostic(tmp_path):
    from modbus_live_scan.app.application import ProjectController

    state = ProjectController().open_project(tmp_path / "missing" / "project.sqlite")

    assert (
        state.is_project_open,
        state.capture_controls_available,
        "could not open project database" in state.diagnostic.lower(),
    ) == (False, False, True)


def test_project_controller_create_project_releases_sqlite_write_lock(tmp_path):
    from modbus_live_scan.app.application import ProjectController

    db_path = tmp_path / "lock_check.sqlite"
    ProjectController(clock=lambda: "2026-06-03T00:00:00.000Z").create_project(db_path)

    with sqlite3.connect(db_path, timeout=0.1) as conn:
        conn.execute(
            """
            INSERT INTO projects(name, created_at, updated_at)
            VALUES ('Second Check', '2026-06-03T00:00:01.000Z', '2026-06-03T00:00:01.000Z')
            """
        )
        conn.commit()
        assert conn.execute("SELECT count(*) FROM projects").fetchone()[0] == 2


def test_main_window_constructs_workspace_shell_without_serial_hardware():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    qt_widgets = pytest.importorskip("PySide6.QtWidgets")

    from modbus_live_scan.app.application import ProjectController
    from modbus_live_scan.ui.main_window import MainWindow

    app = qt_widgets.QApplication.instance() or qt_widgets.QApplication([])
    window = MainWindow(ProjectController())
    try:
        toolbar = window.findChild(qt_widgets.QToolBar, "connection_toolbar")
        splitter = window.findChild(qt_widgets.QSplitter, "workspace_splitter")
        log_dock = window.findChild(qt_widgets.QDockWidget, "event_log_dock")

        assert (
            app is not None,
            window.windowTitle(),
            window.findChild(qt_widgets.QLabel, "rx_only_badge").text(),
            window.findChild(qt_widgets.QLabel, "project_state_label").text(),
            toolbar is not None,
            splitter.count(),
            log_dock.windowTitle(),
            window.statusBar().currentMessage(),
            window.findChild(qt_widgets.QComboBox, "port_selector").isEnabled(),
        ) == (
            True,
            "Modbus Live Scan",
            "RX-only",
            "No project",
            True,
            3,
            "Event Logs",
            "No project open.",
            False,
        )
    finally:
        window.close()


def test_main_window_project_state_enables_workspace_controls(tmp_path):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    qt_widgets = pytest.importorskip("PySide6.QtWidgets")

    from modbus_live_scan.app.application import ProjectController
    from modbus_live_scan.ui.main_window import MainWindow

    controller = ProjectController(clock=lambda: "2026-06-03T00:00:00.000Z")
    window = MainWindow(controller)
    try:
        window.create_project(tmp_path / "workspace.sqlite")

        assert (
            window.findChild(qt_widgets.QLabel, "project_state_label").text(),
            window.findChild(qt_widgets.QComboBox, "port_selector").isEnabled(),
            window.findChild(qt_widgets.QComboBox, "baud_selector").isEnabled(),
            window.findChild(qt_widgets.QPushButton, "refresh_ports_button").isEnabled(),
            window.findChild(qt_widgets.QPushButton, "connect_button").isEnabled(),
            window.statusBar().currentMessage(),
        ) == (
            "workspace.sqlite",
            True,
            True,
            True,
            False,
            "Project workspace.sqlite open. Select a COM port to start capture.",
        )
    finally:
        window.close()


def test_app_shell_has_no_serial_tx_or_protocol_decode_imports():
    from modbus_live_scan.app import application
    from modbus_live_scan.ui import main_window

    imported_modules = _imported_modules(application) | _imported_modules(main_window)
    forbidden_widget_text = {"tx", "transmit", "write register", "write coil", "poll"}

    assert (
        imported_modules.isdisjoint({"serial", "pyserial"}),
        not any(module.startswith("modbus_live_scan.protocol") for module in imported_modules),
        not any(module.endswith("function_decode") for module in imported_modules),
        forbidden_widget_text.isdisjoint(inspect.getsource(main_window).lower().split()),
    ) == (True, True, True, True)


def _imported_modules(module) -> set[str]:
    tree = ast.parse(inspect.getsource(module))
    imported_modules = {
        alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
    }
    imported_modules.update(
        node.module
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module is not None
    )
    return imported_modules
