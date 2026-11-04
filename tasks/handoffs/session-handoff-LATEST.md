# Session Handoff — Current

## Completed Work
- 2026-11-04: Review round R2 (`tasks/reports/review-2026-11-04-r2.md`). Five High and six
  Medium defects fixed test-first: baud/stop-bit selection, UNC project open, settings restore,
  session/log-type JSONL exports, map CSV scope, export-to-database refusal, FC01/02 byte count,
  same-session timeout provenance, capture worker error closing.
- 2026-11-04: Review round R1 (`tasks/reports/review-2026-11-04.md`). Live capture wired into
  the main window plus protocol, storage, and export fixes.
- 2026-11-04: Harness modernized per ADR-54 (Mir Yoke v0.13.64 reference).

## Decisions
- Capture runs in `ui/capture_runner.py` on a QThread that owns its own SQLite connection and
  commits each cycle; the GUI only receives `CaptureProgress` signals.
- Real ports go through `capture/serial_port.py`: only `read`/`close` are exposed, RTS/DTR are
  deasserted and an inter-byte timeout is set before open.
- Project files are checked with a plain connection plus `PRAGMA query_only`, not a `file:` URI,
  so UNC paths work.
- Export and picker dialogs go through `MainWindowFileDialogs` (`choose_item`,
  `jsonl_export_path`); tests and `app/ui_action_smoke.py` provide fakes.
- A timeout over a cell that already has a value leaves the cell unchanged (value, source,
  confidence, last seen). Showing timeout state needs a stored status (remaining T15).
- `LiveCaptureService.fail()` marks a non-serial failure; `stop()` always stops the serial
  worker and closes the session even when saving pending evidence fails.

## Unresolved Issues
- R2 remaining Medium: T14 (Decoded/Transactions/Map Updates/Diagnostics log tabs static),
  T15 (timeout state not shown for stored cells/slaves), T16 (no response-timeout control).
- R1 remaining: S38-S42, bit-label meanings in CSV/inspector, S48.

## Next Actions
- Carry T14-T16 and the R1 remaining rows into the next feature work as scenario rows.
- Validate real capture on hardware with `docs/hardware/rx-only-wiring-guide.md` (57600/115200,
  USB latency, RTS-driven adapters) and the native dialogs on a desktop session.

## Verification Results
- `python scripts/verify.py` PASS (ruff, 406 offscreen tests, generated-surface parity).
- Reviews: main-agent pass, project reviewer on GUI flows, Codex whole-program pass, project
  reviewer on the fix diff, Codex confirmation pass after fixes.

## Key Risks
- Hardware timing (USB latency timers, driver buffering) is unverified.
- A long export during capture can hold the SQLite lock past the 5 s busy timeout (T22).
- Signed executable smoke requires the real signing secrets in GitHub Actions.
