# Checklist

## Resolved Design Decisions

- Runtime/UI: Python + PySide6.
- First supported OS: Windows.
- Adapter: generic UART-to-RS485, no model-specific dependency.
- Serial default: 9600 8E1.
- Serial settings: user-selectable and persisted.
- Primary persistence: SQLite.
- Database scope: one SQLite database per project/workspace.
- Annotations: SQLite first, device profile export/import later.
- Export: CSV map export plus JSONL data logs.
- RX-only wiring guide: required.
- Product direction: passive observer, evidence-preserving live map, no TX.
- MVP phase order: protocol core, storage/export, replay UI, live serial, hardening.
- Package layout: `src/modbus_live_scan/{app,protocol,capture,storage,export,domain,ui,safety}`.
- PySide6 threading: UI thread plus serial worker thread, pure protocol core, queued/batched DB writes.
- JSONL log schemas: raw frame, decoded frame, transaction, map update.
- SQLite plan: project DB with schema migrations from the first implementation.
- Overall program design: product flow, system layers, data ownership, map semantics, confidence states, and MVP acceptance criteria.
- Concrete program design: application surfaces, screen IA, services, capture modes, protocol pipeline, map states, evidence, diagnostics, and build order.
- Module blueprints: protocol, capture, domain, storage, export, UI, safety, app.
- Data flow/state model: event types, capture states, transaction states, map cell states, and diagnostics.
- UI workflows: project creation, capture start, slave map inspection, display configuration, bit labeling, and exports.
- UI/UX design: root `DESIGN.md`, Windows-like engineering workspace, PySide6 model/view tables, accessibility contract, tokens, status semantics, and guide references.
- Development plan: phase/slice implementation plan, implementation phase/TDD matrix, TDD strategy, slide-style design outline, and slice backlog.
- Next-session readiness: design/phase/TDD completion record, development start plan, and handoff are prepared.

## Implementation Prep

- Convert `pyproject.toml` from harness-template metadata to Modbus Live Scan app metadata. DONE.
- Create `tasks/tdd.json` entries for the first protocol-core slice before editing `src/`. DONE.
- Decide whether to keep legacy `src/mir` harness runtime code or move it behind a maintenance boundary once app code is scaffolded.
- Add protocol test vectors for RTU timing, function decode, transaction pairing, and map mutation. IN_PROGRESS; protocol-core tests DONE.
- Implement `P1.S2 RTU Timing And Frame Assembly` as the next protocol-core TDD slice. DONE.
- Implement `P1.S3 ADU/PDU Shape Decode` as the next protocol-core TDD slice. DONE.
- Implement `P1.S4 Public Function Decoders` as the next protocol-core TDD slice. DONE.
- Implement `P1.S5 Decode Event Contract` as the next protocol-core TDD slice. DONE.
- Implement `P2.S1 Transaction Matcher` as the next observed-map-engine TDD slice. DONE.
- Implement `P2.S2 Map Domain Model` as the next observed-map-engine TDD slice. DONE.
- Implement `P2.S3 Read Response Map Mutation` as the next observed-map-engine TDD slice. DONE.
- Implement `P2.S4 Write Request Map Mutation` as the next observed-map-engine TDD slice. DONE.
- Implement `P2.S5 Display Rule Domain` as the next observed-map-engine TDD slice. DONE.
- Implement `P3.S1 SQLite Migration Runner` as the next project-storage/export TDD slice. DONE.
- Implement `P3.S2 Session And Frame Repositories` as the next project-storage/export TDD slice. DONE.
- Implement `P3.S3 Map, Annotation, And Settings Repositories` as the next project-storage/export TDD slice. DONE.
- Implement `P3.S4 CSV Map Export` as the next project-storage/export TDD slice. DONE.
- Implement `P3.S5 JSONL Event Exports` as the next project-storage/export TDD slice. DONE.
- Apply `ui-design` gate before P4 UI code. DONE.
- Implement `P4.S1 App Shell And Project Flow` as the next replay-workspace UI TDD slice. DONE.
- Implement `P4.S2 Replay Source Integration` as the next replay-workspace UI TDD slice. DONE.
- Implement `P4.S3 Slave List And Map Table` as the next replay-workspace UI TDD slice. DONE.
- Implement `P4.S4 Details, Formatting, And Bit Labels` as the next replay-workspace UI TDD slice. DONE.
- Implement `P4.S5 Diagnostics And Export Actions` as the next replay-workspace UI TDD slice. DONE.
- Implement `P5.S1 Serial Profile And Port Discovery` as the next live-serial TDD slice. DONE.
- Implement `P5.S2 RX Worker Thread` as the next live-serial TDD slice. DONE.
- Implement `P5.S3 Live Capture Session Orchestration` as the next live-serial TDD slice. DONE.
- Apply `ui-design` gate before P5.S4 live diagnostics UI model work. DONE.
- Implement `P5.S4 Live Diagnostics` as the next live-serial TDD slice. DONE.
- Implement `P6.S1 Long Capture Performance` as the next field-hardening TDD slice. DONE.
- Apply `ui-design` gate before P6.S2 session browser UI model work. DONE.
- Implement `P6.S2 Session Browser And Replay` as the next field-hardening TDD slice. DONE.
- Apply `ui-design` gate before P6.S3 UI polish/accessibility work. DONE.
- Implement `P6.S3 UI Polish And Accessibility` as the next field-hardening TDD slice. DONE.
- Fix existing Hatch wheel `force-include` duplicate before packaging verification. DONE.
- Implement `P6.S4 Windows Packaging` as the next field-hardening TDD slice. DONE.
- Complete P6 Field Hardening And Packaging gate. DONE.
- Keep future TDD entries in planned/red state until their tests are written and verified.
- Use `DESIGN.md` as the UI implementation contract before any P4 UI code.
- Start the next session from `tasks/handoffs/development-start-handoff-2026-06-03.md`. DONE.

## MVP Readiness

- Create TDD ledger entries before implementation files are edited.
- Add protocol test vectors before serial hardware work.
- Keep first implementation RX-only at the product-core boundary.
- Begin full development with `P1.S2 RTU Timing And Frame Assembly`. DONE.
