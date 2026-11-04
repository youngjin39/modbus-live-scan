import ast
import inspect

import pytest

from modbus_live_scan.protocol import transaction_matcher
from modbus_live_scan.protocol.adu import decode_adu
from modbus_live_scan.protocol.crc import crc_bytes
from modbus_live_scan.protocol.function_decode import MessageRole, ModbusTable, decode_function
from modbus_live_scan.protocol.transaction_matcher import (
    ObservedFrame,
    TransactionMatcher,
    TransactionState,
)


def _frame(payload_before_crc: bytes) -> bytes:
    return payload_before_crc + crc_bytes(payload_before_crc)


def _observed(
    frame_id: str,
    timestamp: float,
    payload_before_crc: bytes,
    role: MessageRole,
) -> ObservedFrame:
    return ObservedFrame(
        frame_id=frame_id,
        timestamp=timestamp,
        slave_address=payload_before_crc[0],
        decoded=decode_function(decode_adu(_frame(payload_before_crc)), role),
    )


def test_read_request_followed_by_compatible_read_response_confirms_transaction():
    matcher = TransactionMatcher(timeout_seconds=1.0)

    pending = matcher.observe(
        _observed("req-1", 0.0, bytes.fromhex("11 03 00 6B 00 02"), MessageRole.REQUEST)
    )
    confirmed = matcher.observe(
        _observed(
            "rsp-1",
            0.2,
            bytes.fromhex("11 03 04 00 0A 01 02"),
            MessageRole.RESPONSE,
        )
    )

    assert (
        pending[0].state,
        confirmed[0].state,
        confirmed[0].request_frame_id,
        confirmed[0].response_frame_id,
        confirmed[0].slave_address,
        confirmed[0].function_code,
        confirmed[0].table,
        confirmed[0].start_address,
        confirmed[0].quantity,
    ) == (
        TransactionState.PENDING_REQUEST,
        TransactionState.CONFIRMED,
        "req-1",
        "rsp-1",
        0x11,
        0x03,
        ModbusTable.HOLDING_REGISTERS,
        0x006B,
        2,
    )


@pytest.mark.parametrize(
    ("frame_id", "payload_before_crc"),
    [
        ("wrong-slave", bytes.fromhex("12 03 04 00 0A 01 02")),
        ("wrong-function", bytes.fromhex("11 04 04 00 0A 01 02")),
    ],
)
def test_wrong_slave_or_function_response_is_orphan_and_request_times_out(
    frame_id: str,
    payload_before_crc: bytes,
):
    matcher = TransactionMatcher(timeout_seconds=1.0)
    matcher.observe(
        _observed("req-1", 0.0, bytes.fromhex("11 03 00 6B 00 02"), MessageRole.REQUEST)
    )

    orphan = matcher.observe(_observed(frame_id, 0.2, payload_before_crc, MessageRole.RESPONSE))
    timeout = matcher.expire(1.1)

    assert (
        orphan[0].state,
        orphan[0].response_frame_id,
        timeout[0].state,
        timeout[0].request_frame_id,
    ) == (
        TransactionState.ORPHAN_RESPONSE,
        frame_id,
        TransactionState.TIMEOUT,
        "req-1",
    )


def test_stale_response_after_timeout_does_not_confirm_transaction():
    matcher = TransactionMatcher(timeout_seconds=1.0)
    matcher.observe(
        _observed("req-1", 0.0, bytes.fromhex("11 03 00 6B 00 02"), MessageRole.REQUEST)
    )

    facts = matcher.observe(
        _observed(
            "rsp-stale",
            1.2,
            bytes.fromhex("11 03 04 00 0A 01 02"),
            MessageRole.RESPONSE,
        )
    )

    assert [(fact.state, fact.request_frame_id, fact.response_frame_id) for fact in facts] == [
        (TransactionState.TIMEOUT, "req-1", None),
        (TransactionState.ORPHAN_RESPONSE, None, "rsp-stale"),
    ]


def test_exception_response_for_pending_request_emits_exception_transaction():
    matcher = TransactionMatcher(timeout_seconds=1.0)
    matcher.observe(
        _observed("req-1", 0.0, bytes.fromhex("11 03 00 6B 00 02"), MessageRole.REQUEST)
    )

    facts = matcher.observe(
        _observed("rsp-exception", 0.2, bytes.fromhex("11 83 02"), MessageRole.RESPONSE)
    )

    assert (
        facts[0].state,
        facts[0].request_frame_id,
        facts[0].response_frame_id,
        facts[0].exception_code,
        facts[0].table,
        facts[0].start_address,
        facts[0].quantity,
    ) == (
        TransactionState.EXCEPTION,
        "req-1",
        "rsp-exception",
        0x02,
        ModbusTable.HOLDING_REGISTERS,
        0x006B,
        2,
    )


def test_broadcast_request_is_logged_without_pending_response_expectation():
    matcher = TransactionMatcher(timeout_seconds=1.0)

    facts = matcher.observe(
        _observed(
            "broadcast-write",
            0.0,
            bytes.fromhex("00 10 00 01 00 02 04 00 0A 01 02"),
            MessageRole.REQUEST,
        )
    )

    assert (facts[0].state, facts[0].request_frame_id, matcher.pending_count) == (
        TransactionState.BROADCAST_REQUEST,
        "broadcast-write",
        0,
    )


def test_write_single_echo_confirms_and_value_mismatch_is_diagnosed():
    matcher = TransactionMatcher(timeout_seconds=1.0)
    matcher.observe(
        _observed("write-req", 0.0, bytes.fromhex("11 06 00 2A 12 34"), MessageRole.REQUEST)
    )
    confirmed = matcher.observe(
        _observed("write-rsp", 0.1, bytes.fromhex("11 06 00 2A 12 34"), MessageRole.RESPONSE)
    )

    mismatch_matcher = TransactionMatcher(timeout_seconds=1.0)
    mismatch_matcher.observe(
        _observed("bad-write-req", 0.0, bytes.fromhex("11 06 00 2A 12 34"), MessageRole.REQUEST)
    )
    orphan = mismatch_matcher.observe(
        _observed("bad-write-rsp", 0.1, bytes.fromhex("11 06 00 2A 56 78"), MessageRole.RESPONSE)
    )

    assert (
        confirmed[0].state,
        confirmed[0].table,
        confirmed[0].start_address,
        confirmed[0].quantity,
        orphan[0].state,
        "write_echo_mismatch" in orphan[0].diagnostics,
        mismatch_matcher.pending_count,
    ) == (
        TransactionState.CONFIRMED,
        ModbusTable.HOLDING_REGISTERS,
        0x002A,
        1,
        TransactionState.ORPHAN_RESPONSE,
        True,
        1,
    )


def test_write_multiple_response_confirms_matching_range_and_diagnoses_mismatch():
    matcher = TransactionMatcher(timeout_seconds=1.0)
    matcher.observe(
        _observed(
            "multi-req",
            0.0,
            bytes.fromhex("11 10 00 01 00 02 04 00 0A 01 02"),
            MessageRole.REQUEST,
        )
    )
    confirmed = matcher.observe(
        _observed("multi-rsp", 0.1, bytes.fromhex("11 10 00 01 00 02"), MessageRole.RESPONSE)
    )

    mismatch_matcher = TransactionMatcher(timeout_seconds=1.0)
    mismatch_matcher.observe(
        _observed(
            "bad-multi-req",
            0.0,
            bytes.fromhex("11 0F 00 13 00 0A 02 CD 01"),
            MessageRole.REQUEST,
        )
    )
    orphan = mismatch_matcher.observe(
        _observed("bad-multi-rsp", 0.1, bytes.fromhex("11 0F 00 14 00 0A"), MessageRole.RESPONSE)
    )

    assert (
        confirmed[0].state,
        confirmed[0].table,
        confirmed[0].start_address,
        confirmed[0].quantity,
        orphan[0].state,
        "write_echo_mismatch" in orphan[0].diagnostics,
        mismatch_matcher.pending_count,
    ) == (
        TransactionState.CONFIRMED,
        ModbusTable.HOLDING_REGISTERS,
        0x0001,
        2,
        TransactionState.ORPHAN_RESPONSE,
        True,
        1,
    )


def test_nearest_compatible_pending_request_is_confirmed_first():
    matcher = TransactionMatcher(timeout_seconds=1.0)
    matcher.observe(
        _observed("req-old", 0.0, bytes.fromhex("11 03 00 6B 00 02"), MessageRole.REQUEST)
    )
    matcher.observe(
        _observed("req-new", 0.2, bytes.fromhex("11 03 00 6B 00 02"), MessageRole.REQUEST)
    )

    confirmed = matcher.observe(
        _observed(
            "rsp-1",
            0.3,
            bytes.fromhex("11 03 04 00 0A 01 02"),
            MessageRole.RESPONSE,
        )
    )
    timeout = matcher.expire(1.1)

    assert (
        confirmed[0].request_frame_id,
        timeout[0].request_frame_id,
    ) == ("req-new", "req-old")


def test_transaction_matcher_module_has_no_ui_serial_or_storage_imports():
    tree = ast.parse(inspect.getsource(transaction_matcher))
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


@pytest.mark.parametrize("function_code", [0x01, 0x02])
@pytest.mark.parametrize("quantity", [1, 8, 9])
@pytest.mark.parametrize("extra_bytes", [0, 1])
def test_bit_read_response_requires_exact_byte_count(function_code, quantity, extra_bytes):
    matcher = TransactionMatcher()
    request = bytes([0x11, function_code, 0, 0, 0, quantity])
    byte_count = (quantity + 7) // 8 + extra_bytes
    response = bytes([0x11, function_code, byte_count]) + bytes(byte_count)
    matcher.observe(_observed("req", 0.0, request, MessageRole.REQUEST))

    facts = matcher.observe(_observed("rsp", 0.1, response, MessageRole.RESPONSE))

    expected = TransactionState.ORPHAN_RESPONSE if extra_bytes else TransactionState.CONFIRMED
    assert facts[0].state == expected
    assert matcher.pending_count == extra_bytes
