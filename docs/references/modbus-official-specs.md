---
title: Official Modbus References
keywords: [modbus, rtu, serial, protocol, references]
related: []
created: 2026-06-03
last_used: 2026-06-03
---

# Official Modbus References

## Source Of Truth

This project uses Modbus Organization documents as the protocol authority:

- [Modbus Specifications and Implementation Guides](https://www.modbus.org/modbus-specifications)
- [MODBUS Application Protocol Specification V1.1b3](https://www.modbus.org/file/secure/modbusprotocolspecification.pdf)
- [MODBUS Serial Line Protocol and Implementation Guide V1.02](https://www.modbus.org/file/secure/modbusoverserial.pdf)

## Design Consequences

- The product implements Modbus RTU, not a custom frame protocol.
- The serial-line guide is the authority for RTU frame boundaries, CRC, serial
  parameters, and RS-485 serial-line behavior.
- The application protocol specification is the authority for PDU structure,
  public function codes, exception responses, data model, and addressing.
- Public function codes are decoded where the official specification defines
  enough request/response structure to extract map facts.
- Reserved, vendor-specific, malformed, and unsupported frames are retained in
  the event log but do not update the live data map unless a user-defined
  decoder is added later.

## Key Facts Used By The Design

- Modbus is request/reply at the application layer.
- Modbus RTU ADU layout is slave address, function code, data, CRC.
- RTU frames are delimited by silent intervals, not by explicit start/end bytes.
- RTU CRC is transmitted low byte first, then high byte.
- The Modbus data model has four primary tables: coils, discrete inputs, input
  registers, and holding registers.
- Protocol addresses in the PDU are zero-based. User-facing labels may also show
  traditional one-based references such as 00001, 10001, 30001, and 40001.
- Slave address 0 is broadcast. Broadcast requests do not produce normal slave
  responses and must be treated carefully in passive mode.
