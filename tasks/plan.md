# Plan

Single active cursor for this repository. Keep it short; history lives in `tasks/change_log.md`.

## P0 - bootstrap

Step P0: DONE | finished=2026-06-03 | scope=initial template install and project registry. Ran `setup.sh`, added `modbus-live-scan` family config, and prepared `.mir/repo-profile.toml`.

## P1 - structured product design

Step P1: DONE | finished=2026-06-03 | scope=structured product direction and product-specific harness profile. Recorded product direction, MVP roadmap, implementation structure, JSONL schemas, SQLite schema plan, RX-only wiring guide, project harness profile, and Modbus Live Scan role policy.

## P2 - implementation planning

Step P2: DONE | finished=2026-06-03 | scope=convert project metadata, create TDD ledger entries, scaffold protocol-core package, complete design/phase/TDD planning, and implement first verified Modbus RTU protocol slice. Project metadata, package scaffold, Modbus RTU constants, RX-only safety contract, CRC-16/A001 helper, `DESIGN.md`, phase/TDD matrix, completion record, development start plan, and handoff are prepared.

## P3 - development execution

Step P3: DONE | finished=2026-06-03 | scope=P3 Project Storage And Export. SQLite migrations, session/frame repositories, map/annotation/settings repositories, CSV map export, and JSONL event exports are implemented and verified.

Step P4: DONE | finished=2026-06-03 | scope=P4 Replay Workspace UI. App shell/project flow, replay source integration, slave/map table models, cell-detail/format/bit-label models, and replay-safe diagnostics/export actions are implemented and verified without serial hardware.

Step P5: DONE | finished=2026-06-03 | scope=P5 Live Serial Capture. Serial profile validation/COM discovery, RX worker thread, fake-live capture orchestration, live capture counters, timeout flush, and UI-ready live diagnostics are implemented and verified without serial writes.

Step P6: DONE | finished=2026-06-03 | scope=P6 Field Hardening And Packaging. Long capture guardrails, session browser/replay inspection, UI accessibility polish, wheel build fix, PyInstaller Windows bundle config, GUI entrypoint startup, and repeatable packaged smoke workflow are implemented and verified without live serial hardware.

Step P7: DONE | started=2026-06-04 | finished=2026-06-04 | scope=P7.S1 Product Pixel Icons And Clickable UI Smoke. Deterministic project-local pixel icons, PySide6 app/window/toolbar application, packaging bundle wiring, Qt button-click TDD, real Windows visual smoke capture, light-theme readability polish, and RX-only/no-TX regression are implemented and verified.

Step P7.S2: DONE | started=2026-06-04 | finished=2026-06-04 | scope=GitHub Actions automatic build workflow. Branch push / PR / manual build automation for product tests, lint, wheel build, Windows PyInstaller bundle, and build artifact upload is implemented and locally verified.

Step P7.S3: DONE | started=2026-06-04 | finished=2026-06-04 | scope=Windows Actions checkout symlink fix. Fixed Windows checkout failure on generated .agents symlinks with pre-checkout Git config, updated official Actions versions for Node 24 readiness, pinned the Windows runner label explicitly, switched PyInstaller build to `python -m PyInstaller`, and kept local build verification passing.

Step P7.S4: DONE | started=2026-06-05 | finished=2026-06-05 | scope=Windows code signing automation. Added CI signing for the PyInstaller executable with GitHub Secrets-backed PFX material, SHA-256 timestamping, signature verification before artifact upload, deployment setup notes, and TDD coverage for secret handling and signing-step ordering. Local unsigned executable launch was attempted and blocked by Windows Application Control, so signed executable smoke requires the real certificate secrets in GitHub Actions.

Step P7.S5: DONE | started=2026-06-05 | finished=2026-06-05 | scope=Git commit build hook. Added a versioned pre-commit hook template plus installed local .git hook that builds wheel and Windows bundle outputs into dist, writes commit-time build metadata, and force-stages final dist artifacts into the same commit.

Step P7.S6: DONE | started=2026-06-05 | finished=2026-06-05 | scope=Menu and shortcut action wiring. Fixed existing PySide6 menu/toolbar/shortcut actions so they execute real project/export/help behavior, disabled visible placeholders instead of leaving no-op actions, removed duplicate F5 shortcut ambiguity, and added deterministic UI plus packaged EXE action smoke tests that verify actual slots rather than only QAction metadata.

## H1 - harness modernization

Step H1: DONE | started=2026-11-04 | finished=2026-11-04 | scope=Replace the 2026-06 claude-codex-harness template with a Mir Yoke v0.13.64-referenced harness (ADR-54). `HARNESS.md` contract, thin `CLAUDE.md`, generated `AGENTS.md` and Codex surfaces, project-unique skills and read-only reviewer, pinned SQLite+FTS5 memory index, template residue and vendored `src/mir` removed.

## R1 - review rounds

Step R1: DONE | started=2026-11-04 | finished=2026-11-04 | scope=Review round over P7.S6 and the whole program (`tasks/reports/review-2026-11-04.md`). Wired live capture into the main window (worker thread, RX-only pyserial adapter, slave list and map tables), guarded project open against foreign SQLite files, fixed frame splitting across serial reads, Modbus limits, cross-session map value loss, CSV line endings, map-update logging, ISO timestamps, and bounded capture memory. Seven Medium/Low defects remain recorded in the report for the next feature work.

Step R2: DONE | started=2026-11-04 | finished=2026-11-04 | scope=Second review round over the R1 capture wiring and the whole program (`tasks/reports/review-2026-11-04-r2.md`). Fixed five High (baud rates, UNC project open, JSONL export of a failed latest session, export overwriting the project database, FC01/02 byte count) and six Medium defects; three Medium defects (T14-T16) remain for the next feature work.

Step R3: DONE | started=2026-11-04 | finished=2026-11-04 | scope=Remaining-defects slice over R1 S38-S42, bit labels, S48 and R2 T14-T16 (`tasks/reports/remaining-defects-2026-11-04.md`). All recorded Medium defects fixed test-first; Low items remain listed in the report.
