from dataclasses import dataclass

from modbus_live_scan.capture import serial_profiles
from modbus_live_scan.capture.serial_profiles import (
    DEFAULT_READ_TIMEOUT_SECONDS,
    DEFAULT_SERIAL_PROFILE,
    PortInfo,
    SerialProfile,
    discover_serial_ports,
    validate_serial_profile,
)


def test_default_serial_profile_is_passive_rx_9600_8e1_with_positive_timeout():
    assert (
        DEFAULT_SERIAL_PROFILE.name,
        DEFAULT_SERIAL_PROFILE.baud_rate,
        DEFAULT_SERIAL_PROFILE.data_bits,
        DEFAULT_SERIAL_PROFILE.parity,
        DEFAULT_SERIAL_PROFILE.stop_bits,
        DEFAULT_SERIAL_PROFILE.read_timeout_seconds > 0,
        DEFAULT_SERIAL_PROFILE.is_default,
    ) == (
        "Passive RX 9600 8E1",
        9600,
        8,
        "E",
        1.0,
        True,
        True,
    )


def test_validation_accepts_supported_profile_values():
    result = validate_serial_profile(
        SerialProfile(
            name="Passive RX bench link",
            baud_rate=38400,
            data_bits=7,
            parity="O",
            stop_bits=2,
            read_timeout_seconds=0.25,
            is_default=False,
        )
    )

    assert (result.is_valid, result.diagnostics) == (True, ())


def test_validation_rejects_unsupported_values_with_clear_diagnostics():
    result = validate_serial_profile(
        SerialProfile(
            name="bad profile",
            baud_rate=12345,
            data_bits=6,
            parity="M",
            stop_bits=3,
            read_timeout_seconds=0,
            is_default=False,
        )
    )

    assert tuple(d.message for d in result.diagnostics) == (
        "baud_rate 12345 is not supported; supported baud rates: "
        "1200, 2400, 4800, 9600, 19200, 38400, 57600, 115200",
        "data_bits 6 is not supported; supported data bits: 7, 8",
        "parity M is not supported; supported parity: E, N, O",
        "stop_bits 3 is not supported; supported stop bits: 1, 1.5, 2",
        "read_timeout_seconds must be greater than 0",
    )


def test_profile_round_trips_to_existing_storage_fields():
    fields = DEFAULT_SERIAL_PROFILE.to_storage_fields()
    round_tripped = SerialProfile.from_storage_fields(fields)

    assert (fields, round_tripped) == (
        {
            "name": "Passive RX 9600 8E1",
            "baud_rate": 9600,
            "data_bits": 8,
            "parity": "E",
            "stop_bits": 1.0,
            "is_default": 1,
            "response_timeout_ms": 1000,
        },
        SerialProfile(
            name="Passive RX 9600 8E1",
            baud_rate=9600,
            data_bits=8,
            parity="E",
            stop_bits=1.0,
            read_timeout_seconds=DEFAULT_READ_TIMEOUT_SECONDS,
            is_default=True,
        ),
    )


def test_profile_builds_from_existing_storage_record_object():
    @dataclass(frozen=True, slots=True)
    class StorageRecord:
        name: str
        baud_rate: int
        data_bits: int
        parity: str
        stop_bits: float
        is_default: int

    profile = SerialProfile.from_storage_fields(
        StorageRecord(
            name="COM3 19200 8N1",
            baud_rate=19200,
            data_bits=8,
            parity="N",
            stop_bits=1.0,
            is_default=0,
        ),
        read_timeout_seconds=0.5,
    )

    assert profile == SerialProfile(
        name="COM3 19200 8N1",
        baud_rate=19200,
        data_bits=8,
        parity="N",
        stop_bits=1.0,
        read_timeout_seconds=0.5,
        is_default=False,
    )


def test_port_discovery_normalizes_dict_object_and_tuple_records_in_com_order():
    @dataclass(frozen=True, slots=True)
    class ObjectPort:
        device: str
        name: str
        description: str
        hwid: str
        manufacturer: str
        serial_number: str

    result = discover_serial_ports(
        provider=lambda: [
            {"device": "COM10", "description": "USB RS485 B", "hwid": "USB VID:PID=2"},
            ObjectPort(
                device="COM2",
                name="COM2",
                description="USB RS485 A",
                hwid="USB VID:PID=1",
                manufacturer="Acme",
                serial_number="A-001",
            ),
            ("COM1", "Built-in serial", "ACPI"),
        ]
    )

    assert result.ports == (
        PortInfo(device="COM1", description="Built-in serial", hwid="ACPI"),
        PortInfo(
            device="COM2",
            name="COM2",
            description="USB RS485 A",
            hwid="USB VID:PID=1",
            manufacturer="Acme",
            serial_number="A-001",
        ),
        PortInfo(device="COM10", description="USB RS485 B", hwid="USB VID:PID=2"),
    )


def test_port_discovery_reports_provider_errors_as_diagnostics():
    def provider():
        raise OSError("list_ports failed")

    result = discover_serial_ports(provider=provider)

    assert (
        result.ports,
        tuple(d.message for d in result.diagnostics),
    ) == (
        (),
        ("port provider failed: list_ports failed",),
    )


def test_port_discovery_skips_malformed_records_with_diagnostics():
    result = discover_serial_ports(
        provider=lambda: [
            {"description": "missing device"},
            ("COM3",),
        ]
    )

    assert (
        result.ports,
        tuple(d.message for d in result.diagnostics),
    ) == (
        (PortInfo(device="COM3"),),
        ("port record 1 missing device",),
    )


def test_module_exposes_no_public_write_tx_transmit_or_send_api():
    public_names = {
        name.lower() for name in dir(serial_profiles) if not name.startswith("_")
    }

    assert not any(
        blocked in name
        for blocked in ("write", "tx", "transmit", "send", "request")
        for name in public_names
    )
