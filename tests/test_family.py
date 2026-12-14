"""The ``family`` command and the ``provenance.family`` block of PAIF reports.

The shared module (``_family.py``) is tested in full where it is maintained,
PyTaskWireCheck; these tests check that this tool ships it with its tool list,
answers ``pystreamxl family``, and adds the block to every PAIF report.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from pystreamxl import _family
from pystreamxl._paif import PaifDocument

TOOL = "PyStreamXL"


def _command() -> str:
    found = shutil.which(
        "pystreamxl", path=str(Path(sys.executable).parent)
    ) or shutil.which("pystreamxl")
    assert found, "the pystreamxl command is not installed; install the package first"
    return found


def test_package_ships_the_tool_list_with_this_tool_in_it():
    registry = _family.load_registry()
    me = _family.find_tool(registry, TOOL)
    assert me is not None and me["commands"] == ["pystreamxl"]


def test_family_command_reports_this_tool(tmp_path):
    env = dict(os.environ, PAIF_OUTPUT_DIR=str(tmp_path))
    done = subprocess.run(
        [_command(), "family", "--json", "--no-probe"],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    report = json.loads(done.stdout)
    assert report["format"] == "family-report/1"
    assert report["self"]["name"] == TOOL
    me = next(t for t in report["tools"] if t["name"] == TOOL)
    assert me["status"] == "this_tool"
    assert report["inbox"]["source"] == "PAIF_OUTPUT_DIR"


def test_family_command_rejects_a_missing_inbox(tmp_path):
    done = subprocess.run(
        [_command(), "family", "--inbox", str(tmp_path / "nope")],
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 2
    assert "does not exist" in done.stderr


def test_paif_reports_carry_the_family_block(tmp_path):
    doc = PaifDocument(TOOL, "0", environ={"PAIF_OUTPUT_DIR": str(tmp_path)})
    family = doc.to_dict()["provenance"]["family"]
    assert family["registry_version"] == _family.load_registry()["registry_version"]
    assert TOOL in {t["name"] for t in family["installed"]}
    assert family["inbox"] == {}
    off = PaifDocument(TOOL, "0", environ={"PAIF_FAMILY": "0"})
    assert "family" not in off.to_dict()["provenance"]
