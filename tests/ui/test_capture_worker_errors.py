"""Worker failures preserve durable session state and the last capture counters."""

import itertools
import sqlite3

import pytest

from modbus_live_scan.capture.live_capture import LiveCaptureService
from modbus_live_scan.capture.serial_profiles import DEFAULT_SERIAL_PROFILE
from modbus_live_scan.protocol.crc import crc_bytes
from modbus_live_scan.storage.migration import migrate_database
from modbus_live_scan.ui.capture_runner import CaptureRequest, CaptureWorker


@pytest.mark.parametrize("message", ["database is locked", "database or disk is full"])
@pytest.mark.parametrize("close_fails", [False, True])
def test_process_error_marks_session_error_and_preserves_counters(
    tmp_path, monkeypatch, message, close_fails,
):
    database_path = tmp_path / "capture.sqlite"
    with sqlite3.connect(database_path) as conn:
        migrate_database(conn)
        project_id = conn.execute(
            "INSERT INTO projects(name, created_at, updated_at) VALUES ('test', 't', 't')"
        ).lastrowid
    conn.close()
    serial = _ScriptedSerial([_frame("1103006B0001"), _frame("1103020102"), b""])
    counters_at_failure = []

    def factory(conn, request):
        ticks = itertools.count(step=0.05)
        service = LiveCaptureService(
            database=conn,
            project_id=request.project_id,
            serial=serial,
            profile=request.profile,
            clock=lambda: next(ticks),
        )
        process_available = service.process_available
        calls = 0

        def process(**kwargs):
            nonlocal calls
            calls += 1
            if calls == 4:
                counters_at_failure.append(service.result(include_events=False).counters)
                raise sqlite3.OperationalError(message)
            return process_available(**kwargs)

        monkeypatch.setattr(service, "process_available", process)
        if close_fails:
            def fail_close():
                raise sqlite3.OperationalError("close failed")

            monkeypatch.setattr(service, "close", fail_close)
        return service

    worker = CaptureWorker(
        CaptureRequest(database_path, project_id, "COM7", DEFAULT_SERIAL_PROFILE),
        factory,
        reads_per_cycle=1,
    )
    outcomes = []
    worker.finished.connect(outcomes.append)

    worker.run()

    assert len(outcomes) == 1
    outcome = outcomes[0]
    assert outcome.status == "error"
    assert outcome.message == f"Capture failed: {message}"
    assert outcome.counters == counters_at_failure[0]
    assert outcome.counters.bytes_read == 15
    assert outcome.counters.valid_frames == 2
    assert outcome.counters.transactions == 1
    assert outcome.counters.map_updates == 1
    with sqlite3.connect(database_path) as conn:
        status, ended_at = conn.execute("SELECT status, ended_at FROM capture_sessions").fetchone()
    conn.close()
    assert status == ("capturing" if close_fails else "error")
    assert (ended_at is None) == close_fails
    assert serial.closed == (not close_fails)


def _frame(payload_hex):
    payload = bytes.fromhex(payload_hex)
    return payload + crc_bytes(payload)


class _ScriptedSerial:
    def __init__(self, reads):
        self._reads = list(reads)
        self.closed = False

    def read(self, _size):
        return self._reads.pop(0) if self._reads else b""

    def close(self):
        self.closed = True


def test_persistent_error_while_saving_pending_evidence_still_closes_session_and_port(
    tmp_path, monkeypatch,
):
    database_path = tmp_path / "capture.sqlite"
    with sqlite3.connect(database_path) as conn:
        migrate_database(conn)
        project_id = conn.execute(
            "INSERT INTO projects(name, created_at, updated_at) VALUES ('test', 't', 't')"
        ).lastrowid
    conn.close()
    request = _frame("1103006B0001")
    serial = _ScriptedSerial([request, _frame("1103020102"), request, b""])

    def factory(conn, capture_request):
        ticks = itertools.count(step=0.05)
        service = LiveCaptureService(
            database=conn,
            project_id=capture_request.project_id,
            serial=serial,
            profile=capture_request.profile,
            clock=lambda: next(ticks),
        )
        process_available = service.process_available
        calls = 0

        def process(**kwargs):
            nonlocal calls
            calls += 1
            if calls == 4:
                # The disk stays full: the timeout for the pending request cannot be saved.
                def disk_full(*_args, **_kwargs):
                    raise sqlite3.OperationalError("database or disk is full")

                monkeypatch.setattr(service._session_repo, "insert_transaction", disk_full)
                raise sqlite3.OperationalError("database or disk is full")
            return process_available(**kwargs)

        monkeypatch.setattr(service, "process_available", process)
        return service

    worker = CaptureWorker(
        CaptureRequest(database_path, project_id, "COM7", DEFAULT_SERIAL_PROFILE),
        factory,
        reads_per_cycle=1,
    )
    outcomes = []
    worker.finished.connect(outcomes.append)

    worker.run()

    with sqlite3.connect(database_path) as conn:
        status, ended_at = conn.execute("SELECT status, ended_at FROM capture_sessions").fetchone()
    conn.close()
    assert (outcomes[0].status, status, ended_at is not None, serial.closed) == (
        "error",
        "error",
        True,
        True,
    )
