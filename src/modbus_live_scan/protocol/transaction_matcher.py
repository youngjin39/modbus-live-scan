"""Transaction matching for decoded Modbus RTU function facts."""

from __future__ import annotations

from dataclasses import dataclass, replace
from enum import StrEnum

from modbus_live_scan.protocol.function_decode import (
    ExceptionPayload,
    FunctionDecode,
    FunctionDecodeStatus,
    FunctionShape,
    MessageRole,
    ModbusTable,
    ReadBitsResponsePayload,
    ReadRegistersResponsePayload,
    ReadRequestPayload,
    WriteMultipleRequestPayload,
    WriteMultipleResponsePayload,
    WriteSinglePayload,
)


class TransactionState(StrEnum):
    PENDING_REQUEST = "pending_request"
    CONFIRMED = "confirmed"
    EXCEPTION = "exception"
    TIMEOUT = "timeout"
    ORPHAN_RESPONSE = "orphan_response"
    BROADCAST_REQUEST = "broadcast_request"
    AMBIGUOUS = "ambiguous"


@dataclass(frozen=True, slots=True)
class ObservedFrame:
    frame_id: str
    timestamp: float
    slave_address: int
    decoded: FunctionDecode
    event_id: str | None = None
    dual_shape: bool = False


@dataclass(frozen=True, slots=True)
class TransactionFact:
    state: TransactionState
    timestamp: float
    slave_address: int | None
    function_code: int | None
    table: ModbusTable | None
    start_address: int | None
    quantity: int | None
    request_frame_id: str | None = None
    response_frame_id: str | None = None
    exception_code: int | None = None
    diagnostics: tuple[str, ...] = ()
    stopped: bool = False
    dual_shape: bool = False


@dataclass(frozen=True, slots=True)
class _RequestSignature:
    slave_address: int
    function_code: int
    shape: FunctionShape
    table: ModbusTable
    start_address: int
    quantity: int
    write_value: int | None = None
    raw_values: bytes = b""


@dataclass(frozen=True, slots=True)
class _PendingRequest:
    frame: ObservedFrame
    signature: _RequestSignature


class TransactionMatcher:
    def __init__(self, *, timeout_seconds: float = 1.0) -> None:
        self._timeout_seconds = timeout_seconds
        self._pending: list[_PendingRequest] = []

    @property
    def pending_count(self) -> int:
        return len(self._pending)

    def has_pending_write_target(self, frame: ObservedFrame) -> bool:
        return any(
            pending.frame.timestamp <= frame.timestamp
            and not self._is_timed_out(pending, frame.timestamp)
            and _is_same_write_target(pending.signature, frame)
            for pending in self._pending
        )

    def observe(self, frame: ObservedFrame) -> tuple[TransactionFact, ...]:
        facts = list(self.expire(frame.timestamp))
        if frame.decoded.role == MessageRole.REQUEST:
            facts.append(self._observe_request(frame))
            return tuple(facts)
        if frame.decoded.role == MessageRole.RESPONSE:
            facts.extend(self._observe_response(frame))
            return tuple(facts)

        facts.append(_ambiguous_fact(frame, "unsupported_message_role"))
        return tuple(facts)

    def expire(self, now: float, *, all_pending: bool = False) -> tuple[TransactionFact, ...]:
        facts: list[TransactionFact] = []
        remaining: list[_PendingRequest] = []
        for pending in self._pending:
            if all_pending or self._is_timed_out(pending, now):
                state = (
                    TransactionState.AMBIGUOUS
                    if pending.frame.dual_shape
                    else TransactionState.TIMEOUT
                )
                facts.append(replace(_pending_fact(state, pending, now), stopped=all_pending))
            else:
                remaining.append(pending)
        self._pending = remaining
        return tuple(facts)

    def _observe_request(self, frame: ObservedFrame) -> TransactionFact:
        signature = _request_signature(frame)
        if frame.slave_address == 0:
            return _request_fact(
                state=TransactionState.BROADCAST_REQUEST,
                frame=frame,
                signature=signature,
                diagnostics=() if signature is not None else _decode_diagnostics(frame),
            )
        if signature is None:
            return _ambiguous_fact(frame, *_decode_diagnostics(frame))

        pending = _PendingRequest(frame=frame, signature=signature)
        self._pending.append(pending)
        return _pending_fact(TransactionState.PENDING_REQUEST, pending, frame.timestamp)

    def _observe_response(self, frame: ObservedFrame) -> tuple[TransactionFact, ...]:
        if frame.decoded.status != FunctionDecodeStatus.DECODED:
            return (_ambiguous_fact(frame, *_decode_diagnostics(frame)),)

        if frame.decoded.shape == FunctionShape.EXCEPTION_RESPONSE:
            return self._observe_exception_response(frame)

        pending = self._nearest_compatible_pending(frame)
        if pending is None:
            return (
                _orphan_fact(
                    frame,
                    self._orphan_diagnostics(frame),
                ),
            )

        self._pending.remove(pending)
        return (_matched_fact(TransactionState.CONFIRMED, pending, frame),)

    def _observe_exception_response(self, frame: ObservedFrame) -> tuple[TransactionFact, ...]:
        pending = self._nearest_exception_pending(frame)
        if pending is None:
            return (_orphan_fact(frame, self._orphan_diagnostics(frame)),)

        self._pending.remove(pending)
        return (_matched_fact(TransactionState.EXCEPTION, pending, frame),)

    def _nearest_compatible_pending(self, frame: ObservedFrame) -> _PendingRequest | None:
        compatible = [
            pending
            for pending in self._pending
            if pending.frame.timestamp <= frame.timestamp
            and not self._is_timed_out(pending, frame.timestamp)
            and _is_compatible_response(pending.signature, frame)
        ]
        if not compatible:
            return None
        return max(compatible, key=lambda pending: pending.frame.timestamp)

    def _nearest_exception_pending(self, frame: ObservedFrame) -> _PendingRequest | None:
        compatible = [
            pending
            for pending in self._pending
            if pending.frame.timestamp <= frame.timestamp
            and not self._is_timed_out(pending, frame.timestamp)
            and pending.signature.slave_address == frame.slave_address
            and pending.signature.function_code == frame.decoded.base_function_code
        ]
        if not compatible:
            return None
        return max(compatible, key=lambda pending: pending.frame.timestamp)

    def _is_timed_out(self, pending: _PendingRequest, now: float) -> bool:
        return now - pending.frame.timestamp > self._timeout_seconds

    def _orphan_diagnostics(self, frame: ObservedFrame) -> tuple[str, ...]:
        if not self._pending:
            return ("no_pending_request",)
        if _has_same_slave_function_pending(self._pending, frame):
            if frame.decoded.shape in {
                FunctionShape.WRITE_SINGLE,
                FunctionShape.WRITE_MULTIPLE_RESPONSE,
            }:
                return ("write_echo_mismatch",)
            return ("response_shape_mismatch",)
        return ("no_matching_pending_request",)


def _request_signature(frame: ObservedFrame) -> _RequestSignature | None:
    decoded = frame.decoded
    if decoded.status != FunctionDecodeStatus.DECODED:
        return None
    if decoded.role != MessageRole.REQUEST:
        return None
    if decoded.base_function_code is None:
        return None

    payload = decoded.payload
    if isinstance(payload, ReadRequestPayload):
        return _RequestSignature(
            slave_address=frame.slave_address,
            function_code=decoded.base_function_code,
            shape=FunctionShape.READ_REQUEST,
            table=payload.table,
            start_address=payload.start_address,
            quantity=payload.quantity,
        )
    if isinstance(payload, WriteSinglePayload):
        return _RequestSignature(
            slave_address=frame.slave_address,
            function_code=decoded.base_function_code,
            shape=FunctionShape.WRITE_SINGLE,
            table=payload.table,
            start_address=payload.address,
            quantity=1,
            write_value=payload.value,
        )
    if isinstance(payload, WriteMultipleRequestPayload):
        return _RequestSignature(
            slave_address=frame.slave_address,
            function_code=decoded.base_function_code,
            shape=FunctionShape.WRITE_MULTIPLE_REQUEST,
            table=payload.table,
            start_address=payload.start_address,
            quantity=payload.quantity,
            raw_values=payload.raw_values,
        )
    return None


def _is_compatible_response(signature: _RequestSignature, frame: ObservedFrame) -> bool:
    decoded = frame.decoded
    if signature.slave_address != frame.slave_address:
        return False
    if signature.function_code != decoded.base_function_code:
        return False

    payload = decoded.payload
    if isinstance(payload, ReadBitsResponsePayload | ReadRegistersResponsePayload):
        return _is_compatible_read_response(signature, payload)
    if isinstance(payload, WriteSinglePayload):
        return _is_compatible_write_single_response(signature, payload)
    if isinstance(payload, WriteMultipleResponsePayload):
        return _is_compatible_write_multiple_response(signature, payload)
    return False


def _is_same_write_target(signature: _RequestSignature, frame: ObservedFrame) -> bool:
    if (
        signature.slave_address != frame.slave_address
        or signature.function_code != frame.decoded.base_function_code
    ):
        return False
    payload = frame.decoded.payload
    if isinstance(payload, WriteSinglePayload):
        return (
            signature.shape == FunctionShape.WRITE_SINGLE
            and signature.start_address == payload.address
        )
    if isinstance(payload, WriteMultipleResponsePayload):
        return (
            signature.shape == FunctionShape.WRITE_MULTIPLE_REQUEST
            and signature.start_address == payload.start_address
        )
    return False


def _is_compatible_read_response(
    signature: _RequestSignature,
    payload: ReadBitsResponsePayload | ReadRegistersResponsePayload,
) -> bool:
    if signature.shape != FunctionShape.READ_REQUEST:
        return False
    if signature.table != payload.table:
        return False
    if isinstance(payload, ReadBitsResponsePayload):
        return payload.byte_count == (signature.quantity + 7) // 8
    return len(payload.registers) == signature.quantity


def _is_compatible_write_single_response(
    signature: _RequestSignature,
    payload: WriteSinglePayload,
) -> bool:
    return (
        signature.shape == FunctionShape.WRITE_SINGLE
        and signature.table == payload.table
        and signature.start_address == payload.address
        and signature.quantity == 1
        and signature.write_value == payload.value
    )


def _is_compatible_write_multiple_response(
    signature: _RequestSignature,
    payload: WriteMultipleResponsePayload,
) -> bool:
    return (
        signature.shape == FunctionShape.WRITE_MULTIPLE_REQUEST
        and signature.table == _write_multiple_table(signature.function_code)
        and signature.start_address == payload.start_address
        and signature.quantity == payload.quantity
    )


def _write_multiple_table(function_code: int) -> ModbusTable | None:
    if function_code == 0x0F:
        return ModbusTable.COILS
    if function_code == 0x10:
        return ModbusTable.HOLDING_REGISTERS
    return None


def _has_same_slave_function_pending(
    pending_requests: list[_PendingRequest],
    frame: ObservedFrame,
) -> bool:
    return any(
        pending.signature.slave_address == frame.slave_address
        and pending.signature.function_code == frame.decoded.base_function_code
        for pending in pending_requests
    )


def _pending_fact(
    state: TransactionState,
    pending: _PendingRequest,
    timestamp: float,
) -> TransactionFact:
    return TransactionFact(
        state=state,
        timestamp=timestamp,
        slave_address=pending.signature.slave_address,
        function_code=pending.signature.function_code,
        table=pending.signature.table,
        start_address=pending.signature.start_address,
        quantity=pending.signature.quantity,
        request_frame_id=pending.frame.frame_id,
        dual_shape=pending.frame.dual_shape,
    )


def _request_fact(
    *,
    state: TransactionState,
    frame: ObservedFrame,
    signature: _RequestSignature | None,
    diagnostics: tuple[str, ...] = (),
) -> TransactionFact:
    return TransactionFact(
        state=state,
        timestamp=frame.timestamp,
        slave_address=frame.slave_address,
        function_code=frame.decoded.base_function_code,
        table=signature.table if signature is not None else None,
        start_address=signature.start_address if signature is not None else None,
        quantity=signature.quantity if signature is not None else None,
        request_frame_id=frame.frame_id,
        diagnostics=diagnostics,
    )


def _matched_fact(
    state: TransactionState,
    pending: _PendingRequest,
    frame: ObservedFrame,
) -> TransactionFact:
    exception_code = None
    if isinstance(frame.decoded.payload, ExceptionPayload):
        exception_code = frame.decoded.payload.exception_code

    return TransactionFact(
        state=state,
        timestamp=frame.timestamp,
        slave_address=pending.signature.slave_address,
        function_code=pending.signature.function_code,
        table=pending.signature.table,
        start_address=pending.signature.start_address,
        quantity=pending.signature.quantity,
        request_frame_id=pending.frame.frame_id,
        response_frame_id=frame.frame_id,
        exception_code=exception_code,
    )


def _orphan_fact(frame: ObservedFrame, diagnostics: tuple[str, ...]) -> TransactionFact:
    return TransactionFact(
        state=TransactionState.ORPHAN_RESPONSE,
        timestamp=frame.timestamp,
        slave_address=frame.slave_address,
        function_code=frame.decoded.base_function_code,
        table=_response_table(frame),
        start_address=_response_start_address(frame),
        quantity=_response_quantity(frame),
        response_frame_id=frame.frame_id,
        exception_code=_exception_code(frame),
        diagnostics=diagnostics,
    )


def _ambiguous_fact(frame: ObservedFrame, *diagnostics: str) -> TransactionFact:
    return TransactionFact(
        state=TransactionState.AMBIGUOUS,
        timestamp=frame.timestamp,
        slave_address=frame.slave_address,
        function_code=frame.decoded.base_function_code,
        table=None,
        start_address=None,
        quantity=None,
        request_frame_id=frame.frame_id if frame.decoded.role == MessageRole.REQUEST else None,
        response_frame_id=frame.frame_id if frame.decoded.role == MessageRole.RESPONSE else None,
        diagnostics=diagnostics,
    )


def _response_table(frame: ObservedFrame) -> ModbusTable | None:
    payload = frame.decoded.payload
    if isinstance(payload, ReadBitsResponsePayload | ReadRegistersResponsePayload):
        return payload.table
    if isinstance(payload, WriteSinglePayload):
        return payload.table
    if isinstance(payload, WriteMultipleResponsePayload) and frame.decoded.base_function_code:
        return _write_multiple_table(frame.decoded.base_function_code)
    return None


def _response_start_address(frame: ObservedFrame) -> int | None:
    payload = frame.decoded.payload
    if isinstance(payload, WriteSinglePayload):
        return payload.address
    if isinstance(payload, WriteMultipleResponsePayload):
        return payload.start_address
    return None


def _response_quantity(frame: ObservedFrame) -> int | None:
    payload = frame.decoded.payload
    if isinstance(payload, WriteSinglePayload):
        return 1
    if isinstance(payload, WriteMultipleResponsePayload):
        return payload.quantity
    if isinstance(payload, ReadBitsResponsePayload):
        return payload.bit_count
    if isinstance(payload, ReadRegistersResponsePayload):
        return len(payload.registers)
    return None


def _exception_code(frame: ObservedFrame) -> int | None:
    if isinstance(frame.decoded.payload, ExceptionPayload):
        return frame.decoded.payload.exception_code
    return None


def _decode_diagnostics(frame: ObservedFrame) -> tuple[str, ...]:
    diagnostics = tuple(frame.decoded.diagnostics)
    if diagnostics:
        return diagnostics
    return (frame.decoded.status.value,)


__all__ = [
    "ObservedFrame",
    "TransactionFact",
    "TransactionMatcher",
    "TransactionState",
]
