# Remaining Defects Slice 2026-11-04

Scope: the defects that rounds R1 and R2 left open (R1 S38-S42, bit-label meanings, S48; R2
T14-T16). Echo rule decided by the user: within the configurable response timeout a same-target
write frame is the response (identical = confirmed echo, different = orphan
`write_echo_mismatch`); after the timeout it is a new request.

Platform: Windows 11 desktop, Python 3.14, PySide6; tests offscreen unless marked.

## Behavior Scenario Table

| # | Entry point | State | Failure / delay / cancel | Transition | Expected | Status |
|---|---|---|---|---|---|---|
| U1 | Live capture | no pending request | FC01/02 frame valid both as request and response (`010103FF0050`) | - | if a response follows it is a request; if nothing follows it is `ambiguous`, no map cells | fixed |
| U2 | Live capture | FC05/06 pending, timeout 200 ms | identical copy 300 ms later, no echo | - | first request times out, copy is a new request; nothing confirmed | pass (already held with a short timeout; resolved by U5) |
| U3 | Live capture | FC05/06 pending | identical copy within the timeout | - | confirmed echo, value committed | pass (existing behavior, now tested) |
| U4 | Live capture | FC06 write 3 pending | `010600010004` within the timeout | - | orphan `write_echo_mismatch`, value not committed | fixed |
| U5 | Connect | project open | operator sets response timeout (ms), invalid value | reopen | timeout used by pairing, persisted with the serial profile, restored; invalid refused | fixed |
| U6 | Live capture | stored value | later read times out (not at Stop) | - | value/source/confidence/last seen kept; cell `error` (timeout); slave "timeout" | fixed |
| U7 | Live capture | cell in timeout error | next confirmed read | - | cell `observed`, slave "active" | fixed |
| U8 | Stop | request pending | Stop expires it | - | timeout transaction recorded; cell status unchanged | fixed |
| U9 | Live capture | stored value | exception response | - | cell `error` (exception); slave "exception" | fixed |
| U10 | Event log dock | capturing | long capture | tab switch | Raw, Decoded, Transactions, Map Updates, Diagnostics tables update with bounded rows | fixed |
| U11 | Event log dock | project open, idle | open project with sessions | - | latest session's recent rows shown | fixed |
| U12 | Event log row | any | select a transaction or map-update row | - | slave, table tab, and affected map rows selected | fixed |
| U13 | Map table | project open | select a cell | - | details pane shows address, reference, raw, display, status, confidence, source, last seen, format, bit labels, note | fixed |
| U14 | Details pane | cell selected, idle or capturing | change format mode; edit bit labels; edit note; save | capture keeps writing | rule and labels persisted, Display/Name/Notes columns update, raw value untouched, capture continues | fixed |
| U15 | Details pane | cell selected | invalid bit index / empty label | - | refused with message | fixed |
| U16 | Export > Map CSV | bit labels with 0/1 texts | - | - | `bit_labels` column carries zero/one meanings | fixed |
| U17 | Inspector bit rows | bit labels with 0/1 texts | - | - | 0/1 columns show zero_text/one_text | fixed |
| U18 | Replay | app's own decoded/transaction/raw JSONL export | - | - | replay rebuilds the map | fixed |
| U19 | Open Project | project already open in another instance | - | - | refused with message; first instance's live session untouched | fixed |
| U20 | Open Project | other instance crashed | stale lock | - | project opens; crashed session closed `interrupted` | fixed |
| U21 | Close Project / exit | project open | - | - | lock released; another instance can open it | fixed |

| U22 | Replay | raw export with FC06 echo or FC01 dual-shape response | - | - | same map as live capture | fixed (re-review C1) |
| U23 | Replay | decoded export with dual-shape frame; session timeout 3000 ms | - | - | ambiguous kept; stored timeout used | fixed (re-review C2) |
| U24 | Close then reopen project | immediately, 50 times | - | - | always opens | fixed (re-review C3) |
| U25 | Open Project | corrupt `decoded_frames.fields_json` row | - | - | project opens, logs empty, message | fixed (re-review C6) |
| U26 | Desktop | capturing (fake serial) | native Windows platform plugin | desktop | toolbar timeout, error cells, details, diagnostics rendered | pass (rendered and inspected) |
| U27 | Desktop / hardware | real dialogs, editors, RS-485 tap | - | desktop/hardware | as designed | unverified |

Unverified: 1 of 27 rows (U27). R1 S43, S45, S46, S47 and R2 T22-T24 remain unverified.

## Fixed

| Grade | Row | Input -> wrong result before | Tests |
|---|---|---|---|
| Medium | U1 (R1 S38) | `010103FF0050` with no answer -> 80 bogus requested coil cells | `test_u1_dual_shape_without_response_is_ambiguous_without_map`, `test_u1_dual_shape_with_compatible_response_commits_request_range` |
| Medium | U4 (R1 S40) | `010600010003` then `010600010004` -> two requests and timeouts | `test_u4_same_target_write_mismatch_is_orphan_not_new_request` |
| Medium | U5 (R2 T16, resolves R1 S39 by the chosen rule) | Response timeout fixed at 1.0 s; no control; retries inside 1 s taken as echoes | `tests/storage/test_response_timeout_migration.py`, `tests/ui/test_response_timeout_gui.py` |
| Medium | U6-U9 (R2 T15) | Timeouts after stored values invisible; slave "active" | `test_cell_health_scenario[U6..U9]` |
| Medium | U10-U12 (R2 T14) | Decoded/Transactions/Map Updates/Diagnostics tabs always "No events" | `tests/ui/test_event_log_scenarios.py` |
| Medium | U13-U15 (R1 S42) | Details pane static; no format, bit-label, or note editing | `tests/ui/test_cell_details_scenarios.py` |
| Medium | U16-U17 (R1 bit labels) | CSV `bit_labels` and inspector dropped 0/1 meanings | `tests/export/test_csv_maps.py`, `tests/ui/test_cell_detail_model.py` |
| Medium | U18 (R1 S41) | Own JSONL exports replayed to zero cells | `tests/capture/test_replay_exports.py` |
| Low | U19-U21 (R1 S48) | Second instance marked the first instance's live session interrupted | `tests/ui/test_project_lock.py` |
| Medium | U22-U23 (re-review) | Replay used request-first decode, no dual-shape flag, fixed 1.0 s timeout | `tests/capture/test_replay_exports.py` |
| Low | U24 (re-review) | Lock released late on Windows close; reopen refused | `tests/ui/test_project_lock.py` |
| Medium | U25 (re-review) | Corrupt decoded row raised out of the Open Project slot | `tests/ui/test_gui_project_defects.py` |
| Low | re-review | Blank 0/1 texts saved as `''` (`0:Alarm[0=|1=]`); export to `<db>.lock` gave Errno 13 | `tests/ui/test_cell_details_scenarios.py`, `test_g6_export_refuses_database_and_sidecars` |

## Remaining (Low, reported only)

- Event-log tables reset on every 250 ms progress update during capture, clearing the selected row and scroll position (selection still navigates the map).
- Each details Save adds a `format_rules` row and never deletes the previous one; map reloads and CSV exports run one bit-label query per rule ever created.
- A project in a read-only folder cannot be opened because `<db>.lock` must be created beside it.
- A cell left in error by an earlier session keeps the slave at "exception"/"timeout" until that address is read again.
- After a failed Connect, the event dock shows the newest (empty) session while the export picker defaults to the newest session with frames.
- Raw-frame rows show confidence "inferred"; slave list text is clipped in the default pane width; register rows in Raw format show a Bit Summary.

## UI Design Note (U5, U10-U15)

Flow: Connect area gains a response-timeout field; the bottom dock becomes five tables; selecting
a map cell fills the right-hand Details pane, whose editors write format rules, bit labels, and
notes for that cell.

```
Toolbar: [Project] | [COM v][R] [Baud v][Data v][Parity v][Stop v] [Timeout 1000 ms] [Connect] [RX-only] [Guide]
Right pane "Details":
  Address 107   Reference 400108   Raw 0x0102 (258)   Display 258
  Status observed   Confidence confirmed   Source frame 12   Last seen ...
  Format [Raw v]  (bit-list shows the bit label table)
  Bit labels: | Bit | Label | 0 text | 1 text |   [Add] [Remove]
  Note: [multi-line]                                 [Save] [Revert]
Bottom dock tabs: Raw | Decoded | Transactions | Map Updates | Diagnostics  (QTableView each)
```

Components:
- `QSpinBox` object `response_timeout_selector`, accessible name "Response timeout", suffix
  " ms", range 10-60000, tooltip "Set below the master's retry interval"; locked while capturing.
- Event log: one `QAbstractTableModel` per tab, object names kept (`raw_event_log_view`, ...);
  columns always include timestamp, slave, function, status, confidence, summary, and frame or
  transaction id; raw adds hex, CRC, timing; decoded adds direction. Rows capped (oldest dropped).
  Rows arrive in `CaptureProgress`; the GUI thread never reads the worker connection.
- Details: object `cell_details_pane`; editors `format_mode_selector`, `bit_label_table`,
  `cell_note_editor`, `save_cell_details_button`, `revert_cell_details_button`. Empty state "Select
  a map cell". Save writes on the GUI thread with its own connection; errors go to the status bar.
- Status text stays non-color-only; nothing implies transmission.
