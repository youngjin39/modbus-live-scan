"""Read-only CSV export for observed Modbus map cells."""

from __future__ import annotations

import csv
import io
from collections.abc import Iterable
from dataclasses import dataclass

from modbus_live_scan.domain.format_rules import (
    BitLabel,
    DisplayRule,
    format_raw_value,
)
from modbus_live_scan.domain.map import RawValue
from modbus_live_scan.storage.map_repository import (
    AnnotationRecord,
    BitLabelRecord,
    FormatRuleRecord,
    MapCellRecord,
    MapRepository,
)

CSV_MAP_HEADER = [
    "slave_address",
    "table_name",
    "address",
    "raw_value",
    "display_value",
    "display_mode",
    "bit_labels",
    "confidence",
    "source_frame_id",
    "last_seen",
    "annotation_note",
]


@dataclass(frozen=True, slots=True)
class MapExportSelection:
    slave_address: int
    table_name: str | None = None


def export_selected_maps_csv(
    repository: MapRepository,
    *,
    project_id: int,
    selections: Iterable[MapExportSelection],
) -> str:
    format_rules = {rule.id: rule for rule in repository.list_format_rules(project_id)}
    bit_labels = {
        rule_id: repository.list_bit_labels(rule_id) for rule_id in format_rules
    }
    annotations = _cell_annotations(
        repository.list_annotations(project_id, target_type="cell")
    )

    rows = []
    seen: set[tuple[int, str, int]] = set()
    for selection in selections:
        slave_map = repository.get_slave_map(
            project_id=project_id,
            slave_address=selection.slave_address,
        )
        if slave_map is None:
            continue

        for cell in repository.list_map_cells(slave_map.id, selection.table_name):
            identity = (selection.slave_address, cell.table_name, cell.address)
            if identity in seen:
                continue
            seen.add(identity)
            rows.append(
                _csv_row(
                    slave_address=selection.slave_address,
                    cell=cell,
                    format_rules=format_rules,
                    bit_labels=bit_labels,
                    annotations=annotations,
                )
            )

    rows.sort(key=_row_order)

    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=CSV_MAP_HEADER, lineterminator="\r\n")
    writer.writeheader()
    writer.writerows(rows)
    return output.getvalue()


def _csv_row(
    *,
    slave_address: int,
    cell: MapCellRecord,
    format_rules: dict[int, FormatRuleRecord],
    bit_labels: dict[int, tuple[BitLabelRecord, ...]],
    annotations: dict[str, str],
) -> dict[str, str]:
    rule = _cell_rule(cell, format_rules)
    labels = _cell_bit_labels(rule, bit_labels)
    display_value, display_mode = _display_fields(cell, rule, labels)
    return {
        "slave_address": str(slave_address),
        "table_name": cell.table_name,
        "address": str(cell.address),
        "raw_value": _optional_text(cell.raw_value),
        "display_value": display_value,
        "display_mode": display_mode,
        "bit_labels": _bit_label_text(labels),
        "confidence": cell.confidence,
        "source_frame_id": _optional_text(cell.source_frame_id),
        "last_seen": cell.last_seen,
        "annotation_note": annotations.get(
            _cell_target_ref(slave_address, cell.table_name, cell.address),
            "",
        ),
    }


def _cell_rule(
    cell: MapCellRecord,
    format_rules: dict[int, FormatRuleRecord],
) -> FormatRuleRecord | None:
    if cell.format_rule_id is None:
        return None
    return format_rules.get(cell.format_rule_id)


def _cell_bit_labels(
    rule: FormatRuleRecord | None,
    bit_labels: dict[int, tuple[BitLabelRecord, ...]],
) -> tuple[BitLabelRecord, ...]:
    if rule is None:
        return ()
    return bit_labels.get(rule.id, ())


def _display_fields(
    cell: MapCellRecord,
    rule: FormatRuleRecord | None,
    labels: tuple[BitLabelRecord, ...],
) -> tuple[str, str]:
    display_rule = _display_rule(rule, labels)
    if cell.raw_value is None:
        return "", display_rule.mode.value

    formatted = format_raw_value(
        RawValue(value=cell.raw_value, value_width=cell.value_width_bits),
        display_rule,
    )
    return formatted.text, formatted.mode.value


def _display_rule(
    rule: FormatRuleRecord | None,
    labels: tuple[BitLabelRecord, ...],
) -> DisplayRule:
    if rule is None:
        return DisplayRule()
    return DisplayRule(
        mode=rule.display_mode,
        bit_labels=tuple(BitLabel(bit=label.bit_index, label=label.label) for label in labels),
    )


def _cell_annotations(annotations: tuple[AnnotationRecord, ...]) -> dict[str, str]:
    notes: dict[str, str] = {}
    for annotation in annotations:
        notes.setdefault(annotation.target_ref, annotation.note)
    return notes


def _bit_label_text(labels: tuple[BitLabelRecord, ...]) -> str:
    entries = []
    for label in sorted(labels, key=lambda label: label.bit_index):
        entry = f"{label.bit_index}:{_escape_bit_text(label.label)}"
        meanings = [
            f"{value}={_escape_bit_text(text)}"
            for value, text in ((0, label.zero_text), (1, label.one_text))
            if text is not None
        ]
        if meanings:
            entry += "[" + "|".join(meanings) + "]"
        entries.append(entry)
    return ";".join(entries)


def _escape_bit_text(text: str) -> str:
    escaped = text.replace("\\", "\\\\")
    for delimiter in ";:[]|=":
        escaped = escaped.replace(delimiter, "\\" + delimiter)
    return escaped.replace("\n", "\\n").replace("\r", "\\r")


def _optional_text(value: int | None) -> str:
    if value is None:
        return ""
    return str(value)


def _row_order(row: dict[str, str]) -> tuple[str, int, int]:
    return (row["table_name"], int(row["address"]), int(row["slave_address"]))


def _cell_target_ref(slave_address: int, table_name: str, address: int) -> str:
    return f"slave={slave_address};table={table_name};address={address}"


__all__ = [
    "CSV_MAP_HEADER",
    "MapExportSelection",
    "export_selected_maps_csv",
]
