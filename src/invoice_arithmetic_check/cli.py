"""Command-line interface for invoice-arithmetic-check."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from typing import cast

from .checker import check_invoice
from .model import CheckReport, load_invoice_json, loads_invoice_json
from .numbers import DecimalSep, parse_decimal

__all__ = ["format_report_text", "main"]


def format_report_text(report: CheckReport) -> str:
    """Render a :class:`CheckReport` as a compact, human-readable text report."""
    lines: list[str] = []

    if report.invoice_id or report.currency:
        header_parts: list[str] = []
        if report.invoice_id:
            header_parts.append(report.invoice_id)
        if report.currency:
            header_parts.append(f"({report.currency})")
        lines.append(f"Invoice: {' '.join(header_parts)}")

    overall = "OK" if report.ok else "MISMATCH"
    passed = len(report.passed_checks)
    failed = len(report.failed_checks)
    total = len(report.checks)
    lines.append(
        f"Result: {overall} ({passed}/{total} checks passed, {failed} failed; "
        f"tolerance {report.tolerance})"
    )

    lines.append("")
    lines.append("Equations:")
    if not report.checks:
        lines.append("  (none)")
    else:
        id_width = max(len(check.check_id) for check in report.checks)
        for check in report.checks:
            tag = "PASS" if check.passed else "FAIL"
            lines.append(
                f"  [{tag}] {check.check_id:<{id_width}}  {check.expression} "
                f"(expected {check.expected}, actual {check.actual}, delta {check.delta})"
            )

    confirmed_count = len(report.confirmed_cells)
    mismatch_count = len(report.mismatched_cells)
    unchecked_count = len(report.unchecked_cells)
    lines.append("")
    lines.append(
        f"Cells ({confirmed_count} CONFIRMED, {mismatch_count} MISMATCH, "
        f"{unchecked_count} UNCHECKED):"
    )
    if not report.cells:
        lines.append("  (none)")
    else:
        cell_width = max(len(cell.cell_id) for cell in report.cells)
        val_width = max(len(str(cell.value)) for cell in report.cells)
        for cell in report.cells:
            details: list[str] = []
            if cell.confirmed_by:
                details.append(f"confirmed_by: {', '.join(cell.confirmed_by)}")
            if cell.failed_in:
                details.append(f"failed_in: {', '.join(cell.failed_in)}")
            detail_str = f"  [{'; '.join(details)}]" if details else ""
            lines.append(
                f"  {cell.status.value:<9}  {cell.cell_id:<{cell_width}}  "
                f"{cell.value!s:<{val_width}}{detail_str}"
            )

    return "\n".join(lines)


def _build_parser() -> argparse.ArgumentParser:
    from . import __version__

    parser = argparse.ArgumentParser(
        prog="invoice-arithmetic-check",
        description=(
            "Check invoice table arithmetic with Decimal and classify every numeric cell "
            "as CONFIRMED, MISMATCH, or UNCHECKED."
        ),
    )
    parser.add_argument(
        "path",
        help="Path to a JSON invoice table file, or '-' to read JSON from stdin.",
    )
    parser.add_argument(
        "--format",
        choices=("text", "json"),
        default="text",
        help="Output format (default: text).",
    )
    parser.add_argument(
        "--tolerance",
        default="0.01",
        help="Maximum allowed absolute difference between expected and actual (default: 0.01).",
    )
    parser.add_argument(
        "--decimal-sep",
        choices=("auto", ".", ","),
        default="auto",
        help="Decimal separator hint for string numbers (default: auto).",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point for the ``invoice-arithmetic-check`` CLI.

    Exit codes:
    - ``0``: all arithmetic checks passed (0 mismatches)
    - ``1``: one or more arithmetic checks failed
    - ``2``: invalid input file, JSON syntax error, or invalid numeric value
    """
    parser = _build_parser()
    args = parser.parse_args(argv)

    decimal_sep = cast(DecimalSep, args.decimal_sep)

    try:
        tolerance = parse_decimal(args.tolerance)
        if args.path == "-":
            table = loads_invoice_json(sys.stdin.read(), decimal_sep=decimal_sep)
        else:
            table = load_invoice_json(args.path, decimal_sep=decimal_sep)
        report = check_invoice(table, tolerance=tolerance)
    except (OSError, json.JSONDecodeError, TypeError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.format == "json":
        print(json.dumps(report.to_dict(), indent=2))
    else:
        print(format_report_text(report))

    return 0 if report.ok else 1
