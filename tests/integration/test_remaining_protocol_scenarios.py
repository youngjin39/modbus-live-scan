"""Direction inference regression scenarios U1-U4."""

import json
import sqlite3

import pytest

from modbus_live_scan.capture.live_capture import LiveCaptureService
from modbus_live_scan.domain.map import MapTable
from modbus_live_scan.protocol.crc import crc_bytes
from modbus_live_scan.storage.migration import migrate_database


class _Clock:
    now = 0.0

    def __call__(self):
        return self.now


class _Serial:
    is_open = True

    def __init__(self, clock, frames):
        self.clock = clock
        self.frames = iter(frames)

    def read(self, _size):
        timestamp, payload = next(self.frames, (self.clock.now + 0.01, b""))
        self.clock.now = timestamp
        return payload

    def close(self):
        self.is_open = False


def _frame(payload):
    data = bytes.fromhex(payload)
    return data + crc_bytes(data)


def _capture(frames):
    conn = sqlite3.connect(":memory:")
    migrate_database(conn)
    project_id = conn.execute(
        "INSERT INTO projects(name, created_at, updated_at) VALUES ('Test', '0', '0')"
    ).lastrowid
    clock = _Clock()
    service = LiveCaptureService(
        database=conn, project_id=project_id, serial=_Serial(clock, frames), clock=clock,
        transaction_timeout_seconds=0.2, timestamp_formatter=str,
    )
    service.process_available()
    result = service.stop()
    return conn, result


def test_normal_read_opens_requested_cells_before_stop_without_changing_them_at_stop():
    conn = sqlite3.connect(":memory:")
    migrate_database(conn)
    project_id = conn.execute(
        "INSERT INTO projects(name, created_at, updated_at) VALUES ('Test', '0', '0')"
    ).lastrowid
    clock = _Clock()
    service = LiveCaptureService(
        database=conn, project_id=project_id,
        serial=_Serial(clock, [(0.01, _frame("010300010001"))]), clock=clock,
        transaction_timeout_seconds=0.2, timestamp_formatter=str,
    )
    try:
        before_stop = service.process_available()
        cell = before_stop.slave_maps[1].get_cell(MapTable.HOLDING_REGISTERS, 1)
        assert cell.status.value == "requested"
        assert cell.raw_value is None
        stopped = service.stop()
        assert stopped.slave_maps[1] == before_stop.slave_maps[1]
        assert [tx.status for tx in stopped.transactions] == ["timeout"]
    finally:
        service.close()
        conn.close()


@pytest.mark.parametrize("function", [1, 2])
@pytest.mark.parametrize("expired", [False, True])
def test_u1_dual_shape_without_response_is_ambiguous_without_map(function, expired):
    frames = [(0.01, _frame(f"01{function:02X}03FF0050"))]
    if expired:
        frames.append((0.3, b""))
    conn, result = _capture(frames)
    try:
        assert [(tx.status, tx.confidence) for tx in result.transactions] == [
            ("ambiguous", "inferred")
        ]
        assert not result.slave_maps
        assert conn.execute("SELECT count(*) FROM map_cells").fetchone() == (0,)
    finally:
        conn.close()


@pytest.mark.parametrize("function", [1, 2])
def test_u1_dual_shape_with_compatible_response_commits_request_range(function):
    conn, result = _capture([
        (0.01, _frame(f"01{function:02X}03FF0050")),
        (0.06, _frame(f"01{function:02X}0A" + "FF" * 10)),
    ])
    try:
        assert [tx.status for tx in result.transactions] == ["confirmed"]
        assert len(result.slave_maps[1].cells) == 80
    finally:
        conn.close()


@pytest.mark.parametrize("payload", ["01050001FF00", "010600010003"])
def test_u2_write_copy_after_timeout_is_new_request(payload):
    conn, result = _capture([(0.01, _frame(payload)), (0.31, _frame(payload))])
    try:
        assert [tx.status for tx in result.transactions] == ["timeout", "timeout"]
        assert conn.execute(
            "SELECT count(*) FROM map_cells WHERE raw_value IS NOT NULL"
        ).fetchone() == (0,)
    finally:
        conn.close()


@pytest.mark.parametrize("payload,value", [("01050001FF00", True), ("010600010003", 3)])
def test_u3_write_echo_within_timeout_commits_value(payload, value):
    conn, result = _capture([(0.01, _frame(payload)), (0.06, _frame(payload))])
    try:
        assert [tx.status for tx in result.transactions] == ["confirmed"]
        assert result.slave_maps[1].cells[0].raw_value.value == value
    finally:
        conn.close()


@pytest.mark.parametrize("first,second", [
    ("010600010003", "010600010004"),
    ("01050001FF00", "010500010000"),
    ("011000010001020003", "011000010002"),
    ("010F000100010101", "010F00010002"),
])
def test_u4_same_target_write_mismatch_is_orphan_not_new_request(first, second):
    conn, result = _capture([(0.01, _frame(first)), (0.06, _frame(second))])
    try:
        assert [tx.status for tx in result.transactions] == ["orphan_response", "timeout"]
        assert result.decoded_frames[1].direction_inference == "response"
        assert "write_echo_mismatch" in json.loads(result.decoded_frames[1].diagnostics_json)
        assert conn.execute("SELECT count(*) FROM map_cells WHERE raw_value = 4").fetchone() == (0,)
        cell = result.slave_maps.get(1)
        assert cell is None or cell.get_cell(MapTable.HOLDING_REGISTERS, 1) is None
    finally:
        conn.close()
