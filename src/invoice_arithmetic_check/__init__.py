"""Verify invoice table arithmetic with Decimal and classify every numeric cell."""

from .checker import check_invoice
from .model import (
    CellStatus,
    CellVerdict,
    CheckReport,
    EquationCheck,
    InvoiceTable,
    LineItem,
    Subtotal,
    TaxBreakdown,
    load_invoice_json,
    load_lines_csv,
    loads_invoice_json,
)
from .numbers import DecimalSep, parse_decimal

__version__ = "0.1.1"

__all__ = [
    "CellStatus",
    "CellVerdict",
    "CheckReport",
    "DecimalSep",
    "EquationCheck",
    "InvoiceTable",
    "LineItem",
    "Subtotal",
    "TaxBreakdown",
    "__version__",
    "check_invoice",
    "load_invoice_json",
    "load_lines_csv",
    "loads_invoice_json",
    "parse_decimal",
]
