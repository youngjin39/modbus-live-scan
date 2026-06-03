---
title: ADR-52 Project DB, SQLite Annotations, And RX-Only Wiring Guide
keywords: [adr, sqlite, annotations, device-profile, rx-only, wiring]
related: [docs/architecture/storage-and-export-model.md, docs/hardware/rx-only-wiring-guide.md]
created: 2026-06-03
last_used: 2026-06-03
---

# ADR-52 Project DB, SQLite Annotations, And RX-Only Wiring Guide

## Status

Accepted for initial implementation.

## Decision

The MVP uses one SQLite database per project/workspace. Each capture run is
stored as a session inside that project database.

Map annotations are stored in SQLite first. Device profile export/import is a
future feature layered on top of the SQLite-backed project model.

The product requires an RX-only wiring guide and in-app RX-only safety cues.

## Rationale

A project database keeps repeated captures, live maps, annotations, display
settings, and exports together. This is a better fit than one database per
capture session because the user is trying to build knowledge about a line or
device over time.

SQLite-first annotations keep the MVP simple and durable. Device profiles are
valuable, but they should export/import a working annotation model rather than
become the first source of truth.

The RX-only wiring guide is required because software RX-only behavior does not
guarantee safe physical wiring. Many adapters can still drive the bus if wired or
configured incorrectly.

## Consequences

- The project creation/open workflow must include a project database path.
- Capture sessions are rows/entities inside that database.
- CSV and JSONL exports are generated from the project database.
- Device profile files are not required for MVP.
- The UI must surface RX-only status and link users to wiring guidance.
