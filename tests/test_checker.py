"""Unit tests for InvoiceTable models and check_invoice arithmetic verification."""

from __future__ import annotations

import io
from decimal import Decimal

import pytest

from invoice_arithmetic_check import (
    CellStatus,
    InvoiceTable,
    LineItem,
    Subtotal,
    TaxBreakdown,
    check_invoice,
    load_lines_csv,
)


class TestStrictModelValidation:
    def test_line_item_rejects_float_and_bool(self) -> None:
        with pytest.raises(TypeError, match="float"):
            LineItem(quantity=1.5)  # type: ignore[arg-type]
        with pytest.raises(TypeError, match="bool"):
            LineItem(unit_price=True)  # type: ignore[arg-type]

    def test_subtotal_validates_range_and_amount(self) -> None:
        with pytest.raises(ValueError, match="start_line"):
            Subtotal(start_line=-1, end_line=2, amount=Decimal("10.00"))
        with pytest.raises(ValueError, match="end_line"):
            Subtotal(start_line=2, end_line=2, amount=Decimal("10.00"))
        with pytest.raises(TypeError, match="float"):
            Subtotal(start_line=0, end_line=1, amount=10.0)  # type: ignore[arg-type]

    def test_check_invoice_rejects_float_tolerance_and_negative_tolerance(self) -> None:
        table = InvoiceTable()
        with pytest.raises(TypeError, match="float"):
            check_invoice(table, tolerance=0.01)  # type: ignore[arg-type]
        with pytest.raises(ValueError, match="tolerance"):
            check_invoice(table, tolerance=Decimal("-0.01"))
        with pytest.raises(ValueError, match="quantum"):
            check_invoice(table, quantum=Decimal("0"))

    def test_from_dict_rejects_float_values(self) -> None:
        with pytest.raises(TypeError, match="float"):
            InvoiceTable.from_dict({"net_total": 100.50})


class TestLineArithmeticAndDiscounts:
    def test_line_with_discount_percent_and_amount(self) -> None:
        table = InvoiceTable(
            lines=(
                LineItem(
                    quantity=Decimal("4"),
                    unit_price=Decimal("50.00"),
                    discount_percent=Decimal("10"),
                    line_total=Decimal("180.00"),
                ),
                LineItem(
                    quantity=Decimal("2"),
                    unit_price=Decimal("75.00"),
                    discount_amount=Decimal("15.00"),
                    line_total=Decimal("135.00"),
                ),
                LineItem(
                    quantity=Decimal("10"),
                    unit_price=Decimal("20.00"),
                    discount_percent=Decimal("10"),
                    discount_amount=Decimal("5.00"),
                    line_total=Decimal("175.00"),
                ),
            ),
            net_total=Decimal("490.00"),
        )
        report = check_invoice(table)
        assert report.ok
        assert len(report.checks) == 4
        assert report.cell("line[0].discount_percent").status is CellStatus.CONFIRMED
        assert report.cell("line[1].discount_amount").status is CellStatus.CONFIRMED
        assert report.cell("line[2].discount_percent").status is CellStatus.CONFIRMED
        assert report.cell("line[2].discount_amount").status is CellStatus.CONFIRMED

    def test_negative_credit_line(self) -> None:
        table = InvoiceTable(
            lines=(
                LineItem(
                    quantity=Decimal("2"),
                    unit_price=Decimal("100.00"),
                    line_total=Decimal("200.00"),
                ),
                LineItem(
                    quantity=Decimal("-1"),
                    unit_price=Decimal("25.00"),
                    line_total=Decimal("-25.00"),
                ),
            ),
            net_total=Decimal("175.00"),
        )
        report = check_invoice(table)
        assert report.ok
        assert report.check("column_sum").expression == "200.00 - 25.00 == 175.00"

    def test_round_half_up_midpoint_and_tolerance(self) -> None:
        # 145 * 0.285 = 41.325 -> ROUND_HALF_UP = 41.33 (ROUND_HALF_EVEN would be 41.32)
        table_exact = InvoiceTable(
            lines=(
                LineItem(
                    quantity=Decimal("145"),
                    unit_price=Decimal("0.285"),
                    line_total=Decimal("41.33"),
                ),
            )
        )
        exact_report = check_invoice(table_exact, tolerance=Decimal("0.00"))
        assert exact_report.ok
        assert exact_report.check("line[0]").expected == Decimal("41.33")
        assert exact_report.check("line[0]").delta == Decimal("0.00")

        table_half_even = InvoiceTable(
            lines=(
                LineItem(
                    quantity=Decimal("145"),
                    unit_price=Decimal("0.285"),
                    line_total=Decimal("41.32"),
                ),
            )
        )
        assert check_invoice(table_half_even, tolerance=Decimal("0.01")).ok
        strict_report = check_invoice(table_half_even, tolerance=Decimal("0.00"))
        assert not strict_report.ok
        assert strict_report.check("line[0]").delta == Decimal("-0.01")


class TestSubtotalsAndTaxes:
    def test_subtotal_mismatch_and_out_of_range(self) -> None:
        bad_range = InvoiceTable(
            lines=(LineItem(line_total=Decimal("10.00")),),
            subtotals=(Subtotal(start_line=0, end_line=2, amount=Decimal("10.00")),),
        )
        with pytest.raises(ValueError, match="exceeds number of lines"):
            check_invoice(bad_range)

        table = InvoiceTable(
            lines=(
                LineItem(
                    quantity=Decimal("1"),
                    unit_price=Decimal("50.00"),
                    line_total=Decimal("50.00"),
                ),
                LineItem(
                    quantity=Decimal("1"),
                    unit_price=Decimal("30.00"),
                    line_total=Decimal("30.00"),
                ),
            ),
            subtotals=(Subtotal(start_line=0, end_line=2, amount=Decimal("85.00")),),
            net_total=Decimal("80.00"),
        )
        report = check_invoice(table)
        assert not report.ok
        assert not report.check("subtotal[0]").passed
        assert report.check("subtotal[0]").expected == Decimal("80.00")
        assert report.check("subtotal[0]").delta == Decimal("5.00")
        assert report.cell("subtotal[0]").status is CellStatus.MISMATCH
        assert report.cell("line[0].line_total").status is CellStatus.MISMATCH
        assert "line[0]" in report.cell("line[0].line_total").confirmed_by
        assert "column_sum" in report.cell("line[0].line_total").confirmed_by
        assert report.cell("line[0].line_total").failed_in == ("subtotal[0]",)
        assert report.cell("net_total").status is CellStatus.CONFIRMED

    def test_multi_rate_tax_breakdown_and_errors(self) -> None:
        table = InvoiceTable(
            net_total=Decimal("300.00"),
            tax_breakdown=(
                TaxBreakdown(
                    rate=Decimal("19"),
                    tax_base=Decimal("200.00"),
                    tax_amount=Decimal("38.00"),
                ),
                TaxBreakdown(
                    rate=Decimal("7"),
                    tax_base=Decimal("100.00"),
                    tax_amount=Decimal("7.50"),  # Should be 7.00
                ),
            ),
            total_tax=Decimal("45.50"),
            gross_total=Decimal("345.50"),
        )
        report = check_invoice(table)
        assert not report.ok
        assert report.check("tax[0]").passed
        assert not report.check("tax[1]").passed
        assert report.check("tax[1]").expected == Decimal("7.00")
        assert report.check("tax[1]").delta == Decimal("0.50")
        assert report.check("tax_base_sum").passed
        assert report.check("tax_amount_sum").passed
        assert report.check("grand_total").passed
        assert report.cell("tax[1].tax_amount").status is CellStatus.MISMATCH
        assert report.cell("tax[1].tax_amount").confirmed_by == ("tax_amount_sum",)
        assert report.cell("tax[1].tax_amount").failed_in == ("tax[1]",)
        assert report.cell("tax[0].tax_amount").status is CellStatus.CONFIRMED

    def test_grand_total_without_explicit_total_tax(self) -> None:
        table = InvoiceTable(
            net_total=Decimal("100.00"),
            tax_breakdown=(
                TaxBreakdown(
                    rate=Decimal("19"),
                    tax_base=Decimal("100.00"),
                    tax_amount=Decimal("19.00"),
                ),
            ),
            gross_total=Decimal("119.00"),
        )
        report = check_invoice(table)
        assert report.ok
        assert report.check("grand_total").passed
        assert report.cell("gross_total").status is CellStatus.CONFIRMED
        assert not report.unchecked_cells


class TestCellStatusClassification:
    def test_unchecked_cells_when_equations_cannot_run(self) -> None:
        table = InvoiceTable(
            lines=(
                LineItem(
                    quantity=Decimal("2"),
                    line_total=Decimal("100.00"),
                ),
                LineItem(
                    quantity=Decimal("3"),
                    unit_price=Decimal("20.00"),
                    line_total=Decimal("60.00"),
                ),
            ),
            subtotals=(Subtotal(start_line=0, end_line=2, amount=Decimal("160.00")),),
            net_total=Decimal("160.00"),
            gross_total=Decimal("190.40"),
        )
        report = check_invoice(table)
        assert report.ok
        assert report.cell("line[0].quantity").status is CellStatus.UNCHECKED
        assert report.cell("line[0].line_total").status is CellStatus.CONFIRMED
        assert report.cell("line[1].quantity").status is CellStatus.CONFIRMED
        assert report.cell("gross_total").status is CellStatus.UNCHECKED
        assert {c.cell_id for c in report.unchecked_cells} == {
            "line[0].quantity",
            "gross_total",
        }

    def test_report_lookup_and_serialization(self) -> None:
        table = InvoiceTable.from_dict(
            {
                "invoice_id": "SYN-1",
                "currency": "EUR",
                "lines": [
                    {
                        "quantity": "2",
                        "unit_price": "€ 50,00",
                        "line_total": "€ 100,00",
                    }
                ],
                "net_total": "100,00 €",
                "total_tax": "19,00 €",
                "gross_total": "119,00 €",
            }
        )
        report = check_invoice(table)
        assert report.ok
        payload = report.to_dict()
        assert payload["ok"] is True
        assert payload["invoice_id"] == "SYN-1"
        assert payload["summary"]["cells_confirmed"] == 6
        assert payload["summary"]["cells_mismatch"] == 0
        assert payload["summary"]["cells_unchecked"] == 0
        with pytest.raises(KeyError):
            report.cell("nonexistent")
        with pytest.raises(KeyError):
            report.check("nonexistent")


class TestCsvLoader:
    def test_load_lines_csv(self) -> None:
        csv_text = (
            "description,quantity,unit_price,discount_percent,line_total\n"
            'Hosting,2,"€ 100,00",10%,"€ 180,00"\n'
            'Backup,5,"4,00",,"20,00"\n'
        )
        lines = load_lines_csv(io.StringIO(csv_text))
        assert len(lines) == 2
        table = InvoiceTable(lines=lines, net_total=Decimal("200.00"))
        report = check_invoice(table)
        assert report.ok
        assert len(report.confirmed_cells) == 8
