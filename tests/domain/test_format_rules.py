import ast
import inspect
from dataclasses import fields

import pytest

from modbus_live_scan.domain import format_rules
from modbus_live_scan.domain.format_rules import (
    BitLabel,
    DisplayMode,
    DisplayRule,
    FormattedBit,
    format_bit_values,
    format_cell_value,
    format_raw_value,
)
from modbus_live_scan.domain.map import (
    DisplayMetadata,
    MapAnnotation,
    MapCell,
    MapTable,
    RawValue,
)


def test_display_mode_values_are_stable():
    assert tuple(mode.value for mode in DisplayMode) == (
        "raw",
        "decimal",
        "hexadecimal",
        "bit_list",
    )


def test_register_display_modes_return_json_friendly_records():
    raw_value = RawValue(value=0x1234, value_width=16)

    assert (
        format_raw_value(raw_value, DisplayRule(mode=DisplayMode.RAW)).to_record(),
        format_raw_value(raw_value, DisplayRule(mode=DisplayMode.DECIMAL)).to_record(),
        format_raw_value(raw_value, DisplayRule(mode=DisplayMode.HEXADECIMAL)).to_record(),
    ) == (
        {
            "mode": "raw",
            "text": "4660",
            "raw_value": 4660,
            "value_width": 16,
            "bits": [],
        },
        {
            "mode": "decimal",
            "text": "4660",
            "raw_value": 4660,
            "value_width": 16,
            "bits": [],
        },
        {
            "mode": "hexadecimal",
            "text": "0x1234",
            "raw_value": 4660,
            "value_width": 16,
            "bits": [],
        },
    )


def test_string_display_modes_are_normalized_and_invalid_modes_are_rejected():
    raw_value = RawValue(value=0x1234, value_width=16)

    with pytest.raises(ValueError, match="unsupported display mode"):
        format_raw_value(raw_value, DisplayRule(mode="not-a-mode"))

    assert format_raw_value(raw_value, DisplayRule(mode="hexadecimal")).to_record() == {
        "mode": "hexadecimal",
        "text": "0x1234",
        "raw_value": 4660,
        "value_width": 16,
        "bits": [],
    }


def test_register_bit_list_uses_per_bit_labels_and_unlabeled_fallbacks():
    formatted = format_raw_value(
        RawValue(value=0x8025, value_width=16),
        DisplayRule(
            mode=DisplayMode.BIT_LIST,
            bit_labels=(
                BitLabel(bit=0, label="run"),
                BitLabel(bit=2, label="alarm"),
                BitLabel(bit=15, label="fault"),
            ),
        ),
    )

    assert (formatted.text, formatted.bits) == (
        "0:run=1, 2:alarm=1, 5:bit_5=1, 15:fault=1",
        (
            FormattedBit(bit=0, label="run", active=True),
            FormattedBit(bit=2, label="alarm", active=True),
            FormattedBit(bit=5, label=None, active=True),
            FormattedBit(bit=15, label="fault", active=True),
        ),
    )


def test_negative_bit_label_indices_are_rejected():
    with pytest.raises(ValueError, match="bit label index"):
        format_raw_value(
            RawValue(value=0x0001, value_width=16),
            DisplayRule(
                mode=DisplayMode.BIT_LIST,
                bit_labels=(BitLabel(bit=-1, label="invalid"),),
            ),
        )


def test_packed_bit_values_can_include_inactive_per_bit_labels():
    formatted = format_bit_values(
        (
            RawValue(value=True, value_width=1),
            RawValue(value=False, value_width=1),
            RawValue(value=True, value_width=1),
        ),
        DisplayRule(
            mode=DisplayMode.BIT_LIST,
            bit_labels=(
                BitLabel(bit=0, label="coil 0"),
                BitLabel(bit=1, label="coil 1"),
                BitLabel(bit=2, label="coil 2"),
            ),
            include_inactive_bits=True,
        ),
    )

    assert formatted.to_record() == {
        "mode": "bit_list",
        "text": "0:coil 0=1, 1:coil 1=0, 2:coil 2=1",
        "raw_value": [True, False, True],
        "value_width": 3,
        "bits": [
            {"bit": 0, "label": "coil 0", "active": True},
            {"bit": 1, "label": "coil 1", "active": False},
            {"bit": 2, "label": "coil 2", "active": True},
        ],
    }


def test_formatting_cell_does_not_mix_raw_values_display_metadata_or_annotations():
    cell = MapCell(
        slave_address=0x11,
        table=MapTable.HOLDING_REGISTERS,
        address=0x002A,
        raw_value=RawValue(value=0x00FF, value_width=16),
        display=DisplayMetadata(format_rule_id="hex-16", address_style="pdu"),
        annotation=MapAnnotation(name="Speed command", note="Keep user note"),
    )
    formatted_field_names = {field.name for field in fields(type(format_cell_value(cell)))}

    assert (
        format_cell_value(cell, DisplayRule(mode=DisplayMode.HEXADECIMAL)).text,
        cell.raw_value,
        cell.display,
        cell.annotation,
        formatted_field_names.isdisjoint({"format_rule_id", "name", "note"}),
    ) == (
        "0x00FF",
        RawValue(value=0x00FF, value_width=16),
        DisplayMetadata(format_rule_id="hex-16", address_style="pdu"),
        MapAnnotation(name="Speed command", note="Keep user note"),
        True,
    )


def test_format_rules_module_has_no_ui_serial_or_storage_imports():
    tree = ast.parse(inspect.getsource(format_rules))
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
