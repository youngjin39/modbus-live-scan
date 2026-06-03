"""RX-only safety contract for the initial product."""

from __future__ import annotations

from enum import StrEnum


class OperationMode(StrEnum):
    RX_ONLY = "rx_only"


DEFAULT_OPERATION_MODE = OperationMode.RX_ONLY


def tx_enabled() -> bool:
    """Return whether normal product operation exposes serial TX."""
    return False
