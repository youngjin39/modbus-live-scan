import ast
import inspect
import json
import sqlite3
import time

from modbus_live_scan.capture import live_capture
from modbus_live_scan.capture.live_capture import LiveCaptureService
from modbus_live_scan.domain.map import MapTable
from modbus_live_scan.export.jsonl_logs import (
    export_decoded_frame_events_jsonl,
    export_raw_frame_events_jsonl,
    export_transaction_events_jsonl,
)
from modbus_live_scan.protocol.crc import crc_bytes
from modbus_live_scan.storage.map_repository import MapRepository
from modbus_live_scan.storage.migration import migrate_database
from modbus_live_scan.storage.session_repository import SessionRepository


def test_long_fake_live_capture_keeps_map_cells_bounded_and_evidence_queryable():
    conn, project_id, profile_id = _migrated_connection()
    workload = _long_capture_workload()
    clock = StepClock(step_seconds=0.010)
    started_at = time.perf_counter()
    try:
        service = LiveCaptureService(
            database=conn,
            project_id=project_id,
            serial_profile_id=profile_id,
            serial=FakeSerial([*workload.frames, b""]),
            clock=clock,
            timestamp_formatter=_timestamp,
        )

        service.start()
        service.process_available()
        result = service.stop()
        elapsed_seconds = time.perf_counter() - started_at

        session_repo = SessionRepository(conn)
        map_repo = MapRepository(conn)
        session = session_repo.list_capture_sessions(project_id)[0]
        raw_frames = session_repo.list_raw_frame_events(session.id)
        decoded_frames = session_repo.list_decoded_frames(session_id=session.id)
        transactions = session_repo.list_transactions(session.id)
        raw_records = _jsonl_records(
            export_raw_frame_events_jsonl(
                session_repo,
                project_id=project_id,
                session_id=session.id,
            )
        )
        decoded_records = _jsonl_records(
            export_decoded_frame_events_jsonl(
                session_repo,
                project_id=project_id,
                session_id=session.id,
            )
        )
        transaction_records = _jsonl_records(
            export_transaction_events_jsonl(
                session_repo,
                project_id=project_id,
                session_id=session.id,
            )
        )
        map_cells = tuple(
            cell
            for slave_address in workload.slave_addresses
            for cell in map_repo.list_map_cells(
                map_repo.get_slave_map(
                    project_id=project_id,
                    slave_address=slave_address,
                ).id,
                MapTable.HOLDING_REGISTERS.value,
            )
        )
        duplicate_cells = conn.execute(
            """
            SELECT slave_map_id, table_name, address, COUNT(*)
            FROM map_cells
            GROUP BY slave_map_id, table_name, address
            HAVING COUNT(*) > 1
            """
        ).fetchall()

        assert (
            result.status,
            result.counters.bytes_read,
            result.counters.raw_frames,
            result.counters.valid_frames,
            result.counters.invalid_frames,
            result.counters.decoded_frames,
            result.counters.transactions,
            result.counters.map_updates,
            result.counters.map_cells,
            len(result.slave_maps),
            tuple(len(slave_map.cells) for slave_map in result.slave_maps.values()),
            len(raw_frames),
            len(decoded_frames),
            len(transactions),
            len(map_cells),
            duplicate_cells,
            [record["frame_id"] for record in raw_records],
            [record["frame_id"] for record in decoded_records],
            [record["transaction_id"] for record in transaction_records],
            {record["status"] for record in transaction_records},
            elapsed_seconds < 30.0,
        ) == (
            "stopped",
            workload.expected_bytes_read,
            workload.expected_raw_frames,
            workload.expected_raw_frames,
            0,
            workload.expected_raw_frames,
            workload.expected_transactions,
            workload.expected_map_updates,
            workload.expected_unique_cells,
            len(workload.slave_addresses),
            (workload.cells_per_slave,) * len(workload.slave_addresses),
            workload.expected_raw_frames,
            workload.expected_raw_frames,
            workload.expected_transactions,
            workload.expected_unique_cells,
            [],
            list(range(1, workload.expected_raw_frames + 1)),
            list(range(1, workload.expected_raw_frames + 1)),
            list(range(1, workload.expected_transactions + 1)),
            {"confirmed"},
            True,
        )
    finally:
        conn.close()


def test_long_capture_import_boundary_stays_rx_only():
    tree = ast.parse(inspect.getsource(live_capture))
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
    public_names = {name.lower() for name in live_capture.__all__}
    public_names.update(
        name.lower()
        for name in dir(LiveCaptureService)
        if not name.startswith("_")
    )

    assert (
        imported_roots.isdisjoint({"PySide6", "serial", "pyserial"}),
        any(
            blocked in name
            for blocked in ("tx", "write", "transmit", "send")
            for name in public_names
        ),
    ) == (True, False)


class FakeSerial:
    def __init__(self, reads: list[bytes]) -> None:
        self._reads = list(reads)
        self.close_calls = 0
        self.write_calls = 0

    def read(self, _size: int) -> bytes:
        if not self._reads:
            return b""
        return self._reads.pop(0)

    def close(self) -> None:
        self.close_calls += 1

    def write(self, _payload: bytes) -> None:
        self.write_calls += 1
        raise AssertionError("long live capture fixture must stay RX-only")


class StepClock:
    def __init__(self, *, step_seconds: float) -> None:
        self._value = 0.0
        self._step_seconds = step_seconds

    def __call__(self) -> float:
        value = self._value
        self._value += self._step_seconds
        return value


class LongCaptureWorkload:
    def __init__(
        self,
        *,
        frames: tuple[bytes, ...],
        slave_addresses: tuple[int, ...],
        cells_per_slave: int,
        expected_map_updates: int,
    ) -> None:
        self.frames = frames
        self.slave_addresses = slave_addresses
        self.cells_per_slave = cells_per_slave
        self.expected_map_updates = expected_map_updates

    @property
    def expected_bytes_read(self) -> int:
        return sum(len(frame) for frame in self.frames)

    @property
    def expected_raw_frames(self) -> int:
        return len(self.frames)

    @property
    def expected_transactions(self) -> int:
        return len(self.frames) // 2

    @property
    def expected_unique_cells(self) -> int:
        return len(self.slave_addresses) * self.cells_per_slave


def _long_capture_workload() -> LongCaptureWorkload:
    slave_addresses = (0x11, 0x12, 0x13, 0x14, 0x15, 0x16)
    base_address = 0x0100
    read_quantity = 4
    read_blocks_per_slave = 4
    rounds = 3
    frames: list[bytes] = []
    map_updates = 0
    for round_index in range(rounds):
        for slave_address in slave_addresses:
            for block_index in range(read_blocks_per_slave):
                start_address = base_address + (block_index * read_quantity)
                values = tuple(
                    _read_value(
                        slave_address=slave_address,
                        address=start_address + offset,
                    )
                    for offset in range(read_quantity)
                )
                frames.extend(
                    (
                        _read_holding_registers_request(
                            slave_address=slave_address,
                            start_address=start_address,
                            quantity=read_quantity,
                        ),
                        _read_holding_registers_response(
                            slave_address=slave_address,
                            values=values,
                        ),
                    )
                )
                map_updates += read_quantity

            write_address = base_address + (round_index % (read_quantity * read_blocks_per_slave))
            frames.extend(
                (
                    _write_single_register(
                        slave_address=slave_address,
                        address=write_address,
                        value=0x4000 + (slave_address * 8) + round_index,
                    ),
                    _write_single_register(
                        slave_address=slave_address,
                        address=write_address,
                        value=0x4000 + (slave_address * 8) + round_index,
                    ),
                )
            )
            map_updates += 1
    return LongCaptureWorkload(
        frames=tuple(frames),
        slave_addresses=slave_addresses,
        cells_per_slave=read_quantity * read_blocks_per_slave,
        expected_map_updates=map_updates,
    )


def _read_holding_registers_request(
    *,
    slave_address: int,
    start_address: int,
    quantity: int,
) -> bytes:
    return _frame(bytes((slave_address, 0x03)) + _u16(start_address) + _u16(quantity))


def _read_holding_registers_response(
    *,
    slave_address: int,
    values: tuple[int, ...],
) -> bytes:
    register_bytes = b"".join(_u16(value) for value in values)
    return _frame(bytes((slave_address, 0x03, len(register_bytes))) + register_bytes)


def _write_single_register(
    *,
    slave_address: int,
    address: int,
    value: int,
) -> bytes:
    return _frame(bytes((slave_address, 0x06)) + _u16(address) + _u16(value))


def _frame(payload_before_crc: bytes) -> bytes:
    return payload_before_crc + crc_bytes(payload_before_crc)


def _u16(value: int) -> bytes:
    return value.to_bytes(2, byteorder="big")


def _read_value(*, slave_address: int, address: int) -> int:
    return (slave_address << 8) + (address & 0x00FF)


def _jsonl_records(content: str) -> list[dict[str, object]]:
    return [json.loads(line) for line in content.splitlines()]


def _migrated_connection() -> tuple[sqlite3.Connection, int, int]:
    conn = sqlite3.connect(":memory:")
    conn.execute("PRAGMA foreign_keys = ON")
    migrate_database(conn)
    project_id = conn.execute(
        """
        INSERT INTO projects(name, created_at, updated_at)
        VALUES ('Long plant checkout', '2026-06-03T00:00:00.000Z', '2026-06-03T00:00:00.000Z')
        """
    ).lastrowid
    profile_id = conn.execute(
        """
        INSERT INTO serial_profiles(name, baud_rate, data_bits, parity, stop_bits, is_default)
        VALUES ('COM3 9600 8E1', 9600, 8, 'E', 1, 1)
        """
    ).lastrowid
    conn.commit()
    return conn, project_id, profile_id


def _timestamp(value: float) -> str:
    return f"T+{value:.3f}"
