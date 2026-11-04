"""Project opening through native paths, including Windows admin shares."""

import os
import sqlite3
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtGui = pytest.importorskip("PySide6.QtGui")
QtWidgets = pytest.importorskip("PySide6.QtWidgets")

from modbus_live_scan.app.application import ProjectController  # noqa: E402
from modbus_live_scan.ui.main_window import MainWindow  # noqa: E402


class _OpenDialog:
    def __init__(self, path):
        self.path = path

    def open_project_path(self, parent):
        return self.path


def _open_from_menu(path):
    window = MainWindow(ProjectController(), file_dialogs=_OpenDialog(path))
    window.findChild(QtGui.QAction, "open_project_action").trigger()
    return window


def test_open_project_checks_native_path_with_query_only_before_schema(tmp_path, monkeypatch):
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    path = tmp_path / "project.sqlite"
    assert ProjectController().create_project(path).is_project_open
    real_connect = sqlite3.connect
    calls = []
    statements = []

    def connect(database, *args, **kwargs):
        calls.append((database, kwargs))
        conn = real_connect(database, *args, **kwargs)
        if len(calls) == 1:
            conn.set_trace_callback(statements.append)
        return conn

    monkeypatch.setattr(sqlite3, "connect", connect)
    window = _open_from_menu(path)
    try:
        assert app is not None
        assert window._project_controller.state.is_project_open
        assert calls[0] == (str(path), {})
        assert statements[0].strip().upper() == "PRAGMA QUERY_ONLY = ON"
    finally:
        window.close()


def test_open_project_from_localhost_admin_share(tmp_path):
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    path = tmp_path / "project.sqlite"
    assert ProjectController().create_project(path).is_project_open
    if os.name != "nt":
        pytest.skip("Windows admin shares are unavailable on this platform")
    unc_path = Path(r"\\localhost" + "\\" + path.drive.rstrip(":") + "$" + str(path)[2:])
    if not unc_path.exists():
        pytest.skip(f"Admin share is unavailable: {unc_path}")
    window = _open_from_menu(unc_path)
    try:
        assert app is not None
        assert window._project_controller.state.is_project_open, window.statusBar().currentMessage()
    finally:
        window.close()
