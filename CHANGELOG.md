# Changelog

All notable changes to this project are documented here. Format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

This file starts at the point it was introduced (2026-09). Earlier
releases (v1.0.0 through v5.3.0) predate it and are not reconstructed
here to avoid fabricating dates/details that weren't tracked at the
time — see `git log` and GitHub Releases for that history.

## [Unreleased]

## [6.3.0] - 2026-12-14

### Added
- `pystreamxl family [--json] [--inbox DIR] [--no-probe]`: which tools of the Data Pipeline
  Reliability & Quality family are installed (versions, what each covers, and any found on
  `PATH` that cannot run), which pipeline phases none of them covers, and each tool's newest
  report in the findings inbox. Every PAIF report carries the same view under
  `provenance.family` (`PAIF_FAMILY=0` leaves it out).
- `pystreamxl check FILE --column NAME:TYPE[:required][:unique]` (with `--sheet`, `--min-rows`,
  `--strict-columns`, `--dataset`, `--output`, `--fail-on`) tests a workbook against a column
  contract and writes PAIF: types, nulls, uniqueness, row counts, missing or unexpected columns,
  Excel error values and circular formulas. Row numbers only, never cell values. Part of the Data Pipeline Reliability & Quality family: findings are written as PAIF 1.0, the family's shared format, and with `PAIF_OUTPUT_DIR` set a copy goes to the family's inbox, where PyTaskWireCheck merges them.

### Fixed
- A release with no PyPI publishing method configured (no `PYPI_API_TOKEN` secret, no trusted
  publisher) now fails, saying what is missing. Before, it passed green with nothing on PyPI.
- `validate_excel_file` validated only the first sheet although it reported "All", and treated
  any text starting with `#` as an Excel error; it now checks every sheet and only Excel's error
  values.

## [6.2.1] - 2026-12-10

### Added
- CI test matrix now covers CPython 3.9 alongside 3.10–3.12.
- Wheel-install smoke job: builds a wheel, installs it non-editably on Python 3.9 and
  3.12, imports `pystreamxl`, checks `detect_circular_references`, and round-trips a
  temporary `.xlsx` file.
- Release workflow builds cp39 wheels for Linux (x86_64, aarch64), macOS (x86_64,
  arm64), and Windows in addition to cp310–cp312.

### Fixed
- Restored the documented Python 3.9 support: source and tests compile under 3.9 and the
  full 3.9 suite passes (188 passed, 1 skipped).
- README no longer claims wheels are macOS arm64-only; the stale Python 3.8 classifier
  was removed from `pyproject.toml`.

### Fixed

- The Rust crates are renamed `streamxl-core` → `pystreamxl-core` and `streamxl-python` → `pystreamxl-python`, and remaining uses of the old name StreamXL in code, benchmarks and docs now say PyStreamXL.

## [6.2.0] - 2026-10-20

### Added
- `detect_circular_references()` / `validate_formula_rows()`: static dependency
  validation for multi-cell cycles, self-references, and range-expanded
  references (`A1:A10`).
- `write(..., validate_formulas=True)` rejects circular workbooks before export
  (opt-in; default streaming behavior is unchanged).
- Tests for cycles, acyclic workbooks, self-references, range expansion, and the
  export gate.

## [6.1.7] - 2026-10-19

### Changed
- Corrected the memory claim: PyStreamXL streams without full-sheet
  materialization, but process RSS grows with allocator retention (~174 MB at
  500k rows) even though the live Python heap stays ~0.003 MB. Added
  `benchmarks/rss_stream.md` with reproducible evidence. No constant-RSS claim.

## [6.1.6] - 2026-10-19

### Added
- Optional Parquet export (`pystreamxl.to_parquet`, `[arrow]` extra) that
  streams XLSX rows into a `ParquetWriter` batch by batch.
- Committed a calamine/Polars comparison (`benchmarks/calamine_vs_pystreamxl.md`):
  PyStreamXL is a streaming reader, not a speed winner against vectorized
  whole-sheet loaders. README now states that explicitly.

## [6.1.5] - 2026-10-18

### Added
- Bridge the three previously-unreachable `streamxl-core` formula analyzers
  into Python (PYSTREAMXL-004): `pystreamxl.CrossSheetAnalyzer`,
  `IncrementalRecalculator`, and `CollaborationDetector` are now exposed via
  `pystreamxl.analyzers` / the package root. Cross-sheet dependency and
  redundancy analysis, invalidation-graph incremental recalculation, and
  collaboration-group / optimization / circular-dependency detection are now
  usable from Python, with tests in `tests/test_analyzers.py`.

### Fixed
- `IncrementalRecalculator::recalculate_batch` was order-dependent and
  clobbered source cells: it iterated the dirty set in hash order and reset
  every dirty cell — including inputs with no tracked dependencies — to
  `sum(empty) == 0`, so a dependent processed after its source could be
  zeroed. It now skips dependency-less source cells and processes the dirty
  set in topological (dependency) order, with cycle fallback. Surfaced while
  bridging the analyzers to Python; regression tests added in
  `incremental_recalculation.rs`.

## [6.1.4] - 2026-10-18

### Security
- Upgrade `zip` crate from `8.x` to `9.x` (`>= 9.0.1`), resolving `RUSTSEC-2026-0367`, `RUSTSEC-2026-0368`, and `RUSTSEC-2026-0369` (RECHECK-029).

### Fixed
- Handle `quick-xml 0.41` `Event::GeneralRef` entities (`&lt;`, `&gt;`, `&amp;`, `&quot;`, `&apos;`, and numeric char refs) across `shared_strings`, `sheet_parser`, `comments`, and `conditional_formatting` so XML special characters round-trip without loss (RECHECK-032).

## [6.1.3] - 2026-10-17

### Fixed
- Audit remediation: security hardening, correctness fixes, and lint/CI gates.

## [6.1.1] - 2026-10-05

### Security
- `PyStreamXLServer`/`run_server` default bind changed from `0.0.0.0`
  (all interfaces) to `127.0.0.1`. Callers that need to bind a
  non-loopback address still can by passing `host` explicitly; there is
  still no authentication on the REST API regardless of bind address —
  see `docs/internal/TECHNICAL_DEBT.md` TD-0012.

### Changed
- `rich` dependency given an upper bound (`>=13.0,<15`) instead of an
  open-ended range.

### Fixed
- Two Rust unit tests in the dead/unwired `collaboration_detection.rs`
  and `cross_sheet_analysis.rs` modules asserted `.len() >= 0` on a
  `usize` — always true, and a `clippy::absurd_extreme_comparisons` hard
  error (not caught by CI, which doesn't run clippy). Replaced with
  honest no-panic checks.
- Unnecessary-parens clippy warning in `incremental_recalculation.rs`
  (also dead/unwired).

### Added
- Root `CLAUDE.md` with agent build-instructions (maturin workflow,
  PyO3 0.23-specific gotchas, cell-type table) — carried forward from
  the old mislabeled `docs/CONTRIBUTING.md` this version's predecessor
  deleted, corrected for the `pystreamxl` rename.

## [6.1.0] - 2026-10-05

### Changed
- **`pystreamxl.server.StreamXLServer` renamed to `PyStreamXLServer`** to
  match the project's own naming convention — it was the one class still
  missing the `Py` prefix that the rest of the codebase (`PyStreamXLDashboard`,
  the `pystreamxl` package itself) already used post-6.0.0. The old name
  remains available as a subclass that emits a `DeprecationWarning` and
  delegates to the new one.

### Fixed
- **Real O(1) memory for `read()`/`stream()`** (docs/internal/ROADMAP_HONEST.md gap #10).
  `XlsxStream::open()` previously decompressed the entire sheet XML into a
  `Vec<u8>` before any row was yielded, so peak RSS scaled with sheet size
  despite the Python-facing API already being a real row-by-row iterator.
  `SheetParser` is now generic over any `BufRead` source and streams the
  zip entry's body incrementally instead of buffering it first; the
  self-referential owned-archive-plus-borrowed-reader this needs is built
  safely via the `self_cell` crate, with no unsafe code added. Verified via
  live RSS sampling across a 1.2M-row file: memory plateaus in the first
  50k rows and stays flat for the remaining 1.15M. All 61 Rust + 168 Python
  tests still pass.

## [6.0.0] - 2026-09-27

### Changed
- **Breaking: PyPI project and import name changed from `streamxl` to
  `pystreamxl`**, to match the CLI command, class names
  (`PyStreamXLDashboard`, `StreamXLServer`), and repo name
  (`Mullassery/PyStreamXL`), which already used the `PyStreamXL`/
  `pystreamxl` spelling — `streamxl` was the odd one out and a real
  source of confusion (reviewers flagged the two names being used
  interchangeably without realizing they referred to the same
  project). `pip install pystreamxl`, `import pystreamxl` going
  forward. The old `streamxl` PyPI project gets one final release
  (see below) that re-exports from `pystreamxl` with a deprecation
  warning rather than being silently abandoned at 5.3.2.

## [5.3.2] - 2026-09-27

### Added
- `.github/workflows/release.yml`: builds wheels for Linux (x86_64,
  aarch64), macOS (x86_64, aarch64), and Windows on Python 3.10-3.12 via
  `PyO3/maturin-action`, plus an sdist, on a version-tag push. Every
  release to date (1.2.0 through 5.3.1) was built by hand with local
  `maturin build`, which produced exactly one wheel per release —
  always `macosx_11_0_arm64`, with the interpreter tag drifting between
  releases based on whichever Python happened to be active locally
  (`cp313` for 1.2.0-5.0.0, `cp39` for 5.1.0, `cp311` for 5.2.0-5.3.0,
  `cp39` again for 5.3.1) — so no Linux/Windows install has ever
  resolved a prebuilt wheel, and even macOS installs on an interpreter
  other than that release's one supported version had to build the
  sdist from source. The workflow's `publish` job (PyPI Trusted
  Publishing) hasn't been exercised end-to-end; it needs a Trusted
  Publisher added on the `streamxl` PyPI project before it will work.

### Fixed
- `pystreamxl --version` (`python/streamxl/cli.py`) was hardcoded to
  `PyStreamXL 5.2.0`, one release behind the actual package version. It
  now reads `streamxl.__version__`.
- The bare `pystreamxl dashboard` (interactive mode) rendered a
  different, unlabeled `Status: Active` placeholder instead of the
  `SAMPLE DATA — not live` metrics shown by `--static`/`--alerts`/
  `--recommendations`/`--export` — despite there being no actual live
  update loop behind "interactive" mode to justify the different
  output. All modes now render the same labeled sample data.

### Removed
- `python/streamxl/scripts/post_install.py`: dead code (nothing
  imported or invoked it — no build hook, no console script) that
  printed fabricated install-time stats (`45,234 formulas extracted`,
  `46x faster than openpyxl` — contradicting the `3.8-5.6x` figure in
  this repo's own benchmarks) and a stale `v1.2.0` banner, as if they
  were real output from the user's own install.

## [5.3.1] - 2026-09-22

### Security
- Fixed dead path-traversal check in `python/streamxl/security.py`. The
  `".." in str(path)` check ran *after* `Path.resolve()` had already
  collapsed any `..` segments, so it could structurally never fire on a
  real traversal attempt. `validate_xlsx_path()`, `validate_read_path()`,
  and `validate_write_path()` now accept an optional `base_dir` argument;
  when passed, the resolved path is verified to actually be inside
  `base_dir` via `os.path.commonpath()`, performed after resolution rather
  than before it. This is opt-in (omitting `base_dir` preserves prior
  behavior — no confinement, matching the library's existing arbitrary-path
  use case) since a general-purpose file API and a service with a real
  trust boundary have different confinement contracts. See
  `tests/test_security.py` for tests exercising real traversal attempts
  and legitimate in-bounds paths.

### Fixed
- `validate_write_path()` (`python/streamxl/security.py:87`) used `print()`
  for overwrite warnings instead of the `logging` module. Now uses
  `logging.getLogger(__name__).warning(...)`, consistent with
  `_formula_support.py`/`integrity.py`/`error_recovery.py`.
- `Cargo.lock` was gitignored and not committed despite this repo
  shipping a compiled Python extension (PyO3/maturin) — it is now
  tracked for reproducible builds.
- Broken repository URLs (`Mullassery/StreamXL` instead of
  `Mullassery/PyStreamXL`) in `README.md`, `llms.txt`, and
  `scripts/install.sh`.
- `SECURITY.md` code examples imported from the nonexistent
  `pystreamxl` package instead of `streamxl`.
- `CONTRIBUTING.md` told contributors this project was MIT-licensed;
  it has been Apache-2.0 since the 2026-09-06 relicense.
- Stale `.cursorrules` claim that multi-sheet support wasn't
  implemented (it has been, via `core/src/sheet_manager.rs`, since
  before this fix).

### Removed
- `pystreaxl/` (`_mcp_tools.py`, `_mcp_connector.py`), `pystreaxl.toml`,
  and `streamxl/okf_sheet_metadata.py` — unused, unreferenced
  boilerplate contamination from an unrelated project template (fake
  "MCP" tool stubs returning hardcoded data, a connector referencing a
  nonexistent `statguardian` package and a `dab` CLI). Not imported by
  any real code or test.
- `docs/ROADMAP.md` and `docs/PRODUCT_VISION.md` — described a
  fictional "MCP 2.0 Platform" (19 projects, 228 tools, a
  `StatGuardian` dependency) with no basis in this codebase.
- `docs/CONTRIBUTING.md` — a stale, misnamed duplicate ("# CLAUDE.md —
  streamxl") of the real `CONTRIBUTING.md`, claiming multi-sheet
  support, dates, and `as_dict=True` were "not yet implemented" when
  all three have shipped for multiple major versions.

### Documentation
- Corrected `SECURITY.md`'s path-traversal claims: the `".." in
  str(path)` check in `python/streamxl/security.py` runs *after*
  `Path.resolve()` already collapsed any `..` segments, so it can never
  fire on a real traversal attempt. The library does not provide
  base-directory confinement; this is now stated plainly instead of
  implied to be a working protection.
- Archived (`docs/archive/*_STALE.md`) four docs describing the
  original single-sheet, read-only MVP, whose specific claims (e.g.
  "sheet1.xml only", multi-sheet "post-MVP") are no longer true:
  `architecture.md`, `design_decisions.md`, `api_spec.md`,
  `performance_model.md`, plus a v1.0-era `SECURITY_AUDIT.md`.
- Added `docs/architecture/README.md` with a current, accurate
  component diagram, including an explicit callout that
  `collaboration_detection.rs`, `incremental_recalculation.rs`, and
  `cross_sheet_analysis.rs` (1,180 lines) are dead code never wired
  into the Python bridge.
- Added `docs/internal/ROADMAP_HONEST.md`.
- Added `Cargo.lock` to `[tool.maturin]` reproducibility story (see
  Fixed above).

### Changed
- Added `ruff`/`black` to the `dev` optional-dependency group so
  `make lint`/`make fmt` work after `pip install -e ".[dev]"` without
  a separate `pre-commit` install.
