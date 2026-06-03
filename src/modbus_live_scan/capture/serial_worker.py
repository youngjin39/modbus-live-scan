"""Pure Python passive serial RX worker boundary."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from modbus_live_scan.capture.serial_profiles import DEFAULT_SERIAL_PROFILE, SerialProfile

DEFAULT_READ_SIZE = 256

type Clock = Callable[[], float]
type ChunkCallback = Callable[["TimestampedByteChunk"], None]
type DiagnosticCallback = Callable[["SerialWorkerDiagnostic"], None]
type SerialFactory = Callable[..., "SerialReader"]


class SerialReader(Protocol):
    def read(self, size: int) -> bytes | bytearray | memoryview | None:
        ...

    def close(self) -> None:
        ...


@dataclass(frozen=True, slots=True)
class TimestampedByteChunk:
    timestamp_monotonic_seconds: float
    payload: bytes


@dataclass(frozen=True, slots=True)
class SerialWorkerDiagnostic:
    timestamp_monotonic_seconds: float
    phase: str
    message: str
    error_type: str


class SerialRxWorker:
    def __init__(
        self,
        *,
        serial: SerialReader | None = None,
        serial_factory: SerialFactory | None = None,
        port: str | None = None,
        profile: SerialProfile = DEFAULT_SERIAL_PROFILE,
        clock: Clock = time.monotonic,
        read_size: int = DEFAULT_READ_SIZE,
        on_chunk: ChunkCallback | None = None,
        on_diagnostic: DiagnosticCallback | None = None,
    ) -> None:
        if serial is not None and serial_factory is not None:
            msg = "provide either serial or serial_factory, not both"
            raise ValueError(msg)
        if read_size <= 0:
            msg = "read_size must be greater than 0"
            raise ValueError(msg)

        self._provided_serial = serial
        self._serial_factory = serial_factory
        self._port = port
        self._profile = profile
        self._clock = clock
        self._read_size = read_size
        self._on_chunk = on_chunk
        self._on_diagnostic = on_diagnostic
        self._serial: SerialReader | None = None
        self._diagnostics: list[SerialWorkerDiagnostic] = []
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.RLock()

    @property
    def is_started(self) -> bool:
        with self._lock:
            return self._serial is not None

    @property
    def is_running(self) -> bool:
        with self._lock:
            return self._thread is not None and self._thread.is_alive()

    @property
    def diagnostics(self) -> tuple[SerialWorkerDiagnostic, ...]:
        with self._lock:
            return tuple(self._diagnostics)

    def start(self) -> bool:
        with self._lock:
            if self._serial is not None:
                return True
            if self._stop_event.is_set() and self._thread is not None and self._thread.is_alive():
                return False
            self._stop_event.clear()
            serial = self._open_serial()
            if serial is None:
                return False
            self._serial = serial
            return True

    def start_background(
        self,
        *,
        thread_name: str | None = None,
        daemon: bool = True,
    ) -> bool:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return True

        if not self.start():
            return False

        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return True
            self._stop_event.clear()
            self._thread = threading.Thread(
                target=self._run_background,
                name=thread_name or "SerialRxWorker",
                daemon=daemon,
            )
            self._thread.start()
            return True

    def read_once(self) -> TimestampedByteChunk | None:
        if not self.start():
            return None

        with self._lock:
            serial = self._serial
        if serial is None:
            return None

        try:
            payload = serial.read(self._read_size)
        except Exception as exc:
            self._emit_diagnostic("read", exc)
            return None

        if not payload:
            return None

        chunk = TimestampedByteChunk(
            timestamp_monotonic_seconds=float(self._clock()),
            payload=bytes(payload),
        )
        if self._on_chunk is not None:
            self._on_chunk(chunk)
        return chunk

    def stop(self, *, join_timeout_seconds: float = 1.0) -> None:
        with self._lock:
            self._stop_event.set()
            serial = self._serial
            thread = self._thread
            self._serial = None

        if serial is not None:
            try:
                serial.close()
            except Exception as exc:
                self._emit_diagnostic("close", exc)

        if thread is None or thread is threading.current_thread():
            return
        thread.join(timeout=join_timeout_seconds)
        if thread.is_alive():
            self._emit_diagnostic(
                "stop",
                RuntimeError(
                    f"background worker did not stop within {join_timeout_seconds:g} seconds"
                ),
            )
            return

        with self._lock:
            if self._thread is thread:
                self._thread = None

    def _open_serial(self) -> SerialReader | None:
        if self._serial_factory is None:
            if self._provided_serial is None:
                self._emit_diagnostic(
                    "open",
                    RuntimeError("serial resource is not configured"),
                )
                return None
            return self._provided_serial

        try:
            return self._serial_factory(**self._factory_kwargs())
        except Exception as exc:
            self._emit_diagnostic("open", exc)
            return None

    def _factory_kwargs(self) -> dict[str, int | float | str | None]:
        return {
            "port": self._port,
            "baudrate": self._profile.baud_rate,
            "bytesize": self._profile.data_bits,
            "parity": self._profile.parity.upper(),
            "stopbits": float(self._profile.stop_bits),
            "timeout": self._profile.read_timeout_seconds,
        }

    def _run_background(self) -> None:
        while not self._stop_event.is_set():
            self.read_once()

    def _emit_diagnostic(self, phase: str, exc: Exception) -> None:
        diagnostic = SerialWorkerDiagnostic(
            timestamp_monotonic_seconds=float(self._clock()),
            phase=phase,
            message=str(exc),
            error_type=type(exc).__name__,
        )
        with self._lock:
            self._diagnostics.append(diagnostic)
        if self._on_diagnostic is not None:
            self._on_diagnostic(diagnostic)


__all__ = [
    "DEFAULT_READ_SIZE",
    "SerialFactory",
    "SerialReader",
    "SerialRxWorker",
    "SerialWorkerDiagnostic",
    "TimestampedByteChunk",
]
