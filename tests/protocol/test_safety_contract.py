from modbus_live_scan.safety import DEFAULT_OPERATION_MODE, OperationMode, tx_enabled


def test_default_operation_mode_is_rx_only():
    assert DEFAULT_OPERATION_MODE is OperationMode.RX_ONLY


def test_normal_product_operation_does_not_enable_tx():
    assert tx_enabled() is False
