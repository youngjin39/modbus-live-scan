"""Background live capture runner that reports progress through Qt signals."""

from __future__ import annotations

import sqlite3
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from PySide6 import QtCore

from modbus_live_scan.capture.event_rows import EventLogRow
from modbus_live_scan.capture.live_capture import (
    LiveCaptureCounters,
    LiveCaptureResult,
    LiveCaptureService,
)
from modbus_live_scan.capture.serial_port import open_rx_serial_port
from modbus_live_scan.capture.serial_profiles import SerialProfile
from modbus_live_scan.domain.map import SlaveMap
from modbus_live_scan.storage.map_repository import MapRepository
from modbus_live_scan.storage.map_snapshot import load_project_slave_maps
from modbus_live_scan.storage.session_repository import RawFrameEventRecord

DEFAULT_PROGRESS_INTERVAL_SECONDS = 0.25
# Real-port reads return after an inter-byte timeout (>= 1 ms) plus USB and scheduling delay.
REAL_PORT_TIMING_TOLERANCE_SECONDS = 0.005
DEFAULT_READS_PER_CYCLE = 8
_IDLE_WAIT_SECONDS = 0.01


@dataclass(frozen=True, slots=True)
class CaptureRequest:
    database_path: Path
    project_id: int
    port: str
    profile: SerialProfile


@dataclass(frozen=True, slots=True)
class CaptureProgress:
    """One GUI update; `slave_maps` is None when the stored map did not change."""

    status: str
    counters: LiveCaptureCounters
    slave_maps: tuple[SlaveMap, ...] | None
    new_raw_frames: tuple[RawFrameEventRecord, ...]
    message: str = ""
    new_decoded_frames: tuple[EventLogRow, ...] = ()
    new_transactions: tuple[EventLogRow, ...] = ()
    new_map_updates: tuple[EventLogRow, ...] = ()
    new_diagnostics: tuple[EventLogRow, ...] = ()


type CaptureServiceFactory = Callable[[sqlite3.Connection, CaptureRequest], LiveCaptureService]


def default_capture_service(
    conn: sqlite3.Connection,
    request: CaptureRequest,
) -> LiveCaptureService:
    serial_profile = MapRepository(conn).ensure_serial_profile(
        name=request.profile.name,
        baud_rate=request.profile.baud_rate,
        data_bits=request.profile.data_bits,
        parity=request.profile.parity,
        stop_bits=request.profile.stop_bits,
        response_timeout_ms=round(request.profile.response_timeout_seconds * 1000),
    )
    return LiveCaptureService(
        database=conn,
        project_id=request.project_id,
        serial_profile_id=serial_profile.id,
        serial_factory=open_rx_serial_port,
        port=request.port,
        profile=request.profile,
        retain_events=False,
        timing_tolerance_seconds=REAL_PORT_TIMING_TOLERANCE_SECONDS,
        transaction_timeout_seconds=request.profile.response_timeout_seconds,
    )


class CaptureWorker(QtCore.QObject):
    """Runs one capture session on a worker thread; the SQLite connection lives there."""

    progressed = QtCore.Signal(object)
    finished = QtCore.Signal(object)

    def __init__(
        self,
        request: CaptureRequest,
        service_factory: CaptureServiceFactory,
        *,
        progress_interval_seconds: float = DEFAULT_PROGRESS_INTERVAL_SECONDS,
        reads_per_cycle: int = DEFAULT_READS_PER_CYCLE,
    ) -> None:
        super().__init__()
        self._request = request
        self._service_factory = service_factory
        self._progress_interval_seconds = progress_interval_seconds
        self._reads_per_cycle = reads_per_cycle
        self._stop_event = threading.Event()
        self._map_updates = 0

    def request_stop(self) -> None:
        self._stop_event.set()

    @QtCore.Slot()
    def run(self) -> None:
        try:
            outcome = self._capture()
        except Exception as exc:  # the worker thread must always report back
            outcome = CaptureProgress(
                status="error",
                counters=LiveCaptureCounters(),
                slave_maps=None,
                new_raw_frames=(),
                message=f"Capture failed: {exc}",
            )
        self.finished.emit(outcome)

    def _capture(self) -> CaptureProgress:
        conn = sqlite3.connect(self._request.database_path)
        try:
            conn.execute("PRAGMA foreign_keys = ON")
            service = self._service_factory(conn, self._request)
            try:
                try:
                    return self._run_session(conn, service)
                except Exception as exc:
                    service.fail(str(exc))
                    raise
                finally:
                    service.close()
                    conn.commit()
            except Exception as exc:
                service.fail(str(exc))
                return CaptureProgress(
                    status="error",
                    counters=service.result(include_events=False).counters,
                    slave_maps=None,
                    new_raw_frames=(),
                    message=f"Capture failed: {service.failure}",
                    new_diagnostics=service.drain_diagnostics(),
                )
        finally:
            conn.close()

    def _run_session(
        self,
        conn: sqlite3.Connection,
        service: LiveCaptureService,
    ) -> CaptureProgress:
        if not service.start():
            conn.commit()
            return CaptureProgress(
                status="failed",
                counters=LiveCaptureCounters(),
                slave_maps=None,
                new_raw_frames=(),
                message=_open_failure_message(self._request.port, service),
                new_diagnostics=service.drain_diagnostics(),
            )
        conn.commit()

        last_emit = 0.0
        while not self._stop_event.is_set():
            bytes_before = service.result(include_events=False).counters.bytes_read
            result = service.process_available(
                max_reads=self._reads_per_cycle,
                include_events=False,
            )
            conn.commit()
            if service.failure is not None:
                break
            now = time.monotonic()
            if now - last_emit >= self._progress_interval_seconds:
                self.progressed.emit(self._progress(conn, service, result, status="capturing"))
                last_emit = now
            if result.counters.bytes_read == bytes_before:
                self._stop_event.wait(_IDLE_WAIT_SECONDS)

        result = service.stop()
        conn.commit()
        return self._progress(
            conn,
            service,
            result,
            status=result.status,
            message=service.failure or "",
            reload_maps=True,
        )

    def _progress(
        self,
        conn: sqlite3.Connection,
        service: LiveCaptureService,
        result: LiveCaptureResult,
        *,
        status: str,
        message: str = "",
        reload_maps: bool = False,
    ) -> CaptureProgress:
        new_raw_frames = service.drain_raw_frames()
        slave_maps = None
        if reload_maps or result.counters.map_updates != self._map_updates:
            self._map_updates = result.counters.map_updates
            slave_maps = load_project_slave_maps(conn, project_id=self._request.project_id)
        return CaptureProgress(
            status=status,
            counters=result.counters,
            slave_maps=slave_maps,
            new_raw_frames=new_raw_frames,
            new_decoded_frames=service.drain_decoded_frames(),
            new_transactions=service.drain_transactions(),
            new_map_updates=service.drain_map_updates(),
            new_diagnostics=service.drain_diagnostics(),
            message=message,
        )


class CaptureRunner(QtCore.QObject):
    """Owns the worker thread for one capture at a time."""

    progressed = QtCore.Signal(object)
    finished = QtCore.Signal(object)

    def __init__(
        self,
        service_factory: CaptureServiceFactory | None = None,
        parent: QtCore.QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._service_factory = service_factory or default_capture_service
        self._thread: QtCore.QThread | None = None
        self._worker: CaptureWorker | None = None

    @property
    def is_running(self) -> bool:
        return self._thread is not None

    def start(self, request: CaptureRequest) -> bool:
        if self._thread is not None:
            return False
        thread = QtCore.QThread()
        worker = CaptureWorker(request, self._service_factory)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.progressed.connect(self.progressed)
        worker.finished.connect(self._handle_worker_finished)
        self._thread = thread
        self._worker = worker
        thread.start()
        return True

    def request_stop(self) -> None:
        if self._worker is not None:
            self._worker.request_stop()

    def stop_and_wait(self, timeout_ms: int = 10_000) -> bool:
        """Stop the capture and block until the session is closed (window shutdown)."""
        thread = self._thread
        if thread is None:
            return True
        worker = self._worker
        if worker is not None:
            worker.finished.disconnect(self._handle_worker_finished)
        self.request_stop()
        thread.quit()
        finished = thread.wait(timeout_ms)
        if finished:
            self._release()
        elif worker is not None:
            # Still stopping: keep reporting so a later close or the GUI can finish it.
            worker.finished.connect(self._handle_worker_finished)
        return finished

    @QtCore.Slot(object)
    def _handle_worker_finished(self, outcome: CaptureProgress) -> None:
        thread = self._thread
        if thread is not None:
            thread.quit()
            thread.wait()
        self._release()
        self.finished.emit(outcome)

    def _release(self) -> None:
        # The thread has finished, so Python can drop both objects from here.
        self._worker = None
        self._thread = None


def _open_failure_message(port: str, service: LiveCaptureService) -> str:
    for diagnostic in reversed(service.serial_diagnostics):
        if diagnostic.phase == "open":
            return f"Could not open {port}: {diagnostic.message}"
    return f"Could not open {port}."


__all__ = [
    "CaptureProgress",
    "CaptureRequest",
    "CaptureRunner",
    "CaptureServiceFactory",
    "CaptureWorker",
    "REAL_PORT_TIMING_TOLERANCE_SECONDS",
    "default_capture_service",
]
