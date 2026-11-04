"""Field-flow regressions for live capture found in the 2026-11-04 review round."""

import json
import re
import sqlite3

from modbus_live_scan.capture.live_capture import LiveCaptureService
from modbus_live_scan.domain.map import MapTable
from modbus_live_scan.export.jsonl_logs import export_map_update_events_jsonl
from modbus_live_scan.protocol.crc import crc_bytes
from modbus_live_scan.storage.map_repository import FormatRuleRecord, MapRepository
from modbus_live_scan.storage.migration import migrate_database
from modbus_live_scan.storage.session_repository import SessionRepository

_READ_REQUEST = "1103006B0001"
_READ_RESPONSE = "1103020102"


def test_oversized_bit_response_does_not_write_a_map_value():
    conn, project_id, profile_id = _migrated_connection()
    try:
        result = _capture(
            conn, project_id, profile_id, [_frame("110100000001"), _frame("1101020100")]
        )
        assert result.counters.valid_frames == 2
        assert {tx.status for tx in result.transactions} == {"orphan_response", "timeout"}
        cell = result.slave_maps[0x11].get_cell(MapTable.COILS, 0)
        assert cell.raw_value is None
        stored_values = conn.execute(
            "SELECT count(*) FROM map_cells WHERE raw_value IS NOT NULL"
        ).fetchone()
        assert stored_values == (0,)
    finally:
        conn.close()


def test_later_sessions_keep_stored_value_and_format_rule_of_existing_cell():
    conn, project_id, profile_id = _migrated_connection()
    try:
        _capture(conn, project_id, profile_id, [_frame(_READ_REQUEST), _frame(_READ_RESPONSE)])
        map_repo = MapRepository(conn)
        slave_map = map_repo.get_slave_map(project_id=project_id, slave_address=0x11)
        cell = map_repo.list_map_cells(slave_map.id)[0]
        rule = map_repo.create_format_rule(
            FormatRuleRecord(
                id=0,
                project_id=project_id,
                scope_type="cell",
                scope_ref="slave=17;table=holding_registers;address=107",
                display_mode="hexadecimal",
                width_bits=16,
                byte_order=None,
                word_order=None,
                scale=None,
                offset=None,
                unit=None,
            )
        )
        conn.execute("UPDATE map_cells SET format_rule_id = ? WHERE id = ?", (rule.id, cell.id))
        conn.commit()

        _capture(conn, project_id, profile_id, [_frame(_READ_REQUEST), _frame(_READ_RESPONSE)])
        after_second = map_repo.list_map_cells(slave_map.id)[0]
        _capture(conn, project_id, profile_id, [_frame(_READ_REQUEST)], stop_at=5.0)
        after_timeout = map_repo.list_map_cells(slave_map.id)[0]

        assert (
            (after_second.raw_value, after_second.format_rule_id),
            (after_timeout.raw_value, after_timeout.format_rule_id),
        ) == ((0x0102, rule.id), (0x0102, rule.id))
    finally:
        conn.close()


def test_request_still_pending_at_stop_is_recorded_as_timeout_transaction():
    conn, project_id, profile_id = _migrated_connection()
    try:
        _capture(conn, project_id, profile_id, [_frame(_READ_REQUEST)], stop_at=0.05)

        session_repo = SessionRepository(conn)
        session = session_repo.list_capture_sessions(project_id)[0]
        transactions = session_repo.list_transactions(session.id)

        assert tuple(tx.status for tx in transactions) == ("timeout",)
    finally:
        conn.close()


def test_confirmed_read_writes_map_update_log_rows_for_jsonl_export():
    conn, project_id, profile_id = _migrated_connection()
    try:
        _capture(conn, project_id, profile_id, [_frame(_READ_REQUEST), _frame(_READ_RESPONSE)])
        session = SessionRepository(conn).list_capture_sessions(project_id)[0]

        lines = export_map_update_events_jsonl(
            conn,
            project_id=project_id,
            session_id=session.id,
        ).splitlines()
        record = json.loads(lines[0])

        assert (
            len(lines),
            record["slave_address"],
            record["table"] if "table" in record else record.get("table_name"),
            record["address"],
            record["raw_value"],
        ) == (1, 0x11, MapTable.HOLDING_REGISTERS.value, 0x006B, 0x0102)
    finally:
        conn.close()


def test_reserved_slave_address_is_logged_but_not_mapped():
    conn, project_id, profile_id = _migrated_connection()
    try:
        result = _capture(
            conn,
            project_id,
            profile_id,
            [_frame("FA03000A0001"), _frame("FA0302002A")],
        )

        assert (
            result.counters.transactions,
            dict(result.slave_maps),
            MapRepository(conn).get_slave_map(project_id=project_id, slave_address=0xFA),
        ) == (1, {}, None)
    finally:
        conn.close()


def test_default_timestamps_are_iso8601_utc_and_keep_frame_order():
    conn, project_id, profile_id = _migrated_connection()
    try:
        service = LiveCaptureService(
            database=conn,
            project_id=project_id,
            serial_profile_id=profile_id,
            serial=_FakeSerial([_frame(_READ_REQUEST), _frame(_READ_RESPONSE), b""]),
            clock=_ManualClock([99999.99, 99999.99, 100000.01, 100001.0]),
        )
        service.start()
        service.process_available()
        service.stop()

        session = SessionRepository(conn).list_capture_sessions(project_id)[0]
        frames = SessionRepository(conn).list_raw_frame_events(session.id)
        iso = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{6}Z$")

        assert (
            tuple(frame.raw_hex for frame in frames),
            all(iso.match(frame.timestamp_start) for frame in frames),
            bool(iso.match(session.started_at)),
        ) == (
            (_frame(_READ_REQUEST).hex().upper(), _frame(_READ_RESPONSE).hex().upper()),
            True,
            True,
        )
    finally:
        conn.close()


def test_request_and_response_delivered_in_one_read_are_split_by_crc():
    conn, project_id, profile_id = _migrated_connection()
    try:
        result = _capture(
            conn,
            project_id,
            profile_id,
            [_frame(_READ_REQUEST) + _frame(_READ_RESPONSE)],
        )

        assert (
            result.counters.valid_frames,
            result.counters.invalid_frames,
            result.counters.transactions,
            result.slave_maps[0x11].get_cell(MapTable.HOLDING_REGISTERS, 0x006B).raw_value.value,
        ) == (2, 0, 1, 0x0102)
    finally:
        conn.close()


def test_serial_read_error_ends_session_with_error_status():
    conn, project_id, profile_id = _migrated_connection()
    try:
        service = LiveCaptureService(
            database=conn,
            project_id=project_id,
            serial_profile_id=profile_id,
            serial=_FailingSerial(),
            clock=_ManualClock([0.0, 0.1, 0.2]),
            timestamp_formatter=_timestamp,
        )
        service.start()
        service.process_available(max_reads=1)
        result = service.stop()

        session = SessionRepository(conn).list_capture_sessions(project_id)[0]
        assert (result.status, session.status) == ("error", "error")
    finally:
        conn.close()


def _capture(conn, project_id, profile_id, reads, *, stop_at=1.0):
    ticks = [0.0] + [0.05 * (index + 1) for index in range(len(reads))] + [stop_at]
    service = LiveCaptureService(
        database=conn,
        project_id=project_id,
        serial_profile_id=profile_id,
        serial=_FakeSerial([*reads, b""]),
        clock=_ManualClock(ticks),
        timestamp_formatter=_timestamp,
        transaction_timeout_seconds=1.0,
    )
    service.start()
    service.process_available()
    result = service.stop()
    conn.commit()
    return result


class _ManualClock:
    def __init__(self, ticks):
        self._ticks = list(ticks)

    def __call__(self):
        if len(self._ticks) == 1:
            return self._ticks[0]
        return self._ticks.pop(0)


class _FakeSerial:
    def __init__(self, reads):
        self._reads = list(reads)

    def read(self, _size):
        if not self._reads:
            return b""
        return self._reads.pop(0)

    def close(self):
        pass


class _FailingSerial:
    def read(self, _size):
        raise OSError("device disconnected")

    def close(self):
        pass


def _migrated_connection():
    conn = sqlite3.connect(":memory:")
    conn.execute("PRAGMA foreign_keys = ON")
    migrate_database(conn)
    project_id = conn.execute(
        """
        insert into projects(name, created_at, updated_at)
        values ('Plant checkout', '2026-11-04T00:00:00.000Z', '2026-11-04T00:00:00.000Z')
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


def _frame(payload_before_crc_hex):
    payload_before_crc = bytes.fromhex(payload_before_crc_hex)
    return payload_before_crc + crc_bytes(payload_before_crc)


def _timestamp(value):
    return f"T+{value:09.3f}"


def test_quiet_line_after_a_response_completes_the_frame_without_waiting_for_stop():
    conn, project_id, profile_id = _migrated_connection()
    try:
        service = LiveCaptureService(
            database=conn,
            project_id=project_id,
            serial_profile_id=profile_id,
            serial=_FakeSerial([_frame(_READ_REQUEST), _frame(_READ_RESPONSE), b""]),
            clock=_ManualClock([0.0, 0.010, 0.060, 0.200]),
            timestamp_formatter=_timestamp,
        )
        service.start()
        during = service.process_available()
        service.stop()

        assert (during.counters.valid_frames, during.counters.transactions) == (2, 1)
    finally:
        conn.close()


def test_long_response_delivered_across_several_reads_is_one_valid_frame():
    # 9600 8E1: 11 bits per character. A 125-register response is 255 bytes and lasts
    # about 292 ms, so a real port hands it over in several reads. Each read returns
    # just after its last byte arrived; the timestamps are those return times.
    char_time = 11 / 9600
    conn, project_id, profile_id = _migrated_connection()
    request = _frame("11030000007D")
    response = _frame("1103FA" + "0102" * 125)
    chunks = [response[:85], response[85:170], response[170:]]
    request_done = len(request) * char_time
    response_start = request_done + 0.020
    ticks = [0.0, request_done]
    sent = 0
    for chunk in chunks:
        sent += len(chunk)
        ticks.append(response_start + sent * char_time)
    ticks.append(ticks[-1] + 0.5)
    try:
        service = LiveCaptureService(
            database=conn,
            project_id=project_id,
            serial_profile_id=profile_id,
            serial=_FakeSerial([request, *chunks, b""]),
            clock=_ManualClock(ticks),
            timestamp_formatter=_timestamp,
        )
        service.start()
        service.process_available()
        result = service.stop()

        assert (
            result.counters.valid_frames,
            result.counters.invalid_frames,
            result.counters.transactions,
            result.counters.map_cells,
        ) == (2, 0, 1, 125)
    finally:
        conn.close()


def test_same_session_unanswered_request_keeps_confirmed_value_provenance():
    conn, project_id, profile_id = _migrated_connection()
    try:
        service = LiveCaptureService(
            database=conn,
            project_id=project_id,
            serial_profile_id=profile_id,
            serial=_FakeSerial([
                _frame(_READ_REQUEST), _frame(_READ_RESPONSE), b"", _frame(_READ_REQUEST),
            ]),
            clock=_ManualClock([index * 0.05 for index in range(20)]),
            timestamp_formatter=_timestamp,
        )
        service.start()
        confirmed_result = service.process_available(max_reads=3)
        confirmed = confirmed_result.slave_maps[0x11].get_cell(MapTable.HOLDING_REGISTERS, 107)
        assert confirmed.raw_value.value == 258
        service.process_available(max_reads=1)
        stopped = service.stop()
        conn.commit()

        assert stopped.slave_maps[0x11].get_cell(MapTable.HOLDING_REGISTERS, 107) == confirmed
        repo = MapRepository(conn)
        slave_map = repo.get_slave_map(project_id=project_id, slave_address=0x11)
        stored = repo.list_map_cells(slave_map.id)[0]
        assert (stored.raw_value, stored.confidence, stored.last_seen) == (
            258, "confirmed", confirmed.last_seen_at,
        )
        response = SessionRepository(conn).list_raw_frame_events(stopped.session_id)[1]
        assert stored.source_frame_id == response.id
    finally:
        conn.close()


def test_unanswered_request_keeps_the_provenance_of_a_stored_confirmed_value():
    conn, project_id, profile_id = _migrated_connection()
    try:
        _capture(conn, project_id, profile_id, [_frame(_READ_REQUEST), _frame(_READ_RESPONSE)])
        map_repo = MapRepository(conn)
        slave_map = map_repo.get_slave_map(project_id=project_id, slave_address=0x11)
        confirmed = map_repo.list_map_cells(slave_map.id)[0]

        _capture(conn, project_id, profile_id, [_frame(_READ_REQUEST)], stop_at=0.06)
        after_stop = map_repo.list_map_cells(slave_map.id)[0]

        assert (
            after_stop.raw_value,
            after_stop.confidence,
            after_stop.source_frame_id,
            after_stop.last_seen,
        ) == (
            confirmed.raw_value,
            "confirmed",
            confirmed.source_frame_id,
            confirmed.last_seen,
        )
    finally:
        conn.close()


def test_streaming_capture_keeps_no_per_session_event_history_in_memory():
    conn, project_id, profile_id = _migrated_connection()
    reads = [_frame(_READ_REQUEST), _frame(_READ_RESPONSE)] * 50
    try:
        service = LiveCaptureService(
            database=conn,
            project_id=project_id,
            serial_profile_id=profile_id,
            serial=_FakeSerial([*reads, b""]),
            clock=_ManualClock([0.0] + [0.05 * (i + 1) for i in range(len(reads))] + [9.0]),
            timestamp_formatter=_timestamp,
            retain_events=False,
        )
        service.start()
        during = service.process_available()
        first_drain = service.drain_raw_frames()
        second_drain = service.drain_raw_frames()
        result = service.stop()

        assert (
            during.counters.raw_frames,
            during.counters.transactions,
            len(first_drain),
            len(second_drain),
            result.raw_frames,
            result.decoded_frames,
            result.transactions,
            len(service._decodes_by_frame_id),
        ) == (100, 50, 100, 0, (), (), (), 0)
    finally:
        conn.close()


def test_real_port_read_delay_does_not_break_a_long_response_at_19200():
    # 19200 8E1: t1.5 is 0.86 ms, but a read that ends on the inter-byte timeout
    # returns at least 1 ms after its last byte, plus scheduling latency.
    from modbus_live_scan.capture.serial_profiles import SerialProfile
    from modbus_live_scan.ui.capture_runner import REAL_PORT_TIMING_TOLERANCE_SECONDS

    profile = SerialProfile(name="19200", baud_rate=19200, data_bits=8, parity="E", stop_bits=1.0)
    char_time = 11 / 19200
    read_delay = 0.0015
    conn, project_id, profile_id = _migrated_connection()
    request = _frame("11030000007D")
    response = _frame("1103FA" + "0102" * 125)
    request_done = len(request) * char_time
    response_start = request_done + 0.010
    first_read = response_start + 174 * char_time
    second_read = first_read + 81 * char_time + read_delay
    try:
        service = LiveCaptureService(
            database=conn,
            project_id=project_id,
            serial_profile_id=profile_id,
            serial=_FakeSerial([request, response[:174], response[174:], b""]),
            clock=_ManualClock(
                [0.0, request_done + read_delay, first_read, second_read, second_read + 0.5]
            ),
            timestamp_formatter=_timestamp,
            profile=profile,
            timing_tolerance_seconds=REAL_PORT_TIMING_TOLERANCE_SECONDS,
        )
        service.start()
        service.process_available()
        result = service.stop()

        assert (
            result.counters.valid_frames,
            result.counters.invalid_frames,
            result.counters.transactions,
            result.counters.map_cells,
        ) == (2, 0, 1, 125)
    finally:
        conn.close()


def test_request_and_long_response_in_one_read_beyond_256_bytes_are_both_kept():
    conn, project_id, profile_id = _migrated_connection()
    merged = _frame("11030000007D") + _frame("1103FA" + "0102" * 125)
    try:
        result = _capture(conn, project_id, profile_id, [merged])

        assert (
            len(merged),
            result.counters.valid_frames,
            result.counters.invalid_frames,
            result.counters.map_cells,
        ) == (263, 2, 0, 125)
    finally:
        conn.close()


def test_exception_after_a_stored_value_is_visible_as_an_error_cell():
    from modbus_live_scan.domain.map import MapCellStatus
    from modbus_live_scan.storage.map_snapshot import load_project_slave_maps

    conn, project_id, profile_id = _migrated_connection()
    try:
        _capture(conn, project_id, profile_id, [_frame(_READ_REQUEST), _frame(_READ_RESPONSE)])
        _capture(conn, project_id, profile_id, [_frame(_READ_REQUEST), _frame("118302")])

        stored = load_project_slave_maps(conn, project_id=project_id)[0].get_cell(
            MapTable.HOLDING_REGISTERS,
            0x006B,
        )
        assert (stored.raw_value.value, stored.confidence.value, stored.status) == (
            0x0102,
            "invalid",
            MapCellStatus.ERROR,
        )
    finally:
        conn.close()


def test_capture_session_records_the_serial_settings_actually_used():
    from pathlib import Path

    from modbus_live_scan.capture.serial_profiles import SerialProfile
    from modbus_live_scan.ui.capture_runner import CaptureRequest, default_capture_service

    conn, project_id, _profile_id = _migrated_connection()
    profile = SerialProfile(
        name="COM7 38400 8N2",
        baud_rate=38400,
        data_bits=8,
        parity="N",
        stop_bits=2.0,
    )
    try:
        service = default_capture_service(
            conn,
            CaptureRequest(
                database_path=Path("unused.sqlite"),
                project_id=project_id,
                port="COM7",
                profile=profile,
            ),
        )
        session = SessionRepository(conn).create_capture_session(
            project_id=project_id,
            serial_profile_id=service._serial_profile_id,
            started_at="t",
            status="capturing",
        )
        row = conn.execute(
            """
            SELECT baud_rate, data_bits, parity, stop_bits
            FROM serial_profiles
            WHERE id = (SELECT serial_profile_id FROM capture_sessions WHERE id = ?)
            """,
            (session.id,),
        ).fetchone()

        assert row == (38400, 8, "N", 2.0)
    finally:
        conn.close()
