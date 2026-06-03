---
title: Release Process
keywords: [release, packaging, github-actions, checksum, windows]
related: [docs/product/mvp-roadmap.md, docs/hardware/rx-only-wiring-guide.md]
created: 2026-06-04
last_used: 2026-06-04
---

# Release Process

This project publishes Windows MVP builds as GitHub prereleases until a live
RS-485 hardware validation record is attached.

## Release Design

- Pull requests and pushes to `main` run lint, tests, and wheel build on
  Windows.
- Pushes to `main` also build the one-file Windows executable and upload it as
  a workflow artifact.
- Version tags matching `v*.*.*` run the release workflow.
- The release workflow reruns the full pre-commit verification, builds the
  one-file executable, creates a versioned Windows artifact, writes
  `SHA256SUMS.txt`, and uploads all release files to GitHub Releases.
- Release scripts fail immediately when a native tool exits non-zero.
- Local pre-commit builds the executable and falls back to Python packaging
  smoke only when the local Windows policy blocks starting unsigned exe files.
- CI and release workflows use strict one-file smoke verification.
- Releases are marked as prerelease until the checklist below includes real
  hardware evidence.

## Local Release Candidate Build

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\pre_commit_checks.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\create_release_artifacts.ps1 -Version v0.1.1
```

Expected artifacts:

- `dist\modbus-live-scan-v0.1.1-windows-x64.exe`
- `dist\modbus_live_scan-0.1.1-py3-none-any.whl`
- `dist\SHA256SUMS.txt`

## Tag Release

```powershell
git tag v0.1.1
git push origin v0.1.1
```

The `Release` workflow publishes the GitHub release from the tag.

## Hardware Validation Checklist

- Confirm the adapter is wired in receive-only mode or cannot drive the live
  RS-485 bus unexpectedly.
- Connect to a known Modbus RTU line with known serial settings.
- Confirm the app detects valid frames and slaves without serial write calls.
- Capture at least one read transaction and one write transaction already
  present on the bus.
- Export CSV map and JSONL evidence logs.
- Record the adapter model, wiring mode, serial settings, capture duration, and
  checksum of the tested executable.
