"""Modbus RTU timing helpers and passive frame candidate assembly."""

from __future__ import annotations

from dataclasses import dataclass

from modbus_live_scan.protocol.constants import (
    DEFAULT_SERIAL_PROFILE,
    MODBUS_RTU_MAX_ADU_LENGTH,
    SerialProfile,
)
from modbus_live_scan.protocol.crc import MIN_RTU_FRAME_LENGTH, frame_has_valid_crc

FIXED_HIGH_BAUD_T1_5_SECONDS = 0.000750
FIXED_HIGH_BAUD_T3_5_SECONDS = 0.001750
FIXED_TIMING_BAUD_THRESHOLD = 19200

type ByteChunk = int | bytes | bytearray | memoryview


@dataclass(frozen=True, slots=True)
class TimingGap:
    previous_timestamp: float
    current_timestamp: float
    duration_seconds: float


@dataclass(frozen=True, slots=True)
class RtuFrameCandidate:
    payload: bytes
    started_at: float
    ended_at: float
    incomplete: bool = False
    timing_gaps: tuple[TimingGap, ...] = ()


def character_time_seconds(profile: SerialProfile) -> float:
    return _bits_per_character(profile) / profile.baud_rate


def inter_character_timeout_seconds(profile: SerialProfile) -> float:
    if profile.baud_rate > FIXED_TIMING_BAUD_THRESHOLD:
        return FIXED_HIGH_BAUD_T1_5_SECONDS
    return 1.5 * character_time_seconds(profile)


def inter_frame_timeout_seconds(profile: SerialProfile) -> float:
    if profile.baud_rate > FIXED_TIMING_BAUD_THRESHOLD:
        return FIXED_HIGH_BAUD_T3_5_SECONDS
    return 3.5 * character_time_seconds(profile)


class RtuFrameAssembler:
    def __init__(
        self,
        profile: SerialProfile = DEFAULT_SERIAL_PROFILE,
        *,
        timing_tolerance_seconds: float = 0.0,
        max_candidate_length: int = MODBUS_RTU_MAX_ADU_LENGTH,
    ) -> None:
        # Host timestamps carry read and scheduling delay, so callers that stamp bytes
        # on the host widen both gaps by that tolerance; CRC splitting then separates
        # frames that the wider t3.5 no longer does.
        self._t1_5_seconds = inter_character_timeout_seconds(profile) + timing_tolerance_seconds
        self._t3_5_seconds = inter_frame_timeout_seconds(profile) + timing_tolerance_seconds
        self._max_candidate_length = max_candidate_length
        self._payload = bytearray()
        self._started_at: float | None = None
        self._last_timestamp: float | None = None
        self._incomplete = False
        self._timing_gaps: list[TimingGap] = []

    def push(
        self,
        timestamp: float,
        data: ByteChunk,
        *,
        byte_interval_seconds: float = 0.0,
    ) -> tuple[RtuFrameCandidate, ...]:
        """Add bytes; `timestamp` is the first byte, later bytes follow at the interval."""
        chunk = _coerce_chunk(data)
        if not chunk:
            return ()

        emitted: list[RtuFrameCandidate] = []
        first_byte_timestamp = timestamp
        for index, value in enumerate(chunk):
            timestamp = first_byte_timestamp + index * byte_interval_seconds
            if self._payload and self._last_timestamp is not None:
                gap = timestamp - self._last_timestamp
                if gap >= self._t3_5_seconds:
                    emitted.append(self._finish_frame())
                elif gap > self._t1_5_seconds:
                    self._incomplete = True
                    self._timing_gaps.append(
                        TimingGap(
                            previous_timestamp=self._last_timestamp,
                            current_timestamp=timestamp,
                            duration_seconds=gap,
                        )
                    )

            if not self._payload:
                self._started_at = timestamp

            self._payload.append(value)
            self._last_timestamp = timestamp

            if len(self._payload) == self._max_candidate_length:
                emitted.append(self._finish_frame())

        return tuple(emitted)

    def flush(self) -> RtuFrameCandidate | None:
        if not self._payload:
            return None
        return self._finish_frame()

    def flush_if_idle(self, now: float) -> RtuFrameCandidate | None:
        """Finish the pending frame once the line has been quiet for t3.5."""
        if self._last_timestamp is None or now - self._last_timestamp < self._t3_5_seconds:
            return None
        return self.flush()

    def _finish_frame(self) -> RtuFrameCandidate:
        started_at = self._started_at
        ended_at = self._last_timestamp
        if started_at is None or ended_at is None:
            raise RuntimeError("cannot finish an empty RTU frame")

        frame = RtuFrameCandidate(
            payload=bytes(self._payload),
            started_at=started_at,
            ended_at=ended_at,
            incomplete=self._incomplete,
            timing_gaps=tuple(self._timing_gaps),
        )
        self._payload.clear()
        self._started_at = None
        self._last_timestamp = None
        self._incomplete = False
        self._timing_gaps = []
        return frame


def split_crc_delimited_frames(candidate: RtuFrameCandidate) -> tuple[RtuFrameCandidate, ...]:
    """Split a CRC-failing candidate that is back-to-back CRC-valid frames.

    One host serial read can return a request and its response together with a
    single arrival timestamp, so t3.5 cannot separate them. The candidate is
    split only when it decomposes completely into CRC-valid frames.
    """
    payload = candidate.payload
    if (
        candidate.incomplete
        or len(payload) < 2 * MIN_RTU_FRAME_LENGTH
        or frame_has_valid_crc(payload)
    ):
        return (candidate,)

    boundaries = _crc_frame_boundaries(payload)
    if boundaries is None:
        return (candidate,)
    return tuple(
        RtuFrameCandidate(
            payload=payload[start:end],
            started_at=candidate.started_at,
            ended_at=candidate.ended_at,
        )
        for start, end in zip((0, *boundaries[:-1]), boundaries, strict=True)
    )


def _crc_frame_boundaries(payload: bytes) -> tuple[int, ...] | None:
    length = len(payload)
    next_end: list[int | None] = [None] * (length + 1)
    reachable = [False] * (length + 1)
    reachable[length] = True
    for start in range(length - MIN_RTU_FRAME_LENGTH, -1, -1):
        crc = 0xFFFF
        for end in range(start + 1, length + 1):
            crc = (crc >> 8) ^ _CRC_TABLE[(crc ^ payload[end - 1]) & 0xFF]
            if end - start >= MIN_RTU_FRAME_LENGTH and crc == 0 and reachable[end]:
                next_end[start] = end
                reachable[start] = True
                break

    if not reachable[0]:
        return None
    boundaries: list[int] = []
    position = 0
    while position < length:
        end = next_end[position]
        if end is None:
            return None
        boundaries.append(end)
        position = end
    return tuple(boundaries) if len(boundaries) > 1 else None


def _crc_table() -> tuple[int, ...]:
    table = []
    for value in range(256):
        crc = value
        for _ in range(8):
            crc = (crc >> 1) ^ 0xA001 if crc & 0x0001 else crc >> 1
        table.append(crc)
    return tuple(table)


_CRC_TABLE = _crc_table()


def _bits_per_character(profile: SerialProfile) -> int:
    parity_bits = 0 if profile.parity.upper() == "N" else 1
    return 1 + profile.data_bits + parity_bits + profile.stop_bits


def _coerce_chunk(data: ByteChunk) -> bytes:
    if isinstance(data, int):
        if not 0 <= data <= 0xFF:
            raise ValueError("byte value must fit in one octet")
        return bytes((data,))
    return bytes(data)


__all__ = [
    "RtuFrameAssembler",
    "RtuFrameCandidate",
    "TimingGap",
    "character_time_seconds",
    "inter_character_timeout_seconds",
    "inter_frame_timeout_seconds",
    "split_crc_delimited_frames",
]
