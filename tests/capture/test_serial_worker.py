from pathlib import Path
from queue import Empty, Queue
from threading import Event, Thread

import pytest

from modbus_live_scan.capture import serial_worker
from modbus_live_scan.capture.serial_profiles import SerialProfile
from modbus_live_scan.capture.serial_worker import (
    SerialRxWorker,
    SerialWorkerDiagnostic,
    TimestampedByteChunk,
)


def test_read_once_emits_timestamped_byte_chunk_preserving_payload():
    chunks: list[TimestampedByteChunk] = []
    fake = FakeSerial([b"\x01\x03\x00\x2a"])
    worker = SerialRxWorker(
        serial=fake,
        clock=ManualClock([12.5]),
        read_size=64,
        on_chunk=chunks.append,
    )

    chunk = worker.read_once()

    assert (chunk, chunks, fake.read_sizes, fake.write_calls) == (
        TimestampedByteChunk(
            timestamp_monotonic_seconds=12.5,
            payload=b"\x01\x03\x00\x2a",
        ),
        [
            TimestampedByteChunk(
                timestamp_monotonic_seconds=12.5,
                payload=b"\x01\x03\x00\x2a",
            )
        ],
        [64],
        0,
    )


def test_empty_reads_do_not_emit_chunks_or_consume_clock_ticks():
    chunks: list[TimestampedByteChunk] = []
    clock = ManualClock([99.0])
    worker = SerialRxWorker(
        serial=FakeSerial([b""]),
        clock=clock,
        on_chunk=chunks.append,
    )

    chunk = worker.read_once()

    assert (chunk, chunks, clock.calls) == (None, [], 0)


def test_serial_factory_uses_profile_values_and_read_timeout():
    opened_kwargs: list[dict[str, object]] = []

    def factory(**kwargs):
        opened_kwargs.append(kwargs)
        return FakeSerial([bytearray(b"\x7f")])

    profile = SerialProfile(
        name="Bench COM7",
        baud_rate=38400,
        data_bits=7,
        parity="O",
        stop_bits=2.0,
        read_timeout_seconds=0.25,
    )
    worker = SerialRxWorker(
        serial_factory=factory,
        port="COM7",
        profile=profile,
        clock=ManualClock([1.0]),
    )

    chunk = worker.read_once()

    assert (opened_kwargs, chunk) == (
        [
            {
                "port": "COM7",
                "baudrate": 38400,
                "bytesize": 7,
                "parity": "O",
                "stopbits": 2.0,
                "timeout": 0.25,
            }
        ],
        TimestampedByteChunk(timestamp_monotonic_seconds=1.0, payload=b"\x7f"),
    )


def test_factory_read_and_close_errors_are_reported_as_diagnostics():
    diagnostics: list[SerialWorkerDiagnostic] = []

    def failing_factory(**_kwargs):
        raise OSError("open failed")

    opener = SerialRxWorker(
        serial_factory=failing_factory,
        clock=ManualClock([2.0]),
        on_diagnostic=diagnostics.append,
    )
    assert opener.start() is False

    reader = SerialRxWorker(
        serial=FakeSerial([RuntimeError("read failed")]),
        clock=ManualClock([3.0]),
        on_diagnostic=diagnostics.append,
    )
    assert reader.read_once() is None

    closer = SerialRxWorker(
        serial=FakeSerial([], close_error=OSError("close failed")),
        clock=ManualClock([4.0]),
        on_diagnostic=diagnostics.append,
    )
    assert closer.start() is True
    closer.stop()

    assert diagnostics == [
        SerialWorkerDiagnostic(
            timestamp_monotonic_seconds=2.0,
            phase="open",
            message="open failed",
            error_type="OSError",
        ),
        SerialWorkerDiagnostic(
            timestamp_monotonic_seconds=3.0,
            phase="read",
            message="read failed",
            error_type="RuntimeError",
        ),
        SerialWorkerDiagnostic(
            timestamp_monotonic_seconds=4.0,
            phase="close",
            message="close failed",
            error_type="OSError",
        ),
    ]


@pytest.mark.parametrize("exception", [KeyboardInterrupt(), SystemExit()])
def test_keyboard_interrupt_and_system_exit_are_not_converted_to_diagnostics(
    exception: BaseException,
):
    worker = SerialRxWorker(serial=FakeSerial([exception]))

    with pytest.raises(type(exception)):
        worker.read_once()


def test_repeated_start_stop_releases_each_serial_resource_once():
    opened: list[FakeSerial] = []

    def factory(**_kwargs):
        fake = FakeSerial([])
        opened.append(fake)
        return fake

    worker = SerialRxWorker(serial_factory=factory)

    assert worker.start() is True
    worker.stop()
    worker.stop()
    assert worker.start() is True
    worker.stop()

    assert ([fake.close_calls for fake in opened], len(opened)) == ([1, 1], 2)


def test_start_background_emits_chunks_from_worker_thread():
    emitted = Event()
    chunks: list[TimestampedByteChunk] = []
    fake = BlockingFakeSerial()

    def on_chunk(chunk: TimestampedByteChunk) -> None:
        chunks.append(chunk)
        emitted.set()

    worker = SerialRxWorker(
        serial=fake,
        clock=ManualClock([20.0]),
        read_size=32,
        on_chunk=on_chunk,
    )

    assert worker.start_background() is True
    assert fake.read_started.wait(timeout=1.0) is True
    fake.push(b"\x10\x03")
    assert emitted.wait(timeout=1.0) is True
    worker.stop()

    assert (
        chunks,
        worker.is_running,
        worker.is_started,
        fake.close_calls,
        fake.write_calls,
    ) == (
        [TimestampedByteChunk(timestamp_monotonic_seconds=20.0, payload=b"\x10\x03")],
        False,
        False,
        1,
        0,
    )


def test_stop_joins_background_worker_and_releases_blocked_read():
    fake = BlockingFakeSerial()
    worker = SerialRxWorker(serial=fake)

    assert worker.start_background() is True
    assert fake.read_started.wait(timeout=1.0) is True
    worker.stop(join_timeout_seconds=1.0)

    assert (worker.is_running, worker.is_started, fake.close_calls) == (False, False, 1)


def test_background_stop_race_does_not_clear_stop_or_reopen_serial():
    entered_read_once = Event()
    release_read_once = Event()
    stop_done = Event()
    opened: list[BlockingFakeSerial] = []

    class RaceProbeWorker(SerialRxWorker):
        def read_once(self) -> TimestampedByteChunk | None:
            entered_read_once.set()
            if not release_read_once.wait(timeout=1.0):
                return None
            return super().read_once()

    def factory(**_kwargs):
        fake = BlockingFakeSerial()
        opened.append(fake)
        return fake

    worker = RaceProbeWorker(serial_factory=factory)

    assert worker.start_background() is True
    assert entered_read_once.wait(timeout=1.0) is True
    stopper = Thread(
        target=lambda: (worker.stop(join_timeout_seconds=1.0), stop_done.set()),
        daemon=True,
    )
    stopper.start()
    assert opened[0].closed.wait(timeout=1.0) is True
    release_read_once.set()
    assert stop_done.wait(timeout=1.5) is True
    stopper.join(timeout=1.0)

    outcome = (
        len(opened),
        worker.is_running,
        worker.is_started,
        [fake.close_calls for fake in opened],
    )
    worker.stop(join_timeout_seconds=0.2)

    assert outcome == (1, False, False, [1])


def test_repeated_background_start_stop_releases_each_factory_resource_once():
    opened: list[BlockingFakeSerial] = []

    def factory(**_kwargs):
        fake = BlockingFakeSerial()
        opened.append(fake)
        return fake

    worker = SerialRxWorker(serial_factory=factory)

    assert worker.start_background() is True
    assert opened[-1].read_started.wait(timeout=1.0) is True
    worker.stop()
    worker.stop()
    assert worker.start_background() is True
    assert opened[-1].read_started.wait(timeout=1.0) is True
    worker.stop()

    assert ([fake.close_calls for fake in opened], len(opened)) == ([1, 1], 2)


def test_public_worker_boundary_exposes_no_tx_api_and_imports_no_forbidden_layers():
    public_names = {
        name.lower() for name in dir(serial_worker) if not name.startswith("_")
    }
    public_names.update(
        name.lower() for name in dir(SerialRxWorker) if not name.startswith("_")
    )
    source = Path(serial_worker.__file__).read_text(encoding="utf-8")

    assert (
        any(
            blocked in name
            for blocked in ("write", "tx", "transmit", "send", "request")
            for name in public_names
        ),
        "PySide6" in source,
        "sqlite3" in source,
        "modbus_live_scan.protocol" in source,
        "modbus_live_scan.storage" in source,
        "modbus_live_scan.domain" in source,
        "modbus_live_scan.export" in source,
        "modbus_live_scan.ui" in source,
    ) == (False, False, False, False, False, False, False, False)


class ManualClock:
    def __init__(self, ticks: list[float] | None = None) -> None:
        self._ticks = list(ticks or [0.0])
        self.calls = 0

    def __call__(self) -> float:
        self.calls += 1
        if len(self._ticks) == 1:
            return self._ticks[0]
        return self._ticks.pop(0)


class FakeSerial:
    def __init__(
        self,
        reads: list[bytes | bytearray | BaseException],
        *,
        close_error: BaseException | None = None,
    ) -> None:
        self._reads = list(reads)
        self._close_error = close_error
        self.read_sizes: list[int] = []
        self.close_calls = 0
        self.write_calls = 0

    def read(self, size: int) -> bytes | bytearray:
        self.read_sizes.append(size)
        if not self._reads:
            return b""
        payload = self._reads.pop(0)
        if isinstance(payload, BaseException):
            raise payload
        return payload

    def close(self) -> None:
        self.close_calls += 1
        if self._close_error is not None:
            raise self._close_error

    def write(self, _payload: bytes) -> None:
        self.write_calls += 1
        raise AssertionError("RX worker must not write to serial")


class BlockingFakeSerial:
    def __init__(self) -> None:
        self._payloads: Queue[bytes | bytearray | BaseException] = Queue()
        self.closed = Event()
        self.read_started = Event()
        self.read_sizes: list[int] = []
        self.close_calls = 0
        self.write_calls = 0

    def push(self, payload: bytes | bytearray | BaseException) -> None:
        self._payloads.put(payload)

    def read(self, size: int) -> bytes | bytearray:
        self.read_sizes.append(size)
        self.read_started.set()
        while not self.closed.is_set():
            try:
                payload = self._payloads.get(timeout=0.01)
            except Empty:
                continue
            if isinstance(payload, BaseException):
                raise payload
            return payload
        return b""

    def close(self) -> None:
        self.close_calls += 1
        self.closed.set()

    def write(self, _payload: bytes) -> None:
        self.write_calls += 1
        raise AssertionError("RX worker must not write to serial")
