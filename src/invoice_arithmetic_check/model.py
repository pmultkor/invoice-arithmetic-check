"""Immutable data models for invoice tables and arithmetic check reports."""

from __future__ import annotations

import csv
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from enum import Enum
from pathlib import Path
from typing import Any, TextIO

from .numbers import DecimalSep, parse_decimal, require_decimal


def _optional_decimal(value: Decimal | None, *, name: str) -> Decimal | None:
    if value is None:
        return None
    return require_decimal(value, name=name)


def _parse_optional_decimal(
    data: Mapping[str, Any],
    key: str,
    *,
    decimal_sep: DecimalSep,
) -> Decimal | None:
    raw = data.get(key)
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        return None
    return parse_decimal(raw, decimal_sep=decimal_sep)


def _require_int(value: object, *, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{name} must be an int, got {type(value).__name__}")
    return value


def _require_str(value: object, *, name: str) -> str:
    if not isinstance(value, str):
        raise TypeError(f"{name} must be a str, got {type(value).__name__}")
    return value


def _reject_json_constant(constant: str) -> Any:
    raise ValueError(f"Non-standard JSON numeric constant is not allowed: {constant!r}")


class CellStatus(str, Enum):
    """Verification status assigned to each numeric cell in an invoice table."""

    CONFIRMED = "CONFIRMED"
    MISMATCH = "MISMATCH"
    UNCHECKED = "UNCHECKED"


@dataclass(frozen=True)
class LineItem:
    """A single line item row in an invoice table."""

    quantity: Decimal | None = None
    unit_price: Decimal | None = None
    line_total: Decimal | None = None
    discount_amount: Decimal | None = None
    discount_percent: Decimal | None = None
    description: str = ""

    def __post_init__(self) -> None:
        _optional_decimal(self.quantity, name="quantity")
        _optional_decimal(self.unit_price, name="unit_price")
        _optional_decimal(self.line_total, name="line_total")
        _optional_decimal(self.discount_amount, name="discount_amount")
        _optional_decimal(self.discount_percent, name="discount_percent")
        _require_str(self.description, name="description")

    @classmethod
    def from_dict(
        cls,
        data: Mapping[str, Any],
        *,
        decimal_sep: DecimalSep = "auto",
    ) -> LineItem:
        """Build a :class:`LineItem` from a mapping, parsing numeric values strictly."""
        description = data.get("description", "")
        if description is None:
            description = ""
        return cls(
            quantity=_parse_optional_decimal(data, "quantity", decimal_sep=decimal_sep),
            unit_price=_parse_optional_decimal(data, "unit_price", decimal_sep=decimal_sep),
            line_total=_parse_optional_decimal(data, "line_total", decimal_sep=decimal_sep),
            discount_amount=_parse_optional_decimal(
                data, "discount_amount", decimal_sep=decimal_sep
            ),
            discount_percent=_parse_optional_decimal(
                data, "discount_percent", decimal_sep=decimal_sep
            ),
            description=_require_str(description, name="description"),
        )


@dataclass(frozen=True)
class Subtotal:
    """A printed section subtotal covering ``lines[start_line:end_line]``."""

    start_line: int
    end_line: int
    amount: Decimal
    label: str = ""

    def __post_init__(self) -> None:
        start = _require_int(self.start_line, name="start_line")
        end = _require_int(self.end_line, name="end_line")
        if start < 0:
            raise ValueError(f"start_line must be >= 0, got {start}")
        if end <= start:
            raise ValueError(f"end_line must be greater than start_line ({start}), got {end}")
        require_decimal(self.amount, name="amount")
        _require_str(self.label, name="label")

    @classmethod
    def from_dict(
        cls,
        data: Mapping[str, Any],
        *,
        decimal_sep: DecimalSep = "auto",
    ) -> Subtotal:
        """Build a :class:`Subtotal` from a mapping."""
        for required in ("start_line", "end_line", "amount"):
            if required not in data or data[required] is None:
                raise ValueError(f"Subtotal is missing required field {required!r}")
        label = data.get("label", "")
        if label is None:
            label = ""
        return cls(
            start_line=_require_int(data["start_line"], name="start_line"),
            end_line=_require_int(data["end_line"], name="end_line"),
            amount=parse_decimal(data["amount"], decimal_sep=decimal_sep),
            label=_require_str(label, name="label"),
        )


@dataclass(frozen=True)
class TaxBreakdown:
    """A single VAT / tax bucket (e.g., 19% standard or 7% reduced rate).

    ``rate`` is expressed in percentage points (e.g., ``Decimal("19")`` for 19%).
    """

    rate: Decimal | None = None
    tax_base: Decimal | None = None
    tax_amount: Decimal | None = None
    label: str = ""

    def __post_init__(self) -> None:
        _optional_decimal(self.rate, name="rate")
        _optional_decimal(self.tax_base, name="tax_base")
        _optional_decimal(self.tax_amount, name="tax_amount")
        _require_str(self.label, name="label")

    @classmethod
    def from_dict(
        cls,
        data: Mapping[str, Any],
        *,
        decimal_sep: DecimalSep = "auto",
    ) -> TaxBreakdown:
        """Build a :class:`TaxBreakdown` from a mapping."""
        label = data.get("label", "")
        if label is None:
            label = ""
        return cls(
            rate=_parse_optional_decimal(data, "rate", decimal_sep=decimal_sep),
            tax_base=_parse_optional_decimal(data, "tax_base", decimal_sep=decimal_sep),
            tax_amount=_parse_optional_decimal(data, "tax_amount", decimal_sep=decimal_sep),
            label=_require_str(label, name="label"),
        )


@dataclass(frozen=True)
class InvoiceTable:
    """Extracted numeric table of an invoice ready for arithmetic verification."""

    lines: Sequence[LineItem] = ()
    subtotals: Sequence[Subtotal] = ()
    net_total: Decimal | None = None
    tax_breakdown: Sequence[TaxBreakdown] = ()
    total_tax: Decimal | None = None
    gross_total: Decimal | None = None
    currency: str | None = None
    invoice_id: str | None = None

    def __post_init__(self) -> None:
        if isinstance(self.lines, (str, bytes)):
            raise TypeError("lines must be a sequence of LineItem, not str or bytes")
        if isinstance(self.subtotals, (str, bytes)):
            raise TypeError("subtotals must be a sequence of Subtotal, not str or bytes")
        if isinstance(self.tax_breakdown, (str, bytes)):
            raise TypeError("tax_breakdown must be a sequence of TaxBreakdown, not str or bytes")

        lines_tuple = tuple(self.lines)
        for index, item in enumerate(lines_tuple):
            if not isinstance(item, LineItem):
                raise TypeError(f"lines[{index}] must be a LineItem, got {type(item).__name__}")
        object.__setattr__(self, "lines", lines_tuple)

        subtotals_tuple = tuple(self.subtotals)
        for index, subtotal in enumerate(subtotals_tuple):
            if not isinstance(subtotal, Subtotal):
                raise TypeError(
                    f"subtotals[{index}] must be a Subtotal, got {type(subtotal).__name__}"
                )
        object.__setattr__(self, "subtotals", subtotals_tuple)

        tax_tuple = tuple(self.tax_breakdown)
        for index, bucket in enumerate(tax_tuple):
            if not isinstance(bucket, TaxBreakdown):
                raise TypeError(
                    f"tax_breakdown[{index}] must be a TaxBreakdown, got {type(bucket).__name__}"
                )
        object.__setattr__(self, "tax_breakdown", tax_tuple)

        _optional_decimal(self.net_total, name="net_total")
        _optional_decimal(self.total_tax, name="total_tax")
        _optional_decimal(self.gross_total, name="gross_total")
        if self.currency is not None:
            _require_str(self.currency, name="currency")
        if self.invoice_id is not None:
            _require_str(self.invoice_id, name="invoice_id")

    @classmethod
    def from_dict(
        cls,
        data: Mapping[str, Any],
        *,
        decimal_sep: DecimalSep = "auto",
    ) -> InvoiceTable:
        """Build an :class:`InvoiceTable` from a JSON-like mapping.

        Raises :class:`TypeError` if any numeric value is a Python ``float`` or ``bool``.
        """
        if not isinstance(data, Mapping):
            raise TypeError(f"Expected a mapping, got {type(data).__name__}")

        raw_lines = data.get("lines", ())
        if not isinstance(raw_lines, list | tuple):
            raise TypeError(f"'lines' must be a list or tuple, got {type(raw_lines).__name__}")
        lines = tuple(LineItem.from_dict(item, decimal_sep=decimal_sep) for item in raw_lines)

        raw_subtotals = data.get("subtotals", ())
        if not isinstance(raw_subtotals, list | tuple):
            raise TypeError(
                f"'subtotals' must be a list or tuple, got {type(raw_subtotals).__name__}"
            )
        subtotals = tuple(
            Subtotal.from_dict(item, decimal_sep=decimal_sep) for item in raw_subtotals
        )

        raw_taxes = data.get("tax_breakdown", ())
        if not isinstance(raw_taxes, list | tuple):
            raise TypeError(
                f"'tax_breakdown' must be a list or tuple, got {type(raw_taxes).__name__}"
            )
        tax_breakdown = tuple(
            TaxBreakdown.from_dict(item, decimal_sep=decimal_sep) for item in raw_taxes
        )

        currency = data.get("currency")
        if currency is not None:
            _require_str(currency, name="currency")

        invoice_id = data.get("invoice_id")
        if invoice_id is not None:
            _require_str(invoice_id, name="invoice_id")

        return cls(
            lines=lines,
            subtotals=subtotals,
            net_total=_parse_optional_decimal(data, "net_total", decimal_sep=decimal_sep),
            tax_breakdown=tax_breakdown,
            total_tax=_parse_optional_decimal(data, "total_tax", decimal_sep=decimal_sep),
            gross_total=_parse_optional_decimal(data, "gross_total", decimal_sep=decimal_sep),
            currency=currency,
            invoice_id=invoice_id,
        )


@dataclass(frozen=True)
class EquationCheck:
    """Result of evaluating a single invoice arithmetic equation."""

    check_id: str
    kind: str
    expression: str
    cells: tuple[str, ...]
    expected: Decimal
    actual: Decimal
    delta: Decimal
    passed: bool

    def __post_init__(self) -> None:
        require_decimal(self.expected, name="expected")
        require_decimal(self.actual, name="actual")
        require_decimal(self.delta, name="delta")

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable dictionary with exact string decimals."""
        return {
            "check_id": self.check_id,
            "kind": self.kind,
            "expression": self.expression,
            "cells": list(self.cells),
            "expected": str(self.expected),
            "actual": str(self.actual),
            "delta": str(self.delta),
            "passed": self.passed,
        }


@dataclass(frozen=True)
class CellVerdict:
    """Arithmetic verification verdict for one numeric cell in an invoice table."""

    cell_id: str
    value: Decimal
    status: CellStatus
    confirmed_by: tuple[str, ...]
    failed_in: tuple[str, ...]

    def __post_init__(self) -> None:
        require_decimal(self.value, name="value")

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable dictionary with exact string decimals."""
        return {
            "cell_id": self.cell_id,
            "value": str(self.value),
            "status": self.status.value,
            "confirmed_by": list(self.confirmed_by),
            "failed_in": list(self.failed_in),
        }


@dataclass(frozen=True)
class CheckReport:
    """Full arithmetic check report containing per-equation and per-cell verdicts."""

    checks: tuple[EquationCheck, ...]
    cells: tuple[CellVerdict, ...]
    tolerance: Decimal
    quantum: Decimal
    invoice_id: str | None = None
    currency: str | None = None

    def __post_init__(self) -> None:
        require_decimal(self.tolerance, name="tolerance")
        require_decimal(self.quantum, name="quantum")

    @property
    def ok(self) -> bool:
        """Return ``True`` when every executed equation passed (zero mismatches)."""
        return all(check.passed for check in self.checks)

    @property
    def passed_checks(self) -> tuple[EquationCheck, ...]:
        """All equations that passed within tolerance."""
        return tuple(check for check in self.checks if check.passed)

    @property
    def failed_checks(self) -> tuple[EquationCheck, ...]:
        """All equations that failed tolerance."""
        return tuple(check for check in self.checks if not check.passed)

    @property
    def confirmed_cells(self) -> tuple[CellVerdict, ...]:
        """All numeric cells classified as :attr:`CellStatus.CONFIRMED`."""
        return tuple(cell for cell in self.cells if cell.status is CellStatus.CONFIRMED)

    @property
    def mismatched_cells(self) -> tuple[CellVerdict, ...]:
        """All numeric cells classified as :attr:`CellStatus.MISMATCH`."""
        return tuple(cell for cell in self.cells if cell.status is CellStatus.MISMATCH)

    @property
    def unchecked_cells(self) -> tuple[CellVerdict, ...]:
        """All numeric cells classified as :attr:`CellStatus.UNCHECKED`."""
        return tuple(cell for cell in self.cells if cell.status is CellStatus.UNCHECKED)

    def cell(self, cell_id: str) -> CellVerdict:
        """Look up a :class:`CellVerdict` by *cell_id*."""
        for verdict in self.cells:
            if verdict.cell_id == cell_id:
                return verdict
        raise KeyError(f"Unknown cell_id: {cell_id!r}")

    def check(self, check_id: str) -> EquationCheck:
        """Look up an :class:`EquationCheck` by *check_id*."""
        for item in self.checks:
            if item.check_id == check_id:
                return item
        raise KeyError(f"Unknown check_id: {check_id!r}")

    def to_dict(self) -> dict[str, Any]:
        """Serialize the report to a JSON-compatible dictionary."""
        result: dict[str, Any] = {
            "ok": self.ok,
            "tolerance": str(self.tolerance),
            "quantum": str(self.quantum),
            "summary": {
                "checks_total": len(self.checks),
                "checks_passed": len(self.passed_checks),
                "checks_failed": len(self.failed_checks),
                "cells_confirmed": len(self.confirmed_cells),
                "cells_mismatch": len(self.mismatched_cells),
                "cells_unchecked": len(self.unchecked_cells),
            },
            "checks": [check.to_dict() for check in self.checks],
            "cells": [cell.to_dict() for cell in self.cells],
        }
        if self.invoice_id is not None:
            result["invoice_id"] = self.invoice_id
        if self.currency is not None:
            result["currency"] = self.currency
        return result


def loads_invoice_json(
    text: str,
    *,
    decimal_sep: DecimalSep = "auto",
) -> InvoiceTable:
    """Parse a JSON string into an :class:`InvoiceTable` without using binary floats."""
    raw = json.loads(
        text,
        parse_float=Decimal,
        parse_constant=_reject_json_constant,
    )
    if not isinstance(raw, Mapping):
        raise ValueError(f"Expected top-level JSON object, got {type(raw).__name__}")
    return InvoiceTable.from_dict(raw, decimal_sep=decimal_sep)


def load_invoice_json(
    path: Path | str,
    *,
    decimal_sep: DecimalSep = "auto",
) -> InvoiceTable:
    """Load an :class:`InvoiceTable` from a UTF-8 JSON file without using binary floats."""
    text = Path(path).read_text(encoding="utf-8")
    return loads_invoice_json(text, decimal_sep=decimal_sep)


def load_lines_csv(
    source: Path | str | TextIO,
    *,
    decimal_sep: DecimalSep = "auto",
) -> tuple[LineItem, ...]:
    """Load :class:`LineItem` rows from a CSV file path or text stream.

    Recognized column headers: ``quantity``, ``unit_price``, ``line_total``,
    ``discount_amount``, ``discount_percent``, and ``description``.
    """
    if isinstance(source, Path | str):
        with Path(source).open("r", encoding="utf-8-sig", newline="") as handle:
            return load_lines_csv(handle, decimal_sep=decimal_sep)

    reader = csv.DictReader(source)
    if reader.fieldnames is None:
        return ()
    rows: list[LineItem] = []
    for raw_row in reader:
        normalized = {
            key.strip(): val for key, val in raw_row.items() if key is not None and key.strip()
        }
        rows.append(LineItem.from_dict(normalized, decimal_sep=decimal_sep))
    return tuple(rows)
