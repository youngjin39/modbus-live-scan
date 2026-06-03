---
title: Product Direction
keywords: [product, direction, modbus, live-scan, mvp, windows]
related: [docs/product/requirements.md, docs/product/mvp-roadmap.md]
created: 2026-06-03
last_used: 2026-06-03
---

# Product Direction

## Product Statement

Modbus Live Scan is a Windows desktop engineering tool for passively observing
live Modbus RTU traffic on an RS-485 line and turning observed traffic into a
usable slave-by-slave map.

The product is not a Modbus master and not a polling tool. Its first value is
safe visibility into a bus that is already running.

## Primary Users

| User | Need |
|---|---|
| Commissioning engineer | Confirm which slaves and addresses are active without disturbing the line. |
| Maintenance technician | Diagnose wiring, CRC, timeout, and unexpected value changes. |
| Controls developer | Reverse-map a device when vendor documentation is incomplete or unclear. |
| Field integrator | Export observed maps and logs for reports or later analysis. |

## Product Principles

- Passive first: never transmit in MVP.
- Trust the wire, not assumptions: only update maps from valid decoded traffic.
- Keep raw evidence: every map change should trace back to captured frames.
- Make uncertainty visible: direction, pairing, and decoded status need confidence.
- Separate data from display: raw value, formatted value, bit labels, and notes
  are distinct.
- Optimize for repeated field work: saved serial settings, project DBs, and
  annotations matter.

## Product Layers

| Layer | Product question | Example output |
|---|---|---|
| Capture | What bytes appeared on the UART? | Raw frame log with timing and CRC. |
| Decode | Is this valid Modbus RTU and what does it mean? | Decoded frame event. |
| Pair | Which request and response belong together? | Transaction with confidence. |
| Map | Which slave/table/address changed? | Slave map cell update. |
| Display | How should this value be shown? | Decimal, hex, bits, labels, notes. |
| Export | How can the user take evidence away? | CSV maps and JSONL logs. |

## MVP Shape

The MVP should be narrow but useful:

- one project database
- one live capture session at a time
- COM-port configuration with saved settings
- RX-only capture
- RTU frame assembly and CRC validation
- MVP function decode: 01, 02, 03, 04, 05, 06, 0F, 10, exception responses
- request/response pairing
- live slave map tables
- bit/decimal/hex display settings
- SQLite annotations
- CSV map export
- JSONL raw/decoded/transaction/map-update log export
- RX-only wiring guide and UI safety indicator

## Non-Goals For MVP

- Active polling.
- Writing Modbus values.
- Multi-master identification beyond inferred request/response behavior.
- Vendor-specific function-code decoders.
- Device profile import/export.
- Cross-platform packaging.
- Automatic electrical safety validation.

## Product Risks

| Risk | Product response |
|---|---|
| A passive tap only sees traffic that exists. | Show unknown ranges and avoid pretending discovery is complete. |
| RS-485 direction may be unavailable. | Track direction confidence and pairing confidence. |
| Incorrect serial settings create garbage frames. | Show CRC/timing diagnostics and make serial settings prominent. |
| Adapter wiring may still drive the bus. | Keep software RX-only and provide wiring guidance. |
| Long captures can grow quickly. | Store in SQLite and export logs on demand. |

## Success Criteria

The MVP is successful when a user can connect to a live Modbus RTU line, see
valid frames and detected slaves, open a slave map, watch values update, label
bits, export the map as CSV, and export the evidence logs as JSONL without the
application transmitting any bytes.
