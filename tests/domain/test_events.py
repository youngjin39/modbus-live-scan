import ast
import inspect

from modbus_live_scan.domain import events
from modbus_live_scan.domain.events import (
    CrcStatus,
    DecodedAduEvent,
    DiagnosticEvent,
    DiagnosticSeverity,
    EventType,
    FunctionDecodedEvent,
    RawFrameEvent,
    TimingStatus,
)
from modbus_live_scan.protocol.adu import decode_adu
from modbus_live_scan.protocol.crc import crc_bytes
from modbus_live_scan.protocol.function_decode import MessageRole, decode_function


def _frame(payload_before_crc: bytes) -> bytes:
    return payload_before_crc + crc_bytes(payload_before_crc)


def test_event_type_values_are_stable():
    assert tuple(event_type.value for event_type in EventType) == (
        "raw_frame",
        "decoded_adu",
        "function_decoded",
        "diagnostic",
    )


def test_raw_frame_event_serializes_frame_evidence_and_timestamps():
    event = RawFrameEvent(
        event_id="event-raw-1",
        frame_id="frame-1",
        raw_bytes=bytes.fromhex("01 03 00 00 00 02 C4 0B"),
        started_at="2026-06-03T00:00:00.000Z",
        ended_at="2026-06-03T00:00:00.012Z",
        timing_status=TimingStatus.COMPLETE,
        crc_status=CrcStatus.VALID,
        source_label="COM3",
    )

    assert event.to_record() == {
        "type": "raw_frame",
        "event_id": "event-raw-1",
        "frame_id": "frame-1",
        "timestamp_start": "2026-06-03T00:00:00.000Z",
        "timestamp_end": "2026-06-03T00:00:00.012Z",
        "raw_hex": "010300000002C40B",
        "length": 8,
        "timing_status": "complete",
        "crc_status": "valid",
        "source_label": "COM3",
    }


def test_raw_frame_event_can_use_single_captured_timestamp():
    event = RawFrameEvent(
        event_id="event-raw-2",
        frame_id="frame-2",
        raw_bytes=b"\x01\x03",
        captured_at="2026-06-03T00:00:01.000Z",
        timing_status=TimingStatus.INCOMPLETE,
        crc_status=CrcStatus.MISSING,
    )

    assert event.to_dict() == {
        "type": "raw_frame",
        "event_id": "event-raw-2",
        "frame_id": "frame-2",
        "captured_at": "2026-06-03T00:00:01.000Z",
        "raw_hex": "0103",
        "length": 2,
        "timing_status": "incomplete",
        "crc_status": "missing",
    }


def test_decoded_adu_event_serializes_protocol_shape_and_crc_facts():
    payload_before_crc = bytes.fromhex("11 03 00 6B 00 03")
    adu = decode_adu(_frame(payload_before_crc))
    event = DecodedAduEvent.from_adu_shape(
        event_id="event-adu-1",
        timestamp="2026-06-03T00:00:02.000Z",
        source_frame_id="frame-1",
        adu=adu,
    )

    assert event.to_record() == {
        "type": "decoded_adu",
        "event_id": "event-adu-1",
        "timestamp": "2026-06-03T00:00:02.000Z",
        "source_frame_id": "frame-1",
        "raw_hex": adu.raw_frame.hex().upper(),
        "status": "valid",
        "crc_valid": True,
        "crc_hex": crc_bytes(payload_before_crc).hex().upper(),
        "slave_address": 17,
        "address_class": "slave",
        "is_mappable_address": True,
        "function_code": 3,
        "base_function_code": 3,
        "function_code_status": "known",
        "is_exception_response": False,
        "pdu_hex": "03006B0003",
        "data_hex": "006B0003",
    }


def test_function_decoded_event_serializes_payload_facts_shallowly():
    adu = decode_adu(_frame(bytes.fromhex("11 01 02 CD 01")))
    decoded = decode_function(adu, MessageRole.RESPONSE)
    event = FunctionDecodedEvent.from_function_decode(
        event_id="event-fn-1",
        timestamp="2026-06-03T00:00:03.000Z",
        source_frame_id="frame-1",
        decoded=decoded,
    )

    assert event.to_record() == {
        "type": "function_decoded",
        "event_id": "event-fn-1",
        "timestamp": "2026-06-03T00:00:03.000Z",
        "source_frame_id": "frame-1",
        "status": "decoded",
        "role": "response",
        "function_code": 1,
        "base_function_code": 1,
        "shape": "read_bits_response",
        "diagnostics": [],
        "raw_data_hex": "02CD01",
        "payload": {
            "table": "coils",
            "byte_count": 2,
            "bit_count": 16,
            "packed_bits_hex": "CD01",
        },
    }


def test_function_decoded_event_preserves_malformed_diagnostics():
    adu = decode_adu(_frame(bytes.fromhex("11 03 03 00 0A 01")))
    decoded = decode_function(adu, MessageRole.RESPONSE)
    event = FunctionDecodedEvent.from_function_decode(
        event_id="event-fn-2",
        timestamp="2026-06-03T00:00:04.000Z",
        source_frame_id="frame-2",
        decoded=decoded,
    )

    assert event.to_record()["diagnostics"] == ["odd_register_byte_count"]


def test_diagnostic_event_preserves_invalid_frame_evidence_without_map_mutation():
    event = DiagnosticEvent(
        event_id="event-diag-1",
        timestamp="2026-06-03T00:00:05.000Z",
        code="crc_error",
        message="CRC mismatch",
        severity=DiagnosticSeverity.ERROR,
        source_frame_id="frame-bad",
        raw_bytes=bytes.fromhex("11 03 02 00 0A 00 00"),
    )

    assert event.to_record() == {
        "type": "diagnostic",
        "event_id": "event-diag-1",
        "timestamp": "2026-06-03T00:00:05.000Z",
        "code": "crc_error",
        "message": "CRC mismatch",
        "severity": "error",
        "source_frame_id": "frame-bad",
        "raw_hex": "110302000A0000",
        "affects_map": False,
    }


def test_events_module_has_no_ui_serial_or_storage_imports():
    tree = ast.parse(inspect.getsource(events))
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

    assert imported_roots.isdisjoint({"PySide6", "serial", "sqlite3"})
