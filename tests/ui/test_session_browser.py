import ast
import inspect
import sqlite3
from dataclasses import dataclass

from modbus_live_scan.domain.map import MapConfidence, MapTable
from modbus_live_scan.storage.map_repository import MapCellRecord, MapRepository
from modbus_live_scan.storage.migration import migrate_database
from modbus_live_scan.storage.session_repository import (
    DecodedFrameRecord,
    RawFrameEventRecord,
    SessionRepository,
    TransactionRecord,
)
from modbus_live_scan.ui import session_browser_model
from modbus_live_scan.ui.session_browser_model import (
    SessionBrowserService,
    SessionEvidenceCounts,
)


def test_sessions_list_with_stable_labels_status_timestamps_and_evidence_counts():
    conn, ids = _migrated_workspace()
    try:
        state = _service(conn).list_sessions(project_id=ids.project_id)

        assert (
            state.status_text,
            state.semantic_marker,
            tuple(
                (
                    row.session_id,
                    row.label,
                    row.status_text,
                    row.semantic_marker,
                    row.started_at,
                    row.ended_at,
                    row.evidence_counts,
                    row.evidence_ref,
                    row.is_selectable,
                )
                for row in state.rows
            ),
        ) == (
            "3 capture sessions found.",
            "status:success",
            (
                (
                    ids.session_one_id,
                    f"Session {ids.session_one_id}",
                    "Closed session: stopped",
                    "status:success",
                    "2026-06-03T00:00:00.000Z",
                    "2026-06-03T00:00:00.500Z",
                    SessionEvidenceCounts(
                        raw_frames=2,
                        decoded_frames=1,
                        transactions=1,
                        map_updates=1,
                    ),
                    f"session:{ids.session_one_id}",
                    True,
                ),
                (
                    ids.session_two_id,
                    f"Session {ids.session_two_id}",
                    "Closed session: stopped",
                    "status:success",
                    "2026-06-03T00:01:00.000Z",
                    "2026-06-03T00:01:00.250Z",
                    SessionEvidenceCounts(
                        raw_frames=1,
                        decoded_frames=0,
                        transactions=0,
                        map_updates=0,
                    ),
                    f"session:{ids.session_two_id}",
                    True,
                ),
                (
                    ids.open_session_id,
                    f"Session {ids.open_session_id}",
                    "Open session: capturing; replay inspection unavailable until stop.",
                    "status:warning",
                    "2026-06-03T00:02:00.000Z",
                    None,
                    SessionEvidenceCounts(
                        raw_frames=0,
                        decoded_frames=0,
                        transactions=0,
                        map_updates=0,
                    ),
                    f"session:{ids.open_session_id}",
                    False,
                ),
            ),
        )
    finally:
        conn.close()


def test_selecting_session_exposes_evidence_refs_and_current_map_comparison():
    conn, ids = _migrated_workspace()
    try:
        selection = _service(conn).select_session(
            project_id=ids.project_id,
            session_id=ids.session_one_id,
        )

        assert (
            selection.status_text,
            selection.semantic_marker,
            tuple(
                (
                    ref.ref,
                    ref.evidence_type,
                    ref.record_id,
                    ref.label,
                    ref.status_text,
                )
                for ref in selection.evidence_refs
            ),
            selection.map_comparison.latest_project_cells,
            selection.map_comparison.selected_session_cells,
            selection.map_comparison.delta_cells,
            selection.map_comparison.status_text,
            selection.map_comparison.semantic_marker,
        ) == (
            f"Replay evidence ready for Session {ids.session_one_id}.",
            "status:success",
            (
                (
                    f"session:{ids.session_one_id}",
                    "session",
                    ids.session_one_id,
                    f"Session {ids.session_one_id}",
                    "Session metadata",
                ),
                (
                    f"raw:{ids.request_frame_id}",
                    "raw",
                    ids.request_frame_id,
                    f"Raw frame {ids.request_frame_id}",
                    "CRC valid; timing complete",
                ),
                (
                    f"raw:{ids.response_frame_id}",
                    "raw",
                    ids.response_frame_id,
                    f"Raw frame {ids.response_frame_id}",
                    "CRC valid; timing complete",
                ),
                (
                    f"decoded:{ids.decoded_frame_id}",
                    "decoded",
                    ids.decoded_frame_id,
                    f"Decoded frame {ids.decoded_frame_id}",
                    "Decode valid; slave 17; function 3",
                ),
                (
                    f"transaction:{ids.transaction_id}",
                    "transaction",
                    ids.transaction_id,
                    f"Transaction {ids.transaction_id}",
                    "confirmed; confidence confirmed",
                ),
                (
                    f"map_update:{ids.map_update_id}",
                    "map_update",
                    ids.map_update_id,
                    f"Map update {ids.map_update_id}",
                    "Map update evidence",
                ),
            ),
            3,
            2,
            1,
            "Selected session accounts for 2 of 3 current map cells.",
            "status:success",
        )
    finally:
        conn.close()


def test_empty_projects_and_open_sessions_have_explicit_text_statuses():
    conn, ids = _migrated_workspace()
    try:
        service = _service(conn)
        empty_state = service.list_sessions(project_id=ids.empty_project_id)
        open_row = service.list_sessions(project_id=ids.project_id).rows[-1]
        open_selection = service.select_session(
            project_id=ids.project_id,
            session_id=ids.open_session_id,
        )

        assert (
            empty_state.status_text,
            empty_state.semantic_marker,
            empty_state.rows,
            open_row.status_text,
            open_row.semantic_marker,
            open_row.is_selectable,
            open_selection.status_text,
            open_selection.semantic_marker,
            open_selection.evidence_refs,
        ) == (
            "No capture sessions found.",
            "status:empty",
            (),
            "Open session: capturing; replay inspection unavailable until stop.",
            "status:warning",
            False,
            "Open session: capturing; stop capture before replay inspection.",
            "status:warning",
            (),
        )
    finally:
        conn.close()


def test_session_browser_import_boundary_excludes_serial_hardware_and_tx_api_names():
    imported_modules = _imported_modules(session_browser_model)
    imported_roots = {module.split(".", maxsplit=1)[0] for module in imported_modules}
    public_names = _public_api_names(session_browser_model)

    assert (
        imported_roots.isdisjoint(
            {"serial", "pyserial", "PySide6", "threading", "concurrent"}
        ),
        not any(module.startswith("modbus_live_scan.capture") for module in imported_modules),
        not any(module.startswith("modbus_live_scan.protocol") for module in imported_modules),
        not any(module.startswith("modbus_live_scan.export") for module in imported_modules),
        not any(
            token in name.lower()
            for token in ("tx", "write", "transmit", "send")
            for name in public_names
        ),
    ) == (True, True, True, True, True)


@dataclass(frozen=True, slots=True)
class _WorkspaceIds:
    project_id: int
    empty_project_id: int
    session_one_id: int
    session_two_id: int
    open_session_id: int
    request_frame_id: int
    response_frame_id: int
    decoded_frame_id: int
    transaction_id: int
    map_update_id: int


def _service(conn: sqlite3.Connection) -> SessionBrowserService:
    return SessionBrowserService(
        map_repository=MapRepository(conn),
        session_repository=SessionRepository(conn),
        connection=conn,
    )


def _imported_modules(module) -> set[str]:
    tree = ast.parse(inspect.getsource(module))
    imported_modules = {
        alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
    }
    imported_modules.update(
        node.module
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module is not None
    )
    return imported_modules


def _public_api_names(module) -> set[str]:
    names: set[str] = set()
    for name, value in inspect.getmembers(module):
        if name.startswith("_"):
            continue
        if inspect.isclass(value) and value.__module__ == module.__name__:
            names.add(name)
            names.update(
                member_name
                for member_name, _member in inspect.getmembers(value)
                if not member_name.startswith("_")
            )
        elif inspect.isfunction(value) and value.__module__ == module.__name__:
            names.add(name)
    return names


def _migrated_workspace() -> tuple[sqlite3.Connection, _WorkspaceIds]:
    conn = sqlite3.connect(":memory:")
    conn.execute("PRAGMA foreign_keys = ON")
    migrate_database(conn)
    project_id = _insert_project(conn, "Plant checkout")
    empty_project_id = _insert_project(conn, "Empty project")
    profile_id = conn.execute(
        """
        INSERT INTO serial_profiles(name, baud_rate, data_bits, parity, stop_bits, is_default)
        VALUES ('COM3 9600 8E1', 9600, 8, 'E', 1, 1)
        """
    ).lastrowid
    session_one_id = _insert_session(
        conn,
        project_id=project_id,
        serial_profile_id=profile_id,
        started_at="2026-06-03T00:00:00.000Z",
        ended_at="2026-06-03T00:00:00.500Z",
        status="stopped",
    )
    session_two_id = _insert_session(
        conn,
        project_id=project_id,
        serial_profile_id=profile_id,
        started_at="2026-06-03T00:01:00.000Z",
        ended_at="2026-06-03T00:01:00.250Z",
        status="stopped",
    )
    open_session_id = _insert_session(
        conn,
        project_id=project_id,
        serial_profile_id=profile_id,
        started_at="2026-06-03T00:02:00.000Z",
        ended_at=None,
        status="capturing",
    )

    session_repo = SessionRepository(conn)
    request = session_repo.insert_raw_frame_event(
        RawFrameEventRecord(
            id=0,
            session_id=session_one_id,
            timestamp_start="2026-06-03T00:00:00.100Z",
            timestamp_end="2026-06-03T00:00:00.110Z",
            raw_hex="1103006B0002C69B",
            length=8,
            timing_status="complete",
            crc_status="valid",
        )
    )
    response = session_repo.insert_raw_frame_event(
        RawFrameEventRecord(
            id=0,
            session_id=session_one_id,
            timestamp_start="2026-06-03T00:00:00.200Z",
            timestamp_end="2026-06-03T00:00:00.212Z",
            raw_hex="110304000A010265F8",
            length=9,
            timing_status="complete",
            crc_status="valid",
        )
    )
    second_session_frame = session_repo.insert_raw_frame_event(
        RawFrameEventRecord(
            id=0,
            session_id=session_two_id,
            timestamp_start="2026-06-03T00:01:00.100Z",
            timestamp_end="2026-06-03T00:01:00.110Z",
            raw_hex="0201016048",
            length=5,
            timing_status="complete",
            crc_status="valid",
        )
    )
    decoded = session_repo.insert_decoded_frame(
        DecodedFrameRecord(
            id=0,
            frame_id=response.id,
            slave_address=17,
            function_code=3,
            direction_inference="response",
            decode_status="valid",
            fields_json='{"shape":"read_registers_response","registers":[10,258]}',
            diagnostics_json="[]",
        )
    )
    transaction = session_repo.insert_transaction(
        TransactionRecord(
            id=0,
            session_id=session_one_id,
            slave_address=17,
            function_code=3,
            request_frame_id=request.id,
            response_frame_id=response.id,
            status="confirmed",
            confidence=MapConfidence.CONFIRMED.value,
            table_name=MapTable.HOLDING_REGISTERS.value,
            start_address=107,
            quantity=2,
            exception_code=None,
        )
    )
    map_update_id = conn.execute(
        """
        INSERT INTO map_updates(
            session_id,
            transaction_id,
            slave_address,
            table_name,
            address,
            raw_value,
            value_width_bits,
            confidence,
            source_frame_id,
            created_at
        )
        VALUES (?, ?, 17, 'holding_registers', 107, 10, 16, 'confirmed', ?, ?)
        """,
        (
            session_one_id,
            transaction.id,
            response.id,
            "2026-06-03T00:00:00.300Z",
        ),
    ).lastrowid

    map_repo = MapRepository(conn)
    session_one_map = map_repo.create_slave_map(
        project_id=project_id,
        slave_address=17,
        created_at="2026-06-03T00:00:00.000Z",
        updated_at="2026-06-03T00:00:00.500Z",
    )
    session_two_map = map_repo.create_slave_map(
        project_id=project_id,
        slave_address=2,
        created_at="2026-06-03T00:01:00.000Z",
        updated_at="2026-06-03T00:01:00.250Z",
    )
    _upsert_cell(
        map_repo,
        slave_map_id=session_one_map.id,
        table_name=MapTable.HOLDING_REGISTERS.value,
        address=107,
        raw_value=10,
        source_frame_id=response.id,
        last_seen="2026-06-03T00:00:00.300Z",
    )
    _upsert_cell(
        map_repo,
        slave_map_id=session_one_map.id,
        table_name=MapTable.HOLDING_REGISTERS.value,
        address=108,
        raw_value=258,
        source_frame_id=response.id,
        last_seen="2026-06-03T00:00:00.301Z",
    )
    _upsert_cell(
        map_repo,
        slave_map_id=session_two_map.id,
        table_name=MapTable.COILS.value,
        address=0,
        raw_value=1,
        source_frame_id=second_session_frame.id,
        last_seen="2026-06-03T00:01:00.200Z",
    )

    conn.commit()
    return conn, _WorkspaceIds(
        project_id=project_id,
        empty_project_id=empty_project_id,
        session_one_id=session_one_id,
        session_two_id=session_two_id,
        open_session_id=open_session_id,
        request_frame_id=request.id,
        response_frame_id=response.id,
        decoded_frame_id=decoded.id,
        transaction_id=transaction.id,
        map_update_id=map_update_id,
    )


def _insert_project(conn: sqlite3.Connection, name: str) -> int:
    return conn.execute(
        """
        INSERT INTO projects(name, created_at, updated_at)
        VALUES (?, '2026-06-03T00:00:00.000Z', '2026-06-03T00:00:00.000Z')
        """,
        (name,),
    ).lastrowid


def _insert_session(
    conn: sqlite3.Connection,
    *,
    project_id: int,
    serial_profile_id: int,
    started_at: str,
    ended_at: str | None,
    status: str,
) -> int:
    return conn.execute(
        """
        INSERT INTO capture_sessions(
            project_id,
            serial_profile_id,
            started_at,
            ended_at,
            status
        )
        VALUES (?, ?, ?, ?, ?)
        """,
        (project_id, serial_profile_id, started_at, ended_at, status),
    ).lastrowid


def _upsert_cell(
    repository: MapRepository,
    *,
    slave_map_id: int,
    table_name: str,
    address: int,
    raw_value: int,
    source_frame_id: int,
    last_seen: str,
) -> None:
    repository.upsert_map_cell(
        MapCellRecord(
            id=0,
            slave_map_id=slave_map_id,
            table_name=table_name,
            address=address,
            raw_value=raw_value,
            value_width_bits=16,
            confidence=MapConfidence.CONFIRMED.value,
            source_frame_id=source_frame_id,
            last_seen=last_seen,
            format_rule_id=None,
        )
    )
