import ast
import csv
import importlib
import inspect
import io
import json
import sqlite3
from pathlib import Path


def test_pyinstaller_spec_targets_app_and_bundles_required_data_files():
    spec_path = Path("packaging/windows/modbus-live-scan.spec")
    source = spec_path.read_text(encoding="utf-8").replace("\\", "/")

    assert (
        "src/modbus_live_scan/app/__main__.py" in source,
        "name='modbus-live-scan'" in source or 'name="modbus-live-scan"' in source,
        "src/modbus_live_scan/storage/migrations/*.sql" in source,
        "modbus_live_scan/storage/migrations" in source,
        "src/modbus_live_scan/ui/assets/*.xpm" in source,
        "modbus_live_scan/ui/assets" in source,
        "docs/hardware/rx-only-wiring-guide.md" in source,
        "docs/hardware" in source,
    ) == (True, True, True, True, True, True, True, True)


def test_packaging_smoke_creates_project_db_and_exports_csv_and_jsonl(tmp_path):
    from modbus_live_scan.app.packaging_smoke import run_packaging_smoke

    result = run_packaging_smoke(tmp_path)

    with sqlite3.connect(result.project_db_path) as conn:
        counts = (
            conn.execute("SELECT count(*) FROM projects").fetchone()[0],
            conn.execute("SELECT count(*) FROM capture_sessions").fetchone()[0],
            conn.execute("SELECT count(*) FROM map_cells").fetchone()[0],
            conn.execute("SELECT count(*) FROM map_updates").fetchone()[0],
        )
    csv_rows = list(csv.DictReader(io.StringIO(result.csv_path.read_text(encoding="utf-8"))))
    raw_json = json.loads(result.raw_jsonl_path.read_text(encoding="utf-8").splitlines()[0])
    map_update_json = json.loads(
        result.map_update_jsonl_path.read_text(encoding="utf-8").splitlines()[0]
    )

    assert (
        result.project_db_path.exists(),
        result.csv_path.exists(),
        result.raw_jsonl_path.exists(),
        result.map_update_jsonl_path.exists(),
        counts,
        csv_rows[0]["slave_address"],
        csv_rows[0]["table_name"],
        csv_rows[0]["raw_value"],
        raw_json["type"],
        map_update_json["type"],
    ) == (
        True,
        True,
        True,
        True,
        (1, 1, 1, 1),
        "17",
        "holding_registers",
        "4660",
        "raw_frame",
        "map_update",
    )


def test_packaging_smoke_can_run_twice_against_same_output_directory(tmp_path):
    from modbus_live_scan.app.packaging_smoke import run_packaging_smoke

    first = run_packaging_smoke(tmp_path)
    second = run_packaging_smoke(tmp_path)

    with sqlite3.connect(second.project_db_path) as conn:
        counts = (
            conn.execute("SELECT count(*) FROM projects").fetchone()[0],
            conn.execute("SELECT count(*) FROM capture_sessions").fetchone()[0],
            conn.execute("SELECT count(*) FROM map_cells").fetchone()[0],
            conn.execute("SELECT count(*) FROM map_updates").fetchone()[0],
        )
    csv_rows = list(csv.DictReader(io.StringIO(second.csv_path.read_text(encoding="utf-8"))))

    assert (
        first.project_db_path == second.project_db_path,
        counts,
        len(csv_rows),
        csv_rows[0]["raw_value"],
        second.raw_jsonl_path.read_text(encoding="utf-8").count("\n"),
        second.map_update_jsonl_path.read_text(encoding="utf-8").count("\n"),
    ) == (True, (1, 1, 1, 1), 1, "4660", 2, 1)


def test_app_entrypoint_packaging_smoke_mode_runs_without_gui_or_serial(tmp_path):
    from modbus_live_scan.app.__main__ import main

    exit_code = main(["--packaging-smoke", str(tmp_path)])

    assert (
        exit_code,
        (tmp_path / "packaging-smoke.sqlite").exists(),
        (tmp_path / "map.csv").exists(),
        (tmp_path / "raw-events.jsonl").exists(),
        (tmp_path / "map-updates.jsonl").exists(),
    ) == (0, True, True, True, True)


def test_app_entrypoint_ui_action_smoke_mode_exercises_gui_slots_without_serial(tmp_path):
    from modbus_live_scan.app.__main__ import main

    exit_code = main(["--ui-action-smoke", str(tmp_path)])
    summary = json.loads((tmp_path / "ui-action-smoke.json").read_text(encoding="utf-8"))

    assert (
        exit_code,
        (tmp_path / "ui-action-smoke.sqlite").exists(),
        (tmp_path / "map.csv").exists(),
        (tmp_path / "raw-events.jsonl").exists(),
        summary["created_project"],
        summary["refreshed_port"],
        summary["map_csv_written"],
        summary["raw_jsonl_written"],
        summary["guide_opened"],
        summary["closed_project"],
    ) == (0, True, True, True, True, "COM7", True, True, True, True)


def test_packaging_entry_modules_keep_safe_import_boundaries():
    entrypoint = importlib.import_module("modbus_live_scan.app.__main__")
    smoke = importlib.import_module("modbus_live_scan.app.packaging_smoke")
    imported_modules = _imported_modules(entrypoint) | _imported_modules(smoke)
    source = inspect.getsource(entrypoint) + inspect.getsource(smoke)

    assert (
        "PySide6" not in _imported_modules(entrypoint),
        imported_modules.isdisjoint({"serial", "pyserial"}),
        "write(" not in source.lower(),
        "transmit" not in source.lower(),
        "send" not in source.lower(),
    ) == (True, True, True, True, True)


def _imported_modules(module) -> set[str]:
    tree = ast.parse(inspect.getsource(module))
    imported_modules = {
        alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
    }
    imported_modules.update(
        node.module
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module is not None
    )
    return imported_modules
