"""Entry point for the Modbus Live Scan desktop application."""

from __future__ import annotations

import argparse
import importlib
import sys
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="modbus-live-scan")
    parser.add_argument(
        "--packaging-smoke",
        metavar="DIR",
        type=Path,
        help="Run deterministic packaging smoke output under DIR and exit.",
    )
    parser.add_argument(
        "--ui-action-smoke",
        metavar="DIR",
        type=Path,
        help="Run deterministic GUI action smoke output under DIR and exit.",
    )
    args = parser.parse_args(argv)

    if args.packaging_smoke is not None:
        return _run_packaging_smoke(args.packaging_smoke)
    if args.ui_action_smoke is not None:
        return _run_ui_action_smoke(args.ui_action_smoke)

    return _run_gui()


def _run_packaging_smoke(output_dir: Path) -> int:
    from modbus_live_scan.app.packaging_smoke import (
        PackagingSmokeError,
        run_packaging_smoke,
    )

    try:
        run_packaging_smoke(output_dir)
    except PackagingSmokeError as exc:
        print(f"Packaging smoke failed: {exc}", file=sys.stderr)
        return 1
    return 0


def _run_ui_action_smoke(output_dir: Path) -> int:
    from modbus_live_scan.app.ui_action_smoke import (
        UiActionSmokeError,
        run_ui_action_smoke,
    )

    try:
        run_ui_action_smoke(output_dir)
    except UiActionSmokeError as exc:
        print(f"UI action smoke failed: {exc}", file=sys.stderr)
        return 1
    return 0


def _run_gui() -> int:
    qt_widgets = importlib.import_module("PySide6.QtWidgets")

    from modbus_live_scan.app.application import ProjectController
    from modbus_live_scan.ui.main_window import MainWindow

    app = qt_widgets.QApplication.instance() or qt_widgets.QApplication(sys.argv[:1])
    window = MainWindow(ProjectController())
    window.show()
    return int(app.exec())


if __name__ == "__main__":
    raise SystemExit(main())
