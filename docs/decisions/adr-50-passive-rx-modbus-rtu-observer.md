---
title: ADR-50 Passive RX Modbus RTU Observer
keywords: [adr, modbus, rtu, passive-rx, architecture]
related: [docs/product/requirements.md, docs/protocol/modbus-rtu-observer.md]
created: 2026-06-03
last_used: 2026-06-03
---

# ADR-50 Passive RX Modbus RTU Observer

## Status

Accepted for initial design.

## Decision

The product will be a passive RX-only Modbus RTU observer. It will listen to an
existing RS-485 line through a generic UART-to-RS485 adapter and build live maps
from observed traffic. It will not act as a Modbus master, will not poll slaves,
and will not transmit frames in the initial product scope.

## Rationale

The target use case is to inspect a line that is already communicating well.
Passive observation reduces risk during troubleshooting because the tool does
not add requests, writes, or timing pressure to the bus.

This choice also matches the user's first requirement: connect to a live 485
line, read the ongoing traffic, separate master/slave exchanges, and display
observed slave maps.

## Consequences

- The tool can only discover addresses and values that appear in observed
  traffic.
- Unobserved map areas remain unknown.
- Master identity is inferred, not addressed, because Modbus RTU frames contain
  slave address but no master address.
- Direction may be inferred from function-code shape and timing unless the
  adapter or wiring exposes separate direction metadata.
- Broadcast writes are logged but not applied to all slave maps by default.
- The parser and map updater need confidence states instead of assuming every
  valid frame is fully understood.

## Rejected Alternative

Active polling was rejected for the initial scope. It would make discovery more
complete, but it would violate the RX-only requirement and could disturb the
line being diagnosed.
