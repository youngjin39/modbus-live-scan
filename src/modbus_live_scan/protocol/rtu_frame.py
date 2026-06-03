"""Modbus RTU timing helpers and passive frame candidate assembly."""

from __future__ import annotations

from dataclasses import dataclass

from modbus_live_scan.protocol.constants import (
    DEFAULT_SERIAL_PROFILE,
    MODBUS_RTU_MAX_ADU_LENGTH,
    SerialProfile,
)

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
    def __init__(self, profile: SerialProfile = DEFAULT_SERIAL_PROFILE) -> None:
        self._t1_5_seconds = inter_character_timeout_seconds(profile)
        self._t3_5_seconds = inter_frame_timeout_seconds(profile)
        self._payload = bytearray()
        self._started_at: float | None = None
        self._last_timestamp: float | None = None
        self._incomplete = False
        self._timing_gaps: list[TimingGap] = []

    def push(self, timestamp: float, data: ByteChunk) -> tuple[RtuFrameCandidate, ...]:
        chunk = _coerce_chunk(data)
        if not chunk:
            return ()

        emitted: list[RtuFrameCandidate] = []
        for value in chunk:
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

            if len(self._payload) == MODBUS_RTU_MAX_ADU_LENGTH:
                emitted.append(self._finish_frame())

        return tuple(emitted)

    def flush(self) -> RtuFrameCandidate | None:
        if not self._payload:
            return None
        return self._finish_frame()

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
]
