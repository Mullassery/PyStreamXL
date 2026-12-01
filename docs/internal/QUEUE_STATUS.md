# Queue status — 2026-12-01

This file records what was shipped, what is blocked/failed, and what is rejected for this repository. It complements `AUDIT_FINDINGS.md`.

## Shipped
- Analyzer bridge, streaming Parquet export, calamine/Polars benchmark, corrected memory claims.
- Published 6.2.0 wheels: cp310-cp312 for Linux (x86_64/aarch64), macOS
  (x86_64/arm64), and Windows, plus sdist. Verified against the PyPI JSON API.

## Blocked / failed
- Python 3.9 wheels: `release.yml` now builds them, but none are published yet.
- PyPI Trusted Publisher registration is still pending a maintainer step; releases
  currently use `scripts/publish_pypi.sh` with a token instead. Local Windows
  cross-compilation still fails, but the release workflow produces those wheels.

## Rejected / deferred
- SQL query language, formula recalculation, dashboard.

## Policy

Any future feature or upgrade must check `AUDIT_FINDINGS.md` and this file before implementation. A blocked item is retried only when its external dependency is available; a rejected item needs new user evidence or a design change to reopen.
