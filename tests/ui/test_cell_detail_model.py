import ast
import inspect
import os

import pytest

from modbus_live_scan.domain.format_rules import (
    BitLabel,
    DisplayMode,
    DisplayRule,
)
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

from modbus_live_scan.ui import cell_detail_model  # noqa: E402
from modbus_live_scan.ui.cell_detail_model import (  # noqa: E402
    BitLabelColumn,
    BitLabelMeaning,
    BitLabelRoles,
    BitLabelTableModel,
    CellDetailModel,
)


def test_selected_cell_summary_exposes_address_source_and_value_fields():
    cell = _holding_speed_cell()
    model = CellDetailModel(
        cell=cell,
        display_rule=DisplayRule(mode=DisplayMode.HEXADECIMAL),
    )

    assert model.state.summary == (
        ("address", "5"),
        ("reference", "400006"),
        ("raw_value", "5"),
        ("display_value", "0x0005"),
        ("status", "observed"),
        ("confidence", "confirmed"),
        ("source_frame", "rsp-holding-5"),
        ("first_seen", "2026-06-03T00:00:01.000Z"),
        ("last_seen", "2026-06-03T00:00:04.000Z"),
    )


def test_conventional_references_match_map_table_model_bases():
    references = tuple(
        CellDetailModel(
            cell=MapCell(
                slave_address=2,
                table=table,
                address=0,
            )
        ).state.reference
        for table in MapTable
    )

    assert references == ("000001", "100001", "300001", "400001")


def test_changing_display_rule_updates_text_without_mutating_input_cell():
    cell = _holding_speed_cell()
    model = CellDetailModel(cell=cell)

    changed = model.with_display_rule(DisplayRule(mode=DisplayMode.HEXADECIMAL))

    assert (
        model.state.display_value,
        changed.state.display_value,
        cell.raw_value,
        changed.state.cell,
        cell,
    ) == (
        "5",
        "0x0005",
        RawValue(value=5, value_width=16),
        cell,
        _holding_speed_cell(),
    )


def test_bit_label_rows_expose_state_text_and_stable_defaults():
    model = BitLabelTableModel(
        cell=_holding_speed_cell(),
        display_rule=DisplayRule(
            mode=DisplayMode.BIT_LIST,
            bit_labels=(
                BitLabel(bit=0, label="run"),
                BitLabel(bit=1, label="ready"),
                BitLabel(bit=2, label="fault"),
            ),
            include_inactive_bits=True,
        ),
    )

    assert (
        model.rowCount(),
        _bit_row(model, 0),
        _bit_row(model, 1),
        _bit_row(model, 2),
        _bit_row(model, 3),
    ) == (
        16,
        (0, "run", True, "0", "1", "0:run=1"),
        (1, "ready", False, "0", "1", "1:ready=0"),
        (2, "fault", True, "0", "1", "2:fault=1"),
        (3, "bit_3", False, "0", "1", "3:bit_3=0"),
    )


def test_bit_label_rows_show_meanings_in_display_and_roles_with_numeric_fallback():
    model = BitLabelTableModel(
        cell=_holding_speed_cell(),
        display_rule=DisplayRule(
            bit_labels=(
                BitLabelMeaning(0, "run", "Stopped", "Running"),
                BitLabelMeaning(1, "ready", None, "Ready"),
                BitLabelMeaning(2, "fault", "", None),
            ),
            include_inactive_bits=True,
        ),
    )

    assert [_bit_row(model, row)[3:5] for row in range(4)] == [
        ("Stopped", "Running"), ("0", "Ready"), ("", "1"), ("0", "1")
    ]
    assert [
        (
            model.data(model.index(row, BitLabelColumn.ZERO_TEXT)),
            model.data(model.index(row, BitLabelColumn.ONE_TEXT)),
        )
        for row in range(4)
    ] == [("Stopped", "Running"), ("0", "Ready"), ("", "1"), ("0", "1")]


def test_annotation_edits_return_new_immutable_cell_and_map_snapshots():
    cell = _holding_speed_cell()
    slave_map = SlaveMap(
        slave_address=cell.slave_address,
        cells=(
            cell,
            MapCell(
                slave_address=cell.slave_address,
                table=MapTable.COILS,
                address=0,
                raw_value=RawValue(value=True, value_width=1),
            ),
        ),
    )
    model = CellDetailModel(cell=cell, slave_map=slave_map)

    edit = model.with_annotation(name="Pump speed", note="Scaled in HMI")

    assert (
        edit.cell is cell,
        edit.cell.annotation,
        edit.slave_map is slave_map,
        edit.slave_map.get_cell(MapTable.HOLDING_REGISTERS, 5),
        slave_map.get_cell(MapTable.HOLDING_REGISTERS, 5),
        cell.annotation,
    ) == (
        False,
        MapAnnotation(name="Pump speed", note="Scaled in HMI"),
        False,
        edit.cell,
        cell,
        MapAnnotation(name="Speed command", note="Vendor page 12"),
    )


def test_empty_selection_returns_deterministic_blank_inspector_text():
    detail = CellDetailModel()
    bit_rows = BitLabelTableModel()

    assert (
        detail.state.is_blank,
        detail.state.blank_text,
        detail.state.summary,
        bit_rows.rowCount(),
    ) == (
        True,
        "No cell selected",
        (
            ("address", ""),
            ("reference", ""),
            ("raw_value", ""),
            ("display_value", ""),
            ("status", ""),
            ("confidence", ""),
            ("source_frame", ""),
            ("first_seen", ""),
            ("last_seen", ""),
        ),
        0,
    )


def test_cell_detail_model_import_boundary_excludes_runtime_wiring():
    imported_modules = _imported_modules(cell_detail_model)
    imported_roots = {module.split(".", maxsplit=1)[0] for module in imported_modules}

    assert (
        imported_roots.isdisjoint(
            {"serial", "pyserial", "sqlite3", "threading", "concurrent"}
        ),
        not any(module.startswith("modbus_live_scan.capture") for module in imported_modules),
        not any(module.startswith("modbus_live_scan.export") for module in imported_modules),
        not any(module.startswith("modbus_live_scan.protocol") for module in imported_modules),
        not any(module.startswith("modbus_live_scan.storage") for module in imported_modules),
    ) == (True, True, True, True, True)


def _bit_row(model: BitLabelTableModel, row: int) -> tuple[int, str, bool, str, str, str]:
    index = model.index(row, int(BitLabelColumn.BIT))
    return (
        model.data(index, BitLabelRoles.BitIndexRole),
        model.data(index, BitLabelRoles.LabelRole),
        model.data(index, BitLabelRoles.ActiveRole),
        model.data(index, BitLabelRoles.ZeroTextRole),
        model.data(index, BitLabelRoles.OneTextRole),
        model.data(index, BitLabelRoles.CompactTextRole),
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


def _holding_speed_cell() -> MapCell:
    return MapCell(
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
