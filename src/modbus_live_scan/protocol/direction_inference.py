"""Shared passive request/response inference for live capture and replay."""

from __future__ import annotations

import copy as _copy
from dataclasses import replace

from modbus_live_scan.protocol import adu as _adu
from modbus_live_scan.protocol import function_decode as _function_decode
from modbus_live_scan.protocol import transaction_matcher as _transaction_matcher

_MATCHED_STATES = frozenset(
    {
        _transaction_matcher.TransactionState.CONFIRMED,
        _transaction_matcher.TransactionState.EXCEPTION,
    }
)


def infer_decode(
    matcher: _transaction_matcher.TransactionMatcher,
    shape: _adu.AduShape,
    frame_id: str,
    timestamp: float,
) -> _function_decode.FunctionDecode:
    response_decode = _function_decode.decode_function(
        shape,
        _function_decode.MessageRole.RESPONSE,
    )
    if shape.is_exception_response:
        return response_decode

    request_decode = _function_decode.decode_function(
        shape,
        _function_decode.MessageRole.REQUEST,
    )
    response_diagnostics = _response_candidate_diagnostics(
        matcher,
        frame_id=frame_id,
        timestamp=timestamp,
        slave_address=shape.slave_address,
        response_decode=response_decode,
    )
    if response_diagnostics is not None:
        return replace(
            response_decode,
            diagnostics=(*response_decode.diagnostics, *response_diagnostics),
        )
    if request_decode.status == _function_decode.FunctionDecodeStatus.DECODED:
        if (
            request_decode.shape == _function_decode.FunctionShape.READ_REQUEST
            and response_decode.status == _function_decode.FunctionDecodeStatus.DECODED
        ):
            return replace(request_decode, diagnostics=(*request_decode.diagnostics, "dual_shape"))
        return request_decode
    if response_decode.status == _function_decode.FunctionDecodeStatus.DECODED:
        return response_decode
    return request_decode


def _response_candidate_diagnostics(
    matcher: _transaction_matcher.TransactionMatcher,
    *,
    frame_id: str,
    timestamp: float,
    slave_address: int | None,
    response_decode: _function_decode.FunctionDecode,
) -> tuple[str, ...] | None:
    if matcher.pending_count == 0 or slave_address is None:
        return None
    observed = _transaction_matcher.ObservedFrame(
        frame_id=frame_id,
        timestamp=timestamp,
        slave_address=slave_address,
        decoded=response_decode,
    )
    same_write_target = matcher.has_pending_write_target(observed)
    trial_matcher = _copy.deepcopy(matcher)
    facts = trial_matcher.observe(observed)
    for fact in facts:
        if fact.state in _MATCHED_STATES:
            return ()
        if (
            fact.state == _transaction_matcher.TransactionState.ORPHAN_RESPONSE
            and "write_echo_mismatch" in fact.diagnostics
            and same_write_target
        ):
            return ("write_echo_mismatch",)
    return None
