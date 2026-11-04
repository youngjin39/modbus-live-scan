"""Rebuild domain slave maps from the stored project map."""

from __future__ import annotations

import sqlite3

from modbus_live_scan.domain.map import (
    DisplayMetadata,
    MapCell,
    MapCellStatus,
    MapConfidence,
    MapTable,
    RawValue,
    SlaveMap,
)


def load_project_slave_maps(
    conn: sqlite3.Connection,
    *,
    project_id: int,
) -> tuple[SlaveMap, ...]:
    rows = conn.execute(
        """
        SELECT slave_maps.slave_address,
               map_cells.table_name,
               map_cells.address,
               map_cells.raw_value,
               map_cells.value_width_bits,
               map_cells.confidence,
               map_cells.last_seen,
               map_cells.source_frame_id,
               map_cells.format_rule_id
        FROM slave_maps
        JOIN map_cells ON map_cells.slave_map_id = slave_maps.id
        WHERE slave_maps.project_id = ?
        ORDER BY slave_maps.slave_address, map_cells.table_name, map_cells.address
        """,
        (project_id,),
    ).fetchall()

    cells_by_slave: dict[int, list[MapCell]] = {}
    for row in rows:
        cell = _map_cell(row)
        cells_by_slave.setdefault(cell.slave_address, []).append(cell)
    return tuple(
        SlaveMap(slave_address=slave_address, cells=tuple(cells))
        for slave_address, cells in sorted(cells_by_slave.items())
    )


def _map_cell(row) -> MapCell:
    (
        slave_address,
        table_name,
        address,
        raw_value,
        value_width_bits,
        confidence,
        last_seen,
        source_frame_id,
        format_rule_id,
    ) = row
    confidence_value = MapConfidence(confidence)
    if confidence_value == MapConfidence.INVALID:
        status = MapCellStatus.ERROR
    elif raw_value is None:
        status = MapCellStatus.REQUESTED
    else:
        status = MapCellStatus.OBSERVED
    return MapCell(
        slave_address=int(slave_address),
        table=MapTable(table_name),
        address=int(address),
        raw_value=(
            RawValue(value=int(raw_value), value_width=int(value_width_bits))
            if raw_value is not None
            else None
        ),
        status=status,
        confidence=confidence_value,
        last_seen_at=last_seen,
        last_source_frame_id=str(source_frame_id) if source_frame_id is not None else None,
        display=DisplayMetadata(
            format_rule_id=str(format_rule_id) if format_rule_id is not None else None
        ),
    )


__all__ = ["load_project_slave_maps"]
