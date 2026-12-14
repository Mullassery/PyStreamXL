"""Which tools of the family are installed here, and what they last reported.

Standard library only; Python 3.8+. This file is the same in every tool of
the family: the canonical copy is ``family/_family.py`` in PyTaskWireCheck,
and ``family/sync.py`` there copies it. The tool list is data, not code: it
is read from ``_family.json`` next to this file, so this module names no
other tool.

Three questions, answered from what is on this machine:

* **Who is here?** A tool counts as installed when its distribution is
  installed in this Python environment, or else when its command is on
  ``PATH`` and runs. Nothing is imported from it.
* **What is not covered?** Each tool covers pipeline phases (code, build,
  ingest, ...). A phase no installed tool covers is listed with the tools
  that would cover it.
* **What did each one last report?** Tools drop a copy of every PAIF report
  in the findings inbox (``PAIF_OUTPUT_DIR``). The newest report of each tool
  is summarised: when, which command, and how many findings of which
  severity.

``main()`` is the ``family`` command; ``provenance_block()`` is the compact
form each tool puts in its PAIF reports under ``provenance.family``.
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

FORMAT = "family-report/1"
SEVERITIES = ("critical", "high", "medium", "low", "info")
REGISTRY_FILE = Path(__file__).with_name("_family.json")
HELP = "show which family tools are here, what they cover, and their latest reports"
_INBOX_SUFFIX = ".paif.json"
_DROP = "where the tools drop PAIF copies"
_NO_INBOX = f"no findings inbox: set PAIF_OUTPUT_DIR ({_DROP}) or pass --inbox DIR"
_OFF = {"0", "off", "false", "no"}
_ABSENT = ("missing", "broken")


class FamilyError(Exception):
    """The registry or the inbox cannot be read; the message says how to fix it."""


# --------------------------------------------------------------------------
# Registry


def load_registry(path: Path | None = None) -> dict[str, Any]:
    """Read and check the tool list. Raises FamilyError naming the problem."""
    path = Path(path) if path else REGISTRY_FILE
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise FamilyError(
            f"the family tool list {path} is missing; the package was built "
            "without its _family.json data file. Reinstall the package."
        ) from None
    except (OSError, ValueError) as exc:
        message = f"could not read the family tool list {path}: {exc}"
        raise FamilyError(message) from None
    problems = _registry_problems(data)
    if problems:
        joined = "; ".join(problems)
        raise FamilyError(f"the family tool list {path} is invalid: {joined}")
    registry: dict[str, Any] = data
    return registry


def _registry_problems(data: Any) -> list[str]:
    if not isinstance(data, dict):
        return ["the top level is not an object"]
    required = ("family", "registry_version", "phases", "tools")
    problems = [f"'{key}' is missing" for key in required if key not in data]
    phase_ids = {p.get("id") for p in data.get("phases", []) if isinstance(p, dict)}
    seen = set()
    for i, tool in enumerate(data.get("tools", [])):
        if not isinstance(tool, dict):
            problems.append(f"tools[{i}] is not an object")
            continue
        problems.extend(
            f"tools[{i}] has no '{key}'"
            for key in ("name", "distribution", "commands", "phases", "owns")
            if key not in tool
        )
        name = str(tool.get("name", i))
        if name.lower() in seen:
            problems.append(f"tool {name} is listed twice")
        seen.add(name.lower())
        unknown = [p for p in tool.get("phases", []) if p not in phase_ids]
        if unknown:
            problems.append(f"tool {name} names unknown phases {', '.join(unknown)}")
    return problems


def find_tool(registry: Mapping[str, Any], name: str) -> dict[str, Any] | None:
    """The registry entry for ``name`` (any case), or None."""
    want = name.lower()
    return next((dict(t) for t in registry["tools"] if t["name"].lower() == want), None)


# --------------------------------------------------------------------------
# Detection


def _distribution_version(distribution: str) -> str | None:
    from importlib import metadata

    try:
        return metadata.version(distribution)
    except metadata.PackageNotFoundError:
        return None


_VERSION_RE = re.compile(
    # A version like 1.2, 1.2.3 or v1.2.3-rc1, not part of a longer word.
    r"(?:^|[^0-9A-Za-z.])[vV]?(\d+\.\d+(?:\.\d+)?(?:[-.+]?[0-9A-Za-z.]+)?)",
)


def _shebang(executable: str) -> str | None:
    """The interpreter a script's ``#!`` line names, if it has one."""
    try:
        with open(executable, "rb") as handle:
            first = handle.readline(512)
    except OSError:
        return None
    if not first.startswith(b"#!"):
        return None
    parts = first[2:].decode("utf-8", "replace").split()
    return parts[0] if parts else None


def _probe_version(
    executable: str,
    timeout: float = 10.0,
) -> tuple[str | None, str | None]:
    """Run ``<command> --version``: (version, None), or (None, why it failed)."""
    try:
        done = subprocess.run(
            [executable, "--version"],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return None, f"'{executable} --version' did not finish within {timeout:g}s"
    except FileNotFoundError as exc:
        interpreter = _shebang(executable)
        if interpreter and not Path(interpreter).exists():
            gone = f"its interpreter {interpreter} no longer exists"
            return None, f"{executable} cannot run: {gone}"
        return None, f"'{executable} --version' could not start: {exc}"
    except (OSError, subprocess.SubprocessError) as exc:
        return None, f"'{executable} --version' could not start: {exc}"
    if done.returncode != 0:
        lines = (done.stderr or done.stdout or "").strip().splitlines()
        tail = f": {lines[-1][:200]}" if lines else ""
        return None, f"'{executable} --version' exited {done.returncode}{tail}"
    match = _VERSION_RE.search(f"{done.stdout or ''} {done.stderr or ''}")
    return (match.group(1) if match else None), None


def detect(tool: Mapping[str, Any], probe: bool = False) -> dict[str, Any]:
    """Is ``tool`` installed? ``how`` is 'distribution', 'path' or None.

    With ``probe``, a command found only on PATH is run with ``--version``;
    if that fails (a stale install whose interpreter is gone, say), ``error``
    says how, and the tool is not counted as covering anything.
    """
    commands = [shutil.which(c) for c in tool["commands"]]
    where = next((c for c in commands if c), None)
    version = _distribution_version(tool["distribution"])
    if version is not None:
        return {
            "installed": True,
            "how": "distribution",
            "version": version,
            "path": where,
        }
    if where is None:
        return {"installed": False, "how": None, "version": None, "path": None}
    version, error = _probe_version(where) if probe else (None, None)
    found = {
        "installed": error is None,
        "how": "path",
        "version": version,
        "path": where,
    }
    if error:
        found["error"] = error
    return found


# --------------------------------------------------------------------------
# Inbox


def _parse_time(text: Any) -> _dt.datetime | None:
    if not isinstance(text, str):
        return None
    value = text.strip().replace("Z", "+00:00")
    # fromisoformat (3.8) takes at most six fractional digits.
    value = re.sub(r"(\.\d{6})\d+", r"\1", value)
    try:
        parsed = _dt.datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=_dt.timezone.utc)


def _summarise(doc: Mapping[str, Any], path: Path, now: _dt.datetime) -> dict[str, Any]:
    findings = [f for f in doc.get("findings") or [] if isinstance(f, dict)]
    by_severity = dict.fromkeys(SEVERITIES, 0)
    for finding in findings:
        if finding.get("severity") in by_severity:
            by_severity[finding["severity"]] += 1
    command = (doc.get("provenance") or {}).get("command") or []
    sub = next(
        (a for a in command[1:] if isinstance(a, str) and not a.startswith("-")),
        None,
    )
    generated = _parse_time(doc.get("generated_at"))
    scope = doc.get("scope")
    return {
        "file": path.name,
        "tool_version": (doc.get("tool") or {}).get("version"),
        "generated_at": doc.get("generated_at"),
        "age_seconds": int((now - generated).total_seconds()) if generated else None,
        "command": sub,
        "scope": scope.get("key") if isinstance(scope, dict) else None,
        "findings": len(findings),
        "by_severity": {s: n for s, n in by_severity.items() if n},
        "worst": next((s for s in SEVERITIES if by_severity[s]), None),
    }


def read_inbox(
    inbox: Path,
    registry: Mapping[str, Any],
    now: _dt.datetime | None = None,
) -> dict[str, Any]:
    """The newest report of each tool in ``inbox``, plus how many it holds.

    Only the newest readable file per tool is parsed. Files of tools that are
    not in the registry are counted under ``other_tools``; files that cannot
    be read are listed under ``unreadable`` with the reason.
    """
    inbox = Path(inbox)
    if not inbox.is_dir():
        raise FamilyError(
            f"the findings inbox {inbox} does not exist or is not a directory. "
            "Point --inbox (or PAIF_OUTPUT_DIR) at the directory the tools write "
            "their PAIF copies to."
        )
    now = now or _dt.datetime.now(_dt.timezone.utc)
    try:
        entries = list(inbox.iterdir())
    except OSError as exc:
        raise FamilyError(f"could not list the findings inbox {inbox}: {exc}") from None
    by_prefix: dict[str, list[Path]] = {}
    for entry in entries:
        name = entry.name
        if name.endswith(_INBOX_SUFFIX) and "-" in name and entry.is_file():
            by_prefix.setdefault(name.split("-", 1)[0].lower(), []).append(entry)
    known = {t["name"].lower(): t["name"] for t in registry["tools"]}
    reports: dict[str, Any] = {}
    unreadable: list[dict[str, str]] = []
    for prefix, files in sorted(by_prefix.items()):
        if prefix not in known:
            continue
        latest = None
        for path in sorted(files, key=lambda p: p.name, reverse=True):
            try:
                doc = json.loads(path.read_text(encoding="utf-8"))
                if not isinstance(doc, dict) or "findings" not in doc:
                    raise ValueError("not a PAIF document (no 'findings')")
            except (OSError, ValueError) as exc:
                unreadable.append({"file": path.name, "reason": str(exc)})
                continue
            latest = _summarise(doc, path, now)
            break
        reports[known[prefix]] = {"reports": len(files), "latest": latest}
    return {
        "path": str(inbox),
        "reports": reports,
        "other_tools": {p: len(f) for p, f in by_prefix.items() if p not in known},
        "unreadable": unreadable,
    }


# --------------------------------------------------------------------------
# Report


def _tool_row(
    entry: Mapping[str, Any],
    me: str,
    version: str | None,
    probe: bool,
) -> dict[str, Any]:
    row = dict(entry)
    if entry["name"] == me:
        found = detect(entry, probe=False)
        found["version"] = version or found["version"]
        row["status"] = "this_tool"
    else:
        found = detect(entry, probe=probe)
        if found.get("error"):
            row["status"] = "broken"
            row["error"] = found["error"]
        else:
            statuses = {"distribution": "installed", "path": "on_path"}
            row["status"] = statuses.get(found["how"] or "", "missing")
    row.update(
        version=found["version"],
        path=found["path"],
        install=f"pip install {entry['distribution']}",
    )
    return row


def _empty_inbox(path: str) -> dict[str, Any]:
    return {
        "path": str(path),
        "source": "PAIF_OUTPUT_DIR",
        "reports": {},
        "other_tools": {},
        "unreadable": [],
        "note": "does not exist yet; tools create it with their first report",
    }


def build_report(
    tool: str,
    version: str | None = None,
    inbox: str | None = None,
    probe: bool = True,
    registry: Mapping[str, Any] | None = None,
    env: Mapping[str, str] | None = None,
    now: _dt.datetime | None = None,
) -> dict[str, Any]:
    """The full family report, as the ``family`` command prints it."""
    env = os.environ if env is None else env
    registry = registry or load_registry()
    me = find_tool(registry, tool)
    if me is None:
        raise FamilyError(
            f"{tool} is not in the family tool list (registry "
            f"{registry.get('registry_version')}); update _family.json."
        )
    now = now or _dt.datetime.now(_dt.timezone.utc)
    tools = [_tool_row(t, me["name"], version, probe) for t in registry["tools"]]
    present = [t for t in tools if t["status"] not in _ABSENT]
    phases = []
    for phase in registry["phases"]:
        covering = [t["name"] for t in present if phase["id"] in t["phases"]]
        absent = [t for t in tools if t["status"] in _ABSENT]
        would = [t["name"] for t in absent if phase["id"] in t["phases"]]
        phases.append(
            dict(
                phase,
                covered_by=covering,
                status="covered" if covering else "uncovered",
                would_cover=would,
            )
        )
    inbox_dir = inbox or env.get("PAIF_OUTPUT_DIR")
    if inbox_dir and not inbox and not os.path.lexists(inbox_dir):
        # Tools create PAIF_OUTPUT_DIR with their first report: nothing yet.
        inbox_view = _empty_inbox(inbox_dir)
    elif inbox_dir:
        inbox_view = read_inbox(Path(inbox_dir), registry, now)
        inbox_view["source"] = "--inbox" if inbox else "PAIF_OUTPUT_DIR"
    else:
        inbox_view = {
            "path": None,
            "note": _NO_INBOX,
        }
    return {
        "format": FORMAT,
        "family": registry["family"],
        "registry_version": registry["registry_version"],
        "ownership": registry.get("ownership"),
        "generated_at": now.isoformat().replace("+00:00", "Z"),
        "self": {
            "name": me["name"],
            "version": next(t["version"] for t in tools if t["status"] == "this_tool"),
        },
        "installed": len(present),
        "total": len(tools),
        "tools": tools,
        "phases": phases,
        "uncovered_phases": [p["id"] for p in phases if p["status"] == "uncovered"],
        "inbox": inbox_view,
    }


def provenance_block(
    tool: str,
    env: Mapping[str, str] | None = None,
    registry: Mapping[str, Any] | None = None,
) -> dict[str, Any] | None:
    """The compact family view a tool puts in its PAIF ``provenance.family``.

    Installed tools with versions and phases, the phases nothing installed
    covers, and (when ``PAIF_OUTPUT_DIR`` is set) each tool's newest inbox
    report. No command is run. ``PAIF_FAMILY=0`` leaves the block out
    (returns None). Never raises: a failure is reported in the block as
    ``error`` (an unreadable tool list or inbox, a malformed report), so the
    PAIF report itself is still written.
    """
    env = os.environ if env is None else env
    if env.get("PAIF_FAMILY", "").strip().lower() in _OFF:
        return None
    try:
        report = build_report(tool, probe=False, env=env, registry=registry)
    # The PAIF report must still be written: say why the block is short.
    except (FamilyError, OSError, ValueError, KeyError, TypeError) as exc:
        return {"error": f"family scan failed: {exc}"}
    block: dict[str, Any] = {
        "registry_version": report["registry_version"],
        "installed": [
            {"name": t["name"], "version": t["version"], "phases": t["phases"]}
            for t in report["tools"]
            if t["status"] not in _ABSENT
        ],
        "uncovered_phases": report["uncovered_phases"],
    }
    if report["inbox"].get("path"):
        keys = ("generated_at", "command", "findings", "worst")
        block["inbox"] = {
            name: {k: v["latest"][k] for k in keys}
            for name, v in report["inbox"]["reports"].items()
            if v["latest"] is not None
        }
    return block


# --------------------------------------------------------------------------
# Text


def _age(seconds: int | None) -> str:
    if seconds is None:
        return "unknown age"
    if seconds < 0:
        return "in the future (clock skew)"
    for unit, size in (("d", 86400), ("h", 3600), ("m", 60)):
        if seconds >= size:
            return f"{seconds // size}{unit} ago"
    return f"{seconds}s ago"


def _render_tools(report: Mapping[str, Any], width: int) -> list[str]:
    out = [f"Installed: {report['installed']} of {report['total']}"]
    notes = {"this_tool": "this tool", "installed": "installed", "on_path": "on PATH"}
    pad = " " * width
    for t in report["tools"]:
        if t["status"] in _ABSENT:
            continue
        version = t["version"] or "?"
        phases = ", ".join(t["phases"])
        status = notes[t["status"]]
        out.append(f"  {t['name']:<{width}}  {version:<10} {status:<12} {phases}")
        out.append(f"  {pad}  {t['owns']}")
        if t.get("paif_command"):
            out.append(f"  {pad}  PAIF: {t['paif_command']}")
    broken = [t for t in report["tools"] if t["status"] == "broken"]
    if broken:
        out += ["", f"Found but not working: {len(broken)}"]
        for t in broken:
            out.append(f"  {t['name']:<{width}}  {t['path']}")
            out.append(f"  {pad}  {t['error']}; reinstall with: {t['install']}")
    missing = [t for t in report["tools"] if t["status"] == "missing"]
    if missing:
        out += ["", f"Not installed: {len(missing)}"]
        iw = max(len(t["install"]) for t in missing)
        for t in missing:
            out.append(f"  {t['name']:<{width}}  {t['install']:<{iw}}  {t['owns']}")
    return out


def _render_phases(report: Mapping[str, Any]) -> list[str]:
    out = ["Pipeline phases"]
    pw = max(len(p["name"]) for p in report["phases"])
    for p in report["phases"]:
        if p["covered_by"]:
            out.append(f"  {p['name']:<{pw}}  covered by {', '.join(p['covered_by'])}")
            continue
        hint = f" (install {' or '.join(p['would_cover'])})" if p["would_cover"] else ""
        out.append(f"  {p['name']:<{pw}}  NOT COVERED{hint}")
    return out


def _render_inbox(inbox: Mapping[str, Any], width: int) -> list[str]:
    if not inbox.get("path"):
        return [f"Findings inbox: {inbox['note']}"]
    out = [f"Findings inbox: {inbox['path']} ({inbox.get('source')})"]
    if inbox.get("note"):
        out.append(f"  {inbox['note']}")
    elif not inbox["reports"]:
        out.append("  no reports from family tools yet")
    for name, v in sorted(inbox["reports"].items()):
        latest = v["latest"]
        if latest is None:
            out.append(f"  {name:<{width}}  {v['reports']} report(s), none readable")
            continue
        counts = ", ".join(f"{n} {s}" for s, n in latest["by_severity"].items())
        out.append(
            f"  {name:<{width}}  {latest['command'] or '-':<10} "
            f"{_age(latest['age_seconds']):<14} {counts or 'no findings'}  "
            f"({v['reports']} report(s) in the inbox)"
        )
    out += [f"  unreadable: {u['file']} ({u['reason']})" for u in inbox["unreadable"]]
    out += [
        f"  {n} report(s) from {prefix}, which is not in the family list"
        for prefix, n in sorted(inbox["other_tools"].items())
    ]
    return out


def render_text(report: Mapping[str, Any]) -> str:
    me = report["self"]
    out = [f"{report['family']} family, seen from {me['name']} {me['version'] or ''}"]
    if report.get("ownership"):
        out.append(f"Who owns what: {report['ownership']}")
    width = max(len(t["name"]) for t in report["tools"])
    out += ["", *_render_tools(report, width), "", *_render_phases(report), ""]
    out += _render_inbox(report["inbox"], width)
    return "\n".join(out) + "\n"


# --------------------------------------------------------------------------
# Command


def configure_parser(parser: argparse.ArgumentParser) -> argparse.ArgumentParser:
    """Add the ``family`` command's options to ``parser``."""
    parser.add_argument("--json", action="store_true", help="print the report as JSON")
    parser.add_argument(
        "--inbox",
        metavar="DIR",
        help="findings inbox to read (default: PAIF_OUTPUT_DIR)",
    )
    parser.add_argument(
        "--no-probe",
        action="store_true",
        help="do not run '<tool> --version' for tools found only on PATH",
    )
    return parser


def run(
    tool: str,
    version: str | None = None,
    inbox: str | None = None,
    as_json: bool = False,
    probe: bool = True,
    stream: Any = None,
) -> int:
    """Print the family report: 0, or 2 when the inbox or tool list is unusable."""
    stream = stream or sys.stdout
    try:
        report = build_report(tool, version=version, inbox=inbox, probe=probe)
    except FamilyError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    text = json.dumps(report, indent=2) + "\n" if as_json else render_text(report)
    stream.write(text)
    return 0


def run_args(args: argparse.Namespace, tool: str, version: str | None = None) -> int:
    """Run from arguments parsed by a parser that ``configure_parser`` set up."""
    return run(
        tool,
        version=version,
        inbox=args.inbox,
        as_json=args.json,
        probe=not args.no_probe,
    )


def main(
    argv: Sequence[str] | None = None,
    tool: str = "",
    version: str | None = None,
    prog: str | None = None,
) -> int:
    description = f"{HELP[0].upper()}{HELP[1:]}."
    parser = argparse.ArgumentParser(prog=prog, description=description)
    configure_parser(parser)
    args = parser.parse_args(list(argv) if argv is not None else None)
    return run_args(args, tool, version)
