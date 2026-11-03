# Modbus Live Scan

Modbus Live Scan is a passive Modbus RTU live scanner for a Windows PC connected to an
existing RS-485 line through a UART-to-RS485 adapter.

The product goal is to observe traffic that is already flowing between a Modbus
master and one or more slaves, decode valid Modbus RTU frames, pair requests and
responses, and build a live slave-by-slave register map without transmitting any
bytes on the bus.

## Current Scope

- Python + PySide6 Windows desktop application.
- Passive RX-only capture from a generic UART serial port.
- Default serial profile: 9600 baud, 8 data bits, even parity, 1 stop bit.
- User-selectable serial settings with saved preferences.
- Modbus RTU framing, CRC validation, and public function-code decoding.
- Slave-address oriented live maps for coils, discrete inputs, input registers,
  and holding registers.
- Automatic map growth when observed requests/responses reveal new addresses.
- Display formats per value or range: bit fields, decimal, hexadecimal, and
  future compound numeric interpretations.
- Bit-level labels for meaning assignment.
- SQLite capture/map storage.
- CSV export and extractable data logs.

## Design Documents

- [DESIGN.md](DESIGN.md)
- [Product Direction](docs/product/product-direction.md)
- [Overall Program Design](docs/product/program-design.md)
- [Concrete Program Design](docs/product/concrete-program-design.md)
- [Product Requirements](docs/product/requirements.md)
- [MVP Roadmap](docs/product/mvp-roadmap.md)
- [Phase And Slice Implementation Plan](docs/development/phase-slice-plan.md)
- [Design Phase TDD Completion](docs/development/design-phase-tdd-completion.md)
- [Development Start Plan](docs/development/development-start-plan.md)
- [Implementation Phase And TDD Matrix](docs/development/implementation-phase-tdd-matrix.md)
- [TDD Strategy](docs/development/tdd-strategy.md)
- [Development Design Slides](docs/development/design-slides.md)
- [Slice Backlog](docs/development/slice-backlog.md)
- [Development Start Handoff](tasks/handoffs/development-start-handoff-2026-06-03.md)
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
- [Official Modbus References](docs/references/modbus-official-specs.md)
- [Awesome DESIGN.md Analysis](docs/references/awesome-design-md-analysis.md)
- [UI UX Design Guide References](docs/references/ui-ux-design-guides.md)
- [Harness Bootstrap And Provenance](docs/harness/harness-bootstrap.md)
- [Passive RX Decision](docs/decisions/adr-50-passive-rx-modbus-rtu-observer.md)
- [Windows PySide6 SQLite Stack Decision](docs/decisions/adr-51-windows-pyside6-sqlite-stack.md)
- [Project Storage And Wiring Decision](docs/decisions/adr-52-project-db-annotations-wiring-guide.md)
- [Harness Modernization Decision](docs/decisions/adr-54-mir-yoke-harness-modernization.md)

## Harness

AI agents follow [HARNESS.md](HARNESS.md), loaded by `CLAUDE.md` and mirrored into the
generated `AGENTS.md`. The harness uses
[youngjin39/mir-yoke](https://github.com/youngjin39/mir-yoke) as read-only reference;
see [Harness Bootstrap And Provenance](docs/harness/harness-bootstrap.md).

```powershell
python scripts/verify.py              # parity, lint, tests
python scripts/memory_sync.py --init  # build the local memory index
```
