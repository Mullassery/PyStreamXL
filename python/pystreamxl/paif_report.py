"""``pystreamxl check``: an Excel input checked against a column contract, as PAIF.

PAIF is the finding format of the Data Pipeline Reliability & Quality family.
PyStreamXL's part is Excel at the edge of a pipeline: before a workbook is
loaded, this says whether it holds what the load expects.

Contract, one ``--column`` per column: ``NAME:TYPE[:required][:unique]``,
TYPE one of ``int``, ``float``, ``number``, ``string``, ``date``,
``datetime``, ``bool``, ``any``. Values are never copied into the report,
only counts and cell references, so a sheet of personal data stays private.

* Resource ``excel.sheet:<file name>!<sheet>``; ``--dataset NAME`` adds
  ``same_as dataset:NAME`` so the findings meet the loaded table's.
* Checks: ``datatypes`` / ``nullability`` / ``uniqueness`` per contracted
  column, ``counts`` for ``--min-rows``.
* Findings: ``STREAMXL.COLUMN.MISSING`` (schema_evolution),
  ``STREAMXL.COLUMN.TYPE_MISMATCH``, ``.NULLS``, ``.DUPLICATES``,
  ``STREAMXL.CELL.ERROR_VALUE`` (``#DIV/0!``, ``#REF!``, ...),
  ``STREAMXL.FORMULA.CIRCULAR``, ``STREAMXL.SHEET.TOO_FEW_ROWS``,
  ``STREAMXL.COLUMN.UNEXPECTED`` (a column the contract does not name), and
  ``STREAMXL.FILE.UNREADABLE`` / ``STREAMXL.FILE.REJECTED`` (security limits).
"""

from __future__ import annotations

import datetime as _dt
import os
from collections import Counter
from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Optional, Sequence

from . import _paif
from .error_recovery import is_excel_error

TOOL = "PyStreamXL"
TYPES = ("int", "float", "number", "string", "date", "datetime", "bool", "any")
_SAMPLE = 10


class ContractError(ValueError):
    """A ``--column`` / ``--sheet`` / ``--dataset`` value that cannot be used."""


@dataclass(frozen=True)
class ColumnRule:
    name: str
    type: str = "any"
    required: bool = False
    unique: bool = False


def parse_column(spec: str) -> ColumnRule:
    parts = spec.split(":")
    name = parts[0].strip()
    if not name:
        raise ContractError(f"--column {spec!r}: the column name is empty")
    kind = parts[1].strip().lower() if len(parts) > 1 and parts[1].strip() else "any"
    if kind not in TYPES:
        raise ContractError(
            f"--column {spec!r}: unknown type {kind!r}; use one of {', '.join(TYPES)}"
        )
    flags = {p.strip().lower() for p in parts[2:] if p.strip()}
    unknown = flags - {"required", "unique"}
    if unknown:
        raise ContractError(
            f"--column {spec!r}: unknown flag(s) {sorted(unknown)}; use required, unique"
        )
    return ColumnRule(name, kind, "required" in flags, "unique" in flags)


def _version() -> str:
    try:
        from importlib.metadata import version

        return version("pystreamxl")
    except Exception:  # pragma: no cover - uninstalled checkout
        return "0.0.0+unknown"


def _col(num: int) -> str:
    out = ""
    num += 1
    while num > 0:
        num, rem = divmod(num - 1, 26)
        out = chr(65 + rem) + out
    return out


def matches(value: Any, kind: str) -> bool:
    """Does a non-empty cell value fit the contracted type?"""
    if kind == "any":
        return True
    if kind == "bool":
        return isinstance(value, bool)
    if isinstance(value, bool):
        return False
    if kind == "int":
        return isinstance(value, int) or (
            isinstance(value, float) and value.is_integer()
        )
    if kind in ("float", "number"):
        return isinstance(value, (int, float))
    if kind == "string":
        return isinstance(value, str)
    if kind == "datetime":
        return isinstance(value, _dt.datetime)
    if kind == "date":
        return isinstance(value, _dt.date)
    return True


def _empty(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def new_document(command: Sequence[str], path: str) -> _paif.PaifDocument:
    return _paif.PaifDocument(
        TOOL,
        _version(),
        command=command,
        inputs=[path],
        scope=_paif.scope_from(mode="snapshot", key="excel:" + os.path.abspath(path)),
    )


def sheet_id(path: str, sheet: str) -> str:
    return f"excel.sheet:{os.path.basename(path)}!{sheet}"


def check_sheet(
    doc: _paif.PaifDocument,
    *,
    path: str,
    sheet: str,
    rows: Iterable[List[Any]],
    columns: Sequence[ColumnRule] = (),
    min_rows: Optional[int] = None,
    dataset: Optional[str] = None,
    strict_columns: bool = False,
) -> int:
    """Check one sheet's rows (row 1 is the header). Returns data rows read."""
    resource = sheet_id(path, sheet)
    related = [{"id": f"dataset:{dataset}", "relation": "same_as"}] if dataset else []

    def add(
        rule: str,
        severity: str,
        category: str,
        message: str,
        evidence: Dict[str, Any],
        recommendation: str,
        discriminator: str = "",
    ) -> None:
        doc.add(
            rule,
            severity,
            category,
            resource,
            message,
            evidence=evidence,
            recommendation=recommendation,
            related=related,
            discriminator=discriminator,
            path=path,
        )

    header: Optional[List[Any]] = None
    positions: Dict[str, int] = {}
    errors: Dict[int, List[str]] = {}
    formulas: List[Any] = []
    bad_type: Dict[str, List[int]] = {}
    nulls: Dict[str, List[int]] = {}
    seen: Dict[str, Counter] = {}
    data_rows = 0

    from ._formula_support import FormulaCell, detect_circular_references

    for r, row in enumerate(rows):
        values = [c.get("value") if isinstance(c, dict) else c for c in row]
        for c, cell in enumerate(row):
            if isinstance(cell, dict) and cell.get("formula"):
                formula = str(cell["formula"])
                formulas.append(
                    FormulaCell(
                        r, c, formula if formula.startswith("=") else "=" + formula
                    )
                )
        for c, value in enumerate(values):
            if is_excel_error(value):
                errors.setdefault(c, []).append(f"{_col(c)}{r + 1}")
        if header is None:
            header = [str(v).strip() if v is not None else "" for v in values]
            positions = {name: i for i, name in enumerate(header) if name}
            continue
        if all(_empty(v) for v in values):
            continue
        data_rows += 1
        for rule in columns:
            pos = positions.get(rule.name)
            if pos is None:
                continue
            value = values[pos] if pos < len(values) else None
            if _empty(value):
                if rule.required:
                    nulls.setdefault(rule.name, []).append(r + 1)
                continue
            if is_excel_error(value):
                continue  # reported as an error value
            if not matches(value, rule.type):
                bad_type.setdefault(rule.name, []).append(r + 1)
            if rule.unique:
                key = (
                    repr(value)
                    if not isinstance(value, float) or not value.is_integer()
                    else repr(int(value))
                )
                seen.setdefault(rule.name, Counter())[key] += 1

    header = header or []
    for rule in columns:
        if rule.name not in positions:
            add(
                "STREAMXL.COLUMN.MISSING",
                "high",
                "schema_evolution",
                f"Column {rule.name!r} is not in the header of {sheet!r}; the load expects it.",
                {"column": rule.name, "header": header[:100]},
                "Restore the column, or update the contract if it was renamed on purpose.",
                rule.name,
            )
            continue
        bad = bad_type.get(rule.name, [])
        if rule.type != "any":
            doc.check(
                "datatypes",
                f"{resource}#{rule.name}",
                not bad,
                f"{len(bad)} value(s) are not {rule.type}",
            )
        if bad:
            add(
                "STREAMXL.COLUMN.TYPE_MISMATCH",
                "high",
                "data_quality",
                f"{len(bad)} value(s) in {rule.name!r} are not {rule.type} "
                f"(first at row {bad[0]}).",
                {
                    "column": rule.name,
                    "expected": rule.type,
                    "count": len(bad),
                    "rows": bad[:_SAMPLE],
                },
                f"Fix the cells, or force the column to {rule.type} in the workbook before loading.",
                rule.name,
            )
        missing = nulls.get(rule.name, [])
        if rule.required:
            doc.check(
                "nullability",
                f"{resource}#{rule.name}",
                not missing,
                f"{len(missing)} empty value(s)",
            )
        if missing:
            add(
                "STREAMXL.COLUMN.NULLS",
                "medium",
                "data_quality",
                f"{len(missing)} required value(s) in {rule.name!r} are empty (first at row {missing[0]}).",
                {"column": rule.name, "count": len(missing), "rows": missing[:_SAMPLE]},
                "Fill the empty cells, or drop the required flag if empties are valid.",
                rule.name,
            )
        if rule.unique:
            dupes = {k: n for k, n in seen.get(rule.name, Counter()).items() if n > 1}
            doc.check(
                "uniqueness",
                f"{resource}#{rule.name}",
                not dupes,
                f"{len(dupes)} duplicated value(s)",
            )
            if dupes:
                add(
                    "STREAMXL.COLUMN.DUPLICATES",
                    "medium",
                    "data_quality",
                    f"{len(dupes)} value(s) in {rule.name!r} appear more than once "
                    f"({sum(dupes.values())} rows).",
                    {
                        "column": rule.name,
                        "duplicated_values": len(dupes),
                        "rows_involved": sum(dupes.values()),
                    },
                    "Remove the duplicate rows, or drop the unique flag.",
                    rule.name,
                )
    if strict_columns and columns:
        named = {rule.name for rule in columns}
        for extra in [h for h in header if h and h not in named]:
            add(
                "STREAMXL.COLUMN.UNEXPECTED",
                "low",
                "schema_evolution",
                f"Column {extra!r} in {sheet!r} is not in the contract.",
                {"column": extra},
                "Add it to the contract, or remove it from the workbook.",
                extra,
            )
    for c, refs in sorted(errors.items()):
        name = header[c] if c < len(header) and header[c] else _col(c)
        add(
            "STREAMXL.CELL.ERROR_VALUE",
            "medium",
            "data_quality",
            f"{len(refs)} cell(s) in column {name!r} hold an Excel error value (#DIV/0!, #REF!, ...), "
            f"first at {refs[0]}.",
            {"column": name, "count": len(refs), "cells": refs[:_SAMPLE]},
            "Fix the formulas or source values that produce the errors.",
            name,
        )
    cycles = detect_circular_references(formulas) if formulas else []
    for cycle in cycles:
        add(
            "STREAMXL.FORMULA.CIRCULAR",
            "medium",
            "data_quality",
            f"Formulas in {sheet!r} depend on each other in a cycle: {' -> '.join(cycle)}.",
            {"cycle": list(cycle)},
            "Break the cycle; the values Excel shows for these cells depend on iteration settings.",
            "|".join(cycle),
        )
    doc.count(resource, data_rows, "input")
    if min_rows is not None:
        doc.check(
            "counts",
            resource,
            data_rows >= min_rows,
            f"{data_rows} data row(s), at least {min_rows} expected",
        )
        if data_rows < min_rows:
            add(
                "STREAMXL.SHEET.TOO_FEW_ROWS",
                "high",
                "data_quality",
                f"{sheet!r} has {data_rows} data row(s); at least {min_rows} are expected.",
                {"rows": data_rows, "min_rows": min_rows},
                "Check that the export that produced this workbook is complete.",
            )
    return data_rows


def file_problem(doc: _paif.PaifDocument, path: str, rule: str, message: str) -> None:
    security = rule.endswith("REJECTED")
    doc.add(
        rule,
        "high",
        "security" if security else "execution",
        f"excel.file:{os.path.basename(path)}",
        message,
        evidence={"error": message},
        recommendation=(
            "The file exceeds PyStreamXL's safety limits (size, compression ratio); check where "
            "it came from before raising the limits."
            if security
            else "Check that the file is a valid .xlsx workbook (not .xls or a renamed CSV)."
        ),
        path=path,
    )


def exit_code(doc: _paif.PaifDocument, fail_on: str) -> int:
    if fail_on == "never" or doc.worst is None:
        return 0
    return int(_paif.SEVERITIES.index(doc.worst) <= _paif.SEVERITIES.index(fail_on))
