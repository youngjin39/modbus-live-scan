---
title: RX-Only Wiring Guide
keywords: [rs485, uart, wiring, rx-only, safety, modbus]
related: [docs/product/requirements.md, docs/protocol/modbus-rtu-observer.md]
created: 2026-06-03
last_used: 2026-06-03
---

# RX-Only Wiring Guide

## Purpose

Modbus Live Scan is a passive observer. It must receive traffic from an existing
RS-485 Modbus RTU line without transmitting on that line.

This guide is required because many UART-to-RS485 adapters are physically
capable of transmitting even when the application is intended to be RX-only.

## Product Rules

- The application must not call serial write APIs during capture.
- The UI must show RX-only status while connected.
- The user should connect the adapter as a passive tap whenever the adapter and
  wiring allow it.
- The app should warn that incorrect wiring or adapter mode can disturb a live
  RS-485 bus.

## Generic Wiring Notes

Actual adapter pin names vary. Common labels include:

- A / B
- D+ / D-
- 485+ / 485-
- RXD / TXD on TTL-side modules
- RE / DE direction-control pins on bare transceiver modules

For finished USB-to-RS485 adapters, the PC normally sees one COM port and the
adapter controls transmit direction internally. In this project, the software
still remains RX-only, but hardware TX capability may still exist.

For bare UART-to-RS485 transceiver modules, prefer a wiring/mode that keeps the
driver disabled and receiver enabled:

- receiver enable active
- driver enable inactive
- TX line unused or held so it cannot drive the bus

## In-App Warning Text

Use concise warning text near the Connect button:

```text
RX-only mode: this app does not transmit. Confirm your RS-485 adapter wiring or
mode cannot drive the live bus unexpectedly.
```

## Future Work

Add adapter-specific diagrams only after a real adapter model is chosen. The MVP
keeps this guide generic because the project targets generic UART-to-RS485
interfaces.
