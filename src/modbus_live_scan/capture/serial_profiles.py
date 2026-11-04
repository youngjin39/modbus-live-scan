"""Pure serial profile validation and injected COM-port discovery."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from typing import Any

DEFAULT_READ_TIMEOUT_SECONDS = 0.1
DEFAULT_PROFILE_NAME = "Passive RX 9600 8E1"
SUPPORTED_BAUD_RATES = (1200, 2400, 4800, 9600, 19200, 38400, 57600, 115200)
SUPPORTED_DATA_BITS = (7, 8)
SUPPORTED_PARITY = ("E", "N", "O")
SUPPORTED_STOP_BITS = (1.0, 1.5, 2.0)

type PortProvider = Callable[[], Iterable[Any]]


@dataclass(frozen=True, slots=True)
class ValidationDiagnostic:
    field: str
    message: str


@dataclass(frozen=True, slots=True)
class ValidationResult:
    diagnostics: tuple[ValidationDiagnostic, ...] = ()

    @property
    def is_valid(self) -> bool:
        return not self.diagnostics


@dataclass(frozen=True, slots=True)
class SerialProfile:
    name: str
    baud_rate: int
    data_bits: int
    parity: str
    stop_bits: float
    read_timeout_seconds: float = DEFAULT_READ_TIMEOUT_SECONDS
    is_default: bool = False
    response_timeout_seconds: float = 1.0

    def to_storage_fields(self) -> dict[str, int | float | str]:
        return {
            "name": self.name,
            "baud_rate": self.baud_rate,
            "data_bits": self.data_bits,
            "parity": self.parity.upper(),
            "stop_bits": float(self.stop_bits),
            "is_default": int(self.is_default),
            "response_timeout_ms": round(self.response_timeout_seconds * 1000),
        }

    @classmethod
    def from_storage_fields(
        cls,
        fields: Mapping[str, Any] | object,
        *,
        read_timeout_seconds: float = DEFAULT_READ_TIMEOUT_SECONDS,
    ) -> SerialProfile:
        return cls(
            name=str(_field_value(fields, "name")),
            baud_rate=int(_field_value(fields, "baud_rate")),
            data_bits=int(_field_value(fields, "data_bits")),
            parity=str(_field_value(fields, "parity")).upper(),
            stop_bits=float(_field_value(fields, "stop_bits")),
            read_timeout_seconds=read_timeout_seconds,
            is_default=bool(_field_value(fields, "is_default")),
            response_timeout_seconds=_response_timeout_ms(fields) / 1000,
        )

    def validate(self) -> ValidationResult:
        return validate_serial_profile(self)


DEFAULT_SERIAL_PROFILE = SerialProfile(
    name=DEFAULT_PROFILE_NAME,
    baud_rate=9600,
    data_bits=8,
    parity="E",
    stop_bits=1.0,
    read_timeout_seconds=DEFAULT_READ_TIMEOUT_SECONDS,
    is_default=True,
)


@dataclass(frozen=True, slots=True)
class PortInfo:
    device: str
    name: str = ""
    description: str = ""
    hwid: str = ""
    manufacturer: str | None = None
    serial_number: str | None = None
    location: str | None = None


@dataclass(frozen=True, slots=True)
class PortDiscoveryDiagnostic:
    message: str
    record_index: int | None = None


@dataclass(frozen=True, slots=True)
class PortDiscoveryResult:
    ports: tuple[PortInfo, ...] = ()
    diagnostics: tuple[PortDiscoveryDiagnostic, ...] = ()


def validate_serial_profile(profile: SerialProfile) -> ValidationResult:
    diagnostics: list[ValidationDiagnostic] = []
    parity = profile.parity.upper()

    if profile.baud_rate not in SUPPORTED_BAUD_RATES:
        diagnostics.append(
            ValidationDiagnostic(
                field="baud_rate",
                message=(
                    f"baud_rate {profile.baud_rate} is not supported; "
                    f"supported baud rates: {_format_supported(SUPPORTED_BAUD_RATES)}"
                ),
            )
        )
    if profile.data_bits not in SUPPORTED_DATA_BITS:
        diagnostics.append(
            ValidationDiagnostic(
                field="data_bits",
                message=(
                    f"data_bits {profile.data_bits} is not supported; "
                    f"supported data bits: {_format_supported(SUPPORTED_DATA_BITS)}"
                ),
            )
        )
    if parity not in SUPPORTED_PARITY:
        diagnostics.append(
            ValidationDiagnostic(
                field="parity",
                message=(
                    f"parity {profile.parity} is not supported; "
                    f"supported parity: {_format_supported(SUPPORTED_PARITY)}"
                ),
            )
        )
    if float(profile.stop_bits) not in SUPPORTED_STOP_BITS:
        diagnostics.append(
            ValidationDiagnostic(
                field="stop_bits",
                message=(
                    f"stop_bits {_format_number(profile.stop_bits)} is not supported; "
                    f"supported stop bits: {_format_supported(SUPPORTED_STOP_BITS)}"
                ),
            )
        )
    if profile.read_timeout_seconds <= 0:
        diagnostics.append(
            ValidationDiagnostic(
                field="read_timeout_seconds",
                message="read_timeout_seconds must be greater than 0",
            )
        )
    if not 0.01 <= profile.response_timeout_seconds <= 60.0:
        diagnostics.append(
            ValidationDiagnostic(
                field="response_timeout_seconds",
                message="response_timeout_seconds must be between 0.01 and 60.0",
            )
        )

    return ValidationResult(tuple(diagnostics))


def discover_serial_ports(provider: PortProvider | None = None) -> PortDiscoveryResult:
    source = provider or _pyserial_com_port_provider
    try:
        raw_records = tuple(source())
    except (ImportError, OSError, RuntimeError) as exc:
        return PortDiscoveryResult(
            diagnostics=(PortDiscoveryDiagnostic(message=f"port provider failed: {exc}"),)
        )

    ports: list[PortInfo] = []
    diagnostics: list[PortDiscoveryDiagnostic] = []
    for index, raw_record in enumerate(raw_records, start=1):
        try:
            ports.append(_coerce_port_info(raw_record, record_index=index))
        except ValueError as exc:
            diagnostics.append(
                PortDiscoveryDiagnostic(message=str(exc), record_index=index)
            )

    return PortDiscoveryResult(
        ports=tuple(sorted(ports, key=_port_sort_key)),
        diagnostics=tuple(diagnostics),
    )


def _pyserial_com_port_provider() -> Iterable[Any]:
    from serial.tools import list_ports

    return list_ports.comports()


def _coerce_port_info(raw_record: Any, *, record_index: int) -> PortInfo:
    if isinstance(raw_record, Mapping):
        device = _optional_string(raw_record.get("device") or raw_record.get("port"))
        if not device:
            raise ValueError(f"port record {record_index} missing device")
        return PortInfo(
            device=device,
            name=_optional_string(raw_record.get("name")) or "",
            description=_optional_string(raw_record.get("description")) or "",
            hwid=_optional_string(raw_record.get("hwid")) or "",
            manufacturer=_optional_string(raw_record.get("manufacturer")),
            serial_number=_optional_string(raw_record.get("serial_number")),
            location=_optional_string(raw_record.get("location")),
        )

    if isinstance(raw_record, tuple | list):
        if not raw_record:
            raise ValueError(f"port record {record_index} missing device")
        device = _optional_string(raw_record[0])
        if not device:
            raise ValueError(f"port record {record_index} missing device")
        description = _optional_string(raw_record[1]) or "" if len(raw_record) > 1 else ""
        hwid = _optional_string(raw_record[2]) or "" if len(raw_record) > 2 else ""
        return PortInfo(
            device=device,
            description=description,
            hwid=hwid,
        )

    device = _optional_string(getattr(raw_record, "device", None))
    if not device:
        raise ValueError(f"port record {record_index} missing device")
    return PortInfo(
        device=device,
        name=_optional_string(getattr(raw_record, "name", None)) or "",
        description=_optional_string(getattr(raw_record, "description", None)) or "",
        hwid=_optional_string(getattr(raw_record, "hwid", None)) or "",
        manufacturer=_optional_string(getattr(raw_record, "manufacturer", None)),
        serial_number=_optional_string(getattr(raw_record, "serial_number", None)),
        location=_optional_string(getattr(raw_record, "location", None)),
    )


def _port_sort_key(port: PortInfo) -> tuple[int, int, str, str, str]:
    normalized = port.device.upper()
    if normalized.startswith("COM") and normalized[3:].isdigit():
        return (0, int(normalized[3:]), normalized, port.description.lower(), port.hwid)
    return (1, 0, normalized, port.description.lower(), port.hwid)


def _response_timeout_ms(fields: Mapping[str, Any] | object) -> int:
    if isinstance(fields, Mapping):
        return int(fields.get("response_timeout_ms", 1000))
    return int(getattr(fields, "response_timeout_ms", 1000))


def _field_value(fields: Mapping[str, Any] | object, name: str) -> Any:
    if isinstance(fields, Mapping):
        if name not in fields:
            raise ValueError(f"storage fields missing {name}")
        return fields[name]
    if not hasattr(fields, name):
        raise ValueError(f"storage fields missing {name}")
    return getattr(fields, name)


def _optional_string(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    return text


def _format_supported(values: tuple[int | float | str, ...]) -> str:
    return ", ".join(
        _format_number(value) if isinstance(value, int | float) else value
        for value in values
    )


def _format_number(value: int | float) -> str:
    return f"{value:g}"


__all__ = [
    "DEFAULT_PROFILE_NAME",
    "DEFAULT_READ_TIMEOUT_SECONDS",
    "DEFAULT_SERIAL_PROFILE",
    "PortDiscoveryDiagnostic",
    "PortDiscoveryResult",
    "PortInfo",
    "SerialProfile",
    "SUPPORTED_BAUD_RATES",
    "SUPPORTED_DATA_BITS",
    "SUPPORTED_PARITY",
    "SUPPORTED_STOP_BITS",
    "ValidationDiagnostic",
    "ValidationResult",
    "discover_serial_ports",
    "validate_serial_profile",
]
