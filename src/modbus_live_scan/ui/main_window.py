"""PySide6 main workspace shell."""

from __future__ import annotations

import os
import sqlite3
import sys
from collections.abc import Callable
from contextlib import closing
from pathlib import Path
from typing import Protocol

from PySide6 import QtCore, QtGui, QtWidgets

from modbus_live_scan.app.application import (
    ProjectController,
    ProjectWorkspaceState,
)
from modbus_live_scan.capture.event_rows import raw_row
from modbus_live_scan.capture.live_capture import LiveCaptureCounters
from modbus_live_scan.capture.serial_profiles import (
    DEFAULT_SERIAL_PROFILE,
    SUPPORTED_BAUD_RATES,
    PortProvider,
    SerialProfile,
    discover_serial_ports,
    validate_serial_profile,
)
from modbus_live_scan.domain.map import MapTable, SlaveMap
from modbus_live_scan.export.csv_maps import MapExportSelection, export_selected_maps_csv
from modbus_live_scan.storage.event_snapshot import load_latest_event_rows
from modbus_live_scan.storage.map_repository import MapRepository
from modbus_live_scan.storage.map_snapshot import load_project_slave_maps
from modbus_live_scan.storage.session_repository import RawFrameEventRecord, SessionRepository
from modbus_live_scan.ui.capture_runner import (
    CaptureProgress,
    CaptureRequest,
    CaptureRunner,
    CaptureServiceFactory,
)
from modbus_live_scan.ui.cell_details_pane import CellDetailsPane
from modbus_live_scan.ui.event_log_model import EventLogTableModel
from modbus_live_scan.ui.export_actions import ExportActionService
from modbus_live_scan.ui.map_table_model import MapTableModel, ModelRoles, ObservedSlavesModel
from modbus_live_scan.ui.pixel_icons import load_pixel_icon

_JSONL_EXPORTS = {
    "raw": ("Raw", "raw", "raw"),
    "decoded": ("Decoded", "decoded", "decoded"),
    "transactions": ("Transactions", "transactions", "transaction"),
    "map_updates": ("Map Updates", "map-updates", "map_update"),
}
_MAP_TABLE_TABS = (
    ("Coils", MapTable.COILS),
    ("Discrete Inputs", MapTable.DISCRETE_INPUTS),
    ("Input Registers", MapTable.INPUT_REGISTERS),
    ("Holding Registers", MapTable.HOLDING_REGISTERS),
)


class MainWindowFileDialogs(Protocol):
    def new_project_path(self, parent: QtWidgets.QWidget) -> Path | None: ...

    def open_project_path(self, parent: QtWidgets.QWidget) -> Path | None: ...

    def map_csv_export_path(self, parent: QtWidgets.QWidget) -> Path | None: ...

    def raw_jsonl_export_path(
        self, parent: QtWidgets.QWidget, default_name: str = "raw-events.jsonl"
    ) -> Path | None: ...

    def jsonl_export_path(
        self, parent: QtWidgets.QWidget, title: str, default_name: str,
    ) -> Path | None: ...

    def choose_item(
        self, parent: QtWidgets.QWidget, title: str, label: str,
        items: list[str], default_index: int,
    ) -> int | None: ...


type HelpOpener = Callable[[Path], bool]


class QtFileDialogs:
    def new_project_path(self, parent: QtWidgets.QWidget) -> Path | None:
        return _selected_path(
            QtWidgets.QFileDialog.getSaveFileName(
                parent,
                "New Project",
                "",
                "SQLite project (*.sqlite *.db);;All files (*)",
            )
        )

    def open_project_path(self, parent: QtWidgets.QWidget) -> Path | None:
        return _selected_path(
            QtWidgets.QFileDialog.getOpenFileName(
                parent,
                "Open Project",
                "",
                "SQLite project (*.sqlite *.db);;All files (*)",
            )
        )

    def map_csv_export_path(self, parent: QtWidgets.QWidget) -> Path | None:
        return _selected_path(
            QtWidgets.QFileDialog.getSaveFileName(
                parent,
                "Export Map CSV",
                "map.csv",
                "CSV (*.csv);;All files (*)",
            )
        )

    def jsonl_export_path(
        self, parent: QtWidgets.QWidget, title: str, default_name: str,
    ) -> Path | None:
        return _selected_path(QtWidgets.QFileDialog.getSaveFileName(
            parent, title, default_name, "JSONL (*.jsonl);;All files (*)"
        ))

    def choose_item(
        self, parent: QtWidgets.QWidget, title: str, label: str,
        items: list[str], default_index: int,
    ) -> int | None:
        item, accepted = QtWidgets.QInputDialog.getItem(
            parent, title, label, items, default_index, False
        )
        return items.index(item) if accepted else None

    def raw_jsonl_export_path(
        self, parent: QtWidgets.QWidget, default_name: str = "raw-events.jsonl"
    ) -> Path | None:
        return _selected_path(
            QtWidgets.QFileDialog.getSaveFileName(
                parent,
                "Export Raw JSONL",
                default_name,
                "JSONL (*.jsonl);;All files (*)",
            )
        )


class MainWindow(QtWidgets.QMainWindow):
    def __init__(
        self,
        project_controller: ProjectController,
        *,
        file_dialogs: MainWindowFileDialogs | None = None,
        port_provider: PortProvider | None = None,
        help_opener: HelpOpener | None = None,
        help_document_path: Path | None = None,
        capture_service_factory: CaptureServiceFactory | None = None,
    ) -> None:
        super().__init__()
        self._project_controller = project_controller
        self._capture_runner = CaptureRunner(capture_service_factory, self)
        self._capture_runner.progressed.connect(self._handle_capture_progress)
        self._capture_runner.finished.connect(self._handle_capture_finished)
        self._capture_state = "idle"
        self._capture_port = ""
        self._slave_maps: tuple[SlaveMap, ...] = ()
        self._selected_slave_address: int | None = None
        self._file_dialogs = file_dialogs or QtFileDialogs()
        self._port_provider = port_provider
        self._help_opener = help_opener or _open_local_file
        self._help_document_path = help_document_path or _resolve_help_document_path()
        self._project_actions: list[QtGui.QAction] = []

        self.setObjectName("main_window")
        self.setWindowTitle("Modbus Live Scan")
        self.setWindowIcon(load_pixel_icon("app_icon"))
        self.resize(1280, 720)
        self.statusBar().setObjectName("application_status_bar")
        self.statusBar().setAccessibleName("Application status")

        self._build_menu_bar()
        self._build_connection_toolbar()
        self._build_workspace()
        self._build_event_log_dock()
        self._apply_flat_workspace_style()
        self.set_project_state(project_controller.state)

    def create_project(
        self,
        database_path,
        *,
        project_name: str | None = None,
    ) -> ProjectWorkspaceState:
        state = self._project_controller.create_project(
            database_path,
            project_name=project_name,
        )
        self.set_project_state(state)
        return state

    def open_project(self, database_path) -> ProjectWorkspaceState:
        state = self._project_controller.open_project(database_path)
        self.set_project_state(state)
        return state

    def close_project(self) -> ProjectWorkspaceState:
        state = self._project_controller.close_project()
        self.set_project_state(state)
        return state

    def closeEvent(self, event: QtGui.QCloseEvent) -> None:
        if self._capture_runner.is_running:
            self.statusBar().showMessage("Stopping capture before exit...")
            if not self._capture_runner.stop_and_wait():
                # Closing now would destroy a running capture thread.
                self.statusBar().showMessage(
                    "Capture is still stopping; close the window again in a moment."
                )
                event.ignore()
                return
            self._capture_state = "idle"
        super().closeEvent(event)

    def keyPressEvent(self, event: QtGui.QKeyEvent) -> None:
        if (
            event.key() == QtCore.Qt.Key.Key_F5
            and self._refresh_ports_action.isEnabled()
        ):
            self._refresh_ports_action.trigger()
            event.accept()
            return
        super().keyPressEvent(event)

    def set_project_state(self, state: ProjectWorkspaceState) -> None:
        display_name = _project_display_name(state)
        controls_available = state.capture_controls_available
        event_log_note = ""

        self._project_state_label.setText(display_name)
        self._rx_only_badge.setText(state.rx_only_text)
        self._close_project_action.setEnabled(state.is_project_open)

        for action in self._project_actions:
            action.setEnabled(controls_available)

        if state.is_project_open and self._capture_state == "idle":
            profile = _stored_serial_profile(state)
            self._baud_selector.setCurrentText(str(profile.baud_rate))
            self._data_bits_selector.setCurrentText(str(profile.data_bits))
            self._parity_selector.setCurrentText(profile.parity)
            self._stop_bits_selector.setCurrentText(format(profile.stop_bits, "g"))
            self._response_timeout_selector.setValue(round(profile.response_timeout_seconds * 1000))
        self._apply_slave_maps(_stored_slave_maps(state))
        if self._capture_state == "idle":
            self._clear_event_logs()
            if state.is_project_open:
                try:
                    with closing(sqlite3.connect(state.project_path)) as conn:
                        event_rows = load_latest_event_rows(conn, state.project_id)
                    for kind, rows in event_rows.items():
                        self._event_log_models[kind].append_rows(rows)
                except (sqlite3.Error, ValueError, KeyError, TypeError) as exc:
                    self._clear_event_logs()
                    event_log_note = f" Event logs unavailable: {exc}"
        self._update_capture_controls()
        if state.diagnostic:
            self.statusBar().showMessage(state.diagnostic + event_log_note)
        elif state.is_project_open:
            self.statusBar().showMessage(
                f"Project {display_name} open. Select a COM port to start capture.{event_log_note}"
            )
        else:
            self.statusBar().showMessage("No project open.")

    def _build_menu_bar(self) -> None:
        file_menu = self.menuBar().addMenu("&File")
        capture_menu = self.menuBar().addMenu("&Capture")
        export_menu = self.menuBar().addMenu("&Export")
        view_menu = self.menuBar().addMenu("&View")
        help_menu = self.menuBar().addMenu("&Help")

        self._new_project_action = QtGui.QAction(
            self.style().standardIcon(QtWidgets.QStyle.StandardPixmap.SP_FileIcon),
            "New Project",
            self,
        )
        self._new_project_action.setObjectName("new_project_action")
        self._new_project_action.setShortcut(QtGui.QKeySequence.StandardKey.New)
        self._new_project_action.setShortcutContext(
            QtCore.Qt.ShortcutContext.ApplicationShortcut
        )

        self._open_project_action = QtGui.QAction(
            self.style().standardIcon(QtWidgets.QStyle.StandardPixmap.SP_DialogOpenButton),
            "Open Project",
            self,
        )
        self._open_project_action.setObjectName("open_project_action")
        self._open_project_action.setShortcut(QtGui.QKeySequence.StandardKey.Open)
        self._open_project_action.setShortcutContext(
            QtCore.Qt.ShortcutContext.ApplicationShortcut
        )

        self._close_project_action = QtGui.QAction("Close Project", self)
        self._close_project_action.setObjectName("close_project_action")
        self._close_project_action.setShortcut(QtGui.QKeySequence("Ctrl+W"))
        self._close_project_action.setShortcutContext(
            QtCore.Qt.ShortcutContext.ApplicationShortcut
        )

        file_menu.addAction(self._new_project_action)
        file_menu.addAction(self._open_project_action)
        file_menu.addAction(self._close_project_action)
        file_menu.addSeparator()
        self._exit_action = QtGui.QAction("Exit", self)
        self._exit_action.setObjectName("exit_action")
        self._exit_action.setShortcut(QtGui.QKeySequence.StandardKey.Quit)
        self._exit_action.setShortcutContext(QtCore.Qt.ShortcutContext.ApplicationShortcut)
        file_menu.addAction(self._exit_action)

        self._connect_action = QtGui.QAction(load_pixel_icon("connect_rx"), "Connect", self)
        self._connect_action.setObjectName("connect_action")
        self._connect_action.setEnabled(False)
        capture_menu.addAction(self._connect_action)
        self._stop_action = QtGui.QAction(load_pixel_icon("stop_capture"), "Stop", self)
        self._stop_action.setObjectName("stop_action")
        self._stop_action.setEnabled(False)
        capture_menu.addAction(self._stop_action)

        self._refresh_ports_action = QtGui.QAction(
            load_pixel_icon("refresh_ports"),
            "Refresh COM Ports",
            self,
        )
        self._refresh_ports_action.setObjectName("refresh_ports_action")
        self._refresh_ports_action.setShortcut(QtGui.QKeySequence("F5"))
        self._refresh_ports_action.setShortcutContext(
            QtCore.Qt.ShortcutContext.ApplicationShortcut
        )
        self._refresh_ports_action.setToolTip("Refresh COM ports")
        capture_menu.addAction(self._refresh_ports_action)

        self._map_csv_export_action = QtGui.QAction(
            load_pixel_icon("export_evidence"),
            "Map CSV",
            self,
        )
        self._map_csv_export_action.setObjectName("map_csv_export_action")
        self._map_csv_export_action.setShortcut(QtGui.QKeySequence("Ctrl+E"))
        self._map_csv_export_action.setShortcutContext(
            QtCore.Qt.ShortcutContext.ApplicationShortcut
        )
        self._map_csv_export_action.setToolTip("Export observed map as CSV")
        self._raw_jsonl_export_action = QtGui.QAction(
            load_pixel_icon("export_evidence"),
            "Raw JSONL",
            self,
        )
        self._raw_jsonl_export_action.setObjectName("raw_jsonl_export_action")
        self._raw_jsonl_export_action.setToolTip("Export raw event evidence as JSONL")
        self._raw_jsonl_export_action.setShortcut(QtGui.QKeySequence("Ctrl+Shift+E"))
        self._raw_jsonl_export_action.setShortcutContext(
            QtCore.Qt.ShortcutContext.ApplicationShortcut
        )
        export_menu.addAction(self._map_csv_export_action)
        export_menu.addAction(self._raw_jsonl_export_action)
        for kind, (label, _suffix, _log_type) in _JSONL_EXPORTS.items():
            if kind == "raw":
                continue
            action = QtGui.QAction(load_pixel_icon("export_evidence"), f"{label} JSONL", self)
            action.setObjectName(f"{kind}_jsonl_export_action")
            action.setToolTip(f"Export {label.lower()} event evidence as JSONL")
            action.triggered.connect(
                lambda _checked=False, kind=kind: self._handle_jsonl_export(kind)
            )
            export_menu.addAction(action)
            self._project_actions.append(action)
        self._address_style_action = QtGui.QAction("Address Style", self)
        self._address_style_action.setObjectName("address_style_action")
        self._address_style_action.setEnabled(False)
        view_menu.addAction(self._address_style_action)
        self._wiring_guide_action = QtGui.QAction(
            load_pixel_icon("wiring_guide"),
            "RX-Only Wiring Guide",
            self,
        )
        self._wiring_guide_action.setObjectName("wiring_guide_action")
        self._wiring_guide_action.setToolTip("Open RX-only wiring guide")
        help_menu.addAction(self._wiring_guide_action)
        self._project_actions.extend(
            [
                self._refresh_ports_action,
                self._map_csv_export_action,
                self._raw_jsonl_export_action,
            ]
        )
        self._new_project_action.triggered.connect(self._handle_new_project)
        self._open_project_action.triggered.connect(self._handle_open_project)
        self._close_project_action.triggered.connect(self.close_project)
        self._exit_action.triggered.connect(self.close)
        self._refresh_ports_action.triggered.connect(self._handle_refresh_ports)
        self._map_csv_export_action.triggered.connect(self._handle_map_csv_export)
        self._raw_jsonl_export_action.triggered.connect(self._handle_raw_jsonl_export)
        self._wiring_guide_action.triggered.connect(self._handle_wiring_guide)
        self._connect_action.triggered.connect(self._handle_connect)
        self._stop_action.triggered.connect(self._handle_stop)

    def _build_connection_toolbar(self) -> None:
        toolbar = QtWidgets.QToolBar("Connection", self)
        toolbar.setObjectName("connection_toolbar")
        toolbar.setMovable(False)
        toolbar.setIconSize(QtCore.QSize(16, 16))
        self.addToolBar(QtCore.Qt.ToolBarArea.TopToolBarArea, toolbar)

        toolbar.addAction(self._new_project_action)
        toolbar.addAction(self._open_project_action)
        toolbar.addSeparator()

        project_caption = QtWidgets.QLabel("Project:", self)
        toolbar.addWidget(project_caption)

        self._project_state_label = QtWidgets.QLabel("No project", self)
        self._project_state_label.setObjectName("project_state_label")
        self._project_state_label.setMinimumWidth(128)
        toolbar.addWidget(self._project_state_label)
        toolbar.addSeparator()

        self._port_selector = QtWidgets.QComboBox(self)
        self._port_selector.setObjectName("port_selector")
        self._port_selector.setAccessibleName("COM port")
        self._port_selector.addItem("Select COM port")
        self._port_selector.setMinimumWidth(132)
        self._port_selector.currentIndexChanged.connect(self._update_capture_controls)
        toolbar.addWidget(self._port_selector)

        self._refresh_ports_button = QtWidgets.QPushButton(self)
        self._refresh_ports_button.setObjectName("refresh_ports_button")
        self._refresh_ports_button.setAccessibleName("Refresh COM ports")
        self._refresh_ports_button.setToolTip("Refresh COM ports")
        self._refresh_ports_button.setIcon(load_pixel_icon("refresh_ports"))
        self._refresh_ports_button.clicked.connect(self._refresh_ports_action.trigger)
        self._refresh_ports_button.setFixedWidth(34)
        toolbar.addWidget(self._refresh_ports_button)

        self._baud_selector = _combo_box(
            "baud_selector", "Baud rate", [str(rate) for rate in SUPPORTED_BAUD_RATES]
        )
        self._baud_selector.setEditable(True)
        self._baud_selector.setInsertPolicy(QtWidgets.QComboBox.InsertPolicy.NoInsert)
        self._baud_selector.setValidator(QtGui.QRegularExpressionValidator(
            QtCore.QRegularExpression("[0-9]{1,7}"), self._baud_selector
        ))
        self._baud_selector.setCurrentText("9600")
        toolbar.addWidget(self._baud_selector)

        self._data_bits_selector = _combo_box("data_bits_selector", "Data bits", ["8", "7"])
        toolbar.addWidget(self._data_bits_selector)

        self._parity_selector = _combo_box("parity_selector", "Parity", ["E", "N", "O"])
        toolbar.addWidget(self._parity_selector)

        self._stop_bits_selector = _combo_box("stop_bits_selector", "Stop bits", ["1", "1.5", "2"])
        toolbar.addWidget(self._stop_bits_selector)

        self._response_timeout_selector = QtWidgets.QSpinBox(self)
        self._response_timeout_selector.setObjectName("response_timeout_selector")
        self._response_timeout_selector.setAccessibleName("Response timeout")
        self._response_timeout_selector.setToolTip("Set below the master's retry interval")
        self._response_timeout_selector.setRange(10, 60000)
        self._response_timeout_selector.setSuffix(" ms")
        self._response_timeout_selector.setValue(1000)
        toolbar.addWidget(self._response_timeout_selector)

        self._connect_button = QtWidgets.QPushButton("Connect", self)
        self._connect_button.setObjectName("connect_button")
        self._connect_button.setAccessibleName("Connect capture")
        self._connect_button.setToolTip("Connect RX capture")
        self._connect_button.setIcon(load_pixel_icon("connect_rx"))
        self._connect_button.clicked.connect(self._handle_connect_button)
        toolbar.addWidget(self._connect_button)

        self._rx_only_badge = QtWidgets.QLabel("RX-only", self)
        self._rx_only_badge.setObjectName("rx_only_badge")
        self._rx_only_badge.setAccessibleName("RX-only status")
        self._rx_only_badge.setToolTip(
            "RX-only passive monitoring; capture never drives the bus."
        )
        self._rx_only_badge.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self._rx_only_badge.setMinimumWidth(72)
        toolbar.addWidget(self._rx_only_badge)

        self._wiring_guide_button = QtWidgets.QPushButton("Guide", self)
        self._wiring_guide_button.setObjectName("wiring_guide_button")
        self._wiring_guide_button.setAccessibleName("RX-only wiring guide")
        self._wiring_guide_button.setToolTip("Open RX-only wiring guide")
        self._wiring_guide_button.setIcon(load_pixel_icon("wiring_guide"))
        self._wiring_guide_button.clicked.connect(self._wiring_guide_action.trigger)
        toolbar.addWidget(self._wiring_guide_button)

        self._serial_setting_controls: tuple[QtWidgets.QWidget, ...] = (
            self._port_selector,
            self._refresh_ports_button,
            self._baud_selector,
            self._data_bits_selector,
            self._parity_selector,
            self._stop_bits_selector,
            self._response_timeout_selector,
        )

    def _handle_new_project(self) -> None:
        path = self._file_dialogs.new_project_path(self)
        if path is None:
            self.statusBar().showMessage("New project cancelled.")
            return
        self.create_project(Path(path))

    def _handle_open_project(self) -> None:
        path = self._file_dialogs.open_project_path(self)
        if path is None:
            self.statusBar().showMessage("Open project cancelled.")
            return
        self.open_project(Path(path))

    def _handle_refresh_ports(self) -> None:
        result = discover_serial_ports(self._port_provider)
        self._port_selector.clear()
        self._port_selector.addItem("Select COM port")
        for port in result.ports:
            self._port_selector.addItem(port.device)

        if result.ports:
            self.statusBar().showMessage(f"Found {len(result.ports)} COM port(s).")
        elif result.diagnostics:
            self.statusBar().showMessage(result.diagnostics[0].message)
        else:
            self.statusBar().showMessage("No COM ports found.")

    def _handle_map_csv_export(self) -> None:
        state = self._project_controller.state
        if not _project_can_export(state):
            self.statusBar().showMessage("Open a project before exporting map CSV.")
            return
        try:
            items, options = _map_export_options(state)
            selections = options[0]
            if len(items) > 1:
                index = self._file_dialogs.choose_item(
                    self, "Export Map CSV", "Scope:", items, 0
                )
                if index is None:
                    self.statusBar().showMessage("Map CSV export cancelled.")
                    return
                selections = options[index]
            path = self._file_dialogs.map_csv_export_path(self)
            if path is None:
                self.statusBar().showMessage("Map CSV export cancelled.")
                return
            if self._refuse_database_export(Path(path)):
                return
            content = _map_csv_content(state, selections)
            _write_text(Path(path), content)
        except (OSError, sqlite3.Error, RuntimeError) as exc:
            self.statusBar().showMessage(f"Map CSV export failed: {exc}")
            return
        self.statusBar().showMessage(f"Exported map CSV to {Path(path)}")

    def _handle_raw_jsonl_export(self) -> None:
        self._handle_jsonl_export("raw")

    def _handle_jsonl_export(self, kind: str) -> None:
        label, suffix, log_type = _JSONL_EXPORTS[kind]
        title = f"{label} JSONL"
        state = self._project_controller.state
        if not _project_can_export(state):
            self.statusBar().showMessage(
                f"Open a project before exporting {label.lower()} JSONL."
            )
            return
        try:
            sessions = _export_sessions(state)
            session_id = None
            if sessions:
                default_index = next((i for i, row in enumerate(sessions) if row[3]), 0)
                items = [f"Session {sid} | {started} | {status} | {count} frames"
                         for sid, started, status, count in sessions]
                index = self._file_dialogs.choose_item(
                    self, f"Export {title}", "Session:", items, default_index
                )
                if index is None:
                    self.statusBar().showMessage(f"{title} export cancelled.")
                    return
                session_id = sessions[index][0]
            default_name = (f"session-{session_id}-{suffix}.jsonl" if session_id is not None
                            else f"{suffix}-events.jsonl")
            if kind == "raw":
                path = self._file_dialogs.raw_jsonl_export_path(self, default_name)
            else:
                path = self._file_dialogs.jsonl_export_path(self, f"Export {title}", default_name)
            if path is None:
                self.statusBar().showMessage(f"{title} export cancelled.")
                return
            if self._refuse_database_export(Path(path)):
                return
            content = _jsonl_content(state, session_id, log_type)
            _write_text(Path(path), content)
        except (OSError, sqlite3.Error, RuntimeError) as exc:
            self.statusBar().showMessage(f"{title} export failed: {exc}")
            return
        self.statusBar().showMessage(f"Exported {label.lower()} JSONL to {Path(path)}")

    def _refuse_database_export(self, path: Path) -> bool:
        database = self._project_controller.state.project_path
        if database is not None and _is_database_export_target(path, database):
            self.statusBar().showMessage(
                f"Export refused: {path} is the open project database."
            )
            return True
        return False

    def _update_capture_controls(self) -> None:
        state = self._project_controller.state
        project_open = state.capture_controls_available
        idle = self._capture_state == "idle"
        capturing = self._capture_state == "capturing"
        can_connect = project_open and idle and self._port_selector.currentIndex() > 0

        for widget in self._serial_setting_controls:
            widget.setEnabled(project_open and idle)
        self._refresh_ports_action.setEnabled(project_open and idle)
        self._new_project_action.setEnabled(idle)
        self._open_project_action.setEnabled(idle)
        self._close_project_action.setEnabled(idle and state.is_project_open)
        self._connect_action.setEnabled(can_connect)
        self._stop_action.setEnabled(capturing)
        self._connect_button.setText("Connect" if idle else "Stop")
        self._connect_button.setEnabled(capturing or can_connect)

    def _handle_connect_button(self) -> None:
        if self._capture_state == "capturing":
            self._stop_action.trigger()
        else:
            self._connect_action.trigger()

    def _handle_connect(self) -> None:
        state = self._project_controller.state
        if self._capture_state != "idle" or state.project_path is None or state.project_id is None:
            return
        if self._port_selector.currentIndex() <= 0:
            self.statusBar().showMessage("Select a COM port before connecting.")
            return

        port = self._port_selector.currentText()
        profile = SerialProfile(
            name=(
                f"{port} {self._baud_selector.currentText()} "
                f"{self._data_bits_selector.currentText()}"
                f"{self._parity_selector.currentText()}"
                f"{self._stop_bits_selector.currentText()}"
                f" timeout {self._response_timeout_selector.value()} ms"
            ),
            baud_rate=_baud_rate(self._baud_selector.currentText()),
            data_bits=int(self._data_bits_selector.currentText()),
            parity=self._parity_selector.currentText(),
            stop_bits=float(self._stop_bits_selector.currentText()),
            response_timeout_seconds=self._response_timeout_selector.value() / 1000,
        )
        validation = validate_serial_profile(profile)
        if not validation.is_valid:
            self.statusBar().showMessage(
                f"Serial settings are not supported: {validation.diagnostics[0].message}"
            )
            return

        self._capture_runner.start(
            CaptureRequest(
                database_path=state.project_path,
                project_id=state.project_id,
                port=port,
                profile=profile,
            )
        )
        self._capture_state = "capturing"
        self._capture_port = port
        self._clear_event_logs()
        self._update_capture_controls()
        self.statusBar().showMessage(f"Capturing on {port} (RX-only).")

    def _handle_stop(self) -> None:
        if self._capture_state != "capturing":
            return
        self._capture_state = "stopping"
        self._capture_runner.request_stop()
        self._update_capture_controls()
        self.statusBar().showMessage("Stopping capture...")

    def _handle_capture_progress(self, progress: CaptureProgress) -> None:
        self._apply_capture_progress(progress)
        if self._capture_state == "capturing":
            counters = progress.counters
            self.statusBar().showMessage(
                f"Capturing on {self._capture_port} (RX-only): "
                f"{counters.raw_frames} frames, {counters.valid_frames} valid, "
                f"{counters.invalid_frames} invalid."
            )

    def _handle_capture_finished(self, outcome: CaptureProgress) -> None:
        self._apply_capture_progress(outcome)
        self._capture_state = "idle"
        self._update_capture_controls()
        if outcome.status == "stopped":
            self.statusBar().showMessage(
                f"Capture stopped: {outcome.counters.raw_frames} frames saved."
            )
        elif outcome.status == "failed":
            self.statusBar().showMessage(outcome.message)
        else:
            self.statusBar().showMessage(
                f"Capture error on {self._capture_port}: {outcome.message}. "
                "Check the adapter, then connect again."
            )

    def _apply_capture_progress(self, progress: CaptureProgress) -> None:
        if progress.status != "failed":
            self._diagnostics_summary.setPlainText(_counters_text(progress.counters))
        self._event_log_models["raw"].append_rows(
            tuple(raw_row(frame) for frame in progress.new_raw_frames)
        )
        for kind, rows in (
            ("decoded", progress.new_decoded_frames),
            ("transactions", progress.new_transactions),
            ("map_updates", progress.new_map_updates),
            ("diagnostics", progress.new_diagnostics),
        ):
            self._event_log_models[kind].append_rows(rows)
        if progress.slave_maps is not None:
            self._apply_slave_maps(progress.slave_maps)

    def _apply_slave_maps(self, slave_maps: tuple[SlaveMap, ...]) -> None:
        self._slave_maps = slave_maps
        selected = self._selected_slave_address
        self._slaves_model.set_slave_maps(slave_maps)
        self._slave_list_empty_label.setVisible(not slave_maps)
        addresses = [slave_map.slave_address for slave_map in sorted(
            slave_maps,
            key=lambda slave_map: slave_map.slave_address,
        )]
        if selected not in addresses:
            selected = addresses[0] if addresses else None
        self._selected_slave_address = selected
        if selected is not None:
            self._slave_list.setCurrentIndex(
                self._slaves_model.index(addresses.index(selected), 0)
            )
        self._show_selected_slave_map()

    def _handle_slave_selected(self, current: QtCore.QModelIndex, _previous) -> None:
        if not current.isValid():
            return
        address = current.data(int(ModelRoles.SlaveAddressRole))
        if address is None or address == self._selected_slave_address:
            return
        self._selected_slave_address = int(address)
        self._show_selected_slave_map()

    def _show_selected_slave_map(self) -> None:
        selected = next(
            (
                slave_map
                for slave_map in self._slave_maps
                if slave_map.slave_address == self._selected_slave_address
            ),
            None,
        )
        tabs = self.findChild(QtWidgets.QTabWidget, "table_type_tabs")
        for tab_index, model in enumerate(self._map_table_models):
            table = tabs.widget(tab_index)
            current = table.currentIndex()
            address = current.data(int(ModelRoles.AddressRole)) if current.isValid() else None
            same_slave = (selected is not None and model.slave_map is not None
                          and selected.slave_address == model.slave_map.slave_address)
            # A growing map resets its model. Restore the same address before notifying
            # the inspector so a live refresh cannot erase pending edits for that cell.
            with QtCore.QSignalBlocker(table.selectionModel()):
                model.set_slave_map(selected)
                if same_slave and address is not None:
                    for row in range(model.rowCount()):
                        index = model.index(row, 0)
                        if index.data(int(ModelRoles.AddressRole)) == address:
                            table.setCurrentIndex(index)
                            break
        self._update_cell_details()

    def _update_cell_details(self, *_args) -> None:
        if not hasattr(self, "_cell_details_pane"):
            return
        tabs = self.findChild(QtWidgets.QTabWidget, "table_type_tabs")
        table = tabs.currentWidget()
        index = table.currentIndex()
        cell = index.data(int(ModelRoles.CellRole)) if index.isValid() else None
        state = self._project_controller.state
        self._cell_details_pane.set_context(state.project_path, state.project_id, cell)

    def _handle_cell_details_saved(self) -> None:
        self._apply_slave_maps(_stored_slave_maps(self._project_controller.state))

    def _handle_wiring_guide(self) -> None:
        guide_path = self._help_document_path
        if not guide_path.exists():
            self.statusBar().showMessage(f"Wiring guide not found: {guide_path}")
            return
        if self._help_opener(guide_path):
            self.statusBar().showMessage(f"Opened RX-only wiring guide: {guide_path}")
        else:
            self.statusBar().showMessage(f"Could not open RX-only wiring guide: {guide_path}")

    def _build_workspace(self) -> None:
        splitter = QtWidgets.QSplitter(QtCore.Qt.Orientation.Horizontal, self)
        splitter.setObjectName("workspace_splitter")
        splitter.addWidget(self._build_left_pane())
        splitter.addWidget(self._build_center_pane())
        splitter.addWidget(self._build_right_pane())
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setStretchFactor(2, 0)
        splitter.setSizes([260, 680, 340])
        self.setCentralWidget(splitter)

    def _build_left_pane(self) -> QtWidgets.QWidget:
        pane = QtWidgets.QWidget(self)
        pane.setObjectName("left_diagnostics_pane")
        layout = QtWidgets.QVBoxLayout(pane)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(8)

        layout.addWidget(_section_label("Slaves"))
        self._slave_list_empty_label = QtWidgets.QLabel("No slaves observed", pane)
        self._slave_list_empty_label.setObjectName("slave_list_empty_label")
        layout.addWidget(self._slave_list_empty_label)
        self._slaves_model = ObservedSlavesModel(parent=self)
        self._slave_list = QtWidgets.QListView(pane)
        self._slave_list.setObjectName("slave_list")
        self._slave_list.setAccessibleName("Observed slaves")
        self._slave_list.setModel(self._slaves_model)
        self._slave_list.selectionModel().currentChanged.connect(self._handle_slave_selected)
        layout.addWidget(self._slave_list, 1)

        layout.addWidget(_section_label("Diagnostics"))
        self._diagnostics_summary = QtWidgets.QPlainTextEdit(pane)
        self._diagnostics_summary.setObjectName("diagnostics_summary")
        self._diagnostics_summary.setReadOnly(True)
        self._diagnostics_summary.setPlainText(_counters_text(LiveCaptureCounters()))
        layout.addWidget(self._diagnostics_summary, 1)
        return pane

    def _build_center_pane(self) -> QtWidgets.QWidget:
        pane = QtWidgets.QWidget(self)
        pane.setObjectName("map_workspace_pane")
        layout = QtWidgets.QVBoxLayout(pane)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(8)

        layout.addWidget(_section_label("Map Workspace"))

        tabs = QtWidgets.QTabWidget(pane)
        tabs.setObjectName("table_type_tabs")
        tabs.setAccessibleName("Observed map table types")
        self._map_table_models: list[MapTableModel] = []
        for title, map_table in _MAP_TABLE_TABS:
            model = MapTableModel(table=map_table, parent=self)
            self._map_table_models.append(model)
            table = QtWidgets.QTableView(tabs)
            table.setModel(model)
            table.setObjectName(f"{title.lower().replace(' ', '_')}_table")
            table.setAccessibleName(f"{title.capitalize()} observed map table")
            table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
            table.horizontalHeader().setStretchLastSection(True)
            table.verticalHeader().setVisible(False)
            table.setAlternatingRowColors(True)
            table.selectionModel().currentChanged.connect(self._update_cell_details)
            tabs.addTab(table, title)
        tabs.currentChanged.connect(self._update_cell_details)
        layout.addWidget(tabs, 1)
        return pane

    def _build_right_pane(self) -> QtWidgets.QWidget:
        self._cell_details_pane = CellDetailsPane(self)
        self._cell_details_pane.message.connect(self.statusBar().showMessage)
        self._cell_details_pane.saved.connect(self._handle_cell_details_saved)
        return self._cell_details_pane

    def _build_event_log_dock(self) -> None:
        dock = QtWidgets.QDockWidget("Event Logs", self)
        dock.setObjectName("event_log_dock")
        dock.setAllowedAreas(
            QtCore.Qt.DockWidgetArea.BottomDockWidgetArea
            | QtCore.Qt.DockWidgetArea.TopDockWidgetArea
        )

        tabs = QtWidgets.QTabWidget(dock)
        tabs.setObjectName("event_log_tabs")
        tabs.setAccessibleName("Event log evidence tabs")
        event_logs = {
            "Raw": ("raw_event_log_view", "Raw frame evidence log"),
            "Decoded": ("decoded_event_log_view", "Decoded frame evidence log"),
            "Transactions": ("transactions_event_log_view", "Transaction evidence log"),
            "Map Updates": ("map_updates_event_log_view", "Map update evidence log"),
            "Diagnostics": ("diagnostics_event_log_view", "Diagnostic evidence log"),
        }
        self._event_log_models = {}
        for title, (object_name, accessible_name) in event_logs.items():
            kind = object_name.removesuffix("_event_log_view")
            model = EventLogTableModel(kind, self)
            self._event_log_models[kind] = model
            view = QtWidgets.QTableView(tabs)
            view.setObjectName(object_name)
            view.setAccessibleName(accessible_name)
            view.setToolTip(f"{title} evidence; select a related event to inspect map addresses")
            view.setModel(model)
            view.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
            view.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.SingleSelection)
            view.setAlternatingRowColors(True)
            view.verticalHeader().setVisible(False)
            view.horizontalHeader().setStretchLastSection(True)
            if kind in {"transactions", "map_updates"}:
                view.selectionModel().currentChanged.connect(self._handle_event_selected)
            tabs.addTab(view, title)
        dock.setWidget(tabs)
        self.addDockWidget(QtCore.Qt.DockWidgetArea.BottomDockWidgetArea, dock)

    def _clear_event_logs(self) -> None:
        for model in self._event_log_models.values():
            model.clear()

    def _handle_event_selected(self, current: QtCore.QModelIndex, _previous) -> None:
        if not current.isValid():
            return
        row = current.data(QtCore.Qt.ItemDataRole.UserRole)
        if row is None or row.slave is None or row.table_name is None:
            return
        for index in range(self._slaves_model.rowCount()):
            candidate = self._slaves_model.index(index, 0)
            if candidate.data(int(ModelRoles.SlaveAddressRole)) == row.slave:
                self._slave_list.setCurrentIndex(candidate)
                break
        tabs = self.findChild(QtWidgets.QTabWidget, "table_type_tabs")
        for index, (_title, table) in enumerate(_MAP_TABLE_TABS):
            if table.value != row.table_name:
                continue
            tabs.setCurrentIndex(index)
            view = tabs.widget(index)
            model = view.model()
            selection = view.selectionModel()
            selection.clearSelection()
            first = None
            for map_row in range(model.rowCount()):
                cell = model.index(map_row, 0)
                address = cell.data(int(ModelRoles.AddressRole))
                if (row.start_address is not None and
                        row.start_address <= address < row.start_address + row.quantity):
                    selection.select(cell, QtCore.QItemSelectionModel.SelectionFlag.Select |
                                     QtCore.QItemSelectionModel.SelectionFlag.Rows)
                    if first is None:
                        first = cell
            if first is not None:
                selection.setCurrentIndex(first, QtCore.QItemSelectionModel.SelectionFlag.NoUpdate)
                view.scrollTo(first)
            break

    def _apply_flat_workspace_style(self) -> None:
        self.setStyleSheet(
            """
            QMainWindow,
            QWidget {
                background: #f7f8fa;
                color: #1f2933;
            }
            QMenuBar,
            QMenu {
                background: #ffffff;
                color: #1f2933;
            }
            QToolBar { background: #ffffff; border-bottom: 1px solid #d8dde5; spacing: 6px; }
            QLabel,
            QComboBox,
            QPushButton {
                background: #ffffff;
                color: #1f2933;
            }
            QComboBox,
            QPushButton {
                border: 1px solid #cbd5e1;
                padding: 2px 6px;
                min-height: 22px;
            }
            QPushButton:disabled {
                color: #64748b;
                background: #f1f5f9;
            }
            QPlainTextEdit,
            QTableView,
            QTableWidget,
            QListView,
            QListWidget {
                background: #ffffff;
                color: #1f2933;
                border: 1px solid #cbd5e1;
                selection-background-color: #dbeafe;
                selection-color: #0f172a;
            }
            QHeaderView::section {
                background: #eef2f7;
                color: #1f2933;
                border: 0;
                border-right: 1px solid #cbd5e1;
                border-bottom: 1px solid #cbd5e1;
                padding: 3px 6px;
            }
            QTabWidget::pane {
                border: 1px solid #cbd5e1;
                background: #ffffff;
            }
            QTabBar::tab {
                background: #eef2f7;
                color: #1f2933;
                border: 1px solid #cbd5e1;
                padding: 4px 10px;
            }
            QTabBar::tab:selected {
                background: #ffffff;
                border-bottom-color: #ffffff;
            }
            QSplitter::handle { background: #d8dde5; }
            QLabel#rx_only_badge {
                color: #334155;
                background: #ffffff;
                border: 1px solid #d8dde5;
                padding: 3px 6px;
                font-weight: 600;
            }
            QWidget#left_diagnostics_pane,
            QWidget#map_workspace_pane,
            QWidget#details_pane {
                background: #ffffff;
                border: 1px solid #d8dde5;
            }
            QLabel[class="sectionLabel"] { font-weight: 600; }
            """
        )


def _combo_box(object_name: str, accessible_name: str, items: list[str]) -> QtWidgets.QComboBox:
    combo = QtWidgets.QComboBox()
    combo.setObjectName(object_name)
    combo.setAccessibleName(accessible_name)
    combo.addItems(items)
    combo.setMinimumWidth(72)
    return combo


def _section_label(text: str) -> QtWidgets.QLabel:
    label = QtWidgets.QLabel(text)
    label.setProperty("class", "sectionLabel")
    return label


def _project_display_name(state: ProjectWorkspaceState) -> str:
    if state.project_path is None:
        return "No project"
    return state.project_path.name


def _baud_rate(text: str) -> int:
    """Parse typed baud text; anything that is not a short digit string becomes 0 (invalid)."""
    if not (text.isascii() and text.isdigit()) or len(text) > 7:
        return 0
    return int(text)


def _stored_serial_profile(state: ProjectWorkspaceState) -> SerialProfile:
    if state.project_path is None or state.project_id is None:
        return DEFAULT_SERIAL_PROFILE
    try:
        with closing(sqlite3.connect(state.project_path)) as conn:
            conn.row_factory = sqlite3.Row
            row = conn.execute(
                """
                SELECT p.* FROM capture_sessions s
                JOIN serial_profiles p ON p.id = s.serial_profile_id
                WHERE s.project_id = ? ORDER BY s.id DESC LIMIT 1
                """, (state.project_id,),
            ).fetchone()
            if row is None:
                row = conn.execute(
                    "SELECT * FROM serial_profiles WHERE is_default = 1 ORDER BY id LIMIT 1"
                ).fetchone()
        return SerialProfile.from_storage_fields(dict(row)) if row else DEFAULT_SERIAL_PROFILE
    except (sqlite3.Error, KeyError, TypeError, ValueError):
        return DEFAULT_SERIAL_PROFILE


def _stored_slave_maps(state: ProjectWorkspaceState) -> tuple[SlaveMap, ...]:
    if state.project_path is None or state.project_id is None:
        return ()
    try:
        with closing(sqlite3.connect(state.project_path)) as conn:
            return load_project_slave_maps(conn, project_id=state.project_id)
    except (sqlite3.Error, ValueError):
        return ()


def _counters_text(counters: LiveCaptureCounters) -> str:
    return (
        f"Frames: {counters.raw_frames}\n"
        f"Valid: {counters.valid_frames}\n"
        f"Invalid: {counters.invalid_frames}\n"
        f"Transactions: {counters.transactions}\n"
        f"Map cells: {counters.map_cells}\n"
        f"Bytes: {counters.bytes_read}"
    )


def _raw_frame_line(frame: RawFrameEventRecord) -> str:
    return f"{frame.timestamp_start}  {frame.raw_hex}  {frame.crc_status} {frame.timing_status}"


def _project_can_export(state: ProjectWorkspaceState) -> bool:
    return state.project_path is not None and state.project_id is not None


def _map_csv_content(
    state: ProjectWorkspaceState, selections: tuple[MapExportSelection, ...],
) -> str:
    if state.project_path is None or state.project_id is None:
        raise RuntimeError("project is not open")

    with closing(sqlite3.connect(state.project_path)) as conn:
        conn.execute("PRAGMA foreign_keys = ON")
        repository = MapRepository(conn)
        return export_selected_maps_csv(
            repository,
            project_id=state.project_id,
            selections=selections,
        )


def _jsonl_content(
    state: ProjectWorkspaceState, session_id: int | None, log_type: str,
) -> str:
    if state.project_path is None or state.project_id is None:
        raise RuntimeError("project is not open")

    with closing(sqlite3.connect(state.project_path)) as conn:
        conn.execute("PRAGMA foreign_keys = ON")
        if session_id is None:
            return ""
        service = ExportActionService(
            map_repository=MapRepository(conn), session_repository=SessionRepository(conn),
            connection=conn,
        )
        return service.jsonl(
            project_id=state.project_id, session_id=session_id, log_type=log_type,
        ).content


def _map_export_options(
    state: ProjectWorkspaceState,
) -> tuple[list[str], list[tuple[MapExportSelection, ...]]]:
    with closing(sqlite3.connect(state.project_path)) as conn:
        rows = conn.execute(
            """
            SELECT DISTINCT s.slave_address, c.table_name FROM slave_maps s
            JOIN map_cells c ON c.slave_map_id = s.id
            WHERE s.project_id = ? ORDER BY s.slave_address
            """, (state.project_id,),
        ).fetchall()
    addresses = sorted({address for address, _table in rows})
    items = ["All slaves"]
    options = [tuple(MapExportSelection(address) for address in addresses)]
    for address in addresses:
        items.append(f"Slave {address} | all tables")
        options.append((MapExportSelection(address),))
        tables = {table for slave, table in rows if slave == address}
        for title, table in _MAP_TABLE_TABS:
            if table.value in tables:
                items.append(f"Slave {address} | {title}")
                options.append((MapExportSelection(address, table.value),))
    return items, options


def _export_sessions(state: ProjectWorkspaceState) -> list[tuple[int, str, str, int]]:
    with closing(sqlite3.connect(state.project_path)) as conn:
        return conn.execute(
            """
            SELECT s.id, s.started_at, s.status, COUNT(f.id)
            FROM capture_sessions s LEFT JOIN frame_events f ON f.session_id = s.id
            WHERE s.project_id = ? GROUP BY s.id ORDER BY s.id DESC
            """, (state.project_id,),
        ).fetchall()


def _is_database_export_target(path: Path, database: Path) -> bool:
    resolved = database.resolve()
    protected = [resolved, *(Path(str(resolved) + suffix)
                             for suffix in ("-journal", "-wal", "-shm", ".lock"))]
    target = os.path.normcase(str(path.resolve()))
    for candidate in protected:
        if target == os.path.normcase(str(candidate)):
            return True
        if path.exists() and candidate.exists() and os.path.samefile(path, candidate):
            return True
    return False


def _write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8", newline="")


def _selected_path(result: tuple[str, str]) -> Path | None:
    selected, _filter = result
    if not selected:
        return None
    return Path(selected)


def _resolve_help_document_path() -> Path:
    relative_path = Path("docs") / "hardware" / "rx-only-wiring-guide.md"
    runtime_root = Path(getattr(sys, "_MEIPASS", "")).resolve()
    candidates = []
    if str(runtime_root) != ".":
        candidates.append(runtime_root / relative_path)
    candidates.extend(
        [
            Path.cwd() / relative_path,
            Path(__file__).resolve().parents[3] / relative_path,
        ]
    )
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return candidates[0]


def _open_local_file(path: Path) -> bool:
    return QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(str(path)))


__all__ = ["MainWindow", "MainWindowFileDialogs", "QtFileDialogs"]

