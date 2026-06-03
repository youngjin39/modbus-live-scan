import os

import pytest

from modbus_live_scan.domain.map import (
    MapCell,
    MapCellStatus,
    MapConfidence,
    MapTable,
    ObservedRange,
    RawValue,
    SlaveMap,
)

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
qt_core = pytest.importorskip("PySide6.QtCore")
qt_gui = pytest.importorskip("PySide6.QtGui")
qt_widgets = pytest.importorskip("PySide6.QtWidgets")
Qt = qt_core.Qt

from modbus_live_scan.app.application import ProjectController  # noqa: E402
from modbus_live_scan.ui.main_window import MainWindow  # noqa: E402
from modbus_live_scan.ui.map_table_model import (  # noqa: E402
    MapTableColumn,
    MapTableModel,
)


def test_project_export_and_refresh_shortcuts_are_keyboard_reachable():
    app = qt_widgets.QApplication.instance() or qt_widgets.QApplication([])
    window = MainWindow(ProjectController())
    try:
        assert (
            app is not None,
            _shortcut_matches(_action(window, "new_project_action"), "Ctrl+N"),
            _shortcut_matches(_action(window, "open_project_action"), "Ctrl+O"),
            _shortcut_matches(_action(window, "map_csv_export_action"), "Ctrl+E"),
            _shortcut_matches(_action(window, "refresh_ports_action"), "F5"),
        ) == (True, True, True, True, True)
    finally:
        window.close()


def test_compact_toolbar_controls_have_accessible_names_tooltips_and_text_status():
    _app = qt_widgets.QApplication.instance() or qt_widgets.QApplication([])
    window = MainWindow(ProjectController())
    try:
        refresh = _widget(window, qt_widgets.QPushButton, "refresh_ports_button")
        connect = _widget(window, qt_widgets.QPushButton, "connect_button")
        guide = _widget(window, qt_widgets.QPushButton, "wiring_guide_button")
        rx_badge = _widget(window, qt_widgets.QLabel, "rx_only_badge")
        status_bar = window.statusBar()

        assert (
            refresh.accessibleName(),
            refresh.toolTip(),
            connect.accessibleName(),
            connect.toolTip(),
            guide.accessibleName(),
            guide.toolTip(),
            rx_badge.text(),
            rx_badge.accessibleName(),
            rx_badge.toolTip(),
            status_bar.accessibleName(),
            status_bar.currentMessage(),
        ) == (
            "Refresh COM ports",
            "Refresh COM ports",
            "Connect capture",
            "Connect RX capture",
            "RX-only wiring guide",
            "Open RX-only wiring guide",
            "RX-only",
            "RX-only status",
            "RX-only passive monitoring; capture never drives the bus.",
            "Application status",
            "No project open.",
        )
    finally:
        window.close()


def test_map_table_tabs_and_event_evidence_views_have_accessible_names():
    _app = qt_widgets.QApplication.instance() or qt_widgets.QApplication([])
    window = MainWindow(ProjectController())
    try:
        table_tabs = _widget(window, qt_widgets.QTabWidget, "table_type_tabs")
        event_tabs = _widget(window, qt_widgets.QTabWidget, "event_log_tabs")

        assert (
            table_tabs.accessibleName(),
            _widget(window, qt_widgets.QTableWidget, "coils_table").accessibleName(),
            _widget(window, qt_widgets.QTableWidget, "discrete_inputs_table").accessibleName(),
            _widget(window, qt_widgets.QTableWidget, "input_registers_table").accessibleName(),
            _widget(window, qt_widgets.QTableWidget, "holding_registers_table").accessibleName(),
            event_tabs.accessibleName(),
            _widget(window, qt_widgets.QPlainTextEdit, "raw_event_log_view").accessibleName(),
            _widget(window, qt_widgets.QPlainTextEdit, "decoded_event_log_view").accessibleName(),
            _widget(
                window,
                qt_widgets.QPlainTextEdit,
                "transactions_event_log_view",
            ).accessibleName(),
            _widget(
                window,
                qt_widgets.QPlainTextEdit,
                "map_updates_event_log_view",
            ).accessibleName(),
            _widget(
                window,
                qt_widgets.QPlainTextEdit,
                "diagnostics_event_log_view",
            ).accessibleName(),
        ) == (
            "Observed map table types",
            "Coils observed map table",
            "Discrete inputs observed map table",
            "Input registers observed map table",
            "Holding registers observed map table",
            "Event log evidence tabs",
            "Raw frame evidence log",
            "Decoded frame evidence log",
            "Transaction evidence log",
            "Map update evidence log",
            "Diagnostic evidence log",
        )
    finally:
        window.close()


def test_raw_protocol_evidence_columns_use_fixed_pitch_font_role():
    model = MapTableModel(_sample_slave_map(), MapTable.HOLDING_REGISTERS)
    raw_font = model.data(
        model.index(0, int(MapTableColumn.RAW_VALUE)),
        Qt.ItemDataRole.FontRole,
    )
    source_font = model.data(
        model.index(0, int(MapTableColumn.SOURCE)),
        Qt.ItemDataRole.FontRole,
    )
    display_font = model.data(
        model.index(0, int(MapTableColumn.DISPLAY_VALUE)),
        Qt.ItemDataRole.FontRole,
    )

    assert (
        isinstance(raw_font, qt_gui.QFont),
        raw_font.fixedPitch(),
        isinstance(source_font, qt_gui.QFont),
        source_font.fixedPitch(),
        display_font is None,
    ) == (True, True, True, True, True)


def _action(window: MainWindow, object_name: str) -> qt_gui.QAction:
    action = window.findChild(qt_gui.QAction, object_name)
    assert action is not None
    return action


def _widget(
    window: MainWindow,
    widget_type: type[qt_widgets.QWidget],
    object_name: str,
) -> qt_widgets.QWidget:
    widget = window.findChild(widget_type, object_name)
    assert widget is not None
    return widget


def _shortcut_matches(action: qt_gui.QAction, sequence: str) -> bool:
    return (
        action.shortcut().matches(qt_gui.QKeySequence(sequence))
        == qt_gui.QKeySequence.SequenceMatch.ExactMatch
    )


def _sample_slave_map() -> SlaveMap:
    cell = MapCell(
        slave_address=2,
        table=MapTable.HOLDING_REGISTERS,
        address=5,
        raw_value=RawValue(value=0x1234, value_width=16),
        observed_range=ObservedRange(
            start_address=5,
            quantity=1,
            source_frame_id="rsp-holding-5",
        ),
        status=MapCellStatus.OBSERVED,
        confidence=MapConfidence.CONFIRMED,
        first_seen_at="2026-06-03T00:00:01.000Z",
        last_seen_at="2026-06-03T00:00:04.000Z",
        last_source_frame_id="rsp-holding-5",
    )
    return SlaveMap(slave_address=2, cells=(cell,))
