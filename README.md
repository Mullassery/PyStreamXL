# PyStreamXL

<!-- badges:start -->
[![PyPI Version](https://img.shields.io/pypi/v/pystreamxl?logo=pypi&logoColor=white)](https://pypi.org/project/pystreamxl/)
[![PyPI Downloads](https://img.shields.io/pypi/dm/pystreamxl?label=downloads%2Fmonth&logo=pypi&logoColor=white)](https://pypistats.org/packages/pystreamxl)
[![Python Versions](https://img.shields.io/pypi/pyversions/pystreamxl?logo=python&logoColor=white)](https://pypi.org/project/pystreamxl/)
[![License](https://img.shields.io/github/license/Mullassery/PyStreamXL)](https://github.com/Mullassery/PyStreamXL/blob/main/LICENSE)

[![CI](https://github.com/Mullassery/PyStreamXL/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Mullassery/PyStreamXL/actions/workflows/ci.yml)

[![GitHub Stars](https://img.shields.io/github/stars/Mullassery/PyStreamXL?style=social)](https://github.com/Mullassery/PyStreamXL/stargazers)
[![GitHub Forks](https://img.shields.io/github/forks/Mullassery/PyStreamXL?style=social)](https://github.com/Mullassery/PyStreamXL/forks)
[![Last Commit](https://img.shields.io/github/last-commit/Mullassery/PyStreamXL)](https://github.com/Mullassery/PyStreamXL/commits/main)
[![Open Issues](https://img.shields.io/github/issues/Mullassery/PyStreamXL)](https://github.com/Mullassery/PyStreamXL/issues)
<!-- badges:end -->

Stream large `.xlsx` files row-by-row with no full-sheet materialization, powered by a Rust core with no `unsafe` code.

## What it is

PyStreamXL reads multi-sheet Excel workbooks without loading them fully into memory,
extracts formulas and comments, writes new `.xlsx` files, and appends to existing ones —
all through a small, plain Python API backed by a Rust engine. It installs as
`pystreamxl` and imports as `pystreamxl`. Compared with `openpyxl` on large exports, the
goal is bounded, row-by-row processing and faster wall-clock time than whole-sheet loaders. Process RSS still grows with allocator retention; see `benchmarks/rss_stream.md`.

## Features / Highlights

- **Streaming reads** — `read()` / `stream()` return a real Rust iterator; rows are
  parsed and yielded one at a time, not collected into a Python list up front.
- **Multi-sheet support** — `sheets()`, `read_all()`, and `writer().add_sheet()`.
- **Streaming writes** — `write()`, `writer()`, and `append()` produce real `.xlsx`
  files; `append()` preserves other sheets.
- **Formula extraction** — formula text plus a best-effort formula-type classification
  (`with_formulas=True`), `FormulaReferenceMapper` for shifting/rewriting references,
  and `FormulaSerializer` for exporting/importing formulas as JSON or CSV.
- **Formula dependency validation** — `detect_circular_references()` /
  `validate_formula_rows()` find multi-cell cycles, self-references, and
  range-expanded dependencies; `write(..., validate_formulas=True)` rejects
  circular workbooks before export.
- **Comment extraction** — cell comments and authors, via `with_formulas=True`.
- **Conditional formatting** — `conditional_formats()` reads every
  `<conditionalFormatting>`/`<cfRule>` (type, operator, formulas, priority,
  `stopIfTrue`) and resolves `dxfId` against `xl/styles.xml` into concrete font/fill
  values.
- **Type-aware cells** — strings, numbers, booleans, dates, datetimes, and empty cells
  round-trip correctly.
- **Error recovery & validation** — `validate_excel_file()` and `ErrorRecoveryHandler`
  classify and optionally recover from malformed cells instead of hard-failing.
- **Security hardening** — path validation, file-size limits, and ZIP-bomb defenses
  enforced before/while a file is opened; CSV export is sanitized against
  formula-injection.
- **Optional REST API** — `pystreamxl.server` (requires `pystreamxl[server]`) wraps the
  streaming engine behind HTTP endpoints. No authentication — see limitations.

## Who it's for / Use cases

- **ETL against large Excel exports** that don't fit comfortably in memory with
  `openpyxl` — `read()` keeps memory flat regardless of file size.
- **Extracting formulas and comments for audit or migration tooling**, not just cell
  values.
- **Appending to a growing log-style `.xlsx` file** without rewriting the whole workbook
  or losing other sheets.
- **Data engineering pipelines** that need a fast, dependency-light reader for `.xlsx`
  with an optional HTTP surface.

## What it is not

- **No SQL-style query language.** `execute_query()` in the REST API streams rows from a
  named sheet; it does not parse arbitrary queries.
- **No pandas/Parquet/Arrow export built in.** Convert `read()`'s output yourself.
- **No formula *evaluation*.** Formula text is extracted and classified, not recalculated.
  Dependency validation detects circular references; it does not resolve
  dynamic references such as `INDIRECT`/`OFFSET`.
- **The `pystreamxl dashboard` CLI renders sample data, not live telemetry.** Every mode
  prints an explicit "SAMPLE DATA — not live" warning.
- **The optional REST server has no authentication.** `PyStreamXLServer` /
  `create_flask_app()` have no login, API key, or token check — anyone who can reach the
  port can read and query every loaded source. Keep it on `localhost` or behind your own
  auth layer (reverse proxy, API gateway).
- **No wheels for Python 3.13+ or PyPy.** PyPI 6.2.0 publishes CPython 3.10–3.12
  wheels for Linux (x86_64, aarch64), macOS (x86_64, arm64), and Windows; the
  release workflow also builds 3.9 but that wheel has not been published yet.
  Other interpreter/platform combinations build from the sdist, which requires
  a Rust toolchain and [maturin](https://www.maturin.rs/).
- **Some listed release features are not reachable from Python.** ~1,180 lines of Rust
  (collaboration detection, incremental recalculation, cross-sheet dependency analysis)
  compile and pass their own tests but are not referenced by `python/src/lib.rs`; see
  [`docs/internal/ROADMAP_HONEST.md`](docs/internal/ROADMAP_HONEST.md).
- **Not all conditional-formatting detail is modeled.** `colorScale`/`dataBar`/`iconSet`
  rules are captured at the type/sqref/priority level only; their inline color-stop and
  threshold definitions are not represented.

## Project status

**Production/stable core, with disclosed gaps.** Current version **6.2.0**
(`Development Status :: 5 - Production/Stable`). The read/write/stream engine is covered
by the Rust and Python test suites and streams row-by-row without materializing the whole sheet (see `benchmarks/rss_stream.md` for process RSS evidence —
[`docs/internal/ROADMAP_HONEST.md`](docs/internal/ROADMAP_HONEST.md) gap #10). The `Production/Stable` classifier is
broader than the test coverage of every optional surface; the honest technical-debt list
lives in `docs/internal/ROADMAP_HONEST.md`.

## What is tested

**Well**: automated tests run the real code, including failures, against the real database or service it needs. **Partly**: only some paths are tested, or a local stand-in replaces the outside service. **No**: no automated test runs it. Try anything not marked **Well** with your own setup before you rely on it.

| Area | Tested | How | Not tested |
|---|---|---|---|
| Reading and writing `.xlsx` | **Well** | 63 Rust tests, and Python tests with real files | Every feature of Excel |
| Dates, formulas, comments, formatting | **Well** | Python tests | Formulas are read, not calculated |
| Damaged and unsafe files | **Well** | Python tests with broken files and ZIP bombs | No known gap |
| Parquet export, REST server | **Partly** | Python tests | Heavy use; each needs its extra |
| `integrity`, `error_messages` | **No** | No test | No known gap |

Last checked: 2026-12-23.

## Installation

```bash
pip install pystreamxl
```

PyPI 6.2.0 publishes prebuilt wheels for Linux (x86_64, aarch64), macOS
(x86_64, arm64), and Windows on CPython 3.10–3.12. The release workflow now
also builds CPython 3.9 wheels, but none have been published yet; Python 3.9
users install from the source distribution. Other interpreter/platform
combinations likewise install from source, which requires a Rust toolchain
(see `rust-toolchain.toml`) and [maturin](https://www.maturin.rs/).

Requires Python 3.9+. CI runs the test suite on CPython 3.9, 3.10, 3.11, and 3.12, and a
wheel-smoke job installs each built wheel non-editably and exercises an XLSX round-trip.
The REST server extra:

```bash
pip install "pystreamxl[server]"
```

## Quick start

```python
import pystreamxl

for row in pystreamxl.read("data.xlsx"):
    print(row)  # ['Name', 'Age', 'Score']
```

## Usage

**Read as dictionaries, keyed by header row:**

```python
for row in pystreamxl.read("sales.xlsx", as_dict=True):
    print(row["Customer"], row["Amount"])
```

**Read only specific columns:**

```python
for row in pystreamxl.read("sales.xlsx", as_dict=True, columns=["Customer", "Amount"]):
    ...
```

**Read every sheet in a workbook:**

```python
sheet_names = pystreamxl.sheets("workbook.xlsx")
all_data = pystreamxl.read_all("workbook.xlsx")  # {sheet_name: [rows...]}
```

**Write a new `.xlsx` file:**

```python
import datetime
import pystreamxl

pystreamxl.write("report.xlsx", [
    ["Name", "Joined", "Score"],
    ["Alice", datetime.date(2024, 1, 15), 95.5],
    ["Bob", datetime.date(2024, 3, 2), 88.0],
])
```

**Stream-write multiple sheets without holding the whole file in memory:**

```python
with pystreamxl.writer("report.xlsx") as w:
    w.write_row(["Name", "Age"])
    w.write_row(["Alice", 30])
    w.add_sheet("Summary")
    w.write_row(["Total", 1])
```

**Append rows to an existing file (other sheets are preserved):**

```python
pystreamxl.write("log.xlsx", [["Date", "Event"]])
pystreamxl.append("log.xlsx", [[datetime.date.today(), "started"]])
pystreamxl.append("log.xlsx", [[datetime.date.today(), "finished"]])
```

**Extract formulas and comments:**

```python
from pystreamxl import FormulaSerializer

rows = list(pystreamxl.read("model.xlsx", with_formulas=True))
# each cell is a dict: {"value": ..., "formula": ..., "formula_type": ...,
#                        "comment": ..., "comment_author": ...}
FormulaSerializer.export_to_json(rows, "formulas.json")
FormulaSerializer.export_to_csv(rows, "formulas.csv")  # sanitized against CSV/formula injection
```

**Validate formula dependencies before export:**

```python
from pystreamxl import FormulaCell, detect_circular_references

cycles = detect_circular_references([
    FormulaCell(0, 0, "=B1"),
    FormulaCell(0, 1, "=A1"),
])
# [['A1', 'B1', 'A1']]

pystreamxl.write("out.xlsx", rows, validate_formulas=True)  # raises on cycles
```

**Export to CSV safely** — untrusted cell content is never written verbatim:

```python
import csv
import pystreamxl
from pystreamxl.security import sanitize_csv_cell

with open("output.csv", "w", newline="") as f:
    writer = csv.writer(f)
    for row in pystreamxl.read("large.xlsx"):
        writer.writerow([sanitize_csv_cell(cell) for cell in row])
```

**Validate a file and recover from bad cells instead of crashing:**

```python
from pystreamxl import validate_excel_file

report = validate_excel_file("questionable.xlsx")
if report.has_fatal_errors():
    print(report.format_summary())
```

**CLI:**

```bash
pystreamxl dashboard          # sample extraction dashboard
pystreamxl dashboard --static # same sample data, clearly labeled "SAMPLE DATA — not live"
pystreamxl --version
```

## Check a workbook before it is loaded (PAIF)

`pystreamxl check` tests an .xlsx against a column contract and writes the
result as PAIF 1.0, the finding format of the Data Pipeline Reliability &
Quality family, so a bad export shows up in the same report as the pipeline
that loads it:

```bash
pystreamxl check orders.xlsx --sheet Orders --dataset raw_orders \
  --column order_id:int:required:unique --column amount:float --column placed:date \
  --min-rows 1 --output orders.paif.json
```

* Contract: `--column NAME:TYPE[:required][:unique]`, TYPE one of `int`,
  `float`, `number`, `string`, `date`, `datetime`, `bool`, `any`;
  `--min-rows`; `--strict-columns` reports columns the contract does not name.
* Each contracted column gets `datatypes`, `nullability` and `uniqueness`
  checks; failures are findings (`STREAMXL.COLUMN.TYPE_MISMATCH`, `.NULLS`,
  `.DUPLICATES`, `.MISSING`) with row numbers, never cell values.
* Excel error values (`#DIV/0!`, `#REF!`, ...) and circular formulas are
  findings too; an unreadable or oversized file is
  `STREAMXL.FILE.UNREADABLE` / `STREAMXL.FILE.REJECTED`.
* `--dataset raw_orders` links the sheet to `dataset:raw_orders`, the table
  other tools check. Exit codes: 0 ok, 1 a finding at `--fail-on` (default
  `high`), 2 bad input.

## Security

- **Path & size validation** — `validate_read_path()` / `validate_write_path()` reject
  non-`.xlsx` paths, path traversal (when a `base_dir` is supplied), and oversized files
  before parsing.
- **ZIP-bomb defenses** — per-entry size limit, compression-ratio limit, and total
  decompressed-size limit enforced by the Rust core (`core/src/zip_reader.rs`).
- **CSV / formula-injection protection** — `pystreamxl.security.sanitize_csv_cell()`
  neutralizes string cells starting with `=`, `+`, `-`, `@`, TAB, or CR.
- **Known gap:** the optional REST server has no authentication.

Enforced limits (by default): max file size 512 MB, max size per ZIP entry 512 MB, max
total decompressed size 1 GB, max compression ratio 30:1. Handle malicious files with:

```python
from pystreamxl import SecurityError, read

try:
    for row in read("data.xlsx"):
        process(row)
except SecurityError as e:
    print(f"Security violation: {e}")
```

Found a security issue? See [SECURITY.md](SECURITY.md).

## Publishing

The release workflow builds Linux/macOS/Windows wheels and an sdist on tag
pushes. Publishing uses PyPI Trusted Publishing when configured; until then a
token-based fallback is available:

```bash
PYPI_API_TOKEN=pypi-... scripts/publish_pypi.sh
```

## Documentation

- [`docs/architecture/README.md`](docs/architecture/README.md) — how the Rust engine and Python API fit together, including the Python analyzer bridge
- [`docs/formula_validation.md`](docs/formula_validation.md) — circular-dependency detection and the export gate
- [`docs/xlsx_format.md`](docs/xlsx_format.md) — XLSX/ZIP/XML format notes
- [`docs/internal/ROADMAP_HONEST.md`](docs/internal/ROADMAP_HONEST.md) — unvarnished list of what's missing, broken, or technical debt
- [`benchmarks/`](benchmarks/) — benchmark scripts and committed results comparing against `openpyxl`
- [`examples/`](examples/) — runnable examples, including `memory_benchmark.py`
- [`CHANGELOG.md`](CHANGELOG.md) — release history
- [`SECURITY.md`](SECURITY.md) — security model, limits, and what it does *not* protect against

Rows are yielded one at a time, and memory stays flat during iteration regardless of sheet
size (fixed 2026-10-04; see `docs/internal/ROADMAP_HONEST.md` gap #10). The `pyproject.toml` description
cites **3.8–5.6x faster than `openpyxl`** in this repo's committed benchmarks
(`benchmarks/results.md`). That is an openpyxl baseline: python-calamine is much
faster at whole-sheet loads (see `benchmarks/calamine_vs_pystreamxl.md`), so
choose PyStreamXL for bounded-memory streaming, not raw speed. Actual numbers
depend heavily on file structure, so measure on
your own workloads rather than trusting a generic table.

## Known issues and deferred work

**Blocked / failed:**
- None currently. Windows wheels have shipped on PyPI since 6.2.0; local
  cross-compilation still fails, so use the GitHub release workflow instead.
- Python 3.9 wheels are configured in `release.yml` but have not been published;
  PyPI Trusted Publisher registration is still pending a maintainer step.

**Rejected / deferred:**
- SQL query language, formula recalculation, dashboard.

Full shipped/blocked/rejected detail: [`docs/internal/QUEUE_STATUS.md`](docs/internal/QUEUE_STATUS.md).

## Contributing

Contributions are welcome. Please read [CONTRIBUTING.md](CONTRIBUTING.md) before opening a
PR. See [CODE_OF_CONDUCT.md](docs/CODE_OF_CONDUCT.md) for community expectations.

```bash
git clone ../PyStreamXL
cd PyStreamXL
pip install -e ".[dev]"        # builds the Rust extension via maturin and installs test deps
pytest tests/ -v
cargo test --release --all-features
```

## Related projects

- [PyStreamXL](../PyStreamXL) — stream large Excel workbooks row-by-row without full-sheet materialization
- [PyStreamPDF](../PyStreamPDF) — token-efficient PDF extraction for RAG
- [PyStreamMCP](../PyStreamMCP) — context and token optimization for AI agents
- [PyStreamAI](../PyStreamAI) — ML deployment toolkit (canary/A-B, cost tracking, ONNX)
- [PyTokenCalc](../PyTokenCalc) — LLM token counting and cost estimation
- [Browse all projects](../Mullassery-profile)

## Which family tools are here: `pystreamxl family`

PyStreamXL is one of the 16 tools of the Data Pipeline Reliability & Quality family, which hand
findings to each other as PAIF 1.0 files ([who owns what](https://github.com/Mullassery/PyTaskWireCheck/blob/main/docs/family/ownership.md)).
`pystreamxl family` shows, from what is on this machine:

- which of the other tools are installed (in this Python environment, or on `PATH`), their
  versions and what each one covers; a tool found on `PATH` that cannot run is reported as
  broken, with the reason;
- which pipeline phases none of the installed tools covers, and which tool would;
- each tool's newest report in the findings inbox (`PAIF_OUTPUT_DIR`, or `--inbox DIR`):
  when it ran, which command, and how many findings of each severity.

```bash
pystreamxl family              # readable report
pystreamxl family --json       # family-report/1 JSON
pystreamxl family --no-probe   # do not run '<tool> --version' on the tools found
```

It exits 0, or 2 when `--inbox` names a directory that does not exist. Every PAIF report PyStreamXL writes carries the
same view, without running anything, under `provenance.family`; `PAIF_FAMILY=0` leaves it
out.

## License

This project is licensed under the [Apache License 2.0](LICENSE).
