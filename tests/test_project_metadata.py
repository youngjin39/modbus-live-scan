import tomllib
from pathlib import Path


def test_project_metadata_targets_modbus_live_scan_app():
    pyproject = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))

    project = pyproject["project"]
    assert project["name"] == "modbus-live-scan"
    assert project["scripts"]["modbus-live-scan"] == "modbus_live_scan.app.__main__:main"


def test_project_dependencies_include_desktop_serial_stack():
    pyproject = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))
    dependencies = "\n".join(pyproject["project"]["dependencies"])

    assert "PySide6" in dependencies
    assert "pyserial" in dependencies


def test_build_ships_only_the_product_package():
    pyproject = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))
    packages = pyproject["tool"]["hatch"]["build"]["targets"]["wheel"]["packages"]

    assert packages == ["src/modbus_live_scan"]
    assert set(pyproject["project"]["scripts"]) == {"modbus-live-scan"}
    assert "entry-points" not in pyproject["project"]


def test_wheel_force_include_does_not_duplicate_declared_package_contents():
    pyproject = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))
    wheel = pyproject["tool"]["hatch"]["build"]["targets"]["wheel"]
    packages = tuple(wheel["packages"])
    force_include = wheel.get("force-include", {})

    duplicate_entries = [
        (source, destination, package)
        for source, destination in force_include.items()
        for package in packages
        if _is_package_duplicate(source, destination, package)
    ]

    assert duplicate_entries == []


def _is_package_duplicate(source: str, destination: str, package: str) -> bool:
    source_path = source.replace("\\", "/").rstrip("/")
    package_path = package.replace("\\", "/").rstrip("/")
    package_name = Path(package_path).name
    destination_path = destination.replace("\\", "/").rstrip("/")

    return (
        source_path == package_path
        or source_path.startswith(f"{package_path}/")
    ) and (
        destination_path == package_name
        or destination_path.startswith(f"{package_name}/")
    )
