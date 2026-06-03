"""Load deterministic project-local pixel icons for the Qt workspace."""

from __future__ import annotations

from importlib import resources
from importlib.resources.abc import Traversable

from PySide6 import QtGui

ASSET_PACKAGE = "modbus_live_scan.ui.assets"
PIXEL_ICON_NAMES = (
    "app_icon",
    "refresh_ports",
    "connect_rx",
    "stop_capture",
    "export_evidence",
    "wiring_guide",
)


def icon_asset_path(name: str) -> Traversable:
    _ensure_known_icon(name)
    return resources.files(ASSET_PACKAGE).joinpath(f"{name}.xpm")


def load_pixel_icon(name: str) -> QtGui.QIcon:
    asset = icon_asset_path(name)
    with resources.as_file(asset) as path:
        pixmap = QtGui.QPixmap(str(path))
    if pixmap.isNull():
        raise ValueError(f"Could not load pixel icon asset: {name}")
    return QtGui.QIcon(pixmap)


def _ensure_known_icon(name: str) -> None:
    if name not in PIXEL_ICON_NAMES:
        raise KeyError(f"Unknown pixel icon asset: {name}")


__all__ = ["PIXEL_ICON_NAMES", "icon_asset_path", "load_pixel_icon"]
