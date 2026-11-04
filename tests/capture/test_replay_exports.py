"""Replay the application's own exported evidence through the public pipeline."""

import json
import sqlite3
from datetime import UTC, datetime

import pytest

from modbus_live_scan.capture.live_capture import LiveCaptureService
from modbus_live_scan.capture.replay_source import replay_to_slave_map
from modbus_live_scan.export.jsonl_logs import (
    export_decoded_frame_events_jsonl,
    export_raw_frame_events_jsonl,
    export_transaction_events_jsonl,
)
from modbus_live_scan.protocol.crc import crc_bytes
from modbus_live_scan.storage.migration import migrate_database
from modbus_live_scan.storage.session_repository import SessionRepository


@pytest.fixture
def captured_read():
    connection = sqlite3.connect(":memory:")
    migrate_database(connection)
    project = connection.execute(
        "INSERT INTO projects(name, created_at, updated_at) VALUES ('Replay', 'now', 'now')"
    ).lastrowid
    profile = connection.execute(
        "INSERT INTO serial_profiles(name, baud_rate, data_bits, parity, stop_bits, is_default) "
        "VALUES ('9600 8E1', 9600, 8, 'E', 1, 1)"
    ).lastrowid
    connection.commit()
    ticks = iter([0.0, 0.05, 0.1, 0.2, 0.3])
    service = LiveCaptureService(
        database=connection,
        project_id=project,
        serial_profile_id=profile,
        serial=_FakeSerial(),
        clock=lambda: next(ticks, 0.3),
    )
    service.start()
    service.process_available()
    result = service.stop()
    connection.commit()
    repository = SessionRepository(connection)
    session = repository.list_capture_sessions(project)[0]
    assert repository.list_transactions(session.id)[0].status == "confirmed"
    try:
        yield repository, project, session.id, result.slave_maps[0x11]
    finally:
        connection.close()


@pytest.mark.parametrize(
    "exporter", [export_raw_frame_events_jsonl, export_decoded_frame_events_jsonl]
)
def test_own_frame_export_rebuilds_confirmed_read_map(captured_read, exporter):
    repository, project_id, session_id, original = captured_read
    exported = exporter(repository, project_id=project_id, session_id=session_id)

    replayed = replay_to_slave_map(exported, slave_address=0x11)

    assert replayed.cells
    assert [
        (cell.table, cell.address, cell.raw_value, cell.confidence) for cell in replayed.cells
    ] == [(cell.table, cell.address, cell.raw_value, cell.confidence) for cell in original.cells]


def test_own_transaction_only_export_reports_missing_values(captured_read):
    repository, project_id, session_id, _ = captured_read
    exported = export_transaction_events_jsonl(
        repository, project_id=project_id, session_id=session_id
    )

    with pytest.raises(ValueError, match="Transaction-only.*no values.*raw.*decoded"):
        replay_to_slave_map(exported, slave_address=0x11)


@pytest.mark.parametrize(
    "exporter", [export_raw_frame_events_jsonl, export_decoded_frame_events_jsonl]
)
def test_frame_exports_do_not_pair_across_sessions(captured_read, exporter):
    repository, project_id, session_id, _ = captured_read
    records = [
        json.loads(line)
        for line in exporter(repository, project_id=project_id, session_id=session_id).splitlines()
    ]
    records[1]["session_id"] = session_id + 1

    replayed = replay_to_slave_map(records, slave_address=0x11)

    assert not any(cell.raw_value is not None for cell in replayed.cells)


@pytest.mark.parametrize("defect", ["invalid_crc", "incomplete"])
def test_invalid_or_incomplete_raw_response_does_not_map_values(captured_read, defect):
    repository, project_id, session_id, _ = captured_read
    records = [
        json.loads(line)
        for line in export_raw_frame_events_jsonl(
            repository, project_id=project_id, session_id=session_id
        ).splitlines()
    ]
    response = records[1]
    if defect == "invalid_crc":
        raw = bytes.fromhex(response["raw_hex"])
        response["raw_hex"] = (raw[:-1] + bytes([raw[-1] ^ 1])).hex().upper()
    else:
        response["timing_status"] = "incomplete"

    replayed = replay_to_slave_map(records, slave_address=0x11)

    assert not any(cell.raw_value is not None for cell in replayed.cells)


class _FakeSerial:
    def __init__(self):
        self.reads = [_frame("1103006B0002"), _frame("110304000A0102"), b""]

    def read(self, _size):
        return self.reads.pop(0) if self.reads else b""

    def close(self):
        pass


def _frame(payload_hex):
    payload = bytes.fromhex(payload_hex)
    return payload + crc_bytes(payload)


@pytest.mark.parametrize(
    "payloads, interval",
    [
        (["010600010003", "010600010003"], 0.1),
        (["010100000018", "010103FF0050"], 0.1),
        (["010103FF0050", "020300000001"], 1.5),
    ],
)
def test_c1_raw_export_uses_live_direction_inference(payloads, interval):
    connection, repository, project, session, original = _capture_payloads(
        payloads, interval=interval
    )
    try:
        exported = export_raw_frame_events_jsonl(repository, project_id=project, session_id=session)
        replayed = replay_to_slave_map(exported, slave_address=1)
        assert _map_values(replayed) == _map_values(original)
    finally:
        connection.close()


def _map_values(slave_map):
    return [
        (cell.table, cell.address, cell.raw_value, cell.confidence, cell.status)
        for cell in slave_map.cells
    ]


def _capture_payloads(payloads, *, interval=0.1, timeout=1.0):
    from modbus_live_scan.domain.map import SlaveMap

    connection = sqlite3.connect(":memory:")
    migrate_database(connection)
    project = connection.execute(
        "INSERT INTO projects(name, created_at, updated_at) VALUES ('Replay', 'now', 'now')"
    ).lastrowid
    profile = connection.execute(
        "INSERT INTO serial_profiles(name, baud_rate, data_bits, parity, stop_bits, "
        "is_default, response_timeout_ms) VALUES ('9600 8E1', 9600, 8, 'E', 1, 1, ?)",
        (round(timeout * 1000),),
    ).lastrowid
    connection.commit()

    class TimedSerial:
        now = 0.0
        reads = iter(payloads)

        def read(self, _size):
            payload = next(self.reads, None)
            self.now += interval if payload is not None else 0.02
            return _frame(payload) if payload is not None else b""

        def close(self):
            pass

    serial = TimedSerial()
    service = LiveCaptureService(
        database=connection,
        project_id=project,
        serial_profile_id=profile,
        serial=serial,
        clock=lambda: serial.now,
        timestamp_formatter=lambda value: datetime.fromtimestamp(value, UTC).isoformat(),
        transaction_timeout_seconds=timeout,
    )
    service.start()
    service.process_available()
    result = service.stop()
    connection.commit()
    return (
        connection,
        SessionRepository(connection),
        project,
        result.session_id,
        result.slave_maps.get(1, SlaveMap(slave_address=1)),
    )


@pytest.mark.parametrize(
    "exporter", [export_raw_frame_events_jsonl, export_decoded_frame_events_jsonl]
)
@pytest.mark.parametrize("explicit_timeout", [False, True])
def test_c2_replay_preserves_session_timeout(exporter, explicit_timeout):
    connection, repository, project, session, original = _capture_payloads(
        ["010300000001", "0103020007"], interval=1.5, timeout=3.0
    )
    try:
        exported = exporter(repository, project_id=project, session_id=session)
        records = [json.loads(line) for line in exported.splitlines()]
        kwargs = {}
        if explicit_timeout:
            for record in records:
                record.pop("response_timeout_ms", None)
            kwargs["response_timeout_seconds"] = 3.0
        replayed = replay_to_slave_map(records, slave_address=1, **kwargs)
        assert _map_values(replayed) == _map_values(original)
        if not explicit_timeout:
            assert all(record["response_timeout_ms"] == 3000 for record in records)
    finally:
        connection.close()


def test_c2_decoded_export_preserves_dual_shape_on_timeout():
    connection, repository, project, session, original = _capture_payloads(
        ["010103FF0050", "020300000001"], interval=1.5
    )
    try:
        exported = export_decoded_frame_events_jsonl(
            repository, project_id=project, session_id=session
        )
        replayed = replay_to_slave_map(exported, slave_address=1)
        assert _map_values(replayed) == _map_values(original) == []
    finally:
        connection.close()
