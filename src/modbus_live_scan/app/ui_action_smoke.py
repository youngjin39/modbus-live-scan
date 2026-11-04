"""Deterministic GUI action smoke for bundled app verification."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

from PySide6 import QtGui, QtWidgets

from modbus_live_scan.app.application import ProjectController
from modbus_live_scan.ui.main_window import MainWindow

_SMOKE_TIME = "2026-06-05T00:00:00.000Z"
_PROJECT_DB = "ui-action-smoke.sqlite"
_MAP_CSV = "map.csv"
_RAW_JSONL = "raw-events.jsonl"
_SUMMARY_JSON = "ui-action-smoke.json"
_GUIDE_MD = "rx-only-wiring-guide.md"


class UiActionSmokeError(RuntimeError):
    """Raised when deterministic GUI action smoke cannot complete."""


@dataclass(frozen=True, slots=True)
class UiActionSmokeResult:
    project_db_path: Path
    map_csv_path: Path
    raw_jsonl_path: Path
    summary_path: Path


def run_ui_action_smoke(output_dir: str | Path) -> UiActionSmokeResult:
    output_path = Path(output_dir)
    try:
        output_path.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise UiActionSmokeError(f"could not prepare UI smoke output directory: {exc}") from exc

    project_db_path = output_path / _PROJECT_DB
    map_csv_path = output_path / _MAP_CSV
    raw_jsonl_path = output_path / _RAW_JSONL
    summary_path = output_path / _SUMMARY_JSON
    guide_path = output_path / _GUIDE_MD
    _remove_existing(project_db_path, map_csv_path, raw_jsonl_path, summary_path)
    guide_path.write_text("# RX-only wiring guide\n", encoding="utf-8")

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    opener = _SmokeHelpOpener()
    dialogs = _SmokeDialogs(
        project_db_path=project_db_path,
        map_csv_path=map_csv_path,
        raw_jsonl_path=raw_jsonl_path,
    )
    window = MainWindow(
        ProjectController(clock=_fixed_clock),
        file_dialogs=dialogs,
        port_provider=lambda: [{"device": "COM7", "description": "Smoke loopback"}],
        help_opener=opener,
        help_document_path=guide_path,
    )
    try:
        window.show()
        app.processEvents()

        _action(window, "new_project_action").trigger()
        timeout = window.findChild(QtWidgets.QSpinBox, "response_timeout_selector")
        details = window.findChild(QtWidgets.QWidget, "cell_details_pane")
        event_tables = [
            window.findChild(QtWidgets.QTableView, f"{kind}_event_log_view")
            for kind in ("raw", "decoded", "transactions", "map_updates", "diagnostics")
        ]
        if timeout is None or details is None or any(view is None for view in event_tables):
            raise UiActionSmokeError("missing timeout, cell details, or event table controls")
        _action(window, "refresh_ports_action").trigger()
        _action(window, "map_csv_export_action").trigger()
        _action(window, "raw_jsonl_export_action").trigger()
        _action(window, "wiring_guide_action").trigger()
        _action(window, "close_project_action").trigger()
        app.processEvents()

        port_selector = window.findChild(QtWidgets.QComboBox, "port_selector")
        project_label = window.findChild(QtWidgets.QLabel, "project_state_label")
        summary = {
            "created_project": project_db_path.exists(),
            "refreshed_port": port_selector.itemText(1) if port_selector.count() > 1 else "",
            "map_csv_written": map_csv_path.exists(),
            "raw_jsonl_written": raw_jsonl_path.exists(),
            "guide_opened": opener.opened,
            "closed_project": project_label.text() == "No project",
        }
        summary_path.write_text(
            json.dumps(summary, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
    finally:
        window.close()

    return UiActionSmokeResult(
        project_db_path=project_db_path,
        map_csv_path=map_csv_path,
        raw_jsonl_path=raw_jsonl_path,
        summary_path=summary_path,
    )


class _SmokeDialogs:
    def __init__(
        self,
        *,
        project_db_path: Path,
        map_csv_path: Path,
        raw_jsonl_path: Path,
    ) -> None:
        self._project_db_path = project_db_path
        self._map_csv_path = map_csv_path
        self._raw_jsonl_path = raw_jsonl_path

    def new_project_path(self, _parent) -> Path:
        return self._project_db_path

    def open_project_path(self, _parent) -> None:
        return None

    def map_csv_export_path(self, _parent) -> Path:
        return self._map_csv_path

    def raw_jsonl_export_path(self, _parent, _default_name: str = "") -> Path:
        return self._raw_jsonl_path

    def jsonl_export_path(self, _parent, _title: str, _default_name: str) -> Path:
        return self._raw_jsonl_path

    def choose_item(
        self,
        _parent,
        _title: str,
        _label: str,
        _items: list[str],
        default_index: int,
    ) -> int:
        return default_index


class _SmokeHelpOpener:
    def __init__(self) -> None:
        self.opened = False

    def __call__(self, _path: Path) -> bool:
        self.opened = True
        return True


def _action(window: MainWindow, object_name: str) -> QtGui.QAction:
    action = window.findChild(QtGui.QAction, object_name)
    if action is None:
        raise UiActionSmokeError(f"missing action: {object_name}")
    return action


def _remove_existing(*paths: Path) -> None:
    for path in paths:
        if path.exists():
            path.unlink()


def _fixed_clock() -> str:
    return _SMOKE_TIME


__all__ = [
    "UiActionSmokeError",
    "UiActionSmokeResult",
    "run_ui_action_smoke",
]
