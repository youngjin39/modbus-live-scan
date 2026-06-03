import ast
import inspect

import pytest

from modbus_live_scan.protocol import rtu_frame
from modbus_live_scan.protocol.constants import DEFAULT_SERIAL_PROFILE, SerialProfile
from modbus_live_scan.protocol.rtu_frame import (
    RtuFrameAssembler,
    character_time_seconds,
    inter_character_timeout_seconds,
    inter_frame_timeout_seconds,
)


def test_character_time_seconds_uses_9600_8e1_framing_bits():
    assert character_time_seconds(DEFAULT_SERIAL_PROFILE) == pytest.approx(11 / 9600)


def test_timing_thresholds_are_derived_from_character_time_for_default_profile():
    character_time = character_time_seconds(DEFAULT_SERIAL_PROFILE)

    assert (
        inter_character_timeout_seconds(DEFAULT_SERIAL_PROFILE),
        inter_frame_timeout_seconds(DEFAULT_SERIAL_PROFILE),
    ) == pytest.approx((1.5 * character_time, 3.5 * character_time))


def test_high_baud_thresholds_use_fixed_modbus_rtu_values():
    profile = SerialProfile(baud_rate=38400, data_bits=8, parity="N", stop_bits=1)

    assert (
        inter_character_timeout_seconds(profile),
        inter_frame_timeout_seconds(profile),
    ) == pytest.approx((0.000750, 0.001750))


def test_contiguous_timestamped_bytes_remain_pending_until_flush():
    assembler = RtuFrameAssembler(DEFAULT_SERIAL_PROFILE)

    emitted = assembler.push(0.0000, b"\x01\x03")

    assert emitted == ()
    assert assembler.flush().payload == b"\x01\x03"


def test_t3_5_gap_emits_previous_frame_and_starts_next():
    assembler = RtuFrameAssembler(DEFAULT_SERIAL_PROFILE)
    t3_5 = inter_frame_timeout_seconds(DEFAULT_SERIAL_PROFILE)

    assembler.push(0.0000, b"\x01\x03")
    emitted = assembler.push(t3_5, b"\x02")

    assert tuple(frame.payload for frame in emitted) == (b"\x01\x03",)
    assert assembler.flush().payload == b"\x02"


def test_gap_above_t1_5_before_t3_5_marks_frame_incomplete():
    assembler = RtuFrameAssembler(DEFAULT_SERIAL_PROFILE)
    t1_5 = inter_character_timeout_seconds(DEFAULT_SERIAL_PROFILE)

    assembler.push(0.0000, b"\x01")
    assembler.push(t1_5 * 1.25, b"\x03")

    assert assembler.flush().incomplete is True


def test_flush_without_pending_bytes_emits_no_frame():
    assert RtuFrameAssembler(DEFAULT_SERIAL_PROFILE).flush() is None


def test_empty_chunk_does_not_emit_frame():
    assert RtuFrameAssembler(DEFAULT_SERIAL_PROFILE).push(0.0000, b"") == ()


def test_rtu_frame_module_has_no_ui_serial_or_storage_imports():
    tree = ast.parse(inspect.getsource(rtu_frame))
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
