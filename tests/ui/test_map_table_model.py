import ast
import inspect
import os

import pytest

from modbus_live_scan.domain.map import (
    MapAnnotation,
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
Qt = qt_core.Qt

from modbus_live_scan.ui import map_table_model  # noqa: E402
from modbus_live_scan.ui.map_table_model import (  # noqa: E402
    MapTableColumn,
    MapTableModel,
    ModelRoles,
    ObservedSlavesModel,
)


def test_observed_slaves_are_stable_numeric_rows_with_counts_last_seen_and_status():
    slave_2, slave_17 = _sample_slave_maps()
    model = ObservedSlavesModel([slave_17, slave_2])

    assert (
        model.rowCount(),
        model.data(model.index(0, 0), Qt.ItemDataRole.DisplayRole),
        model.data(model.index(0, 0), ModelRoles.SlaveAddressRole),
        model.data(model.index(0, 0), ModelRoles.ValueCountRole),
        model.data(model.index(0, 0), ModelRoles.ErrorCountRole),
        model.data(model.index(0, 0), ModelRoles.LastSeenRole),
        model.data(model.index(0, 0), ModelRoles.StatusRole),
        model.data(model.index(1, 0), Qt.ItemDataRole.DisplayRole),
        model.data(model.index(1, 0), ModelRoles.SlaveAddressRole),
        model.data(model.index(1, 0), ModelRoles.ValueCountRole),
        model.data(model.index(1, 0), ModelRoles.ErrorCountRole),
        model.data(model.index(1, 0), ModelRoles.LastSeenRole),
        model.data(model.index(1, 0), ModelRoles.StatusRole),
    ) == (
        2,
        "Slave 2 | active | values 3 | errors 0 | last 2026-06-03T00:00:04.000Z",
        2,
        3,
        0,
        "2026-06-03T00:00:04.000Z",
        "active",
        "Slave 17 | exception | values 1 | errors 1 | last 2026-06-03T00:00:05.000Z",
        17,
        1,
        1,
        "2026-06-03T00:00:05.000Z",
        "exception",
    )


def test_map_table_rows_are_sorted_by_selected_table_address():
    slave_2, _slave_17 = _sample_slave_maps()
    model = MapTableModel(slave_2, MapTable.HOLDING_REGISTERS)

    assert _addresses(model) == (1, 5)


def test_map_table_columns_expose_display_text_and_domain_roles():
    slave_2, _slave_17 = _sample_slave_maps()
    model = MapTableModel(slave_2, MapTable.HOLDING_REGISTERS)
    row = 1

    assert (
        tuple(
            model.headerData(
                int(column),
                Qt.Orientation.Horizontal,
                Qt.ItemDataRole.DisplayRole,
            )
            for column in MapTableColumn
        ),
        _display_row(model, row),
        model.data(model.index(row, int(MapTableColumn.ADDRESS)), ModelRoles.TableRole),
        model.data(model.index(row, int(MapTableColumn.ADDRESS)), ModelRoles.AddressRole),
        model.data(model.index(row, int(MapTableColumn.RAW_VALUE)), ModelRoles.RawValueRole),
        model.data(model.index(row, int(MapTableColumn.STATUS)), ModelRoles.StatusRole),
        model.data(model.index(row, int(MapTableColumn.CONFIDENCE)), ModelRoles.ConfidenceRole),
        model.data(model.index(row, int(MapTableColumn.SOURCE)), ModelRoles.SourceFrameRole),
        model.data(model.index(row, int(MapTableColumn.NOTE)), ModelRoles.NoteRole),
    ) == (
        (
            "Address",
            "Reference",
            "Name",
            "Raw Value",
            "Display Value",
            "Bit Summary",
            "Status",
            "Confidence",
            "Source",
            "Last Seen",
            "Notes",
        ),
        (
            "5",
            "400006",
            "Speed command",
            "5",
            "5",
            "0:bit_0=1, 2:bit_2=1",
            "observed",
            "confirmed",
            "frame:rsp-holding-5",
            "2026-06-03T00:00:04.000Z",
            "note",
        ),
        MapTable.HOLDING_REGISTERS,
        5,
        RawValue(value=5, value_width=16),
        MapCellStatus.OBSERVED,
        MapConfidence.CONFIRMED,
        "rsp-holding-5",
        True,
    )


def test_switching_slave_and_table_is_deterministic_and_does_not_mutate_domain_maps():
    slave_2, slave_17 = _sample_slave_maps()
    original_cells = (slave_2.cells, slave_17.cells)
    model = MapTableModel(slave_2, MapTable.HOLDING_REGISTERS)

    model.set_table(MapTable.COILS)
    coil_reference = model.data(
        model.index(0, int(MapTableColumn.REFERENCE)),
        Qt.ItemDataRole.DisplayRole,
    )
    model.set_slave_map(slave_17)
    empty_coil_count = model.rowCount()
    model.set_table(MapTable.INPUT_REGISTERS)
    input_addresses = _addresses(model)
    model.set_slave_map(slave_2)
    model.set_table(MapTable.HOLDING_REGISTERS)

    assert (
        coil_reference,
        empty_coil_count,
        input_addresses,
        _addresses(model),
        (slave_2.cells, slave_17.cells),
    ) == (
        "000001",
        0,
        (0,),
        (1, 5),
        original_cells,
    )


def test_status_display_is_not_color_only():
    _slave_2, slave_17 = _sample_slave_maps()
    model = MapTableModel(slave_17, MapTable.HOLDING_REGISTERS)
    index = model.index(0, int(MapTableColumn.STATUS))
    status_text = model.data(index, Qt.ItemDataRole.DisplayRole)

    assert (
        "error" in status_text,
        model.data(index, ModelRoles.StatusRole),
        model.data(index, ModelRoles.StatusMarkerRole),
    ) == (
        True,
        MapCellStatus.ERROR,
        "status:error",
    )


@pytest.mark.parametrize(
    ("states", "expected"),
    [
        (((MapCellStatus.OBSERVED, None), (MapCellStatus.ERROR, "timeout")), "timeout"),
        (((MapCellStatus.ERROR, "timeout"), (MapCellStatus.ERROR, "exception")), "exception"),
        (((MapCellStatus.REQUESTED, None),), "timeout"),
        (((MapCellStatus.STALE, None), (MapCellStatus.REQUESTED, None)), "quiet"),
        ((), "quiet"),
    ],
)
def test_slave_health_uses_error_reason_priority(states, expected):
    cells = tuple(
        MapCell(slave_address=17, table=MapTable.HOLDING_REGISTERS,
                address=index, status=status, error_reason=reason)
        for index, (status, reason) in enumerate(states)
    )
    model = ObservedSlavesModel((SlaveMap(slave_address=17, cells=cells),))
    assert model.data(model.index(0, 0), ModelRoles.StatusRole) == expected


def test_map_table_model_import_boundary_excludes_serial_and_pyserial():
    imported_modules = _imported_modules(map_table_model)
    imported_roots = {module.split(".", maxsplit=1)[0] for module in imported_modules}

    assert (
        imported_roots.isdisjoint({"serial", "pyserial", "threading"}),
        not any(module.startswith("modbus_live_scan.capture") for module in imported_modules),
        not any(module.startswith("modbus_live_scan.protocol") for module in imported_modules),
        not any(module.startswith("modbus_live_scan.export") for module in imported_modules),
    ) == (True, True, True, True)


def _display_row(model: MapTableModel, row: int) -> tuple[str, ...]:
    return tuple(
        model.data(model.index(row, int(column)), Qt.ItemDataRole.DisplayRole)
        for column in MapTableColumn
    )


def _addresses(model: MapTableModel) -> tuple[int, ...]:
    return tuple(
        model.data(
            model.index(row, int(MapTableColumn.ADDRESS)),
            ModelRoles.AddressRole,
        )
        for row in range(model.rowCount())
    )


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


def _sample_slave_maps() -> tuple[SlaveMap, SlaveMap]:
    holding_speed = MapCell(
        slave_address=2,
        table=MapTable.HOLDING_REGISTERS,
        address=5,
        raw_value=RawValue(value=5, value_width=16),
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
        annotation=MapAnnotation(name="Speed command", note="Vendor page 12"),
    )
    holding_mode = MapCell(
        slave_address=2,
        table=MapTable.HOLDING_REGISTERS,
        address=1,
        raw_value=RawValue(value=10, value_width=16),
        observed_range=ObservedRange(
            start_address=1,
            quantity=1,
            source_frame_id="rsp-holding-1",
        ),
        status=MapCellStatus.OBSERVED,
        confidence=MapConfidence.INFERRED,
        first_seen_at="2026-06-03T00:00:01.000Z",
        last_seen_at="2026-06-03T00:00:02.000Z",
        last_source_frame_id="rsp-holding-1",
    )
    coil_run = MapCell(
        slave_address=2,
        table=MapTable.COILS,
        address=0,
        raw_value=RawValue(value=True, value_width=1),
        observed_range=ObservedRange(
            start_address=0,
            quantity=1,
            source_frame_id="rsp-coil-0",
        ),
        status=MapCellStatus.OBSERVED,
        confidence=MapConfidence.CONFIRMED,
        first_seen_at="2026-06-03T00:00:01.000Z",
        last_seen_at="2026-06-03T00:00:03.000Z",
        last_source_frame_id="rsp-coil-0",
    )
    input_voltage = MapCell(
        slave_address=17,
        table=MapTable.INPUT_REGISTERS,
        address=0,
        raw_value=RawValue(value=0x1234, value_width=16),
        observed_range=ObservedRange(
            start_address=0,
            quantity=1,
            source_frame_id="rsp-input-0",
        ),
        status=MapCellStatus.OBSERVED,
        confidence=MapConfidence.CONFIRMED,
        first_seen_at="2026-06-03T00:00:01.000Z",
        last_seen_at="2026-06-03T00:00:01.000Z",
        last_source_frame_id="rsp-input-0",
    )
    exception_register = MapCell(
        slave_address=17,
        table=MapTable.HOLDING_REGISTERS,
        address=7,
        status=MapCellStatus.ERROR,
        confidence=MapConfidence.INVALID,
        first_seen_at="2026-06-03T00:00:05.000Z",
        last_seen_at="2026-06-03T00:00:05.000Z",
        last_source_frame_id="rsp-exception",
    )
    return (
        SlaveMap(slave_address=2, cells=(holding_speed, coil_run, holding_mode)),
        SlaveMap(slave_address=17, cells=(exception_register, input_voltage)),
    )


def test_live_value_refresh_keeps_view_selection_instead_of_resetting_models():
    qt_widgets = pytest.importorskip("PySide6.QtWidgets")
    app = qt_widgets.QApplication.instance() or qt_widgets.QApplication([])

    def slave_map(address, value):
        cells = tuple(
            MapCell(
                slave_address=address,
                table=MapTable.HOLDING_REGISTERS,
                address=register,
                raw_value=RawValue(value=value + register, value_width=16),
                status=MapCellStatus.OBSERVED,
                last_seen_at=f"T{value}",
            )
            for register in (10, 11, 12)
        )
        return SlaveMap(slave_address=address, cells=cells)

    table_model = MapTableModel(slave_map(17, 100), MapTable.HOLDING_REGISTERS)
    slaves_model = ObservedSlavesModel((slave_map(3, 100), slave_map(17, 100)))
    table_view = qt_widgets.QTableView()
    table_view.setModel(table_model)
    slave_view = qt_widgets.QListView()
    slave_view.setModel(slaves_model)
    table_view.setCurrentIndex(table_model.index(1, 0))
    slave_view.setCurrentIndex(slaves_model.index(1, 0))
    resets = []
    table_model.modelReset.connect(lambda: resets.append("table"))
    slaves_model.modelReset.connect(lambda: resets.append("slaves"))

    table_model.set_slave_map(slave_map(17, 200))
    slaves_model.set_slave_maps((slave_map(3, 200), slave_map(17, 200)))
    app.processEvents()

    assert (
        resets,
        table_view.currentIndex().row(),
        slave_view.currentIndex().row(),
        table_model.index(1, MapTableColumn.RAW_VALUE).data(),
    ) == ([], 1, 1, "211")
