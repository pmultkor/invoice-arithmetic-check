"""Core invoice arithmetic verification engine using exact Decimal arithmetic."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

from .model import (
    CellStatus,
    CellVerdict,
    CheckReport,
    EquationCheck,
    InvoiceTable,
)
from .numbers import require_decimal

_ZERO = Decimal("0")
_ONE = Decimal("1")
_HUNDRED = Decimal("100")
_DEFAULT_TOLERANCE = Decimal("0.01")
_DEFAULT_QUANTUM = Decimal("0.01")


def _format_sum(values: list[Decimal]) -> str:
    if not values:
        return "0"
    parts = [str(values[0])]
    for val in values[1:]:
        if val < _ZERO:
            parts.append(f"- {-val}")
        else:
            parts.append(f"+ {val}")
    return " ".join(parts)


def _collect_cells(table: InvoiceTable) -> list[tuple[str, Decimal]]:
    cells: list[tuple[str, Decimal]] = []

    for index, line in enumerate(table.lines):
        if line.quantity is not None:
            cells.append((f"line[{index}].quantity", line.quantity))
        if line.unit_price is not None:
            cells.append((f"line[{index}].unit_price", line.unit_price))
        if line.discount_percent is not None:
            cells.append((f"line[{index}].discount_percent", line.discount_percent))
        if line.discount_amount is not None:
            cells.append((f"line[{index}].discount_amount", line.discount_amount))
        if line.line_total is not None:
            cells.append((f"line[{index}].line_total", line.line_total))

    for index, subtotal in enumerate(table.subtotals):
        cells.append((f"subtotal[{index}]", subtotal.amount))

    if table.net_total is not None:
        cells.append(("net_total", table.net_total))

    for index, bucket in enumerate(table.tax_breakdown):
        if bucket.rate is not None:
            cells.append((f"tax[{index}].rate", bucket.rate))
        if bucket.tax_base is not None:
            cells.append((f"tax[{index}].tax_base", bucket.tax_base))
        if bucket.tax_amount is not None:
            cells.append((f"tax[{index}].tax_amount", bucket.tax_amount))

    if table.total_tax is not None:
        cells.append(("total_tax", table.total_tax))

    if table.gross_total is not None:
        cells.append(("gross_total", table.gross_total))

    return cells


def check_invoice(
    table: InvoiceTable,
    *,
    tolerance: Decimal = _DEFAULT_TOLERANCE,
    quantum: Decimal = _DEFAULT_QUANTUM,
) -> CheckReport:
    """Verify arithmetic equations in *table* and classify every numeric cell.

    Checks performed (when all required cells are present):
    1. Line arithmetic: ``quantity * unit_price`` (with optional ``discount_percent``
       and/or ``discount_amount``), rounded with ``ROUND_HALF_UP`` to *quantum*,
       equals ``line_total``.
    2. Section subtotals: sum of ``line_total`` in ``lines[start_line:end_line]``
       equals ``subtotal.amount``.
    3. Column sum: sum of all ``line_total`` values equals ``net_total``.
    4. Tax breakdown:
       - Per bucket: ``tax_base * (rate / 100)`` (rounded ``ROUND_HALF_UP``)
         equals ``tax_amount``.
       - Sum of ``tax_base`` equals ``net_total``.
       - Sum of ``tax_amount`` equals ``total_tax``.
    5. Grand total: ``net_total + total_tax == gross_total`` (or
       ``net_total + sum(tax_amount) == gross_total`` if ``total_tax`` is omitted
       but all tax buckets carry ``tax_amount``).

    Every present numeric cell receives a :class:`CellVerdict`:
    - ``MISMATCH`` if at least one equation involving the cell failed.
    - ``CONFIRMED`` if at least one equation involving the cell passed and none failed.
    - ``UNCHECKED`` if no equation involved the cell.
    """
    if not isinstance(table, InvoiceTable):
        raise TypeError(f"table must be an InvoiceTable, got {type(table).__name__}")

    tol = require_decimal(tolerance, name="tolerance")
    if tol < _ZERO:
        raise ValueError(f"tolerance must be >= 0, got {tol}")

    q = require_decimal(quantum, name="quantum")
    if q <= _ZERO:
        raise ValueError(f"quantum must be > 0, got {q}")

    line_count = len(table.lines)
    for index, subtotal in enumerate(table.subtotals):
        if subtotal.end_line > line_count:
            raise ValueError(
                f"subtotal[{index}] end_line ({subtotal.end_line}) exceeds "
                f"number of lines ({line_count})"
            )

    checks: list[EquationCheck] = []

    # 1. Line arithmetic checks.
    for index, line in enumerate(table.lines):
        if line.quantity is None or line.unit_price is None or line.line_total is None:
            continue

        raw = line.quantity * line.unit_price
        expr = f"{line.quantity} * {line.unit_price}"
        involved = [f"line[{index}].quantity", f"line[{index}].unit_price"]

        if line.discount_percent is not None:
            raw = raw * (_ONE - line.discount_percent / _HUNDRED)
            expr = f"{expr} * (1 - {line.discount_percent}%)"
            involved.append(f"line[{index}].discount_percent")

        if line.discount_amount is not None:
            raw = raw - line.discount_amount
            expr = f"{expr} - {line.discount_amount}"
            involved.append(f"line[{index}].discount_amount")

        expected = raw.quantize(q, rounding=ROUND_HALF_UP)
        actual = line.line_total
        delta = actual - expected
        involved.append(f"line[{index}].line_total")

        checks.append(
            EquationCheck(
                check_id=f"line[{index}]",
                kind="line_arithmetic",
                expression=f"{expr} == {actual}",
                cells=tuple(involved),
                expected=expected,
                actual=actual,
                delta=delta,
                passed=abs(delta) <= tol,
            )
        )

    # 2. Section subtotal checks.
    for index, subtotal in enumerate(table.subtotals):
        segment = table.lines[subtotal.start_line : subtotal.end_line]
        segment_totals = [item.line_total for item in segment]
        if any(total is None for total in segment_totals):
            continue

        values = [total for total in segment_totals if total is not None]
        expected = sum(values, _ZERO)
        actual = subtotal.amount
        delta = actual - expected
        involved_tuple = (
            *(f"line[{i}].line_total" for i in range(subtotal.start_line, subtotal.end_line)),
            f"subtotal[{index}]",
        )
        checks.append(
            EquationCheck(
                check_id=f"subtotal[{index}]",
                kind="subtotal",
                expression=f"{_format_sum(values)} == {actual}",
                cells=involved_tuple,
                expected=expected,
                actual=actual,
                delta=delta,
                passed=abs(delta) <= tol,
            )
        )

    # 3. Column sum check (all line totals == net_total).
    if table.lines and table.net_total is not None:
        all_line_totals = [line.line_total for line in table.lines]
        if all(total is not None for total in all_line_totals):
            values = [total for total in all_line_totals if total is not None]
            expected = sum(values, _ZERO)
            actual = table.net_total
            delta = actual - expected
            checks.append(
                EquationCheck(
                    check_id="column_sum",
                    kind="column_sum",
                    expression=f"{_format_sum(values)} == {actual}",
                    cells=(
                        *(f"line[{i}].line_total" for i in range(len(table.lines))),
                        "net_total",
                    ),
                    expected=expected,
                    actual=actual,
                    delta=delta,
                    passed=abs(delta) <= tol,
                )
            )

    # 4a. Per-bucket tax calculation checks.
    for index, bucket in enumerate(table.tax_breakdown):
        if bucket.rate is None or bucket.tax_base is None or bucket.tax_amount is None:
            continue

        expected = (bucket.tax_base * (bucket.rate / _HUNDRED)).quantize(q, rounding=ROUND_HALF_UP)
        actual = bucket.tax_amount
        delta = actual - expected
        checks.append(
            EquationCheck(
                check_id=f"tax[{index}]",
                kind="tax_calculation",
                expression=f"{bucket.tax_base} * {bucket.rate}% == {actual}",
                cells=(
                    f"tax[{index}].tax_base",
                    f"tax[{index}].rate",
                    f"tax[{index}].tax_amount",
                ),
                expected=expected,
                actual=actual,
                delta=delta,
                passed=abs(delta) <= tol,
            )
        )

    # 4b. Sum of tax bases == net_total.
    if table.tax_breakdown and table.net_total is not None:
        tax_bases = [bucket.tax_base for bucket in table.tax_breakdown]
        if all(base is not None for base in tax_bases):
            values = [base for base in tax_bases if base is not None]
            expected = sum(values, _ZERO)
            actual = table.net_total
            delta = actual - expected
            checks.append(
                EquationCheck(
                    check_id="tax_base_sum",
                    kind="tax_base_sum",
                    expression=f"{_format_sum(values)} == {actual}",
                    cells=(
                        *(f"tax[{i}].tax_base" for i in range(len(table.tax_breakdown))),
                        "net_total",
                    ),
                    expected=expected,
                    actual=actual,
                    delta=delta,
                    passed=abs(delta) <= tol,
                )
            )

    # 4c. Sum of tax amounts == total_tax.
    if table.tax_breakdown and table.total_tax is not None:
        tax_amounts = [bucket.tax_amount for bucket in table.tax_breakdown]
        if all(amount is not None for amount in tax_amounts):
            values = [amount for amount in tax_amounts if amount is not None]
            expected = sum(values, _ZERO)
            actual = table.total_tax
            delta = actual - expected
            checks.append(
                EquationCheck(
                    check_id="tax_amount_sum",
                    kind="tax_amount_sum",
                    expression=f"{_format_sum(values)} == {actual}",
                    cells=(
                        *(f"tax[{i}].tax_amount" for i in range(len(table.tax_breakdown))),
                        "total_tax",
                    ),
                    expected=expected,
                    actual=actual,
                    delta=delta,
                    passed=abs(delta) <= tol,
                )
            )

    # 5. Grand total check.
    if table.net_total is not None and table.gross_total is not None:
        if table.total_tax is not None:
            expected = table.net_total + table.total_tax
            actual = table.gross_total
            delta = actual - expected
            checks.append(
                EquationCheck(
                    check_id="grand_total",
                    kind="grand_total",
                    expression=f"{_format_sum([table.net_total, table.total_tax])} == {actual}",
                    cells=("net_total", "total_tax", "gross_total"),
                    expected=expected,
                    actual=actual,
                    delta=delta,
                    passed=abs(delta) <= tol,
                )
            )
        elif table.tax_breakdown:
            tax_amounts = [bucket.tax_amount for bucket in table.tax_breakdown]
            if all(amount is not None for amount in tax_amounts):
                values = [amount for amount in tax_amounts if amount is not None]
                expected = table.net_total + sum(values, _ZERO)
                actual = table.gross_total
                delta = actual - expected
                checks.append(
                    EquationCheck(
                        check_id="grand_total",
                        kind="grand_total",
                        expression=(f"{_format_sum([table.net_total, *values])} == {actual}"),
                        cells=(
                            "net_total",
                            *(f"tax[{i}].tax_amount" for i in range(len(table.tax_breakdown))),
                            "gross_total",
                        ),
                        expected=expected,
                        actual=actual,
                        delta=delta,
                        passed=abs(delta) <= tol,
                    )
                )

    # 6. Per-cell classification.
    confirmed_map: dict[str, list[str]] = {}
    failed_map: dict[str, list[str]] = {}
    for check in checks:
        target = confirmed_map if check.passed else failed_map
        for cell_id in check.cells:
            target.setdefault(cell_id, []).append(check.check_id)

    verdicts: list[CellVerdict] = []
    for cell_id, value in _collect_cells(table):
        confirmed_by = tuple(confirmed_map.get(cell_id, ()))
        failed_in = tuple(failed_map.get(cell_id, ()))
        if failed_in:
            status = CellStatus.MISMATCH
        elif confirmed_by:
            status = CellStatus.CONFIRMED
        else:
            status = CellStatus.UNCHECKED
        verdicts.append(
            CellVerdict(
                cell_id=cell_id,
                value=value,
                status=status,
                confirmed_by=confirmed_by,
                failed_in=failed_in,
            )
        )

    return CheckReport(
        checks=tuple(checks),
        cells=tuple(verdicts),
        tolerance=tol,
        quantum=q,
        invoice_id=table.invoice_id,
        currency=table.currency,
    )
