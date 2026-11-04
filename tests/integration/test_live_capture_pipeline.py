import ast
import inspect
import sqlite3

from modbus_live_scan.capture import live_capture
from modbus_live_scan.capture.live_capture import LiveCaptureService
from modbus_live_scan.capture.replay_source import replay_to_slave_map
from modbus_live_scan.domain.map import MapConfidence, MapTable
from modbus_live_scan.protocol.crc import crc_bytes
from modbus_live_scan.protocol.rtu_frame import (
    character_time_seconds,
    inter_character_timeout_seconds,
    inter_frame_timeout_seconds,
)
from modbus_live_scan.storage.map_repository import MapRepository
from modbus_live_scan.storage.migration import migrate_database
from modbus_live_scan.storage.session_repository import SessionRepository


def test_fake_serial_stream_records_session_evidence_and_map_cells_matching_replay():
    conn, project_id, profile_id = _migrated_connection()
    request = _frame("1103006B0002")
    response = _frame("110304000A0102")
    try:
        service = LiveCaptureService(
            database=conn,
            project_id=project_id,
            serial_profile_id=profile_id,
            serial=FakeSerial([request, response, b""]),
            clock=ManualClock([0.0, 0.0, 0.010, 0.250]),
            timestamp_formatter=_timestamp,
        )

        service.start()
        service.process_available()
        result = service.stop()

        session_repo = SessionRepository(conn)
        map_repo = MapRepository(conn)
        session = session_repo.list_capture_sessions(project_id)[0]
        raw_frames = session_repo.list_raw_frame_events(session.id)
        decoded_frames = session_repo.list_decoded_frames(session_id=session.id)
        transactions = session_repo.list_transactions(session.id)
        slave_map_record = map_repo.get_slave_map(project_id=project_id, slave_address=0x11)
        map_cells = map_repo.list_map_cells(slave_map_record.id)
        replayed = replay_to_slave_map(
            _replay_records(
                request_frame_id=str(raw_frames[0].id),
                response_frame_id=str(raw_frames[1].id),
            ),
            slave_address=0x11,
        )

        assert (
            session.status,
            tuple((frame.raw_hex, frame.timing_status, frame.crc_status) for frame in raw_frames),
            tuple(frame.direction_inference for frame in decoded_frames),
            transactions[0].status,
            tuple(
                (cell.table_name, cell.address, cell.raw_value, cell.confidence)
                for cell in map_cells
            ),
            result.counters.raw_frames,
            result.counters.decoded_frames,
            result.counters.transactions,
            result.counters.map_cells,
            result.counters.bytes_read,
            result.counters.valid_frames,
            result.counters.invalid_frames,
            result.counters.map_updates,
            result.slave_maps[0x11],
        ) == (
            "stopped",
            (
                (request.hex().upper(), "complete", "valid"),
                (response.hex().upper(), "complete", "valid"),
            ),
            ("request", "response"),
            "confirmed",
            (
                ("holding_registers", 0x006B, 0x000A, "confirmed"),
                ("holding_registers", 0x006C, 0x0102, "confirmed"),
            ),
            2,
            2,
            1,
            2,
            len(request) + len(response),
            2,
            0,
            2,
            replayed,
        )
    finally:
        conn.close()


def test_invalid_crc_and_timing_incomplete_frames_are_raw_only_without_map_mutation():
    conn, project_id, profile_id = _migrated_connection()
    valid_request = _frame("1103006B0002")
    invalid_crc = bytearray(_frame("110304000A0102"))
    invalid_crc[-1] ^= 0x01
    t1_5 = inter_character_timeout_seconds(_protocol_profile())
    t3_5 = inter_frame_timeout_seconds(_protocol_profile())
    char = character_time_seconds(_protocol_profile())
    try:
        service = LiveCaptureService(
            database=conn,
            project_id=project_id,
            serial_profile_id=profile_id,
            serial=FakeSerial(
                [
                    valid_request[:1],
                    valid_request[1:],
                    bytes(invalid_crc),
                    b"",
                ]
            ),
            clock=ManualClock(
                [
                    0.0,
                    char,
                    char + t1_5 * 2.0 + 6 * char,
                    char + t1_5 * 2.0 + 6 * char + t3_5 * 2.0 + (len(invalid_crc) - 1) * char,
                    0.100,
                ]
            ),
            timestamp_formatter=_timestamp,
        )

        service.start()
        service.process_available()
        result = service.stop()

        session_repo = SessionRepository(conn)
        map_repo = MapRepository(conn)
        session = session_repo.list_capture_sessions(project_id)[0]
        raw_frames = session_repo.list_raw_frame_events(session.id)

        assert (
            tuple((frame.timing_status, frame.crc_status) for frame in raw_frames),
            session_repo.list_decoded_frames(session_id=session.id),
            session_repo.list_transactions(session.id),
            map_repo.get_slave_map(project_id=project_id, slave_address=0x11),
            result.counters.bytes_read,
            result.counters.valid_frames,
            result.counters.invalid_frames,
            result.counters.map_updates,
        ) == (
            (("incomplete", "valid"), ("complete", "crc_error")),
            (),
            (),
            None,
            len(valid_request) + len(invalid_crc),
            0,
            2,
            0,
        )
    finally:
        conn.close()


def test_stop_flushes_pending_request_and_persists_timeout_unpaired_cells():
    conn, project_id, profile_id = _migrated_connection()
    request = _frame("110400200003")
    try:
        service = LiveCaptureService(
            database=conn,
            project_id=project_id,
            serial_profile_id=profile_id,
            serial=FakeSerial([request, b""]),
            clock=ManualClock([0.0, 0.0, 2.0]),
            timestamp_formatter=_timestamp,
            transaction_timeout_seconds=1.0,
        )

        service.start()
        service.process_available()
        result = service.stop()

        session_repo = SessionRepository(conn)
        map_repo = MapRepository(conn)
        session = session_repo.list_capture_sessions(project_id)[0]
        transaction = session_repo.list_transactions(session.id)[0]
        slave_map = map_repo.get_slave_map(project_id=project_id, slave_address=0x11)
        cells = map_repo.list_map_cells(slave_map.id, MapTable.INPUT_REGISTERS.value)

        assert (
            transaction.status,
            transaction.request_frame_id,
            transaction.response_frame_id,
            tuple((cell.address, cell.raw_value, cell.confidence) for cell in cells),
            result.counters.bytes_read,
            result.counters.valid_frames,
            result.counters.invalid_frames,
            result.counters.map_updates,
        ) == (
            "timeout",
            1,
            None,
            (
                (0x0020, None, MapConfidence.UNPAIRED.value),
                (0x0021, None, MapConfidence.UNPAIRED.value),
                (0x0022, None, MapConfidence.UNPAIRED.value),
            ),
            len(request),
            1,
            0,
            3,
        )
    finally:
        conn.close()


def test_repeated_start_stop_uses_new_serial_resource_and_closes_each_once():
    conn, project_id, profile_id = _migrated_connection()
    opened: list[FakeSerial] = []

    def factory(**_kwargs):
        fake = FakeSerial([b""])
        opened.append(fake)
        return fake

    try:
        service = LiveCaptureService(
            database=conn,
            project_id=project_id,
            serial_profile_id=profile_id,
            serial_factory=factory,
            clock=ManualClock([0.0, 0.1, 1.0, 1.1]),
            timestamp_formatter=_timestamp,
        )

        assert service.start() is True
        service.process_available()
        service.stop()
        assert service.start() is True
        service.process_available()
        service.stop()

        sessions = SessionRepository(conn).list_capture_sessions(project_id)

        assert (
            [fake.close_calls for fake in opened],
            len(opened),
            tuple(session.status for session in sessions),
        ) == ([1, 1], 2, ("stopped", "stopped"))
    finally:
        conn.close()


def test_live_capture_import_boundary_has_no_ui_export_or_tx_surface():
    tree = ast.parse(inspect.getsource(live_capture))
    imported_roots = {
        alias.name.split(".", maxsplit=1)[0]
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
    }
    imported_modules = {
        node.module
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module is not None
    }
    public_names = {name.lower() for name in live_capture.__all__}
    public_names.update(
        name.lower() for name in dir(LiveCaptureService) if not name.startswith("_")
    )

    assert (
        imported_roots.isdisjoint({"PySide6", "serial", "pyserial"}),
        all(
            not module.startswith(
                (
                    "modbus_live_scan.ui",
                    "modbus_live_scan.export",
                )
            )
            for module in imported_modules
        ),
        "filedialog" in inspect.getsource(live_capture).lower(),
        any(
            blocked in name
            for blocked in ("tx", "write", "transmit", "send", "request")
            for name in public_names
        ),
    ) == (True, True, False, False)


class ManualClock:
    def __init__(self, ticks: list[float]) -> None:
        self._ticks = list(ticks)

    def __call__(self) -> float:
        if len(self._ticks) == 1:
            return self._ticks[0]
        return self._ticks.pop(0)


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
        raise AssertionError("live capture must stay RX-only")


def _migrated_connection() -> tuple[sqlite3.Connection, int, int]:
    conn = sqlite3.connect(":memory:")
    conn.execute("PRAGMA foreign_keys = ON")
    migrate_database(conn)
    project_id = conn.execute(
        """
        insert into projects(name, created_at, updated_at)
        values ('Plant checkout', '2026-06-03T00:00:00.000Z', '2026-06-03T00:00:00.000Z')
        """
    ).lastrowid
    profile_id = conn.execute(
        """
        insert into serial_profiles(name, baud_rate, data_bits, parity, stop_bits, is_default)
        values ('COM3 9600 8E1', 9600, 8, 'E', 1, 1)
        """
    ).lastrowid
    conn.commit()
    return conn, project_id, profile_id


def _frame(payload_before_crc_hex: str) -> bytes:
    payload_before_crc = bytes.fromhex(payload_before_crc_hex)
    return payload_before_crc + crc_bytes(payload_before_crc)


def _timestamp(value: float) -> str:
    return f"T+{value:.3f}"


def _protocol_profile():
    from modbus_live_scan.protocol.constants import DEFAULT_SERIAL_PROFILE

    return DEFAULT_SERIAL_PROFILE


def _replay_records(
    *,
    request_frame_id: str,
    response_frame_id: str,
) -> list[dict[str, object]]:
    return [
        {
            "type": "function_decoded",
            "event_id": "evt-req-read",
            "timestamp": "T+0.000",
            "source_frame_id": request_frame_id,
            "slave_address": 0x11,
            "status": "decoded",
            "role": "request",
            "function_code": 0x03,
            "base_function_code": 0x03,
            "shape": "read_request",
            "diagnostics": [],
            "raw_data_hex": "006B0002",
            "payload": {
                "table": "holding_registers",
                "start_address": 0x006B,
                "quantity": 2,
            },
        },
        {
            "type": "function_decoded",
            "event_id": "evt-rsp-read",
            "timestamp": "T+0.010",
            "source_frame_id": response_frame_id,
            "slave_address": 0x11,
            "status": "decoded",
            "role": "response",
            "function_code": 0x03,
            "base_function_code": 0x03,
            "shape": "read_registers_response",
            "diagnostics": [],
            "raw_data_hex": "04000A0102",
            "payload": {
                "table": "holding_registers",
                "byte_count": 4,
                "registers": [0x000A, 0x0102],
            },
        },
    ]
