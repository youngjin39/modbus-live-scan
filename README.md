# Modbus Live Scan

Modbus Live Scan is a passive Modbus RTU live scanner for a Windows PC connected
to an existing RS-485 line through a UART-to-RS485 adapter.

The application observes traffic that is already flowing between a Modbus
master and one or more slaves, decodes valid Modbus RTU frames, pairs requests
and responses, and builds a live slave-by-slave register map without
transmitting bytes on the bus.

## Current Scope

- Python + PySide6 Windows desktop application.
- Passive RX-only capture from a generic UART serial port.
- Default serial profile: 9600 baud, 8 data bits, even parity, 1 stop bit.
- User-selectable serial settings with saved preferences.
- Modbus RTU framing, CRC validation, and public function-code decoding.
- Slave-oriented live maps for coils, discrete inputs, input registers, and
  holding registers.
- SQLite project storage.
- CSV map export and JSONL evidence-log export.
- Hardware-free packaging smoke mode for release verification.

## Quick Start

Install the package in editable mode with development dependencies:

```powershell
uv sync --all-extras
```

Run the test suite:

```powershell
$env:QT_QPA_PLATFORM='offscreen'
$env:PYTHONPATH='src'
uv run python -m pytest
```

Run the desktop app:

```powershell
uv run modbus-live-scan
```

Run the deterministic packaging smoke workflow:

```powershell
uv run modbus-live-scan --packaging-smoke .\build\packaging-smoke-check
```

Build a Windows PyInstaller bundle:

```powershell
uv run --with pyinstaller pyinstaller --noconfirm --clean packaging/windows/modbus-live-scan.spec
```

Build a one-file executable and run the smoke check:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\build_onefile.ps1
```

The one-file executable is written to:

```text
dist\modbus-live-scan-onefile.exe
```

Install the tracked pre-commit hook:

```powershell
git config core.hooksPath .githooks
```

The hook runs lint, tests, wheel build, one-file build, and smoke verification.

## Release Build

Create a local release candidate with a versioned Windows executable and
SHA256 checksums:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\pre_commit_checks.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\create_release_artifacts.ps1 -Version v0.1.0
```

Tagging `v*.*.*` publishes a GitHub prerelease through the Release workflow.
See [Release Process](docs/release/release-process.md).

## Design Documents

- [DESIGN.md](DESIGN.md)
- [Product Direction](docs/product/product-direction.md)
- [Overall Program Design](docs/product/program-design.md)
- [Concrete Program Design](docs/product/concrete-program-design.md)
- [Product Requirements](docs/product/requirements.md)
- [MVP Roadmap](docs/product/mvp-roadmap.md)
- [Live Scan Architecture](docs/architecture/live-scan-architecture.md)
- [Implementation Structure](docs/architecture/implementation-structure.md)
- [Module Blueprints](docs/architecture/module-blueprints.md)
- [Data Flow And State Model](docs/architecture/data-flow-and-state-model.md)
- [Storage And Export Model](docs/architecture/storage-and-export-model.md)
- [SQLite Schema Plan](docs/architecture/sqlite-schema-plan.md)
- [JSONL Log Schemas](docs/architecture/jsonl-log-schemas.md)
- [RX-Only Wiring Guide](docs/hardware/rx-only-wiring-guide.md)
- [Modbus RTU Observer Protocol](docs/protocol/modbus-rtu-observer.md)
- [Register Map Display](docs/ui/register-map-display.md)
- [UI UX Design System](docs/ui/ui-ux-design-system.md)
- [UI Workflows And Wireframes](docs/ui/workflows-and-wireframes.md)
- [Passive RX Decision](docs/decisions/adr-50-passive-rx-modbus-rtu-observer.md)
- [Windows PySide6 SQLite Stack Decision](docs/decisions/adr-51-windows-pyside6-sqlite-stack.md)
- [Project Storage And Wiring Decision](docs/decisions/adr-52-project-db-annotations-wiring-guide.md)
