"""``pystreamxl check``: a workbook against a column contract, as PAIF 1.0."""

from __future__ import annotations

import datetime
import json
from pathlib import Path

import pytest

import pystreamxl
from pystreamxl.cli import main
from pystreamxl.paif_report import ContractError, matches, parse_column

SCHEMA = json.loads((Path(__file__).parent / "paif-1.0.schema.json").read_text())


def _validate(doc: dict) -> None:
    jsonschema = pytest.importorskip("jsonschema")
    jsonschema.validate(doc, SCHEMA)


@pytest.fixture
def workbook(tmp_path):
    path = tmp_path / "orders.xlsx"
    pystreamxl.write(
        str(path),
        [
            ["order_id", "amount", "placed", "note"],
            [1, 10.5, datetime.date(2024, 1, 2), "#priority"],
            [2, "oops", None, "#DIV/0!"],
            [2, 3.0, datetime.date(2024, 1, 3), None],
            [None, 4.0, datetime.date(2024, 1, 4), "ok"],
        ],
    )
    return path


def _check(capsys, *argv):
    code = main(["check", *argv])
    captured = capsys.readouterr()
    return (
        code,
        (json.loads(captured.out) if captured.out.strip() else None),
        captured.err,
    )


def test_contract_findings_and_checks(workbook, capsys):
    code, doc, _ = _check(
        capsys,
        str(workbook),
        "--column",
        "order_id:int:required:unique",
        "--column",
        "amount:float",
        "--column",
        "placed:date",
        "--column",
        "region:string",
        "--min-rows",
        "10",
        "--dataset",
        "raw_orders",
    )
    _validate(doc)
    assert code == 1
    by_rule = {f["rule_id"]: f for f in doc["findings"]}
    assert by_rule["STREAMXL.COLUMN.TYPE_MISMATCH"]["evidence"]["rows"] == [3]
    assert by_rule["STREAMXL.COLUMN.NULLS"]["evidence"]["rows"] == [5]
    assert by_rule["STREAMXL.COLUMN.DUPLICATES"]["evidence"]["rows_involved"] == 2
    assert by_rule["STREAMXL.COLUMN.MISSING"]["category"] == "schema_evolution"
    assert by_rule["STREAMXL.SHEET.TOO_FEW_ROWS"]["evidence"] == {
        "rows": 4,
        "min_rows": 10,
    }
    # only real Excel errors, not text that starts with "#"
    assert by_rule["STREAMXL.CELL.ERROR_VALUE"]["evidence"]["cells"] == ["D3"]
    finding = by_rule["STREAMXL.COLUMN.TYPE_MISMATCH"]
    assert finding["resource"]["id"] == "excel.sheet:orders.xlsx!Sheet1"
    assert {"id": "dataset:raw_orders", "relation": "same_as"} in finding[
        "related_resources"
    ]
    # values never leave the workbook
    assert "oops" not in json.dumps(doc)
    kinds = {
        (c["kind"], c["resource"].split("#")[-1]): c["passed"] for c in doc["checks"]
    }
    assert kinds[("datatypes", "placed")] is True
    assert kinds[("uniqueness", "order_id")] is False
    assert doc["counts"] == [
        {"resource": "excel.sheet:orders.xlsx!Sheet1", "count": 4, "stage": "input"}
    ]


def test_clean_sheet_passes(tmp_path, capsys):
    path = tmp_path / "ok.xlsx"
    pystreamxl.write(str(path), [["id", "name"], [1, "a"], [2, "b"]])
    code, doc, _ = _check(
        capsys,
        str(path),
        "--column",
        "id:int:required:unique",
        "--strict-columns",
        "--column",
        "name:string",
    )
    _validate(doc)
    assert code == 0 and doc["findings"] == []
    assert all(c["passed"] for c in doc["checks"])


def test_circular_formulas_are_reported(tmp_path, capsys):
    openpyxl = pytest.importorskip("openpyxl")
    path = tmp_path / "loop.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["a", "b"])
    ws["A2"], ws["B2"] = "=B2", "=A2"
    wb.save(path)
    _code, doc, _ = _check(capsys, str(path), "--fail-on", "never")
    _validate(doc)
    cycles = [f for f in doc["findings"] if f["rule_id"] == "STREAMXL.FORMULA.CIRCULAR"]
    assert cycles and set(cycles[0]["evidence"]["cycle"]) >= {"A2", "B2"}


def test_bad_input_exits_2(tmp_path, capsys, workbook):
    assert _check(capsys, str(tmp_path / "missing.xlsx"))[0] == 2
    code, _, err = _check(capsys, str(workbook), "--column", "id:integer")
    assert code == 2 and "unknown type" in err
    code, _, err = _check(capsys, str(workbook), "--sheet", "Nope")
    assert code == 2 and "Nope" in err
    not_xlsx = tmp_path / "fake.xlsx"
    not_xlsx.write_text("a,b\n1,2\n")
    code, doc, _ = _check(capsys, str(not_xlsx))
    assert code == 1
    assert doc["findings"][0]["rule_id"] in (
        "STREAMXL.FILE.UNREADABLE",
        "STREAMXL.FILE.REJECTED",
    )


def test_types_and_column_specs():
    assert matches(3.0, "int") and not matches(3.5, "int")
    assert not matches(True, "int") and matches(True, "bool")
    assert matches(datetime.datetime(2024, 1, 1), "date")
    assert not matches(datetime.date(2024, 1, 1), "datetime")
    assert parse_column("id:int:required:unique").unique
    with pytest.raises(ContractError):
        parse_column("id:int:sometimes")


def test_validate_excel_file_reads_every_sheet(tmp_path):
    path = str(tmp_path / "two.xlsx")
    with pystreamxl.writer(path) as w:
        w.write_row(["#tag"])
        w.add_sheet("Second")
        w.write_row(["#REF!"])
    report = pystreamxl.validate_excel_file(path)
    messages = [e.message for e in report.errors + report.warnings]
    assert messages == ["Error value in cell: #REF!"]
    assert (report.errors + report.warnings)[0].cell_ref == "Second!A1"
