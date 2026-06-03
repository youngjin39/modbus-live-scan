---
title: ADR-51 Windows PySide6 SQLite Stack
keywords: [adr, windows, python, pyside6, sqlite, serial]
related: [docs/product/requirements.md, docs/architecture/live-scan-architecture.md]
created: 2026-06-03
last_used: 2026-06-03
---

# ADR-51 Windows PySide6 SQLite Stack

## Status

Accepted for initial implementation.

## Decision

The first product implementation will be a Windows-only Python desktop
application using PySide6 for the UI, pyserial for generic COM-port UART
capture, and SQLite for persistent storage.

The serial interface will target generic UART COM ports through pyserial. No
UART-to-RS485 adapter model is required for the protocol core. The default
serial profile is 9600 baud, 8 data bits, even parity, and 1 stop bit. Users can
change serial settings and the application persists those settings.

The product will support CSV map export and JSONL data-log extraction in
addition to the SQLite session store. JSONL logs cover raw frames, decoded
frames, transactions, and map updates.

## Rationale

Python keeps the Modbus protocol core and serial capture loop easy to test.
PySide6 provides a native Windows desktop UI without requiring a browser bridge.
pyserial is the standard Python library for COM-port serial access and keeps the
adapter model generic. SQLite is a good fit for long-running capture sessions,
event logs, transactions, maps, and user annotations.

## Consequences

- The first packaging target is Windows.
- UI development should follow PySide6 desktop patterns.
- Serial capture must stay adapter-agnostic and should rely on pyserial COM-port
  configuration.
- The persistence model must be designed before implementation so capture logs,
  live maps, and export surfaces share the same source data.
- Map export code should target CSV, while event-log export code should target
  JSONL.
- Future Linux support is possible but not part of the initial implementation
  contract.
