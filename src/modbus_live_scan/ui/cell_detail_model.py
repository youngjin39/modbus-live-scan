"""Qt-friendly detail models for the selected Modbus map cell inspector."""

from __future__ import annotations

from dataclasses import dataclass, replace
from enum import IntEnum

from PySide6.QtCore import (
    QAbstractTableModel,
    QByteArray,
    QModelIndex,
    Qt,
)

from modbus_live_scan.domain.format_rules import (
    BitLabel,
    DisplayMode,
    DisplayRule,
    format_cell_value,
)
from modbus_live_scan.domain.map import (
    MapAnnotation,
    MapCell,
    MapTable,
    RawValue,
    SlaveMap,
)


def _role_value(role: object) -> int:
    value = getattr(role, "value", role)
    return int(value)


_DISPLAY_ROLE = _role_value(Qt.ItemDataRole.DisplayRole)
_HORIZONTAL = _role_value(Qt.Orientation.Horizontal)
_USER_ROLE = _role_value(Qt.ItemDataRole.UserRole)
_BLANK_TEXT = "No cell selected"


class BitLabelColumn(IntEnum):
    BIT = 0
    LABEL = 1
    ACTIVE = 2
    ZERO_TEXT = 3
    ONE_TEXT = 4
    DISPLAY = 5


class BitLabelRoles(IntEnum):
    BitIndexRole = _USER_ROLE + 1
    LabelRole = _USER_ROLE + 2
    ActiveRole = _USER_ROLE + 3
    ZeroTextRole = _USER_ROLE + 4
    OneTextRole = _USER_ROLE + 5
    CompactTextRole = _USER_ROLE + 6


_HEADERS: dict[BitLabelColumn, str] = {
    BitLabelColumn.BIT: "Bit",
    BitLabelColumn.LABEL: "Label",
    BitLabelColumn.ACTIVE: "Active",
    BitLabelColumn.ZERO_TEXT: "0 Text",
    BitLabelColumn.ONE_TEXT: "1 Text",
    BitLabelColumn.DISPLAY: "Display",
}
_ROLE_NAMES = {
    int(BitLabelRoles.BitIndexRole): QByteArray(b"bitIndex"),
    int(BitLabelRoles.LabelRole): QByteArray(b"label"),
    int(BitLabelRoles.ActiveRole): QByteArray(b"active"),
    int(BitLabelRoles.ZeroTextRole): QByteArray(b"zeroText"),
    int(BitLabelRoles.OneTextRole): QByteArray(b"oneText"),
    int(BitLabelRoles.CompactTextRole): QByteArray(b"compactText"),
}
_REFERENCE_BASES: dict[MapTable, int] = {
    MapTable.COILS: 1,
    MapTable.DISCRETE_INPUTS: 100001,
    MapTable.INPUT_REGISTERS: 300001,
    MapTable.HOLDING_REGISTERS: 400001,
}


@dataclass(frozen=True, slots=True)
class BitLabelMeaning(BitLabel):
    """Inspector label input that preserves optional stored 0/1 meanings."""

    zero_text: str | None = None
    one_text: str | None = None


@dataclass(frozen=True, slots=True)
class CellDetailState:
    cell: MapCell | None
    display_rule: DisplayRule

    @property
    def is_blank(self) -> bool:
        return self.cell is None

    @property
    def blank_text(self) -> str:
        if self.is_blank:
            return _BLANK_TEXT
        return ""

    @property
    def address(self) -> str:
        if self.cell is None:
            return ""
        return str(self.cell.address)

    @property
    def reference(self) -> str:
        if self.cell is None:
            return ""
        return _reference_text(self.cell.table, self.cell.address)

    @property
    def raw_value(self) -> str:
        if self.cell is None:
            return ""
        return _raw_value_text(self.cell.raw_value)

    @property
    def display_value(self) -> str:
        if self.cell is None:
            return ""
        return format_cell_value(self.cell, self.display_rule).text

    @property
    def status(self) -> str:
        if self.cell is None:
            return ""
        status = self.cell.status.value
        return f"{status} ({self.cell.error_reason})" if self.cell.error_reason else status

    @property
    def confidence(self) -> str:
        if self.cell is None:
            return ""
        return self.cell.confidence.value

    @property
    def source_frame(self) -> str:
        if self.cell is None:
            return ""
        return _source_frame_id(self.cell)

    @property
    def first_seen(self) -> str:
        if self.cell is None:
            return ""
        return self.cell.first_seen_at or ""

    @property
    def last_seen(self) -> str:
        if self.cell is None:
            return ""
        return self.cell.last_seen_at or ""

    @property
    def summary(self) -> tuple[tuple[str, str], ...]:
        return (
            ("address", self.address),
            ("reference", self.reference),
            ("raw_value", self.raw_value),
            ("display_value", self.display_value),
            ("status", self.status),
            ("confidence", self.confidence),
            ("source_frame", self.source_frame),
            ("first_seen", self.first_seen),
            ("last_seen", self.last_seen),
        )


@dataclass(frozen=True, slots=True)
class CellAnnotationEdit:
    cell: MapCell | None
    slave_map: SlaveMap | None


class CellDetailModel:
    """Plain selected-cell inspector state suitable for binding to Qt widgets."""

    def __init__(
        self,
        cell: MapCell | None = None,
        slave_map: SlaveMap | None = None,
        display_rule: DisplayRule | None = None,
    ) -> None:
        self._cell = cell
        self._slave_map = slave_map
        self._display_rule = _active_rule(display_rule or (cell.display.rule if cell else None))

    @property
    def state(self) -> CellDetailState:
        return CellDetailState(cell=self._cell, display_rule=self._display_rule)

    def with_display_rule(self, display_rule: DisplayRule) -> CellDetailModel:
        return CellDetailModel(
            cell=self._cell,
            slave_map=self._slave_map,
            display_rule=display_rule,
        )

    def with_annotation(
        self,
        name: str | None,
        note: str | None,
    ) -> CellAnnotationEdit:
        if self._cell is None:
            return CellAnnotationEdit(cell=None, slave_map=self._slave_map)

        updated_cell = replace(
            self._cell,
            annotation=MapAnnotation(
                name=_optional_annotation_text(name),
                note=_optional_annotation_text(note),
            ),
        )
        updated_map = None
        if self._slave_map is not None:
            updated_map = self._slave_map.with_cell(updated_cell)
        return CellAnnotationEdit(cell=updated_cell, slave_map=updated_map)


@dataclass(frozen=True, slots=True)
class _BitLabelRow:
    bit_index: int
    label: str
    active: bool
    zero_text: str = "0"
    one_text: str = "1"

    @property
    def compact_text(self) -> str:
        return f"{self.bit_index}:{self.label}={int(self.active)}"


class BitLabelTableModel(QAbstractTableModel):
    """Read-only bit label table model for a selected map cell."""

    def __init__(
        self,
        cell: MapCell | None = None,
        display_rule: DisplayRule | None = None,
        parent: object | None = None,
    ) -> None:
        super().__init__(parent)
        self._cell = cell
        self._display_rule = _active_rule(display_rule)
        self._rows = _bit_label_rows(cell, self._display_rule)

    def rowCount(self, parent: QModelIndex | None = None) -> int:
        if parent is not None and parent.isValid():
            return 0
        return len(self._rows)

    def columnCount(self, parent: QModelIndex | None = None) -> int:
        if parent is not None and parent.isValid():
            return 0
        return len(BitLabelColumn)

    def data(self, index: QModelIndex, role: int = _DISPLAY_ROLE) -> object:
        if not index.isValid() or not 0 <= index.row() < len(self._rows):
            return None

        try:
            column = BitLabelColumn(index.column())
        except ValueError:
            return None

        row = self._rows[index.row()]
        role_value = _role_value(role)
        if role_value == _DISPLAY_ROLE:
            return _bit_column_text(row, column)
        if role_value == int(BitLabelRoles.BitIndexRole):
            return row.bit_index
        if role_value == int(BitLabelRoles.LabelRole):
            return row.label
        if role_value == int(BitLabelRoles.ActiveRole):
            return row.active
        if role_value == int(BitLabelRoles.ZeroTextRole):
            return row.zero_text
        if role_value == int(BitLabelRoles.OneTextRole):
            return row.one_text
        if role_value == int(BitLabelRoles.CompactTextRole):
            return row.compact_text
        return None

    def headerData(
        self,
        section: int,
        orientation: Qt.Orientation,
        role: int = _DISPLAY_ROLE,
    ) -> object:
        if _role_value(role) != _DISPLAY_ROLE:
            return None
        if _role_value(orientation) != _HORIZONTAL:
            return section + 1

        try:
            return _HEADERS[BitLabelColumn(section)]
        except ValueError:
            return None

    def flags(self, index: QModelIndex) -> Qt.ItemFlag:
        if not index.isValid():
            return Qt.ItemFlag.NoItemFlags
        return Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable

    def roleNames(self) -> dict[int, QByteArray]:
        return dict(_ROLE_NAMES)

    def set_cell(
        self,
        cell: MapCell | None,
        display_rule: DisplayRule | None = None,
    ) -> None:
        self.beginResetModel()
        self._cell = cell
        self._display_rule = _active_rule(display_rule)
        self._rows = _bit_label_rows(cell, self._display_rule)
        self.endResetModel()


def _active_rule(rule: DisplayRule | None) -> DisplayRule:
    if rule is None:
        return DisplayRule()
    return rule


def _bit_label_rows(
    cell: MapCell | None,
    display_rule: DisplayRule,
) -> tuple[_BitLabelRow, ...]:
    if cell is None or cell.raw_value is None:
        return ()

    formatted = format_cell_value(cell, _bit_display_rule(display_rule))
    labels = {label.bit: label for label in display_rule.bit_labels}
    return tuple(
        _BitLabelRow(
            bit_index=bit.bit,
            label=bit.label or f"bit_{bit.bit}",
            active=bit.active,
            zero_text=_bit_meaning(labels.get(bit.bit), "zero_text", "0"),
            one_text=_bit_meaning(labels.get(bit.bit), "one_text", "1"),
        )
        for bit in formatted.bits
    )


def _bit_meaning(label: object, field: str, fallback: str) -> str:
    text = getattr(label, field, None)
    return fallback if text is None else text


def _bit_display_rule(display_rule: DisplayRule) -> DisplayRule:
    if display_rule.mode == DisplayMode.BIT_LIST:
        return display_rule
    return DisplayRule(
        mode=DisplayMode.BIT_LIST,
        bit_labels=display_rule.bit_labels,
        include_inactive_bits=display_rule.include_inactive_bits,
    )


def _bit_column_text(row: _BitLabelRow, column: BitLabelColumn) -> str:
    if column == BitLabelColumn.BIT:
        return str(row.bit_index)
    if column == BitLabelColumn.LABEL:
        return row.label
    if column == BitLabelColumn.ACTIVE:
        return "1" if row.active else "0"
    if column == BitLabelColumn.ZERO_TEXT:
        return row.zero_text
    if column == BitLabelColumn.ONE_TEXT:
        return row.one_text
    if column == BitLabelColumn.DISPLAY:
        return row.compact_text
    return ""


def _reference_text(table: MapTable, address: int) -> str:
    return f"{_REFERENCE_BASES[table] + address:06d}"


def _raw_value_text(raw_value: RawValue | None) -> str:
    if raw_value is None:
        return ""
    if isinstance(raw_value.value, bool):
        return "true" if raw_value.value else "false"
    return str(raw_value.value)


def _source_frame_id(cell: MapCell) -> str:
    if cell.last_source_frame_id is not None:
        return cell.last_source_frame_id
    if cell.observed_range is not None and cell.observed_range.source_frame_id is not None:
        return cell.observed_range.source_frame_id
    return ""


def _optional_annotation_text(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    if stripped == "":
        return None
    return stripped


__all__ = [
    "BitLabelColumn",
    "BitLabelMeaning",
    "BitLabelRoles",
    "BitLabelTableModel",
    "CellAnnotationEdit",
    "CellDetailModel",
    "CellDetailState",
]
