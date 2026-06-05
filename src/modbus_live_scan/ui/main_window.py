"""PySide6 main workspace shell."""

from __future__ import annotations

import sqlite3
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Protocol

from PySide6 import QtCore, QtGui, QtWidgets

from modbus_live_scan.app.application import (
    ProjectController,
    ProjectWorkspaceState,
)
from modbus_live_scan.capture.serial_profiles import PortProvider, discover_serial_ports
from modbus_live_scan.export.csv_maps import MapExportSelection, export_selected_maps_csv
from modbus_live_scan.export.jsonl_logs import export_raw_frame_events_jsonl
from modbus_live_scan.storage.map_repository import MapRepository
from modbus_live_scan.storage.session_repository import SessionRepository
from modbus_live_scan.ui.pixel_icons import load_pixel_icon


class MainWindowFileDialogs(Protocol):
    def new_project_path(self, parent: QtWidgets.QWidget) -> Path | None: ...

    def open_project_path(self, parent: QtWidgets.QWidget) -> Path | None: ...

    def map_csv_export_path(self, parent: QtWidgets.QWidget) -> Path | None: ...

    def raw_jsonl_export_path(self, parent: QtWidgets.QWidget) -> Path | None: ...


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

    def raw_jsonl_export_path(self, parent: QtWidgets.QWidget) -> Path | None:
        return _selected_path(
            QtWidgets.QFileDialog.getSaveFileName(
                parent,
                "Export Raw JSONL",
                "raw-events.jsonl",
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
    ) -> None:
        super().__init__()
        self._project_controller = project_controller
        self._file_dialogs = file_dialogs or QtFileDialogs()
        self._port_provider = port_provider
        self._help_opener = help_opener or _open_local_file
        self._help_document_path = help_document_path or _resolve_help_document_path()
        self._project_controls: list[QtWidgets.QWidget] = []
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

        self._project_state_label.setText(display_name)
        self._rx_only_badge.setText(state.rx_only_text)
        self._close_project_action.setEnabled(state.is_project_open)

        for widget in self._project_controls:
            widget.setEnabled(controls_available)
        for action in self._project_actions:
            action.setEnabled(controls_available)

        self._connect_action.setEnabled(False)
        self._stop_action.setEnabled(False)
        self._connect_button.setEnabled(False)
        if state.diagnostic:
            self.statusBar().showMessage(state.diagnostic)
        elif state.is_project_open:
            self.statusBar().showMessage(
                f"Project {display_name} open. Select a COM port to start capture."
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
        toolbar.addWidget(self._port_selector)

        self._refresh_ports_button = QtWidgets.QPushButton(self)
        self._refresh_ports_button.setObjectName("refresh_ports_button")
        self._refresh_ports_button.setAccessibleName("Refresh COM ports")
        self._refresh_ports_button.setToolTip("Refresh COM ports")
        self._refresh_ports_button.setIcon(load_pixel_icon("refresh_ports"))
        self._refresh_ports_button.clicked.connect(self._refresh_ports_action.trigger)
        self._refresh_ports_button.setFixedWidth(34)
        toolbar.addWidget(self._refresh_ports_button)

        self._baud_selector = _combo_box("baud_selector", "Baud rate", ["9600", "19200", "38400"])
        toolbar.addWidget(self._baud_selector)

        self._data_bits_selector = _combo_box("data_bits_selector", "Data bits", ["8", "7"])
        toolbar.addWidget(self._data_bits_selector)

        self._parity_selector = _combo_box("parity_selector", "Parity", ["E", "N", "O"])
        toolbar.addWidget(self._parity_selector)

        self._stop_bits_selector = _combo_box("stop_bits_selector", "Stop bits", ["1", "2"])
        toolbar.addWidget(self._stop_bits_selector)

        self._connect_button = QtWidgets.QPushButton("Connect", self)
        self._connect_button.setObjectName("connect_button")
        self._connect_button.setAccessibleName("Connect capture")
        self._connect_button.setToolTip("Connect RX capture")
        self._connect_button.setIcon(load_pixel_icon("connect_rx"))
        self._connect_button.clicked.connect(self._connect_action.trigger)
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

        self._project_controls.extend(
            [
                self._port_selector,
                self._refresh_ports_button,
                self._baud_selector,
                self._data_bits_selector,
                self._parity_selector,
                self._stop_bits_selector,
                self._connect_button,
            ]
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
        path = self._file_dialogs.map_csv_export_path(self)
        if path is None:
            self.statusBar().showMessage("Map CSV export cancelled.")
            return
        state = self._project_controller.state
        if not _project_can_export(state):
            self.statusBar().showMessage("Open a project before exporting map CSV.")
            return

        try:
            content = _map_csv_content(state)
            _write_text(Path(path), content)
        except (OSError, sqlite3.Error, RuntimeError) as exc:
            self.statusBar().showMessage(f"Map CSV export failed: {exc}")
            return
        self.statusBar().showMessage(f"Exported map CSV to {Path(path)}")

    def _handle_raw_jsonl_export(self) -> None:
        path = self._file_dialogs.raw_jsonl_export_path(self)
        if path is None:
            self.statusBar().showMessage("Raw JSONL export cancelled.")
            return
        state = self._project_controller.state
        if not _project_can_export(state):
            self.statusBar().showMessage("Open a project before exporting raw JSONL.")
            return

        try:
            content = _raw_jsonl_content(state)
            _write_text(Path(path), content)
        except (OSError, sqlite3.Error, RuntimeError) as exc:
            self.statusBar().showMessage(f"Raw JSONL export failed: {exc}")
            return
        self.statusBar().showMessage(f"Exported raw JSONL to {Path(path)}")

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
        slave_list = QtWidgets.QListWidget(pane)
        slave_list.setObjectName("slave_list")
        slave_list.addItem("No slaves observed")
        layout.addWidget(slave_list, 1)

        layout.addWidget(_section_label("Diagnostics"))
        diagnostics = QtWidgets.QPlainTextEdit(pane)
        diagnostics.setObjectName("diagnostics_summary")
        diagnostics.setReadOnly(True)
        diagnostics.setPlainText("Frames: 0\nValid: 0\nInvalid: 0")
        layout.addWidget(diagnostics, 1)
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
        for title in ("Coils", "Discrete Inputs", "Input Registers", "Holding Registers"):
            table = QtWidgets.QTableWidget(0, 6, tabs)
            table.setObjectName(f"{title.lower().replace(' ', '_')}_table")
            table.setAccessibleName(f"{title.capitalize()} observed map table")
            table.setHorizontalHeaderLabels(
                ["Address", "Reference", "Raw", "Display", "Status", "Last Seen"]
            )
            table.horizontalHeader().setStretchLastSection(True)
            table.verticalHeader().setVisible(False)
            table.setAlternatingRowColors(True)
            tabs.addTab(table, title)
        layout.addWidget(tabs, 1)
        return pane

    def _build_right_pane(self) -> QtWidgets.QWidget:
        pane = QtWidgets.QWidget(self)
        pane.setObjectName("details_pane")
        layout = QtWidgets.QVBoxLayout(pane)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(8)

        layout.addWidget(_section_label("Details"))
        form = QtWidgets.QFormLayout()
        form.setFieldGrowthPolicy(QtWidgets.QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        for label, value in (
            ("Address", "None"),
            ("Source", "No event selected"),
            ("Format", "Raw"),
            ("Bit labels", "None"),
        ):
            field = QtWidgets.QLabel(value, pane)
            field.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)
            form.addRow(label, field)
        layout.addLayout(form)

        notes = QtWidgets.QPlainTextEdit(pane)
        notes.setObjectName("details_notes")
        notes.setReadOnly(True)
        notes.setPlainText("No notes")
        layout.addWidget(notes, 1)
        return pane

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
        for title, (object_name, accessible_name) in event_logs.items():
            view = QtWidgets.QPlainTextEdit(tabs)
            view.setObjectName(object_name)
            view.setAccessibleName(accessible_name)
            view.setReadOnly(True)
            view.setPlainText("No events")
            tabs.addTab(view, title)
        dock.setWidget(tabs)
        self.addDockWidget(QtCore.Qt.DockWidgetArea.BottomDockWidgetArea, dock)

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
            QTableWidget,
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


def _project_can_export(state: ProjectWorkspaceState) -> bool:
    return state.project_path is not None and state.project_id is not None


def _map_csv_content(state: ProjectWorkspaceState) -> str:
    if state.project_path is None or state.project_id is None:
        raise RuntimeError("project is not open")

    with sqlite3.connect(state.project_path) as conn:
        conn.execute("PRAGMA foreign_keys = ON")
        repository = MapRepository(conn)
        return export_selected_maps_csv(
            repository,
            project_id=state.project_id,
            selections=_map_export_selections(conn, project_id=state.project_id),
        )


def _raw_jsonl_content(state: ProjectWorkspaceState) -> str:
    if state.project_path is None or state.project_id is None:
        raise RuntimeError("project is not open")

    with sqlite3.connect(state.project_path) as conn:
        conn.execute("PRAGMA foreign_keys = ON")
        session_id = _latest_session_id(conn, project_id=state.project_id)
        if session_id is None:
            return ""
        return export_raw_frame_events_jsonl(
            SessionRepository(conn),
            project_id=state.project_id,
            session_id=session_id,
        )


def _map_export_selections(
    conn: sqlite3.Connection,
    *,
    project_id: int,
) -> tuple[MapExportSelection, ...]:
    rows = conn.execute(
        """
        SELECT slave_address
        FROM slave_maps
        WHERE project_id = ?
        ORDER BY slave_address
        """,
        (project_id,),
    ).fetchall()
    return tuple(MapExportSelection(slave_address=int(row[0])) for row in rows)


def _latest_session_id(conn: sqlite3.Connection, *, project_id: int) -> int | None:
    row = conn.execute(
        """
        SELECT id
        FROM capture_sessions
        WHERE project_id = ?
        ORDER BY id DESC
        LIMIT 1
        """,
        (project_id,),
    ).fetchone()
    if row is None:
        return None
    return int(row[0])


def _write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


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
