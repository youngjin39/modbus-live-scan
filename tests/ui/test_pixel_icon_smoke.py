import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
qt_core = pytest.importorskip("PySide6.QtCore")
qt_gui = pytest.importorskip("PySide6.QtGui")
qt_test = pytest.importorskip("PySide6.QtTest")
qt_widgets = pytest.importorskip("PySide6.QtWidgets")
Qt = qt_core.Qt
QSignalSpy = qt_test.QSignalSpy

from modbus_live_scan.app.application import ProjectController  # noqa: E402
from modbus_live_scan.ui.main_window import MainWindow  # noqa: E402
from modbus_live_scan.ui.pixel_icons import (  # noqa: E402
    PIXEL_ICON_NAMES,
    icon_asset_path,
    load_pixel_icon,
)


def test_pixel_icon_assets_load_as_nonblank_qicons():
    app = qt_widgets.QApplication.instance() or qt_widgets.QApplication([])

    assert PIXEL_ICON_NAMES == (
        "app_icon",
        "refresh_ports",
        "connect_rx",
        "stop_capture",
        "export_evidence",
        "wiring_guide",
    )

    for name in PIXEL_ICON_NAMES:
        icon = load_pixel_icon(name)
        pixmap = icon.pixmap(32, 32)
        image = pixmap.toImage()

        assert (
            icon_asset_path(name).name,
            icon.isNull(),
            pixmap.isNull(),
            _unique_pixel_count(image) > 3,
            app is not None,
        ) == (f"{name}.xpm", False, False, True, True)


def test_main_window_applies_product_icons_to_window_actions_and_toolbar(tmp_path):
    app = qt_widgets.QApplication.instance() or qt_widgets.QApplication([])
    window = MainWindow(ProjectController())
    try:
        window.create_project(tmp_path / "icons.sqlite")
        window.show()
        app.processEvents()

        assert (
            app is not None,
            window.windowIcon().isNull(),
            _action(window, "refresh_ports_action").icon().isNull(),
            _action(window, "connect_action").icon().isNull(),
            _action(window, "stop_action").icon().isNull(),
            _action(window, "map_csv_export_action").icon().isNull(),
            _action(window, "raw_jsonl_export_action").icon().isNull(),
            _action(window, "wiring_guide_action").icon().isNull(),
            _button(window, "refresh_ports_button").icon().isNull(),
            _button(window, "connect_button").icon().isNull(),
            _button(window, "wiring_guide_button").icon().isNull(),
        ) == (
            True,
            False,
            False,
            False,
            False,
            False,
            False,
            False,
            False,
            False,
            False,
        )
    finally:
        window.close()


def test_toolbar_buttons_route_real_mouse_clicks_to_qactions(tmp_path):
    app = qt_widgets.QApplication.instance() or qt_widgets.QApplication([])
    window = MainWindow(ProjectController())
    try:
        window.create_project(tmp_path / "clicks.sqlite")
        window.show()
        app.processEvents()

        refresh_spy = QSignalSpy(_action(window, "refresh_ports_action").triggered)
        guide_spy = QSignalSpy(_action(window, "wiring_guide_action").triggered)

        qt_test.QTest.mouseClick(_button(window, "refresh_ports_button"), Qt.MouseButton.LeftButton)
        qt_test.QTest.mouseClick(_button(window, "wiring_guide_button"), Qt.MouseButton.LeftButton)
        app.processEvents()

        assert (refresh_spy.count(), guide_spy.count()) == (1, 1)
    finally:
        window.close()


def test_workspace_style_pins_light_theme_readability_tokens():
    _app = qt_widgets.QApplication.instance() or qt_widgets.QApplication([])
    window = MainWindow(ProjectController())
    try:
        stylesheet = window.styleSheet()

        assert (
            "QWidget {" in stylesheet,
            "QLabel," in stylesheet,
            "QComboBox," in stylesheet,
            "QPushButton" in stylesheet,
            "QPlainTextEdit," in stylesheet,
            "QTableWidget," in stylesheet,
            "QListWidget" in stylesheet,
            "QHeaderView::section" in stylesheet,
            "color: #1f2933" in stylesheet,
            "background: #ffffff" in stylesheet,
        ) == (True, True, True, True, True, True, True, True, True, True)
    finally:
        window.close()


def test_workspace_visual_smoke_capture_is_nonblank_at_target_size(tmp_path):
    app = qt_widgets.QApplication.instance() or qt_widgets.QApplication([])
    window = MainWindow(ProjectController())
    try:
        window.resize(1280, 720)
        window.create_project(tmp_path / "visual.sqlite")
        window.show()
        app.processEvents()

        pixmap = window.grab()
        image = pixmap.toImage()
        screenshot_path = tmp_path / "main-window-smoke.png"
        saved = pixmap.save(str(screenshot_path))

        assert (
            pixmap.isNull(),
            pixmap.width() >= 1200,
            pixmap.height() >= 650,
            saved,
            screenshot_path.exists(),
            _unique_pixel_count(image) > 3,
        ) == (False, True, True, True, True, True)
    finally:
        window.close()


def _action(window: MainWindow, object_name: str) -> qt_gui.QAction:
    action = window.findChild(qt_gui.QAction, object_name)
    assert action is not None
    return action


def _button(window: MainWindow, object_name: str) -> qt_widgets.QPushButton:
    button = window.findChild(qt_widgets.QPushButton, object_name)
    assert button is not None
    return button


def _unique_pixel_count(image: qt_gui.QImage) -> int:
    width = image.width()
    height = image.height()
    sample_points = [
        (0, 0),
        (width // 2, height // 2),
        (max(width - 1, 0), max(height - 1, 0)),
        (width // 3, height // 3),
        ((width * 2) // 3, (height * 2) // 3),
    ]
    colors = {
        qt_gui.QColor(image.pixel(x, y)).rgba()
        for x, y in sample_points
        if 0 <= x < width and 0 <= y < height
    }
    if len(colors) > 3:
        return len(colors)

    stride_x = max(width // 8, 1)
    stride_y = max(height // 8, 1)
    for y in range(0, height, stride_y):
        for x in range(0, width, stride_x):
            colors.add(qt_gui.QColor(image.pixel(x, y)).rgba())
    return len(colors)
