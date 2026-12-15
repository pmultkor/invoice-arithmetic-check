"""Tests verifying all bundled synthetic example invoices."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

from invoice_arithmetic_check import CellStatus, check_invoice, load_invoice_json

EXAMPLES_DIR = Path(__file__).resolve().parent.parent / "examples"


def test_valid_invoice_confirms_every_cell() -> None:
    table = load_invoice_json(EXAMPLES_DIR / "valid_invoice.json")
    report = check_invoice(table)

    assert report.ok
    assert len(report.failed_checks) == 0
    assert len(report.mismatched_cells) == 0
    assert len(report.unchecked_cells) == 0
    assert len(report.confirmed_cells) == len(report.cells)
    assert all(cell.status is CellStatus.CONFIRMED for cell in report.cells)
    assert report.check("subtotal[0]").passed
    assert report.check("subtotal[1]").passed
    assert report.check("tax[0]").passed
    assert report.check("tax[1]").passed
    assert report.check("grand_total").passed


def test_ocr_decimal_bug_isolates_line2_unit_price() -> None:
    table = load_invoice_json(EXAMPLES_DIR / "ocr_decimal_bug.json")
    report = check_invoice(table)

    assert not report.ok
    assert [c.check_id for c in report.failed_checks] == ["line[2]"]

    failed = report.check("line[2]")
    assert failed.expected == Decimal("913.00")
    assert failed.actual == Decimal("9.13")
    assert failed.delta == Decimal("-903.87")

    unit_price = report.cell("line[2].unit_price")
    assert unit_price.value == Decimal("913")
    assert unit_price.status is CellStatus.MISMATCH
    assert unit_price.confirmed_by == ()
    assert unit_price.failed_in == ("line[2]",)

    line_total = report.cell("line[2].line_total")
    assert line_total.value == Decimal("9.13")
    assert line_total.status is CellStatus.MISMATCH
    assert line_total.confirmed_by == ("column_sum",)
    assert line_total.failed_in == ("line[2]",)

    # Every other row and summary figure is confirmed by the document's arithmetic.
    for cell_id in (
        "line[0].quantity",
        "line[0].unit_price",
        "line[0].line_total",
        "line[1].quantity",
        "line[1].unit_price",
        "line[1].line_total",
        "net_total",
        "tax[0].rate",
        "tax[0].tax_base",
        "tax[0].tax_amount",
        "total_tax",
        "gross_total",
    ):
        assert report.cell(cell_id).status is CellStatus.CONFIRMED


def test_rounding_edge_passes_default_tolerance_and_flags_zero_tolerance() -> None:
    table = load_invoice_json(EXAMPLES_DIR / "rounding_edge.json")

    default_report = check_invoice(table)
    assert default_report.ok
    assert len(default_report.mismatched_cells) == 0
    assert len(default_report.unchecked_cells) == 0
    assert default_report.check("line[0]").delta == Decimal("0.00")
    assert default_report.check("line[1]").delta == Decimal("-0.01")
    assert default_report.check("line[2]").delta == Decimal("0.00")

    strict_report = check_invoice(table, tolerance=Decimal("0.00"))
    assert not strict_report.ok
    assert [c.check_id for c in strict_report.failed_checks] == ["line[1]"]
    assert strict_report.check("line[1]").expected == Decimal("16.19")
    assert strict_report.check("line[1]").actual == Decimal("16.18")
    assert strict_report.check("line[1]").delta == Decimal("-0.01")
