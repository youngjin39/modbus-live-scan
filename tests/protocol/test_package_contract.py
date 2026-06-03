from modbus_live_scan import __version__
from modbus_live_scan.protocol import (
    DEFAULT_SERIAL_PROFILE,
    MODBUS_BROADCAST_ADDRESS,
    MODBUS_RESERVED_ADDRESS_MIN,
    MODBUS_RTU_MAX_ADU_LENGTH,
    MODBUS_SLAVE_ADDRESS_MAX,
    MODBUS_SLAVE_ADDRESS_MIN,
)


def test_package_version_matches_initial_app_version():
    assert __version__ == "0.1.0"


def test_modbus_rtu_address_constants_match_observer_scope():
    assert (
        MODBUS_BROADCAST_ADDRESS,
        MODBUS_SLAVE_ADDRESS_MIN,
        MODBUS_SLAVE_ADDRESS_MAX,
        MODBUS_RESERVED_ADDRESS_MIN,
    ) == (0, 1, 247, 248)


def test_modbus_rtu_max_adu_length_is_pinned():
    assert MODBUS_RTU_MAX_ADU_LENGTH == 256


def test_default_serial_profile_is_9600_8e1():
    assert (
        DEFAULT_SERIAL_PROFILE.baud_rate,
        DEFAULT_SERIAL_PROFILE.data_bits,
        DEFAULT_SERIAL_PROFILE.parity,
        DEFAULT_SERIAL_PROFILE.stop_bits,
    ) == (9600, 8, "E", 1)
