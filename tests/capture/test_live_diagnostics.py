import ast
import inspect
import sqlite3

from modbus_live_scan.capture import live_diagnostics
from modbus_live_scan.capture.live_capture import LiveCaptureCounters, LiveCaptureResult
from modbus_live_scan.capture.live_diagnostics import (
    CounterRow,
    LiveDiagnosticRow,
    build_live_diagnostics,
)
from modbus_live_scan.capture.serial_worker import SerialWorkerDiagnostic
from modbus_live_scan.storage.migration import migrate_database
from modbus_live_scan.storage.session_repository import (
    RawFrameEventRecord,
    SessionRepository,
    TransactionRecord,
)


def test_serial_worker_diagnostics_become_actionable_rows():
    result = _result()

    summary = build_live_diagnostics(
        result,
        serial_diagnostics=(
            SerialWorkerDiagnostic(
                timestamp_monotonic_seconds=1.25,
                phase="read",
                message="read failed",
                error_type="RuntimeError",
            ),
            SerialWorkerDiagnostic(
                timestamp_monotonic_seconds=2.5,
                phase="open",
                message="COM7 missing",
                error_type="OSError",
            ),
        ),
    )

    assert summary.diagnostics == (
        LiveDiagnosticRow(
            display_text="Serial read error: RuntimeError - read failed",
            status_text="serial_read_error",
            severity="error",
            semantic_marker="status:error",
            evidence_ref="serial:read",
        ),
        LiveDiagnosticRow(
            display_text="Serial open error: OSError - COM7 missing",
            status_text="serial_open_error",
            severity="error",
            semantic_marker="status:error",
            evidence_ref="serial:open",
        ),
    )


def test_live_capture_counters_are_compact_status_rows():
    result = _result(
        counters=LiveCaptureCounters(
            bytes_read=17,
            raw_frames=3,
            valid_frames=2,
            invalid_frames=1,
            decoded_frames=2,
            transactions=1,
            map_updates=2,
            map_cells=2,
        )
    )

    summary = build_live_diagnostics(result)

    assert summary.counters == (
        CounterRow(
            label="Bytes",
            value=17,
            display_text="17 bytes",
            status_text="bytes_read",
            severity="info",
            semantic_marker="status:info",
            evidence_ref="capture:counters",
        ),
        CounterRow(
            label="Valid frames",
            value=2,
            display_text="2 valid frames",
            status_text="valid_frames",
            severity="success",
            semantic_marker="status:success",
            evidence_ref="capture:counters",
        ),
        CounterRow(
            label="Invalid frames",
            value=1,
            display_text="1 invalid frame",
            status_text="invalid_frames",
            severity="error",
            semantic_marker="status:error",
            evidence_ref="capture:counters",
        ),
        CounterRow(
            label="Transactions",
            value=1,
            display_text="1 transaction",
            status_text="transactions",
            severity="info",
            semantic_marker="status:info",
            evidence_ref="capture:counters",
        ),
        CounterRow(
            label="Map updates",
            value=2,
            display_text="2 map updates",
            status_text="map_updates",
            severity="success",
            semantic_marker="status:success",
            evidence_ref="capture:counters",
        ),
    )


def test_stored_crc_and_timing_errors_become_frame_diagnostic_rows():
    conn, session_id = _migrated_session()
    try:
        repo = SessionRepository(conn)
        _raw_frame(repo, session_id, "1103006B0002C69B", "complete", "valid")
        _raw_frame(repo, session_id, "1103006B0002FFFF", "complete", "crc_error")
        _raw_frame(repo, session_id, "110304000A010265F8", "incomplete", "valid")

        summary = build_live_diagnostics(
            _result(session_id=session_id),
            session_repository=repo,
            session_id=session_id,
        )

        assert summary.diagnostics == (
            LiveDiagnosticRow(
                display_text=(
                    "Frame 2 CRC error: crc_error; timing complete; raw 1103006B0002FFFF"
                ),
                status_text="frame_crc_error",
                severity="error",
                semantic_marker="status:error",
                evidence_ref="frame:2",
            ),
            LiveDiagnosticRow(
                display_text=(
                    "Frame 3 timing warning: incomplete; CRC valid; raw 110304000A010265F8"
                ),
                status_text="frame_timing_error",
                severity="warning",
                semantic_marker="status:warning",
                evidence_ref="frame:3",
            ),
        )
    finally:
        conn.close()


def test_transaction_warning_error_states_exclude_confirmed_traffic():
    conn, session_id = _migrated_session()
    try:
        repo = SessionRepository(conn)
        request = _raw_frame(repo, session_id, "1103006B0002C69B", "complete", "valid")
        response = _raw_frame(repo, session_id, "110304000A010265F8", "complete", "valid")
        _transaction(repo, session_id, request.id, response.id, "confirmed", "confirmed")
        _transaction(repo, session_id, request.id, None, "timeout", "unpaired")
        _transaction(repo, session_id, None, response.id, "orphan_response", "unpaired")
        _transaction(repo, session_id, request.id, response.id, "exception", "invalid")
        _transaction(repo, session_id, request.id, None, "ambiguous", "inferred")

        summary = build_live_diagnostics(
            _result(session_id=session_id),
            session_repository=repo,
            session_id=session_id,
        )

        assert tuple(
            (row.status_text, row.severity, row.semantic_marker, row.evidence_ref)
            for row in summary.diagnostics
        ) == (
            ("transaction_timeout", "warning", "status:warning", "transaction:2"),
            (
                "transaction_orphan_response",
                "warning",
                "status:warning",
                "transaction:3",
            ),
            ("transaction_exception", "error", "status:error", "transaction:4"),
            ("transaction_ambiguous", "warning", "status:warning", "transaction:5"),
        )
    finally:
        conn.close()


def test_valid_traffic_invalid_frames_and_diagnostics_coexist_in_one_summary():
    raw_frames = (
        RawFrameEventRecord(
            id=1,
            session_id=1,
            timestamp_start="T+0.000",
            timestamp_end="T+0.010",
            raw_hex="1103006B0002C69B",
            length=8,
            timing_status="complete",
            crc_status="valid",
        ),
        RawFrameEventRecord(
            id=2,
            session_id=1,
            timestamp_start="T+0.020",
            timestamp_end="T+0.030",
            raw_hex="1103006B0002FFFF",
            length=8,
            timing_status="complete",
            crc_status="crc_error",
        ),
    )
    transactions = (
        TransactionRecord(
            id=1,
            session_id=1,
            slave_address=17,
            function_code=3,
            request_frame_id=1,
            response_frame_id=2,
            status="confirmed",
            confidence="confirmed",
            table_name="holding_registers",
            start_address=107,
            quantity=1,
            exception_code=None,
        ),
        TransactionRecord(
            id=2,
            session_id=1,
            slave_address=17,
            function_code=3,
            request_frame_id=1,
            response_frame_id=None,
            status="timeout",
            confidence="unpaired",
            table_name="holding_registers",
            start_address=108,
            quantity=1,
            exception_code=None,
        ),
    )
    result = _result(
        counters=LiveCaptureCounters(
            bytes_read=17,
            raw_frames=2,
            valid_frames=1,
            invalid_frames=1,
            decoded_frames=1,
            transactions=2,
            map_updates=1,
            map_cells=1,
        ),
        raw_frames=raw_frames,
        transactions=transactions,
    )

    summary = build_live_diagnostics(result)

    assert (
        summary.status_text,
        summary.semantic_marker,
        tuple(row.status_text for row in summary.counters),
        tuple(row.evidence_ref for row in summary.diagnostics),
    ) == (
        "live_capture_error",
        "status:error",
        (
            "bytes_read",
            "valid_frames",
            "invalid_frames",
            "transactions",
            "map_updates",
        ),
        ("frame:2", "transaction:2"),
    )


def test_live_diagnostics_import_boundary_has_no_ui_serial_or_tx_surface():
    tree = ast.parse(inspect.getsource(live_diagnostics))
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
    public_names = {name.lower() for name in live_diagnostics.__all__}
    source = inspect.getsource(live_diagnostics)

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
        "filedialog" in source.lower(),
        any(
            blocked in name
            for blocked in ("tx", "write", "transmit", "send")
            for name in public_names
        ),
    ) == (True, True, False, False)


def _result(
    *,
    counters: LiveCaptureCounters | None = None,
    session_id: int | None = None,
    raw_frames: tuple[RawFrameEventRecord, ...] = (),
    transactions: tuple[TransactionRecord, ...] = (),
) -> LiveCaptureResult:
    return LiveCaptureResult(
        session_id=session_id,
        status="stopped",
        counters=counters or LiveCaptureCounters(),
        slave_maps={},
        raw_frames=raw_frames,
        transactions=transactions,
    )


def _migrated_session() -> tuple[sqlite3.Connection, int]:
    conn = sqlite3.connect(":memory:")
    conn.execute("PRAGMA foreign_keys = ON")
    migrate_database(conn)
    project_id = conn.execute(
        """
        INSERT INTO projects(name, created_at, updated_at)
        VALUES ('Plant checkout', '2026-06-03T00:00:00.000Z', '2026-06-03T00:00:00.000Z')
        """
    ).lastrowid
    profile_id = conn.execute(
        """
        INSERT INTO serial_profiles(name, baud_rate, data_bits, parity, stop_bits, is_default)
        VALUES ('COM3 9600 8E1', 9600, 8, 'E', 1, 1)
        """
    ).lastrowid
    conn.commit()
    session = SessionRepository(conn).create_capture_session(
        project_id=project_id,
        serial_profile_id=profile_id,
        started_at="2026-06-03T00:00:00.000Z",
        status="capturing",
    )
    return conn, session.id


def _raw_frame(
    repo: SessionRepository,
    session_id: int,
    raw_hex: str,
    timing_status: str,
    crc_status: str,
) -> RawFrameEventRecord:
    return repo.insert_raw_frame_event(
        RawFrameEventRecord(
            id=0,
            session_id=session_id,
            timestamp_start=f"T+{session_id}.000",
            timestamp_end=f"T+{session_id}.010",
            raw_hex=raw_hex,
            length=len(bytes.fromhex(raw_hex)),
            timing_status=timing_status,
            crc_status=crc_status,
        )
    )


def _transaction(
    repo: SessionRepository,
    session_id: int,
    request_frame_id: int | None,
    response_frame_id: int | None,
    status: str,
    confidence: str,
) -> TransactionRecord:
    return repo.insert_transaction(
        TransactionRecord(
            id=0,
            session_id=session_id,
            slave_address=17,
            function_code=3,
            request_frame_id=request_frame_id,
            response_frame_id=response_frame_id,
            status=status,
            confidence=confidence,
            table_name="holding_registers",
            start_address=107,
            quantity=1,
            exception_code=2 if status == "exception" else None,
        )
    )
