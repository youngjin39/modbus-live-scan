import csv
import io
import os
import sqlite3
from pathlib import Path

import pytest

from modbus_live_scan.domain.map import MapConfidence, MapTable
from modbus_live_scan.storage.map_repository import MapCellRecord, MapRepository

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
qt_core = pytest.importorskip("PySide6.QtCore")
qt_gui = pytest.importorskip("PySide6.QtGui")
qt_test = pytest.importorskip("PySide6.QtTest")
qt_widgets = pytest.importorskip("PySide6.QtWidgets")
Qt = qt_core.Qt

from modbus_live_scan.app.application import ProjectController  # noqa: E402
from modbus_live_scan.ui.main_window import MainWindow  # noqa: E402


def test_project_menu_actions_create_open_and_close_real_project_databases(tmp_path):
    app = qt_widgets.QApplication.instance() or qt_widgets.QApplication([])
    new_path = tmp_path / "new-project.sqlite"
    open_path = tmp_path / "opened-project.sqlite"
    ProjectController(clock=lambda: "2026-06-05T00:00:00.000Z").create_project(open_path)
    dialogs = _FakeDialogs(new_project_paths=[new_path], open_project_paths=[open_path])
    window = MainWindow(ProjectController(), file_dialogs=dialogs)
    try:
        _action(window, "new_project_action").trigger()
        _assert_project_table(new_path, "new-project")

        assert (
            app is not None,
            window.findChild(qt_widgets.QLabel, "project_state_label").text(),
            window.statusBar().currentMessage(),
        ) == (
            True,
            "new-project.sqlite",
            "Project new-project.sqlite open. Select a COM port to start capture.",
        )

        _action(window, "close_project_action").trigger()
        assert (
            window.findChild(qt_widgets.QLabel, "project_state_label").text(),
            window.statusBar().currentMessage(),
        ) == ("No project", "No project open.")

        _action(window, "open_project_action").trigger()
        assert (
            window.findChild(qt_widgets.QLabel, "project_state_label").text(),
            window.statusBar().currentMessage(),
        ) == (
            "opened-project.sqlite",
            "Project opened-project.sqlite open. Select a COM port to start capture.",
        )
    finally:
        window.close()


def test_keyboard_shortcuts_execute_project_creation_export_and_refresh(tmp_path):
    app = qt_widgets.QApplication.instance() or qt_widgets.QApplication([])
    project_path = tmp_path / "shortcut-project.sqlite"
    csv_path = tmp_path / "shortcut-map.csv"
    dialogs = _FakeDialogs(
        new_project_paths=[project_path],
        map_csv_export_paths=[csv_path],
    )
    window = MainWindow(
        ProjectController(clock=lambda: "2026-06-05T00:00:00.000Z"),
        file_dialogs=dialogs,
        port_provider=lambda: [{"device": "COM9", "description": "Loopback"}],
    )
    try:
        window.show()
        app.processEvents()

        qt_test.QTest.keyClick(window, Qt.Key.Key_N, Qt.KeyboardModifier.ControlModifier)
        app.processEvents()
        _seed_single_map_cell(project_path)

        qt_test.QTest.keyClick(window, Qt.Key.Key_F5)
        app.processEvents()

        qt_test.QTest.keyClick(window, Qt.Key.Key_E, Qt.KeyboardModifier.ControlModifier)
        app.processEvents()

        rows = list(csv.DictReader(io.StringIO(csv_path.read_text(encoding="utf-8"))))
        port_selector = window.findChild(qt_widgets.QComboBox, "port_selector")
        assert (
            project_path.exists(),
            port_selector.itemText(1),
            csv_path.exists(),
            rows[0]["slave_address"],
            rows[0]["table_name"],
            rows[0]["raw_value"],
            window.statusBar().currentMessage(),
        ) == (
            True,
            "COM9",
            True,
            "17",
            "holding_registers",
            "4660",
            f"Exported map CSV to {csv_path}",
        )
    finally:
        window.close()


def test_export_actions_write_csv_and_raw_jsonl_files_from_menu_slots(tmp_path):
    project_path = tmp_path / "exports.sqlite"
    csv_path = tmp_path / "map.csv"
    raw_path = tmp_path / "raw-events.jsonl"
    dialogs = _FakeDialogs(
        map_csv_export_paths=[csv_path],
        raw_jsonl_export_paths=[raw_path],
    )
    window = MainWindow(ProjectController(), file_dialogs=dialogs)
    try:
        window.create_project(project_path)
        _seed_single_map_cell(project_path)

        _action(window, "map_csv_export_action").trigger()
        _action(window, "raw_jsonl_export_action").trigger()

        rows = list(csv.DictReader(io.StringIO(csv_path.read_text(encoding="utf-8"))))
        assert (
            csv_path.exists(),
            rows[0]["display_value"],
            raw_path.exists(),
            raw_path.read_text(encoding="utf-8"),
            window.statusBar().currentMessage(),
        ) == (True, "4660", True, "", f"Exported raw JSONL to {raw_path}")
    finally:
        window.close()


def test_cancelled_dialogs_disabled_exports_and_missing_help_are_diagnostic_only(tmp_path):
    missing_help = tmp_path / "missing-guide.md"
    csv_path = tmp_path / "should-not-exist.csv"
    dialogs = _FakeDialogs(
        new_project_paths=[None],
        map_csv_export_paths=[csv_path],
    )
    opener = _RecordingHelpOpener()
    window = MainWindow(
        ProjectController(),
        file_dialogs=dialogs,
        help_opener=opener,
        help_document_path=missing_help,
    )
    try:
        _action(window, "new_project_action").trigger()
        _action(window, "map_csv_export_action").trigger()
        _action(window, "wiring_guide_action").trigger()

        assert (
            window.findChild(qt_widgets.QLabel, "project_state_label").text(),
            csv_path.exists(),
            opener.paths,
            "Wiring guide not found" in window.statusBar().currentMessage(),
        ) == ("No project", False, [], True)
    finally:
        window.close()


def test_repeated_action_sequence_keeps_project_database_writeable(tmp_path):
    project_path = tmp_path / "lock-safe.sqlite"
    csv_one = tmp_path / "one.csv"
    csv_two = tmp_path / "two.csv"
    dialogs = _FakeDialogs(
        new_project_paths=[project_path],
        map_csv_export_paths=[csv_one, csv_two],
    )
    window = MainWindow(ProjectController(), file_dialogs=dialogs)
    try:
        _action(window, "new_project_action").trigger()
        _seed_single_map_cell(project_path)
        _action(window, "map_csv_export_action").trigger()
        _action(window, "map_csv_export_action").trigger()
        _action(window, "close_project_action").trigger()

        with sqlite3.connect(project_path, timeout=0.1) as conn:
            conn.execute(
                """
                INSERT INTO projects(name, created_at, updated_at)
                VALUES ('write-lock-check', '2026-06-05T00:00:01.000Z', '2026-06-05T00:00:01.000Z')
                """
            )
            conn.commit()
            project_count = conn.execute("SELECT count(*) FROM projects").fetchone()[0]

        assert (
            csv_one.exists(),
            csv_two.exists(),
            project_count,
            window.statusBar().currentMessage(),
        ) == (True, True, 2, "No project open.")
    finally:
        window.close()


def test_help_menu_action_opens_existing_wiring_guide_through_injected_opener(tmp_path):
    help_path = tmp_path / "rx-only-wiring-guide.md"
    help_path.write_text("# Guide\n", encoding="utf-8")
    opener = _RecordingHelpOpener()
    window = MainWindow(ProjectController(), help_opener=opener, help_document_path=help_path)
    try:
        _action(window, "wiring_guide_action").trigger()

        assert (
            opener.paths,
            window.statusBar().currentMessage(),
        ) == ([help_path], f"Opened RX-only wiring guide: {help_path}")
    finally:
        window.close()


def test_menu_actions_that_are_visible_are_wired_or_explicitly_disabled():
    _app = qt_widgets.QApplication.instance() or qt_widgets.QApplication([])
    window = MainWindow(ProjectController())
    try:
        expected_enabled = {
            "new_project_action",
            "open_project_action",
            "exit_action",
            "wiring_guide_action",
        }
        expected_disabled = {
            "close_project_action",
            "connect_action",
            "stop_action",
            "refresh_ports_action",
            "map_csv_export_action",
            "raw_jsonl_export_action",
            "address_style_action",
        }
        actual_enabled = {
            action.objectName()
            for action in window.findChildren(qt_gui.QAction)
            if action.objectName().endswith("_action") and action.isEnabled()
        }
        actual_disabled = {
            action.objectName()
            for action in window.findChildren(qt_gui.QAction)
            if action.objectName().endswith("_action") and not action.isEnabled()
        }

        assert (
            expected_enabled <= actual_enabled,
            expected_disabled <= actual_disabled,
        ) == (True, True)
    finally:
        window.close()


class _FakeDialogs:
    def __init__(
        self,
        *,
        new_project_paths: list[Path | None] | None = None,
        open_project_paths: list[Path | None] | None = None,
        map_csv_export_paths: list[Path | None] | None = None,
        raw_jsonl_export_paths: list[Path | None] | None = None,
    ) -> None:
        self._new_project_paths = list(new_project_paths or [])
        self._open_project_paths = list(open_project_paths or [])
        self._map_csv_export_paths = list(map_csv_export_paths or [])
        self._raw_jsonl_export_paths = list(raw_jsonl_export_paths or [])

    def choose_item(self, _parent, title, label, items, default_index):
        return default_index

    def new_project_path(self, _parent) -> Path | None:
        return self._pop(self._new_project_paths)

    def open_project_path(self, _parent) -> Path | None:
        return self._pop(self._open_project_paths)

    def map_csv_export_path(self, _parent) -> Path | None:
        return self._pop(self._map_csv_export_paths)

    def raw_jsonl_export_path(self, _parent, default_name="raw-events.jsonl") -> Path | None:
        return self._pop(self._raw_jsonl_export_paths)

    @staticmethod
    def _pop(paths: list[Path | None]) -> Path | None:
        if not paths:
            return None
        return paths.pop(0)


class _RecordingHelpOpener:
    def __init__(self) -> None:
        self.paths: list[Path] = []

    def __call__(self, path: Path) -> bool:
        self.paths.append(path)
        return True


def _action(window: MainWindow, object_name: str) -> qt_gui.QAction:
    action = window.findChild(qt_gui.QAction, object_name)
    assert action is not None
    return action


def _assert_project_table(database_path: Path, expected_name: str) -> None:
    with sqlite3.connect(database_path) as conn:
        assert conn.execute("SELECT name FROM projects").fetchone()[0] == expected_name


def _seed_single_map_cell(database_path: Path) -> None:
    with sqlite3.connect(database_path) as conn:
        conn.execute("PRAGMA foreign_keys = ON")
        project_id = conn.execute("SELECT id FROM projects ORDER BY id LIMIT 1").fetchone()[0]
        repository = MapRepository(conn)
        slave_map = repository.create_slave_map(
            project_id=project_id,
            slave_address=17,
            created_at="2026-06-05T00:00:00.000Z",
            updated_at="2026-06-05T00:00:00.000Z",
        )
        repository.upsert_map_cell(
            MapCellRecord(
                id=0,
                slave_map_id=slave_map.id,
                table_name=MapTable.HOLDING_REGISTERS.value,
                address=107,
                raw_value=4660,
                value_width_bits=16,
                confidence=MapConfidence.CONFIRMED.value,
                source_frame_id=None,
                last_seen="2026-06-05T00:00:00.100Z",
            )
        )
        conn.commit()


def test_map_csv_export_keeps_crlf_rows_without_blank_lines_on_windows(tmp_path):
    qt_widgets.QApplication.instance() or qt_widgets.QApplication([])
    project_path = tmp_path / "newline.sqlite"
    csv_path = tmp_path / "map.csv"
    dialogs = _FakeDialogs(map_csv_export_paths=[csv_path])
    window = MainWindow(ProjectController(), file_dialogs=dialogs)
    try:
        window.create_project(project_path)
        _seed_single_map_cell(project_path)

        _action(window, "map_csv_export_action").trigger()

        data = csv_path.read_bytes()
        with csv_path.open(encoding="utf-8", newline="") as handle:
            rows = list(csv.reader(handle))
        assert (b"\r\r\n" in data, data.count(b"\r\n"), len(rows)) == (False, 2, 2)
    finally:
        window.close()
