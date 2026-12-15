# invoice-arithmetic-check

[![CI](https://github.com/pmultkor/invoice-arithmetic-check/actions/workflows/ci.yml/badge.svg)](https://github.com/pmultkor/invoice-arithmetic-check/actions/workflows/ci.yml)

A small Python library and CLI that checks the internal arithmetic of an extracted invoice table using `decimal.Decimal` and classifies every numeric cell as `CONFIRMED`, `MISMATCH`, or `UNCHECKED`.

- Python 3.10+, zero runtime dependencies (standard library only).
- `Decimal` everywhere: `float` and `bool` inputs raise `TypeError` so binary floating-point rounding errors cannot enter checks.
- Parses US (`1,234.56`), European (`1.234,56`, `€ 516,00`), Swiss (`CHF 1'234.50`), signed/parenthesized, and percentage (`19%`) formats.

This implements the same arithmetic verification concept described at [CheckedPDF: how it checks][how-it-checks], written from scratch as a standalone library.

## What it checks

Given an `InvoiceTable`, `check_invoice()` runs every applicable equation using exact `Decimal` arithmetic (`ROUND_HALF_UP` rounding for multiplicative steps, default tolerance `Decimal("0.01")`):

1. **Line arithmetic:** `quantity * unit_price` (with optional `discount_percent` and/or `discount_amount`) `== line_total`.
2. **Section subtotals:** sum of `line_total` over each subtotal slice `lines[start_line:end_line]` `== subtotal.amount`.
3. **Column sum:** sum of all `line_total` values `== net_total`.
4. **Tax breakdown:** for each tax bucket, `tax_base * (rate / 100) == tax_amount`, sum of `tax_base == net_total`, and sum of `tax_amount == total_tax`.
5. **Grand total:** `net_total + total_tax == gross_total` (or `net_total + sum(tax_amount) == gross_total` if `total_tax` is omitted).

### Cell statuses

Every numeric cell present in the table (`line[i].*`, `subtotal[j]`, `net_total`, `tax[k].*`, `total_tax`, `gross_total`) receives a `CellVerdict(cell_id, value, status, confirmed_by, failed_in)`:

- **`CONFIRMED`**: at least one equation involving the cell passed within tolerance, and none failed.
- **`MISMATCH`**: at least one equation involving the cell failed. Both `confirmed_by` and `failed_in` are recorded so you can see which equations still hold (for example, when a line's total still sums cleanly into `net_total`, isolating a broken `unit_price`).
- **`UNCHECKED`**: no equation could evaluate the cell because other required operands were missing.

## Installation

```bash
pip install invoice-arithmetic-check
```

For local development from a clone:

```bash
pip install -e ".[dev]"
```

## CLI usage

Run the CLI against a JSON invoice table (or `-` to read from stdin):

```bash
invoice-arithmetic-check examples/ocr_decimal_bug.json
```

In `examples/ocr_decimal_bug.json`, OCR dropped the decimal point from `line[2].unit_price`, reading `9.13` as `913` while `line[2].line_total` remained `9.13` and `net_total` remained `612.53`:

```text
Invoice: INV-2026-0108 (EUR)
Result: MISMATCH (7/8 checks passed, 1 failed; tolerance 0.01)

Equations:
  [PASS] line[0]         4 * 129.00 == 516.00 (expected 516.00, actual 516.00, delta 0.00)
  [PASS] line[1]         23 * 3.80 == 87.40 (expected 87.40, actual 87.40, delta 0.00)
  [FAIL] line[2]         1 * 913 == 9.13 (expected 913.00, actual 9.13, delta -903.87)
  [PASS] column_sum      516.00 + 87.40 + 9.13 == 612.53 (expected 612.53, actual 612.53, delta 0.00)
  [PASS] tax[0]          612.53 * 19% == 116.38 (expected 116.38, actual 116.38, delta 0.00)
  [PASS] tax_base_sum    612.53 == 612.53 (expected 612.53, actual 612.53, delta 0.00)
  [PASS] tax_amount_sum  116.38 == 116.38 (expected 116.38, actual 116.38, delta 0.00)
  [PASS] grand_total     612.53 + 116.38 == 728.91 (expected 728.91, actual 728.91, delta 0.00)

Cells (12 CONFIRMED, 3 MISMATCH, 0 UNCHECKED):
  CONFIRMED  line[0].quantity    4       [confirmed_by: line[0]]
  CONFIRMED  line[0].unit_price  129.00  [confirmed_by: line[0]]
  CONFIRMED  line[0].line_total  516.00  [confirmed_by: line[0], column_sum]
  CONFIRMED  line[1].quantity    23      [confirmed_by: line[1]]
  CONFIRMED  line[1].unit_price  3.80    [confirmed_by: line[1]]
  CONFIRMED  line[1].line_total  87.40   [confirmed_by: line[1], column_sum]
  MISMATCH   line[2].quantity    1       [failed_in: line[2]]
  MISMATCH   line[2].unit_price  913     [failed_in: line[2]]
  MISMATCH   line[2].line_total  9.13    [confirmed_by: column_sum; failed_in: line[2]]
  CONFIRMED  net_total           612.53  [confirmed_by: column_sum, tax_base_sum, grand_total]
  CONFIRMED  tax[0].rate         19      [confirmed_by: tax[0]]
  CONFIRMED  tax[0].tax_base     612.53  [confirmed_by: tax[0], tax_base_sum]
  CONFIRMED  tax[0].tax_amount   116.38  [confirmed_by: tax[0], tax_amount_sum]
  CONFIRMED  total_tax           116.38  [confirmed_by: tax_amount_sum, grand_total]
  CONFIRMED  gross_total         728.91  [confirmed_by: grand_total]
```

All other rows and summary totals are `CONFIRMED`. On `line[2]`, `line[2].line_total` (`9.13`) is still corroborated by `column_sum`, while `line[2].unit_price` (`913`) has no confirming equation.

Machine-readable JSON output and custom tolerance are also supported:

```bash
invoice-arithmetic-check examples/ocr_decimal_bug.json --format json
invoice-arithmetic-check examples/rounding_edge.json --tolerance 0.00
```

Exit codes:

- `0`: all executed checks passed (zero mismatches).
- `1`: one or more checks failed.
- `2`: input file, JSON syntax, or numeric parsing error.

## Python API

```python
from decimal import Decimal
from invoice_arithmetic_check import (
    CellStatus,
    InvoiceTable,
    LineItem,
    TaxBreakdown,
    check_invoice,
    parse_decimal,
)

table = InvoiceTable(
    lines=(
        LineItem(
            quantity=parse_decimal("4"),
            unit_price=parse_decimal("€ 129,00"),
            line_total=parse_decimal("€ 516,00"),
        ),
        LineItem(
            quantity=Decimal("1"),
            unit_price=Decimal("913"),
            line_total=Decimal("9.13"),
        ),
    ),
    net_total=Decimal("525.13"),
    tax_breakdown=(
        TaxBreakdown(
            rate=parse_decimal("19%"),
            tax_base=Decimal("525.13"),
            tax_amount=Decimal("99.77"),
        ),
    ),
    total_tax=Decimal("99.77"),
    gross_total=Decimal("624.90"),
)

report = check_invoice(table, tolerance=Decimal("0.01"))
assert not report.ok
assert report.cell("line[1].unit_price").status is CellStatus.MISMATCH
assert report.cell("net_total").status is CellStatus.CONFIRMED
```

To load directly from JSON or CSV line items:

```python
from invoice_arithmetic_check import check_invoice, load_invoice_json, load_lines_csv

table = load_invoice_json("examples/valid_invoice.json")
report = check_invoice(table)
```

Passing a `float` anywhere raises `TypeError`:

```python
parse_decimal(9.13)  # raises TypeError
```

## Examples

All files under [`examples/`][examples] contain synthetic test data. There are no real invoices in this repository.

- [`examples/valid_invoice.json`][valid-invoice]: multi-line invoice with a percentage discount, two section subtotals, and two VAT rates (19% and 7%). All 12 checks pass and all 24 cells are `CONFIRMED`.
- [`examples/ocr_decimal_bug.json`][ocr-decimal-bug]: synthetic invoice with a dropped decimal point (`913` instead of `9.13`) on `line[2].unit_price`. Exits `1` and isolates `line[2]` while confirming all other rows and totals.
- [`examples/rounding_edge.json`][rounding-edge]: three-decimal unit prices with `.xx5` rounding midpoints. Passes with the default `0.01` tolerance and flags the `-0.01` difference on `line[1]` when run with `--tolerance 0.00`.

## What this does not check

- **Original document accuracy:** arithmetic checks prove internal consistency of the numbers you pass in, not that the printed source invoice itself was free of typos or billed the right contract price.
- **Compensating errors:** if two extracted figures are wrong by equal and opposite amounts, or if both a line total and the grand total were misread consistently, the equations can still balance.
- **PDF or image extraction:** this library checks structured numeric tables you already extracted. To extract tables from PDF invoices and inspect cell-level verification directly in the browser, see [CheckedPDF][checkedpdf] and [how it checks][how-it-checks].
- **Tax or legal compliance:** checking that `tax_base * rate == tax_amount` does not determine whether the chosen VAT rate is legally applicable or deductible.

## Development

```bash
pytest
ruff check .
ruff format --check .
mypy --strict src
```

## License

[MIT][license]. Published by [CheckedPDF][checkedpdf].

[how-it-checks]: https://checkedpdf.com/how-it-checks/
[examples]: https://github.com/pmultkor/invoice-arithmetic-check/tree/main/examples/
[valid-invoice]: https://github.com/pmultkor/invoice-arithmetic-check/blob/main/examples/valid_invoice.json
[ocr-decimal-bug]: https://github.com/pmultkor/invoice-arithmetic-check/blob/main/examples/ocr_decimal_bug.json
[rounding-edge]: https://github.com/pmultkor/invoice-arithmetic-check/blob/main/examples/rounding_edge.json
[checkedpdf]: https://checkedpdf.com/
[license]: https://github.com/pmultkor/invoice-arithmetic-check/blob/main/LICENSE
