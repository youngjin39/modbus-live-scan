import ast
import inspect
from dataclasses import fields

from modbus_live_scan.domain import map as map_models
from modbus_live_scan.domain.map import (
    DisplayMetadata,
    MapAnnotation,
    MapCell,
    MapCellStatus,
    MapConfidence,
    MapTable,
    ObservedRange,
    RawValue,
    SlaveMap,
)


def test_map_table_values_are_stable():
    assert tuple(table.value for table in MapTable) == (
        "coils",
        "discrete_inputs",
        "input_registers",
        "holding_registers",
    )


def test_map_cell_identity_and_observation_evidence_are_explicit():
    cell = MapCell(
        slave_address=17,
        table=MapTable.HOLDING_REGISTERS,
        address=0x006B,
        raw_value=RawValue(value=0x1234, value_width=16),
        observed_range=ObservedRange(
            start_address=0x006B,
            quantity=2,
            source_frame_id="frame-response-1",
        ),
        status=MapCellStatus.OBSERVED,
        confidence=MapConfidence.CONFIRMED,
        first_seen_at="2026-06-03T00:00:00.000Z",
        last_seen_at="2026-06-03T00:00:00.250Z",
        last_source_frame_id="frame-response-1",
    )

    assert (
        cell.slave_address,
        cell.table,
        cell.address,
        cell.raw_value,
        cell.observed_range,
        cell.status,
        cell.confidence,
        cell.first_seen_at,
        cell.last_seen_at,
        cell.last_source_frame_id,
    ) == (
        17,
        MapTable.HOLDING_REGISTERS,
        0x006B,
        RawValue(value=0x1234, value_width=16),
        ObservedRange(start_address=0x006B, quantity=2, source_frame_id="frame-response-1"),
        MapCellStatus.OBSERVED,
        MapConfidence.CONFIRMED,
        "2026-06-03T00:00:00.000Z",
        "2026-06-03T00:00:00.250Z",
        "frame-response-1",
    )


def test_raw_value_preserves_bit_and_register_width_without_display_transform():
    coil_value = RawValue(value=True, value_width=1)
    register_value = RawValue(value=0xFF00, value_width=16)

    assert (
        coil_value.value,
        coil_value.value_width,
        register_value.value,
        register_value.value_width,
    ) == (
        True,
        1,
        0xFF00,
        16,
    )


def test_display_metadata_and_annotations_are_separate_from_raw_value():
    cell = MapCell(
        slave_address=17,
        table=MapTable.INPUT_REGISTERS,
        address=12,
        raw_value=RawValue(value=0x000A, value_width=16),
        display=DisplayMetadata(format_rule_id="hex-16", address_style="pdu"),
        annotation=MapAnnotation(name="Line voltage", note="Vendor manual page 12"),
    )
    raw_field_names = {field.name for field in fields(RawValue)}

    assert (
        cell.raw_value,
        cell.display,
        cell.annotation,
        raw_field_names.isdisjoint({"format_rule_id", "address_style", "name", "note"}),
    ) == (
        RawValue(value=0x000A, value_width=16),
        DisplayMetadata(format_rule_id="hex-16", address_style="pdu"),
        MapAnnotation(name="Line voltage", note="Vendor manual page 12"),
        True,
    )


def test_slave_map_returns_updated_copy_and_keeps_cells_by_table_and_address():
    original_cell = MapCell(
        slave_address=17,
        table=MapTable.HOLDING_REGISTERS,
        address=1,
        raw_value=RawValue(value=10, value_width=16),
    )
    updated_cell = MapCell(
        slave_address=17,
        table=MapTable.HOLDING_REGISTERS,
        address=1,
        raw_value=RawValue(value=11, value_width=16),
    )
    coil_cell = MapCell(
        slave_address=17,
        table=MapTable.COILS,
        address=1,
        raw_value=RawValue(value=False, value_width=1),
    )

    slave_map = SlaveMap(slave_address=17).with_cell(original_cell).with_cell(coil_cell)
    updated_map = slave_map.with_cell(updated_cell)

    assert (
        slave_map.get_cell(MapTable.HOLDING_REGISTERS, 1),
        updated_map.get_cell(MapTable.HOLDING_REGISTERS, 1),
        updated_map.get_cell(MapTable.COILS, 1),
        updated_map.get_cell(MapTable.DISCRETE_INPUTS, 1),
        updated_map.cells_for_table(MapTable.HOLDING_REGISTERS),
    ) == (
        original_cell,
        updated_cell,
        coil_cell,
        None,
        (updated_cell,),
    )


def test_status_and_confidence_values_cover_map_uncertainty():
    assert (
        {status.value for status in MapCellStatus},
        {confidence.value for confidence in MapConfidence},
    ) == (
        {"requested", "observed", "error", "stale"},
        {"confirmed", "inferred", "unpaired", "invalid"},
    )


def test_map_module_has_no_ui_serial_or_storage_imports():
    tree = ast.parse(inspect.getsource(map_models))
    imported_roots = {
        alias.name.split(".", maxsplit=1)[0]
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
    }
    imported_roots.update(
        node.module.split(".", maxsplit=1)[0]
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module is not None
    )

    assert imported_roots.isdisjoint({"PySide6", "serial", "sqlite3"})
