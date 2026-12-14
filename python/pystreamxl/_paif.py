"""PAIF 1.0 output (standard library only).

This file is the same in every tool of the family (it started in
StatGuardian); change it there and copy it, so all tools write PAIF alike.

PAIF (Pipeline Assurance Interchange Format) is the finding contract shared by
the data-pipeline tools in this family. This module writes it; it does not
need PyTaskWireCheck, which is only one possible reader. The normative schema
is ``paif-1.0.schema.json`` (vendored in ``tests/``), and the tests validate
every document this module writes against it.

Works alone and inside a workflow:

* ``TRACEPARENT`` (W3C) is continued when set, so findings join the caller's
  trace; otherwise a new trace starts. ``PAIF_CORRELATION_ID`` overrides the
  correlation id.
* ``PAIF_WINDOW_START`` / ``PAIF_WINDOW_END`` / ``PAIF_WATERMARK`` /
  ``PAIF_ALLOWED_LATENESS`` describe the data slice when the CLI does not.
* ``provenance.family`` lists the family's tools installed here, the
  pipeline phases none of them covers, and (with ``PAIF_OUTPUT_DIR``) each
  one's newest inbox report; ``PAIF_FAMILY=0`` leaves it out.
* With ``opentelemetry-api`` installed and a tracer provider configured, the
  run is also recorded as a span (OpenTelemetry's guidance for libraries:
  depend on the API only, and do nothing when no SDK is configured).

Evidence must never carry personal data: counts, column names, row indices
and hashed subject references only.
"""

from __future__ import annotations

import contextlib
import datetime as _dt
import hashlib
import json
import os
import re
import secrets
from collections.abc import Iterator, Mapping, Sequence
from pathlib import Path
from typing import Any

PAIF_VERSION = "1.0"
SEVERITIES = ("critical", "high", "medium", "low", "info")
_TRACEPARENT = re.compile(r"^00-([0-9a-f]{32})-([0-9a-f]{16})-[0-9a-f]{2}$")
_DURATION = re.compile(r"^(\d+)([smhd])$")


def fingerprint(
    tool: str,
    rule_id: str,
    resource_id: str,
    discriminator: str = "",
) -> str:
    joined = f"{tool}\x1f{rule_id}\x1f{resource_id}\x1f{discriminator}"
    return "sha256:" + hashlib.sha256(joined.encode("utf-8")).hexdigest()


def now() -> str:
    return _utc_text(_dt.datetime.now(_dt.timezone.utc))


def _utc_text(moment: _dt.datetime) -> str:
    """``2026-01-02T03:04:05Z`` for an aware datetime."""
    stamp = moment.astimezone(_dt.timezone.utc).replace(microsecond=0)
    return stamp.isoformat().replace("+00:00", "Z")


def iso(value: Any) -> str | None:
    """ISO-8601 UTC text for a datetime/date/str (naive datetimes are UTC)."""
    if value is None:
        return None
    if isinstance(value, str):
        return value
    if isinstance(value, _dt.datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=_dt.timezone.utc)
        return _utc_text(value)
    if isinstance(value, _dt.date):
        return value.isoformat() + "T00:00:00Z"
    return str(value)


def parse_time(value: str | None) -> _dt.datetime | None:
    if not value:
        return None
    text = value.strip()
    if text[-1:] in ("Z", "z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = _dt.datetime.fromisoformat(text)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=_dt.timezone.utc)


def parse_duration(value: str | None) -> int | None:
    """Seconds from ``900`` / ``15m`` / ``2h`` / ``1d``; None for None."""
    if value is None or value == "":
        return None
    text = str(value).strip()
    if text.isdigit():
        return int(text)
    match = _DURATION.match(text)
    if not match:
        raise ValueError(f"not a duration: {value!r} (use seconds, or 30s/15m/2h/1d)")
    unit = {"s": 1, "m": 60, "h": 3600, "d": 86400}[match.group(2)]
    return int(match.group(1)) * unit


def sha256_file(path: str) -> str | None:
    p = Path(path)
    if not p.is_file():
        return None
    digest = hashlib.sha256()
    with p.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _trace_context(environ: Mapping[str, str]) -> dict[str, str]:
    span = secrets.token_hex(8)
    match = _TRACEPARENT.match(environ.get("TRACEPARENT", "").strip().lower())
    if match and match.group(1) != "0" * 32 and match.group(2) != "0" * 16:
        return {
            "trace_id": match.group(1),
            "span_id": span,
            "parent_span_id": match.group(2),
        }
    return {"trace_id": secrets.token_hex(16), "span_id": span}


def scope_from(
    *,
    mode: str | None = None,
    window: str | None = None,
    watermark: str | None = None,
    allowed_lateness: str | None = None,
    partition: Sequence[str] = (),
    key: str | None = None,
    offsets: Sequence[Mapping[str, Any]] = (),
    environ: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Build a PAIF scope from CLI values, falling back to ``PAIF_*`` variables."""
    env = os.environ if environ is None else environ
    start = end = None
    if window:
        start, sep, end = window.partition("/")
        if not sep or not start or not end:
            raise ValueError("--window must be START/END")
    else:
        start, end = env.get("PAIF_WINDOW_START"), env.get("PAIF_WINDOW_END")
    for label, value in (("window start", start), ("window end", end)):
        if value and parse_time(value) is None:
            raise ValueError(f"{label} is not ISO-8601: {value!r}")
    if start and end and parse_time(start) > parse_time(end):  # type: ignore[operator]
        raise ValueError("window start is after its end")
    mark = watermark or env.get("PAIF_WATERMARK") or None
    if mark and parse_time(mark) is None:
        raise ValueError(f"watermark is not ISO-8601: {mark!r}")
    lateness = parse_duration(allowed_lateness or env.get("PAIF_ALLOWED_LATENESS"))
    parts: dict[str, str] = {}
    for item in partition:
        k, sep, v = item.partition("=")
        if not sep or not k:
            raise ValueError(f"--partition must be key=value, got {item!r}")
        parts[k] = v
    if mode is None:
        mode = "incremental" if (start or end or mark) else "batch"
    scope: dict[str, Any] = {"mode": mode}
    if start or end:
        scope["window"] = {"start": start, "end": end}
    if mark:
        scope["watermark"] = mark
    if lateness is not None:
        scope["allowed_lateness_seconds"] = lateness
    if parts:
        scope["partition"] = parts
    if offsets:
        scope["offsets"] = [dict(o) for o in offsets]
    if key:
        scope["key"] = key
    return scope


class PaifDocument:
    """Accumulates one run's findings, checks, counts and freshness."""

    def __init__(
        self,
        tool: str,
        version: str,
        *,
        rule_set_version: str | None = None,
        command: Sequence[str] = (),
        inputs: Sequence[str] = (),
        scope: Mapping[str, Any] | None = None,
        environ: Mapping[str, str] | None = None,
    ) -> None:
        env = os.environ if environ is None else environ
        self._env = env
        self.tool = tool
        self.version = version
        self.rule_set_version = rule_set_version
        self.trace = _trace_context(env)
        self._correlation = env.get("PAIF_CORRELATION_ID") or None
        self.scope = dict(scope) if scope else None
        self.generated_at = now()
        self.findings: list[dict[str, Any]] = []
        self.checks: list[dict[str, Any]] = []
        self.counts: list[dict[str, Any]] = []
        self.freshness: list[dict[str, Any]] = []
        self.provenance: dict[str, Any] = {
            "command": list(command),
            "inputs": [self._input(p) for p in inputs if p],
        }

    @staticmethod
    def _input(path: str) -> dict[str, Any]:
        entry: dict[str, Any] = {"path": str(path)}
        digest = sha256_file(path)
        if digest:
            entry["sha256"] = digest
            entry["size"] = Path(path).stat().st_size
        return entry

    def add(
        self,
        rule_id: str,
        severity: str,
        category: str,
        resource_id: str,
        message: str,
        *,
        evidence: Mapping[str, Any] | None = None,
        recommendation: str | None = None,
        related: Sequence[Mapping[str, Any]] = (),
        privacy: Mapping[str, Any] | None = None,
        discriminator: str = "",
        resource_name: str = "",
        path: str | None = None,
        line: int | None = None,
    ) -> dict[str, Any]:
        if severity not in SEVERITIES:
            raise ValueError(f"unknown severity {severity!r}")
        resource: dict[str, Any] = {
            "id": resource_id,
            "type": resource_id.split(":", 1)[0],
        }
        if resource_name:
            resource["name"] = resource_name
        if path:
            resource["location"] = {"path": path, **({"line": line} if line else {})}
        finding: dict[str, Any] = {
            "rule_id": rule_id,
            "severity": severity,
            "category": category,
            "resource": resource,
            "message": message,
            "evidence": dict(evidence or {}),
            "recommendation": recommendation,
            "related_resources": [dict(r) for r in related],
            "fingerprint": fingerprint(self.tool, rule_id, resource_id, discriminator),
        }
        if privacy:
            finding["privacy"] = dict(privacy)
        self.findings.append(finding)
        return finding

    def check(
        self,
        kind: str,
        resource_id: str,
        passed: bool,
        detail: str | None = None,
    ) -> None:
        entry: dict[str, Any] = {
            "kind": kind,
            "resource": resource_id,
            "passed": bool(passed),
        }
        if detail:
            entry["detail"] = detail
        self.checks.append(entry)

    def count(self, resource_id: str, value: int, stage: str = "output") -> None:
        count = {"resource": resource_id, "count": int(value), "stage": stage}
        self.counts.append(count)

    def fresh(
        self,
        resource_id: str,
        last_updated: Any,
        *,
        sla_seconds: int | None = None,
        observed_at: Any = None,
    ) -> None:
        entry: dict[str, Any] = {
            "resource": resource_id,
            "last_updated": iso(last_updated),
        }
        if observed_at is not None:
            entry["observed_at"] = iso(observed_at)
        if sla_seconds is not None:
            entry["sla_seconds"] = int(sla_seconds)
        self.freshness.append(entry)

    @property
    def correlation_id(self) -> str:
        return self._correlation or self.trace["trace_id"]

    @property
    def worst(self) -> str | None:
        ranks = [SEVERITIES.index(f["severity"]) for f in self.findings]
        return SEVERITIES[min(ranks)] if ranks else None

    def _provenance(self) -> dict[str, Any]:
        """Provenance, plus ``family``: which family tools are installed here,
        the pipeline phases none of them covers, and each one's newest report
        in the findings inbox (``_family.py``). ``PAIF_FAMILY=0`` leaves it
        out. Worked out once per document."""
        if not hasattr(self, "_family"):
            family: dict[str, Any] | None
            try:
                from . import _family
            except ImportError as exc:  # a build that left the module out
                family = {"error": f"family scan unavailable: {exc}"}
            else:
                family = _family.provenance_block(self.tool, env=self._env)
            self._family = family
        if self._family is None:
            return self.provenance
        return {**self.provenance, "family": self._family}

    def to_dict(self) -> dict[str, Any]:
        doc: dict[str, Any] = {
            "paif_version": PAIF_VERSION,
            "tool": {"name": self.tool, "version": self.version},
            "generated_at": self.generated_at,
            "correlation_id": self.correlation_id,
            "trace": dict(self.trace),
            "provenance": self._provenance(),
            "findings": self.findings,
        }
        if self.rule_set_version:
            doc["tool"]["rule_set_version"] = self.rule_set_version
        if self.scope:
            doc["scope"] = self.scope
        for key in ("checks", "counts", "freshness"):
            if getattr(self, key):
                doc[key] = getattr(self, key)
        return doc

    def dumps(self) -> str:
        return json.dumps(self.to_dict(), indent=2, sort_keys=True, default=str)

    def write(self, path: str | None) -> None:
        """Write to ``path`` atomically, or to stdout when ``path`` is None/'-'.

        When ``PAIF_OUTPUT_DIR`` is set, a copy also goes there, named
        ``<tool>-<generated_at>-<span_id>.paif.json``. That directory is the
        family's inbox: tools that run at different times (CI, schedules,
        by hand) drop their findings in it, and a reader such as
        ``pytaskwirecheck assure collect --inbox`` merges the latest of each.
        """
        text = self.dumps() + "\n"
        inbox = os.environ.get("PAIF_OUTPUT_DIR")
        if inbox:
            stamp = re.sub(r"[^0-9A-Za-z]", "", self.generated_at)
            name = f"{self.tool.lower()}-{stamp}-{self.trace['span_id']}.paif.json"
            _atomic_write(Path(inbox) / name, text)
        if not path or path == "-":
            print(text, end="")
            return
        _atomic_write(Path(path), text)


def _atomic_write(target: Path, text: str) -> None:
    """Write via a temp file and rename, so readers never see half a document.

    Special files (``/dev/null``, a pipe, ``/dev/stdout``) cannot be renamed
    over; they are written directly. Failures raise ``OSError`` naming the
    path and the reason.
    """
    blocker = next((p for p in target.parents if p.exists() and not p.is_dir()), None)
    if blocker is not None:
        raise OSError(
            f"could not write the PAIF report to {target}: {blocker} is a file, "
            "not a directory. Pass an --output path inside a directory."
        )
    try:
        if target.exists() and not target.is_file():
            with target.open("w", encoding="utf-8") as handle:
                handle.write(text)
            return
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name(target.name + ".tmp")
        tmp.write_text(text, encoding="utf-8")
        tmp.replace(target)
    except OSError as exc:
        raise OSError(
            f"could not write the PAIF report to {target}: {exc.strerror or exc}. "
            "Check that the directory exists and is writable, or pass another --output."
        ) from exc


@contextlib.contextmanager
def otel_span(
    name: str,
    doc: PaifDocument,
    attributes: Mapping[str, Any] | None = None,
) -> Iterator[None]:
    """Record the run as an OTel span when ``opentelemetry-api`` is available.

    The span's parent comes from ``TRACEPARENT``. If the API is missing, or no
    SDK is configured (the API's no-op default), this does nothing.
    """
    try:
        from opentelemetry import trace as ot_trace  # type: ignore[import-not-found]
        from opentelemetry.propagate import extract  # type: ignore[import-not-found]
    except ImportError:  # pragma: no cover - optional dependency
        yield
        return
    parent = os.environ.get("TRACEPARENT")
    carrier = {"traceparent": parent} if parent else {}
    tracer = ot_trace.get_tracer(doc.tool, doc.version)
    with tracer.start_as_current_span(name, context=extract(carrier)) as span:
        try:
            yield
        finally:
            ctx = span.get_span_context()
            if getattr(ctx, "is_valid", False):
                # Keep PAIF and the exported span on the same ids.
                doc.trace["trace_id"] = format(ctx.trace_id, "032x")
                doc.trace["span_id"] = format(ctx.span_id, "016x")
            span.set_attribute("paif.findings", len(doc.findings))
            if doc.worst:
                span.set_attribute("paif.worst_severity", doc.worst)
            for key, value in (attributes or {}).items():
                span.set_attribute(key, value)
