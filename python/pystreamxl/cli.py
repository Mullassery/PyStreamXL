"""PyStreamXL CLI - Spreadsheet formula extraction"""

import sys
import argparse
from pystreamxl import __version__, _family
from pystreamxl.cli_dashboard import PyStreamXLDashboard


def dashboard_command(args):
    try:
        dashboard = PyStreamXLDashboard(config_path=args.config)
        if args.export:
            dashboard.export_json(args.export)
        elif args.alerts:
            dashboard.show_alerts()
        elif args.recommendations:
            dashboard.show_recommendations()
        else:
            dashboard.run_dashboard(interactive=not args.static)
    except KeyboardInterrupt:
        print("\n\nDashboard stopped.")
        sys.exit(0)
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)


def check_command(args) -> int:
    """Check a workbook against a column contract; write PAIF. Exit 0/1/2."""
    from pystreamxl import _paif, paif_report
    from pystreamxl.security import SecurityError

    try:
        columns = [paif_report.parse_column(spec) for spec in args.column]
    except paif_report.ContractError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if args.min_rows is not None and args.min_rows < 0:
        print("error: --min-rows must be 0 or more", file=sys.stderr)
        return 2
    import os

    if not os.path.isfile(args.file):
        print(f"error: {args.file}: no such file", file=sys.stderr)
        return 2
    import pystreamxl

    doc = paif_report.new_document(["pystreamxl", *(args.argv or [])], args.file)
    with _paif.otel_span("pystreamxl.check", doc):
        try:
            names = pystreamxl.sheets(args.file)
        except SecurityError as exc:
            paif_report.file_problem(doc, args.file, "STREAMXL.FILE.REJECTED", str(exc))
            names = []
        except Exception as exc:
            paif_report.file_problem(
                doc, args.file, "STREAMXL.FILE.UNREADABLE", str(exc)
            )
            names = []
        if args.sheet:
            missing = [s for s in args.sheet if s not in names]
            if names and missing:
                print(
                    f"error: sheet(s) {missing} not in {args.file}; it has {names}",
                    file=sys.stderr,
                )
                return 2
            names = [s for s in names if s in args.sheet]
        if args.dataset and len(names) > 1:
            print(
                "error: --dataset names one table; pick its sheet with --sheet",
                file=sys.stderr,
            )
            return 2
        for name in names:
            try:
                rows = pystreamxl.read(args.file, sheet=name, with_formulas=True)
                paif_report.check_sheet(
                    doc,
                    path=args.file,
                    sheet=name,
                    rows=rows,
                    columns=columns,
                    min_rows=args.min_rows,
                    dataset=args.dataset,
                    strict_columns=args.strict_columns,
                )
            except SecurityError as exc:
                paif_report.file_problem(
                    doc, args.file, "STREAMXL.FILE.REJECTED", str(exc)
                )
            except Exception as exc:
                paif_report.file_problem(
                    doc, args.file, "STREAMXL.FILE.UNREADABLE", f"sheet {name!r}: {exc}"
                )
    try:
        doc.write(args.output)
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    return paif_report.exit_code(doc, args.fail_on)


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="PyStreamXL - Formula Extraction & Analysis",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n  pystreamxl dashboard\n  pystreamxl dashboard --static\n"
            "  pystreamxl dashboard --export metrics.json\n"
            "  pystreamxl check orders.xlsx --column order_id:int:required:unique "
            "--output orders.paif.json"
        ),
    )

    subparsers = parser.add_subparsers(dest="command", help="Commands")

    dashboard_parser = subparsers.add_parser(
        "dashboard", help="View extraction dashboard"
    )
    dashboard_parser.add_argument(
        "--static", action="store_true", help="Show static snapshot"
    )
    dashboard_parser.add_argument(
        "--alerts", action="store_true", help="Show alerts only"
    )
    dashboard_parser.add_argument(
        "--recommendations", action="store_true", help="Show recommendations"
    )
    dashboard_parser.add_argument("--export", metavar="FILE", help="Export to JSON")
    dashboard_parser.add_argument("--config", metavar="PATH", help="Config file path")
    dashboard_parser.set_defaults(func=dashboard_command)

    check_parser = subparsers.add_parser(
        "check",
        help="Check a workbook against a column contract and write PAIF findings",
        description=(
            "Check an .xlsx file before it is loaded: contracted columns (type, required, "
            "unique), row count, Excel error values and circular formulas. Writes PAIF 1.0, "
            "the Data Pipeline Reliability & Quality family's finding format. Cell values are "
            "never copied into the report. Exit codes: 0 ok, 1 a finding at --fail-on or "
            "worse, 2 bad input."
        ),
    )
    check_parser.add_argument("file", help="The .xlsx workbook")
    check_parser.add_argument(
        "--column",
        action="append",
        default=[],
        metavar="NAME:TYPE[:required][:unique]",
        help="A contracted column (repeatable), e.g. order_id:int:required:unique. "
        "Types: int, float, number, string, date, datetime, bool, any",
    )
    check_parser.add_argument(
        "--sheet",
        action="append",
        default=[],
        help="Check only this sheet (repeatable)",
    )
    check_parser.add_argument(
        "--min-rows", type=int, default=None, help="Fewest data rows expected"
    )
    check_parser.add_argument(
        "--strict-columns",
        action="store_true",
        help="Report columns the contract does not name",
    )
    check_parser.add_argument(
        "--dataset",
        default=None,
        help="The table this sheet is loaded into, e.g. raw_orders (adds same_as dataset:NAME)",
    )
    check_parser.add_argument(
        "--output", default=None, help="PAIF output path (default: stdout)"
    )
    check_parser.add_argument(
        "--fail-on",
        choices=["critical", "high", "medium", "low", "info", "never"],
        default="high",
        help="Exit 1 when a finding is at least this severe (default: high)",
    )
    check_parser.set_defaults(func=check_command)

    family_parser = subparsers.add_parser("family", help=_family.HELP)
    _family.configure_parser(family_parser)
    family_parser.set_defaults(func=lambda a: _family.run_args(a, "PyStreamXL"))

    parser.add_argument(
        "--version", action="version", version=f"PyStreamXL {__version__}"
    )

    args = parser.parse_args(argv)
    args.argv = list(argv) if argv is not None else sys.argv[1:]

    if args.command is None:
        parser.print_help()
        sys.exit(0)

    if hasattr(args, "func"):
        code = args.func(args)
        if isinstance(code, int):
            return code
    return 0


if __name__ == "__main__":
    sys.exit(main())
