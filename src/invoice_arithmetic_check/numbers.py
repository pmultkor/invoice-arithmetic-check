"""Strict Decimal parsing for invoice numbers in US, European, and currency formats."""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation
from typing import Literal

DecimalSep = Literal["auto", ".", ","]

_CURRENCY_SYMBOLS = frozenset("€$£¥₹₽₩₺₴₪₫₱฿")

_CURRENCY_CODES = frozenset(
    {
        "AED",
        "AUD",
        "BGN",
        "BRL",
        "CAD",
        "CHF",
        "CNY",
        "CZK",
        "DKK",
        "EUR",
        "GBP",
        "HKD",
        "HUF",
        "ILS",
        "INR",
        "JPY",
        "KRW",
        "MXN",
        "NOK",
        "NZD",
        "PLN",
        "RON",
        "SAR",
        "SEK",
        "SGD",
        "TRY",
        "USD",
        "ZAR",
    }
)

_UNICODE_SPACES = str.maketrans(
    {
        "\u00a0": " ",
        "\u2009": " ",
        "\u202f": " ",
        "\u2212": "-",
        "\u2013": "-",
        "\u2014": "-",
    }
)

_ALLOWED_BODY_RE = re.compile(r"^[0-9., '\u2019]+$")
_DIGITS_RE = re.compile(r"^\d+$")
_OPT_DIGITS_RE = re.compile(r"^\d*$")
_AUTO_THOUSANDS_INT_RE = re.compile(r"^[1-9]\d{0,2}$")
_LEADING_ISO_RE = re.compile(r"^([A-Z]{3})(?:\s+|(?=[+\-0-9.,]))")
_TRAILING_ISO_RE = re.compile(r"(?:\s+|(?<=[0-9.,+\-]))([A-Z]{3})$")


def require_decimal(value: object, *, name: str = "value") -> Decimal:
    """Validate that *value* is a finite :class:`~decimal.Decimal`.

    Rejects ``float``, ``bool``, ``int``, ``str``, and non-finite ``Decimal`` values.
    """
    if isinstance(value, bool):
        raise TypeError(f"{name} must be a Decimal, not bool")
    if isinstance(value, float):
        raise TypeError(
            f"{name} must be a Decimal, not float; pass Decimal or parse_decimal() "
            "to avoid binary floating-point rounding errors"
        )
    if not isinstance(value, Decimal):
        raise TypeError(f"{name} must be a Decimal, got {type(value).__name__}")
    if not value.is_finite():
        raise ValueError(f"{name} must be a finite Decimal, got {value!r}")
    return value


def parse_decimal(
    value: Decimal | int | str,
    *,
    decimal_sep: DecimalSep = "auto",
) -> Decimal:
    """Parse a ``Decimal``, ``int``, or formatted numeric string into a finite ``Decimal``.

    Strictly rejects ``float`` and ``bool`` with :class:`TypeError` so binary
    floating-point inaccuracies cannot enter invoice arithmetic.

    Supported string formats include:
    - US / international formatting: ``"1,234.56"``, ``"-9.13"``, ``"$1,200.00"``
    - European formatting: ``"1.234,56"``, ``"€ 516,00"``, ``"1 234,56 EUR"``
    - Swiss formatting: ``"CHF 1'234.50"``
    - Accounting negatives and trailing minus: ``"(123.45)"``, ``"123,45-"``
    - Percentage rates: ``"19%"`` and ``"7,7 %"`` parse to ``Decimal("19")`` and
      ``Decimal("7.7")`` (percentage points).

    When *decimal_sep* is ``"auto"``, a single comma followed by exactly three digits
    with a non-zero 1-3 digit prefix (e.g. ``"1,234"``) is parsed as a US thousands
    separator, while a single dot (e.g. ``"1.235"``) is parsed as a decimal point.
    Pass ``decimal_sep=","`` or ``decimal_sep="."`` to override for a known locale.
    """
    if decimal_sep not in ("auto", ".", ","):
        raise ValueError(f"decimal_sep must be 'auto', '.', or ',', got {decimal_sep!r}")

    if isinstance(value, bool):
        raise TypeError("bool values are not accepted; pass Decimal, int, or str")
    if isinstance(value, float):
        raise TypeError(
            "float values are not accepted; pass Decimal, int, or str "
            "to avoid binary floating-point errors"
        )
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ValueError(f"Non-finite Decimal is not allowed: {value!r}")
        return value
    if isinstance(value, int):
        return Decimal(value)
    if not isinstance(value, str):
        raise TypeError(f"Expected Decimal, int, or str, got {type(value).__name__}")

    return _parse_decimal_string(value, decimal_sep)


def _strip_leading_currency(text: str) -> tuple[str, bool]:
    if not text:
        return text, False
    if text[0] in _CURRENCY_SYMBOLS:
        return text[1:].lstrip(), True
    match = _LEADING_ISO_RE.match(text)
    if match and match.group(1) in _CURRENCY_CODES:
        return text[match.end() :].lstrip(), True
    return text, False


def _strip_trailing_currency(text: str) -> tuple[str, bool]:
    if not text:
        return text, False
    if text[-1] in _CURRENCY_SYMBOLS:
        return text[:-1].rstrip(), True
    match = _TRAILING_ISO_RE.search(text)
    if match and match.group(1) in _CURRENCY_CODES:
        return text[: match.start()].rstrip(), True
    return text, False


def _strip_grouped_int(int_part: str, sep: str, raw: str) -> str:
    pattern = rf"^[1-9]\d{{0,2}}(?:{re.escape(sep)}\d{{3}})+$"
    if not re.fullmatch(pattern, int_part):
        raise ValueError(f"Invalid thousands grouping in {raw!r}")
    return int_part.replace(sep, "")


def _normalize_numeric_body(body: str, decimal_sep: DecimalSep, raw: str) -> str:
    if not _ALLOWED_BODY_RE.fullmatch(body):
        raise ValueError(f"Cannot parse decimal value: {raw!r}")

    body = body.replace("\u2019", "'")
    has_space = " " in body
    has_apos = "'" in body

    if has_space and has_apos:
        raise ValueError(f"Mixed thousands separators in {raw!r}")

    if has_space or has_apos:
        group_sep = "'" if has_apos else " "
        if "." in body and "," in body:
            raise ValueError(f"Ambiguous separators in {raw!r}")
        if "." in body:
            if decimal_sep == "," or body.count(".") != 1:
                raise ValueError(f"Invalid decimal separator in {raw!r}")
            int_part, frac_part = body.split(".")
            if not _DIGITS_RE.fullmatch(frac_part):
                raise ValueError(f"Invalid fractional digits in {raw!r}")
            digits = _strip_grouped_int(int_part, group_sep, raw)
            return f"{digits}.{frac_part}"
        if "," in body:
            if decimal_sep == "." or body.count(",") != 1:
                raise ValueError(f"Invalid decimal separator in {raw!r}")
            int_part, frac_part = body.split(",")
            if not _DIGITS_RE.fullmatch(frac_part):
                raise ValueError(f"Invalid fractional digits in {raw!r}")
            digits = _strip_grouped_int(int_part, group_sep, raw)
            return f"{digits}.{frac_part}"
        return _strip_grouped_int(body, group_sep, raw)

    dots = body.count(".")
    commas = body.count(",")

    if dots == 0 and commas == 0:
        if not _DIGITS_RE.fullmatch(body):
            raise ValueError(f"Cannot parse decimal value: {raw!r}")
        return body

    if dots > 0 and commas > 0:
        if body.rfind(".") > body.rfind(","):
            if decimal_sep == "," or dots != 1:
                raise ValueError(f"Invalid decimal separator in {raw!r}")
            int_part, frac_part = body.split(".")
            if "," in frac_part or not _DIGITS_RE.fullmatch(frac_part):
                raise ValueError(f"Invalid fractional digits in {raw!r}")
            digits = _strip_grouped_int(int_part, ",", raw)
            return f"{digits}.{frac_part}"

        if decimal_sep == "." or commas != 1:
            raise ValueError(f"Invalid decimal separator in {raw!r}")
        int_part, frac_part = body.split(",")
        if "." in frac_part or not _DIGITS_RE.fullmatch(frac_part):
            raise ValueError(f"Invalid fractional digits in {raw!r}")
        digits = _strip_grouped_int(int_part, ".", raw)
        return f"{digits}.{frac_part}"

    if dots > 0:
        if dots > 1:
            if decimal_sep == ".":
                raise ValueError(f"Multiple decimal points in {raw!r}")
            return _strip_grouped_int(body, ".", raw)
        if decimal_sep == ",":
            return _strip_grouped_int(body, ".", raw)
        int_part, frac_part = body.split(".")
        if not _OPT_DIGITS_RE.fullmatch(int_part) or not _DIGITS_RE.fullmatch(frac_part):
            raise ValueError(f"Invalid decimal format in {raw!r}")
        return f"{int_part or '0'}.{frac_part}"

    # Only commas are present.
    if commas > 1:
        if decimal_sep == ",":
            raise ValueError(f"Multiple decimal commas in {raw!r}")
        return _strip_grouped_int(body, ",", raw)

    int_part, frac_part = body.split(",")
    if decimal_sep == ".":
        return _strip_grouped_int(body, ",", raw)
    if decimal_sep == ",":
        if not _OPT_DIGITS_RE.fullmatch(int_part) or not _DIGITS_RE.fullmatch(frac_part):
            raise ValueError(f"Invalid decimal format in {raw!r}")
        return f"{int_part or '0'}.{frac_part}"

    # Auto mode with a single comma.
    if len(frac_part) == 3 and _AUTO_THOUSANDS_INT_RE.fullmatch(int_part):
        return f"{int_part}{frac_part}"
    if not _OPT_DIGITS_RE.fullmatch(int_part) or not _DIGITS_RE.fullmatch(frac_part):
        raise ValueError(f"Invalid decimal format in {raw!r}")
    return f"{int_part or '0'}.{frac_part}"


def _parse_decimal_string(raw: str, decimal_sep: DecimalSep) -> Decimal:
    text = raw.translate(_UNICODE_SPACES).strip()
    if not text:
        raise ValueError(f"Cannot parse empty string as Decimal: {raw!r}")

    negative_parens = False
    if text.startswith("(") and text.endswith(")"):
        negative_parens = True
        text = text[1:-1].strip()
        if not text or "(" in text or ")" in text:
            raise ValueError(f"Invalid parenthesized amount: {raw!r}")

    sign: str | None = None
    if text and text[0] in "+-":
        sign = text[0]
        text = text[1:].lstrip()

    text, has_leading_currency = _strip_leading_currency(text)

    if sign is None and text and text[0] in "+-":
        sign = text[0]
        text = text[1:].lstrip()

    has_percent = False
    if text.endswith("%"):
        has_percent = True
        text = text[:-1].rstrip()

    if sign is None and text and text[-1] in "+-":
        sign = text[-1]
        text = text[:-1].rstrip()

    text, has_trailing_currency = _strip_trailing_currency(text)

    if sign is None and text and text[-1] in "+-":
        sign = text[-1]
        text = text[:-1].rstrip()

    if has_leading_currency and has_trailing_currency:
        raise ValueError(f"Multiple currency indicators in {raw!r}")
    if has_percent and (has_leading_currency or has_trailing_currency):
        raise ValueError(f"Cannot combine currency symbol and percent sign in {raw!r}")
    if negative_parens:
        if sign is not None:
            raise ValueError(f"Cannot combine parentheses with explicit sign in {raw!r}")
        sign = "-"

    if not text:
        raise ValueError(f"No numeric digits found in {raw!r}")

    normalized = _normalize_numeric_body(text, decimal_sep, raw)
    if sign == "-":
        normalized = f"-{normalized}"

    try:
        result = Decimal(normalized)
    except InvalidOperation as exc:
        raise ValueError(f"Cannot parse decimal value: {raw!r}") from exc

    if not result.is_finite():
        raise ValueError(f"Non-finite decimal value: {raw!r}")
    return result
