"""Serialization-ready domain events for decoded Modbus evidence."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, fields
from enum import Enum, StrEnum

from modbus_live_scan.protocol.adu import AduShape
from modbus_live_scan.protocol.function_decode import FunctionDecode

type JsonValue = str | int | float | bool | None | list["JsonValue"] | dict[str, "JsonValue"]


class EventType(StrEnum):
    RAW_FRAME = "raw_frame"
    DECODED_ADU = "decoded_adu"
    FUNCTION_DECODED = "function_decoded"
    DIAGNOSTIC = "diagnostic"


class TimingStatus(StrEnum):
    COMPLETE = "complete"
    GAP_SPLIT = "gap_split"
    INCOMPLETE = "incomplete"
    OVERSIZE = "oversize"


class CrcStatus(StrEnum):
    VALID = "valid"
    INVALID = "invalid"
    MISSING = "missing"


class DiagnosticSeverity(StrEnum):
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"


@dataclass(frozen=True, slots=True)
class RawFrameEvent:
    event_id: str
    frame_id: str
    raw_bytes: bytes
    timing_status: TimingStatus
    crc_status: CrcStatus
    captured_at: str | None = None
    started_at: str | None = None
    ended_at: str | None = None
    source_label: str | None = None

    def to_record(self) -> dict[str, JsonValue]:
        record: dict[str, JsonValue] = {
            "type": EventType.RAW_FRAME.value,
            "event_id": self.event_id,
            "frame_id": self.frame_id,
        }
        _set_if_present(record, "captured_at", self.captured_at)
        _set_if_present(record, "timestamp_start", self.started_at)
        _set_if_present(record, "timestamp_end", self.ended_at)
        record.update(
            {
                "raw_hex": _hex(self.raw_bytes),
                "length": len(self.raw_bytes),
                "timing_status": self.timing_status.value,
                "crc_status": self.crc_status.value,
            }
        )
        _set_if_present(record, "source_label", self.source_label)
        return record

    def to_dict(self) -> dict[str, JsonValue]:
        return self.to_record()


@dataclass(frozen=True, slots=True)
class DecodedAduEvent:
    event_id: str
    timestamp: str
    source_frame_id: str
    raw_bytes: bytes
    status: str
    crc_valid: bool
    crc_bytes: bytes
    slave_address: int | None
    address_class: str | None
    is_mappable_address: bool
    function_code: int | None
    base_function_code: int | None
    function_code_status: str | None
    is_exception_response: bool
    pdu_bytes: bytes
    data_bytes: bytes

    @classmethod
    def from_adu_shape(
        cls,
        *,
        event_id: str,
        timestamp: str,
        source_frame_id: str,
        adu: AduShape,
    ) -> DecodedAduEvent:
        return cls(
            event_id=event_id,
            timestamp=timestamp,
            source_frame_id=source_frame_id,
            raw_bytes=adu.raw_frame,
            status=adu.status.value,
            crc_valid=adu.crc_valid,
            crc_bytes=adu.crc,
            slave_address=adu.slave_address,
            address_class=_optional_enum_value(adu.address_class),
            is_mappable_address=adu.is_mappable_address,
            function_code=adu.function_code,
            base_function_code=adu.base_function_code,
            function_code_status=_optional_enum_value(adu.function_code_status),
            is_exception_response=adu.is_exception_response,
            pdu_bytes=adu.pdu,
            data_bytes=adu.data,
        )

    def to_record(self) -> dict[str, JsonValue]:
        return {
            "type": EventType.DECODED_ADU.value,
            "event_id": self.event_id,
            "timestamp": self.timestamp,
            "source_frame_id": self.source_frame_id,
            "raw_hex": _hex(self.raw_bytes),
            "status": self.status,
            "crc_valid": self.crc_valid,
            "crc_hex": _hex(self.crc_bytes),
            "slave_address": self.slave_address,
            "address_class": self.address_class,
            "is_mappable_address": self.is_mappable_address,
            "function_code": self.function_code,
            "base_function_code": self.base_function_code,
            "function_code_status": self.function_code_status,
            "is_exception_response": self.is_exception_response,
            "pdu_hex": _hex(self.pdu_bytes),
            "data_hex": _hex(self.data_bytes),
        }

    def to_dict(self) -> dict[str, JsonValue]:
        return self.to_record()


@dataclass(frozen=True, slots=True)
class FunctionDecodedEvent:
    event_id: str
    timestamp: str
    source_frame_id: str
    status: str
    role: str
    function_code: int | None
    base_function_code: int | None
    shape: str
    diagnostics: tuple[str, ...]
    raw_data: bytes
    payload: object | None

    @classmethod
    def from_function_decode(
        cls,
        *,
        event_id: str,
        timestamp: str,
        source_frame_id: str,
        decoded: FunctionDecode,
    ) -> FunctionDecodedEvent:
        return cls(
            event_id=event_id,
            timestamp=timestamp,
            source_frame_id=source_frame_id,
            status=decoded.status.value,
            role=decoded.role.value,
            function_code=decoded.function_code,
            base_function_code=decoded.base_function_code,
            shape=decoded.shape.value,
            diagnostics=decoded.diagnostics,
            raw_data=decoded.raw_data,
            payload=decoded.payload,
        )

    def to_record(self) -> dict[str, JsonValue]:
        return {
            "type": EventType.FUNCTION_DECODED.value,
            "event_id": self.event_id,
            "timestamp": self.timestamp,
            "source_frame_id": self.source_frame_id,
            "status": self.status,
            "role": self.role,
            "function_code": self.function_code,
            "base_function_code": self.base_function_code,
            "shape": self.shape,
            "diagnostics": list(self.diagnostics),
            "raw_data_hex": _hex(self.raw_data),
            "payload": _payload_record(self.payload),
        }

    def to_dict(self) -> dict[str, JsonValue]:
        return self.to_record()


@dataclass(frozen=True, slots=True)
class DiagnosticEvent:
    event_id: str
    timestamp: str
    code: str
    message: str
    severity: DiagnosticSeverity
    source_frame_id: str | None = None
    raw_bytes: bytes | None = None
    details: Mapping[str, object] | None = None
    affects_map: bool = False

    def to_record(self) -> dict[str, JsonValue]:
        record: dict[str, JsonValue] = {
            "type": EventType.DIAGNOSTIC.value,
            "event_id": self.event_id,
            "timestamp": self.timestamp,
            "code": self.code,
            "message": self.message,
            "severity": self.severity.value,
        }
        _set_if_present(record, "source_frame_id", self.source_frame_id)
        if self.raw_bytes is not None:
            record["raw_hex"] = _hex(self.raw_bytes)
        if self.details is not None:
            record["details"] = _json_value(dict(self.details))
        record["affects_map"] = self.affects_map
        return record

    def to_dict(self) -> dict[str, JsonValue]:
        return self.to_record()


def _payload_record(payload: object | None) -> dict[str, JsonValue] | None:
    if payload is None:
        return None

    record: dict[str, JsonValue] = {}
    for field in fields(payload):
        value = getattr(payload, field.name)
        if isinstance(value, bytes):
            record[f"{field.name}_hex"] = _hex(value)
        else:
            record[field.name] = _json_value(value)
    return record


def _json_value(value: object) -> JsonValue:
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, bytes):
        return _hex(value)
    if isinstance(value, tuple | list):
        return [_json_value(item) for item in value]
    if isinstance(value, dict):
        return {str(key): _json_value(item) for key, item in value.items()}
    return value


def _optional_enum_value(value: Enum | None) -> str | None:
    if value is None:
        return None
    return value.value


def _set_if_present(record: dict[str, JsonValue], key: str, value: JsonValue) -> None:
    if value is not None:
        record[key] = value


def _hex(data: bytes) -> str:
    return data.hex().upper()


__all__ = [
    "CrcStatus",
    "DecodedAduEvent",
    "DiagnosticEvent",
    "DiagnosticSeverity",
    "EventType",
    "FunctionDecodedEvent",
    "RawFrameEvent",
    "TimingStatus",
]
