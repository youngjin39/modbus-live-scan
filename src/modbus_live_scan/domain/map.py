"""Pure domain models for observed Modbus slave maps."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from modbus_live_scan.domain.format_rules import DisplayRule


class MapTable(StrEnum):
    COILS = "coils"
    DISCRETE_INPUTS = "discrete_inputs"
    INPUT_REGISTERS = "input_registers"
    HOLDING_REGISTERS = "holding_registers"


class MapCellStatus(StrEnum):
    REQUESTED = "requested"
    OBSERVED = "observed"
    ERROR = "error"
    STALE = "stale"


class MapConfidence(StrEnum):
    CONFIRMED = "confirmed"
    INFERRED = "inferred"
    UNPAIRED = "unpaired"
    INVALID = "invalid"


@dataclass(frozen=True, slots=True)
class RawValue:
    value: int | bool
    value_width: int


@dataclass(frozen=True, slots=True)
class ObservedRange:
    start_address: int
    quantity: int
    source_frame_id: str | None = None


@dataclass(frozen=True, slots=True)
class DisplayMetadata:
    format_rule_id: str | None = None
    address_style: str | None = None
    rule: DisplayRule | None = None


@dataclass(frozen=True, slots=True)
class MapAnnotation:
    name: str | None = None
    note: str | None = None


@dataclass(frozen=True, slots=True)
class MapCell:
    slave_address: int
    table: MapTable
    address: int
    raw_value: RawValue | None = None
    observed_range: ObservedRange | None = None
    status: MapCellStatus = MapCellStatus.REQUESTED
    confidence: MapConfidence = MapConfidence.INFERRED
    first_seen_at: str | None = None
    last_seen_at: str | None = None
    last_source_frame_id: str | None = None
    display: DisplayMetadata = DisplayMetadata()
    annotation: MapAnnotation = MapAnnotation()
    error_reason: Literal["timeout", "exception"] | None = None

    @property
    def identity(self) -> tuple[int, MapTable, int]:
        return (self.slave_address, self.table, self.address)


@dataclass(frozen=True, slots=True)
class SlaveMap:
    slave_address: int
    cells: tuple[MapCell, ...] = ()

    def get_cell(self, table: MapTable, address: int) -> MapCell | None:
        for cell in self.cells:
            if cell.table == table and cell.address == address:
                return cell
        return None

    def with_cell(self, cell: MapCell) -> SlaveMap:
        if cell.slave_address != self.slave_address:
            msg = "cell slave_address does not match slave map"
            raise ValueError(msg)

        remaining = tuple(existing for existing in self.cells if existing.identity != cell.identity)
        return SlaveMap(slave_address=self.slave_address, cells=(*remaining, cell))

    def cells_for_table(self, table: MapTable) -> tuple[MapCell, ...]:
        return tuple(
            sorted((cell for cell in self.cells if cell.table == table), key=_cell_address)
        )


def _cell_address(cell: MapCell) -> int:
    return cell.address


__all__ = [
    "DisplayMetadata",
    "MapAnnotation",
    "MapCell",
    "MapCellStatus",
    "MapConfidence",
    "MapTable",
    "ObservedRange",
    "RawValue",
    "SlaveMap",
]
