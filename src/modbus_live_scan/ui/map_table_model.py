"""Qt models for observed slave navigation and Modbus map tables."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from enum import IntEnum

from PySide6.QtCore import (
    QAbstractListModel,
    QAbstractTableModel,
    QByteArray,
    QModelIndex,
    Qt,
)
from PySide6.QtGui import QFont

from modbus_live_scan.domain.format_rules import (
    DisplayMode,
    DisplayRule,
    format_cell_value,
)
from modbus_live_scan.domain.map import (
    MapCell,
    MapCellStatus,
    MapTable,
    RawValue,
    SlaveMap,
)


def _role_value(role: object) -> int:
    value = getattr(role, "value", role)
    return int(value)


_USER_ROLE = _role_value(Qt.ItemDataRole.UserRole)


class ModelRoles(IntEnum):
    CellRole = _USER_ROLE + 1
    SlaveMapRole = _USER_ROLE + 2
    SlaveAddressRole = _USER_ROLE + 3
    TableRole = _USER_ROLE + 4
    AddressRole = _USER_ROLE + 5
    RawValueRole = _USER_ROLE + 6
    StatusRole = _USER_ROLE + 7
    StatusMarkerRole = _USER_ROLE + 8
    ConfidenceRole = _USER_ROLE + 9
    ValueCountRole = _USER_ROLE + 10
    ErrorCountRole = _USER_ROLE + 11
    LastSeenRole = _USER_ROLE + 12
    SourceFrameRole = _USER_ROLE + 13
    NoteRole = _USER_ROLE + 14
    DisplayValueRole = _USER_ROLE + 15
    BitSummaryRole = _USER_ROLE + 16
    ReferenceRole = _USER_ROLE + 17


class MapTableColumn(IntEnum):
    ADDRESS = 0
    REFERENCE = 1
    NAME = 2
    RAW_VALUE = 3
    DISPLAY_VALUE = 4
    BIT_SUMMARY = 5
    STATUS = 6
    CONFIDENCE = 7
    SOURCE = 8
    LAST_SEEN = 9
    NOTE = 10


_DISPLAY_ROLE = _role_value(Qt.ItemDataRole.DisplayRole)
_FONT_ROLE = _role_value(Qt.ItemDataRole.FontRole)
_HORIZONTAL = _role_value(Qt.Orientation.Horizontal)
_HEADERS: dict[MapTableColumn, str] = {
    MapTableColumn.ADDRESS: "Address",
    MapTableColumn.REFERENCE: "Reference",
    MapTableColumn.NAME: "Name",
    MapTableColumn.RAW_VALUE: "Raw Value",
    MapTableColumn.DISPLAY_VALUE: "Display Value",
    MapTableColumn.BIT_SUMMARY: "Bit Summary",
    MapTableColumn.STATUS: "Status",
    MapTableColumn.CONFIDENCE: "Confidence",
    MapTableColumn.SOURCE: "Source",
    MapTableColumn.LAST_SEEN: "Last Seen",
    MapTableColumn.NOTE: "Notes",
}
_REFERENCE_BASES: dict[MapTable, int] = {
    MapTable.COILS: 1,
    MapTable.DISCRETE_INPUTS: 100001,
    MapTable.INPUT_REGISTERS: 300001,
    MapTable.HOLDING_REGISTERS: 400001,
}
_FIXED_PITCH_COLUMNS = {
    MapTableColumn.RAW_VALUE,
    MapTableColumn.SOURCE,
}
_ROLE_NAMES = {
    int(ModelRoles.CellRole): QByteArray(b"cell"),
    int(ModelRoles.SlaveMapRole): QByteArray(b"slaveMap"),
    int(ModelRoles.SlaveAddressRole): QByteArray(b"slaveAddress"),
    int(ModelRoles.TableRole): QByteArray(b"table"),
    int(ModelRoles.AddressRole): QByteArray(b"address"),
    int(ModelRoles.RawValueRole): QByteArray(b"rawValue"),
    int(ModelRoles.StatusRole): QByteArray(b"status"),
    int(ModelRoles.StatusMarkerRole): QByteArray(b"statusMarker"),
    int(ModelRoles.ConfidenceRole): QByteArray(b"confidence"),
    int(ModelRoles.ValueCountRole): QByteArray(b"valueCount"),
    int(ModelRoles.ErrorCountRole): QByteArray(b"errorCount"),
    int(ModelRoles.LastSeenRole): QByteArray(b"lastSeen"),
    int(ModelRoles.SourceFrameRole): QByteArray(b"sourceFrame"),
    int(ModelRoles.NoteRole): QByteArray(b"note"),
    int(ModelRoles.DisplayValueRole): QByteArray(b"displayValue"),
    int(ModelRoles.BitSummaryRole): QByteArray(b"bitSummary"),
    int(ModelRoles.ReferenceRole): QByteArray(b"reference"),
}


@dataclass(frozen=True, slots=True)
class _SlaveSummary:
    slave_map: SlaveMap
    slave_address: int
    value_count: int
    error_count: int
    last_seen: str
    status: str

    @classmethod
    def from_slave_map(cls, slave_map: SlaveMap) -> _SlaveSummary:
        cells = slave_map.cells
        return cls(
            slave_map=slave_map,
            slave_address=slave_map.slave_address,
            value_count=sum(1 for cell in cells if cell.raw_value is not None),
            error_count=sum(1 for cell in cells if cell.status == MapCellStatus.ERROR),
            last_seen=max(
                (cell.last_seen_at for cell in cells if cell.last_seen_at is not None),
                default="",
            ),
            status=_slave_status(cells),
        )

    @property
    def display_text(self) -> str:
        last_seen = self.last_seen if self.last_seen else "-"
        return (
            f"Slave {self.slave_address} | {self.status} | "
            f"values {self.value_count} | errors {self.error_count} | last {last_seen}"
        )


class ObservedSlavesModel(QAbstractListModel):
    """Read-only list model for observed Modbus slave summaries."""

    def __init__(
        self,
        slave_maps: Sequence[SlaveMap] = (),
        parent: object | None = None,
    ) -> None:
        super().__init__(parent)
        self._rows = _slave_summary_rows(slave_maps)

    def rowCount(self, parent: QModelIndex | None = None) -> int:
        if parent is not None and parent.isValid():
            return 0
        return len(self._rows)

    def data(self, index: QModelIndex, role: int = _DISPLAY_ROLE) -> object:
        if not index.isValid() or not 0 <= index.row() < len(self._rows):
            return None

        row = self._rows[index.row()]
        role_value = _role_value(role)
        if role_value == _DISPLAY_ROLE:
            return row.display_text
        if role_value == int(ModelRoles.SlaveMapRole):
            return row.slave_map
        if role_value == int(ModelRoles.SlaveAddressRole):
            return row.slave_address
        if role_value == int(ModelRoles.ValueCountRole):
            return row.value_count
        if role_value == int(ModelRoles.ErrorCountRole):
            return row.error_count
        if role_value == int(ModelRoles.LastSeenRole):
            return row.last_seen
        if role_value == int(ModelRoles.StatusRole):
            return row.status
        if role_value == int(ModelRoles.StatusMarkerRole):
            return f"state:{row.status}"
        return None

    def roleNames(self) -> dict[int, QByteArray]:
        return dict(_ROLE_NAMES)

    def set_slave_maps(self, slave_maps: Sequence[SlaveMap]) -> None:
        rows = _slave_summary_rows(slave_maps)
        if _row_keys(rows, _summary_key) == _row_keys(self._rows, _summary_key):
            # Same slaves: refresh values in place so views keep selection and scroll.
            self._rows = rows
            _emit_rows_changed(self, len(rows), 1)
            return
        self.beginResetModel()
        self._rows = rows
        self.endResetModel()


class MapTableModel(QAbstractTableModel):
    """Read-only table model for one selected slave and Modbus table."""

    def __init__(
        self,
        slave_map: SlaveMap | None = None,
        table: MapTable | str = MapTable.HOLDING_REGISTERS,
        parent: object | None = None,
    ) -> None:
        super().__init__(parent)
        self._slave_map = slave_map
        self._table = MapTable(table)
        self._rows = _table_rows(slave_map, self._table)

    @property
    def slave_map(self) -> SlaveMap | None:
        return self._slave_map

    @property
    def table(self) -> MapTable:
        return self._table

    def rowCount(self, parent: QModelIndex | None = None) -> int:
        if parent is not None and parent.isValid():
            return 0
        return len(self._rows)

    def columnCount(self, parent: QModelIndex | None = None) -> int:
        if parent is not None and parent.isValid():
            return 0
        return len(MapTableColumn)

    def data(self, index: QModelIndex, role: int = _DISPLAY_ROLE) -> object:
        if not index.isValid() or not 0 <= index.row() < len(self._rows):
            return None

        try:
            column = MapTableColumn(index.column())
        except ValueError:
            return None

        cell = self._rows[index.row()]
        role_value = _role_value(role)
        if role_value == _DISPLAY_ROLE:
            return _display_text(cell, column)
        if role_value == _FONT_ROLE and column in _FIXED_PITCH_COLUMNS:
            return _fixed_pitch_font()
        if role_value == int(ModelRoles.CellRole):
            return cell
        if role_value == int(ModelRoles.SlaveAddressRole):
            return cell.slave_address
        if role_value == int(ModelRoles.TableRole):
            return cell.table
        if role_value == int(ModelRoles.AddressRole):
            return cell.address
        if role_value == int(ModelRoles.RawValueRole):
            return cell.raw_value
        if role_value == int(ModelRoles.StatusRole):
            return cell.status
        if role_value == int(ModelRoles.StatusMarkerRole):
            return _status_marker(cell.status)
        if role_value == int(ModelRoles.ConfidenceRole):
            return cell.confidence
        if role_value == int(ModelRoles.LastSeenRole):
            return cell.last_seen_at or ""
        if role_value == int(ModelRoles.SourceFrameRole):
            return _source_frame_id(cell)
        if role_value == int(ModelRoles.NoteRole):
            return bool(cell.annotation.note)
        if role_value == int(ModelRoles.DisplayValueRole):
            return _display_value_text(cell)
        if role_value == int(ModelRoles.BitSummaryRole):
            return _bit_summary_text(cell)
        if role_value == int(ModelRoles.ReferenceRole):
            return _reference_text(cell.table, cell.address)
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
            return _HEADERS[MapTableColumn(section)]
        except ValueError:
            return None

    def flags(self, index: QModelIndex) -> Qt.ItemFlag:
        if not index.isValid():
            return Qt.ItemFlag.NoItemFlags
        return Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable

    def roleNames(self) -> dict[int, QByteArray]:
        return dict(_ROLE_NAMES)

    def set_slave_map(self, slave_map: SlaveMap | None) -> None:
        rows = _table_rows(slave_map, self._table)
        same_slave = (slave_map is None) == (self._slave_map is None) and (
            slave_map is None or slave_map.slave_address == self._slave_map.slave_address
        )
        if same_slave and _row_keys(rows, _cell_key) == _row_keys(self._rows, _cell_key):
            # Same cells: refresh values in place so views keep selection and scroll.
            self._slave_map = slave_map
            self._rows = rows
            _emit_rows_changed(self, len(rows), len(MapTableColumn))
            return
        self.beginResetModel()
        self._slave_map = slave_map
        self._rows = rows
        self.endResetModel()

    def set_table(self, table: MapTable | str) -> None:
        self.beginResetModel()
        self._table = MapTable(table)
        self._rows = _table_rows(self._slave_map, self._table)
        self.endResetModel()


def _row_keys(rows, key) -> tuple[object, ...]:
    return tuple(key(row) for row in rows)


def _summary_key(row: _SlaveSummary) -> int:
    return row.slave_address


def _cell_key(cell: MapCell) -> tuple[MapTable, int]:
    return (cell.table, cell.address)


def _emit_rows_changed(model, row_count: int, column_count: int) -> None:
    if row_count:
        model.dataChanged.emit(
            model.index(0, 0),
            model.index(row_count - 1, column_count - 1),
        )


def _slave_summary_rows(slave_maps: Sequence[SlaveMap]) -> tuple[_SlaveSummary, ...]:
    return tuple(
        _SlaveSummary.from_slave_map(slave_map)
        for slave_map in sorted(slave_maps, key=_slave_address)
    )


def _table_rows(slave_map: SlaveMap | None, table: MapTable) -> tuple[MapCell, ...]:
    if slave_map is None:
        return ()
    return slave_map.cells_for_table(table)


def _slave_address(slave_map: SlaveMap) -> int:
    return slave_map.slave_address


def _slave_status(cells: tuple[MapCell, ...]) -> str:
    statuses = {cell.status for cell in cells}
    errors = tuple(cell for cell in cells if cell.status == MapCellStatus.ERROR)
    if any(cell.error_reason != "timeout" for cell in errors):
        return "exception"
    if any(cell.error_reason == "timeout" for cell in errors):
        return "timeout"
    if MapCellStatus.OBSERVED in statuses:
        return "active"
    if statuses == {MapCellStatus.REQUESTED}:
        return "timeout"
    return "quiet"


def _display_text(cell: MapCell, column: MapTableColumn) -> str:
    if column == MapTableColumn.ADDRESS:
        return str(cell.address)
    if column == MapTableColumn.REFERENCE:
        return _reference_text(cell.table, cell.address)
    if column == MapTableColumn.NAME:
        return cell.annotation.name or ""
    if column == MapTableColumn.RAW_VALUE:
        return _raw_value_text(cell.raw_value)
    if column == MapTableColumn.DISPLAY_VALUE:
        return _display_value_text(cell)
    if column == MapTableColumn.BIT_SUMMARY:
        return _bit_summary_text(cell)
    if column == MapTableColumn.STATUS:
        if cell.status == MapCellStatus.ERROR and cell.error_reason is not None:
            return f"error ({cell.error_reason})"
        return cell.status.value
    if column == MapTableColumn.CONFIDENCE:
        return cell.confidence.value
    if column == MapTableColumn.SOURCE:
        source_frame_id = _source_frame_id(cell)
        if source_frame_id == "":
            return ""
        return f"frame:{source_frame_id}"
    if column == MapTableColumn.LAST_SEEN:
        return cell.last_seen_at or ""
    if column == MapTableColumn.NOTE:
        if cell.annotation.note:
            return "note"
        return ""
    return ""


def _reference_text(table: MapTable, address: int) -> str:
    return f"{_REFERENCE_BASES[table] + address:06d}"


def _raw_value_text(raw_value: RawValue | None) -> str:
    if raw_value is None:
        return ""
    if isinstance(raw_value.value, bool):
        return "true" if raw_value.value else "false"
    return str(raw_value.value)


def _display_value_text(cell: MapCell) -> str:
    return format_cell_value(cell, cell.display.rule).text


def _bit_summary_text(cell: MapCell) -> str:
    if cell.raw_value is None:
        return ""
    rule = cell.display.rule or DisplayRule()
    return format_cell_value(cell, DisplayRule(
        mode=DisplayMode.BIT_LIST, bit_labels=rule.bit_labels,
        include_inactive_bits=rule.include_inactive_bits,
    )).text


def _source_frame_id(cell: MapCell) -> str:
    if cell.last_source_frame_id is not None:
        return cell.last_source_frame_id
    if cell.observed_range is not None and cell.observed_range.source_frame_id is not None:
        return cell.observed_range.source_frame_id
    return ""


def _status_marker(status: MapCellStatus) -> str:
    return f"status:{status.value}"


def _fixed_pitch_font() -> QFont:
    font = QFont()
    font.setStyleHint(QFont.StyleHint.Monospace)
    font.setFixedPitch(True)
    return font


__all__ = [
    "MapTableColumn",
    "MapTableModel",
    "ModelRoles",
    "ObservedSlavesModel",
]
