import pytest

from modbus_live_scan.protocol.crc import compute_crc, crc_bytes, frame_has_valid_crc


@pytest.mark.parametrize(
    ("payload", "expected_crc", "expected_crc_bytes"),
    [
        (bytes.fromhex("01 03 00 00 00 0A"), 0xCDC5, bytes.fromhex("C5 CD")),
        (bytes.fromhex("01 01 00 13 00 25"), 0x140C, bytes.fromhex("0C 14")),
        (bytes.fromhex("11 03 00 6B 00 03"), 0x8776, bytes.fromhex("76 87")),
        (bytes.fromhex("01 03 02 00 0A"), 0x4338, bytes.fromhex("38 43")),
    ],
)
def test_compute_crc_matches_modbus_rtu_vectors(
    payload: bytes,
    expected_crc: int,
    expected_crc_bytes: bytes,
):
    assert compute_crc(payload) == expected_crc
    assert crc_bytes(payload) == expected_crc_bytes


@pytest.mark.parametrize(
    "frame",
    [
        bytes.fromhex("01 03 00 00 00 0A C5 CD"),
        bytes.fromhex("01 01 00 13 00 25 0C 14"),
        bytes.fromhex("11 03 00 6B 00 03 76 87"),
        bytes.fromhex("01 03 02 00 0A 38 43"),
    ],
)
def test_frame_has_valid_crc_accepts_complete_rtu_frames(frame: bytes):
    assert frame_has_valid_crc(frame) is True


def test_frame_has_valid_crc_rejects_corrupted_frames():
    frame = bytearray.fromhex("01 03 00 00 00 0A C5 CD")
    frame[3] ^= 0x01

    assert frame_has_valid_crc(bytes(frame)) is False


@pytest.mark.parametrize("frame", [b"", b"\x01", b"\x01\x03"])
def test_frame_has_valid_crc_rejects_frames_too_short_for_payload_and_crc(
    frame: bytes,
):
    assert frame_has_valid_crc(frame) is False
