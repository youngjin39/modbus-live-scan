# Session Handoff — Current

## Completed Work
- 2026-11-04: Review round R1 (`tasks/reports/review-2026-11-04.md`). Live capture is now wired
  into the main window (Connect/Stop, worker thread, slave list, map tables, raw log, counters),
  plus the protocol, storage, and export fixes listed in the report.
- 2026-11-04: Harness modernized per ADR-54 (Mir Yoke v0.13.64 reference).

## Decisions
- Capture runs in `ui/capture_runner.py` on a QThread that owns its own SQLite connection and
  commits each cycle; the GUI only receives `CaptureProgress` signals.
- Real ports go through `capture/serial_port.py`: only `read`/`close` are exposed, RTS/DTR are
  deasserted and an inter-byte timeout is set before open.
- Read chunks are back-dated at the line rate before t1.5/t3.5 checks; CRC-concatenated
  candidates are split only when they decompose completely into valid frames.
- Stored map cells keep value, provenance, and format rule when a later update carries no value.
- `HARNESS.md` is the single contract; `AGENTS.md` and Codex surfaces are generated.

## Unresolved Issues
- Remaining Medium/Low defects S38-S42, bit-label meanings in CSV/inspector, and S48: see the
  report's "Remaining Defects" table. Carry them as scenario rows into the next feature work.

## Next Actions
- Validate real capture on hardware with `docs/hardware/rx-only-wiring-guide.md` (USB adapter
  latency, RTS-driven adapters, long frames at 9600 and 115200).
- Start substantial work with `python scripts/mir.py context pull "<task query>" --db
  .mir/memory.db --project-root .`.

## Verification Results
- `python scripts/verify.py` PASS (ruff, 327 offscreen tests, generated-surface parity).
- Reviews: two Claude whole-program passes, project reviewer on the fix diff, final Codex pass.
- Fake capture rendered on the native Windows platform plugin and inspected.

## Key Risks
- Hardware timing (USB latency timers, driver buffering) is unverified; frame splitting relies on
  back-dating plus CRC.
- Signed executable smoke requires the real signing secrets in GitHub Actions.
- Every poll rewrites `last_seen` and adds `map_updates` rows, so long captures grow the DB.
