"""Tests for strict Decimal parsing in invoice_arithmetic_check.numbers."""

from __future__ import annotations

from decimal import Decimal

import pytest

from invoice_arithmetic_check import parse_decimal


class TestParseDecimalTypes:
    def test_accepts_decimal_and_int(self) -> None:
        assert parse_decimal(Decimal("12.34")) == Decimal("12.34")
        assert parse_decimal(0) == Decimal("0")
        assert parse_decimal(-42) == Decimal("-42")

    @pytest.mark.parametrize("bad_value", [0.1, 9.13, -0.0, float("inf"), float("nan")])
    def test_rejects_float(self, bad_value: float) -> None:
        with pytest.raises(TypeError, match="float"):
            parse_decimal(bad_value)  # type: ignore[arg-type]

    @pytest.mark.parametrize("bad_value", [True, False])
    def test_rejects_bool(self, bad_value: bool) -> None:
        with pytest.raises(TypeError, match="bool"):
            parse_decimal(bad_value)

    def test_rejects_none_and_other_objects(self) -> None:
        with pytest.raises(TypeError):
            parse_decimal(None)  # type: ignore[arg-type]
        with pytest.raises(TypeError):
            parse_decimal(["10"])  # type: ignore[arg-type]

    @pytest.mark.parametrize("bad_decimal", [Decimal("NaN"), Decimal("Infinity"), Decimal("-Inf")])
    def test_rejects_non_finite_decimal(self, bad_decimal: Decimal) -> None:
        with pytest.raises(ValueError, match="Non-finite"):
            parse_decimal(bad_decimal)


class TestParseDecimalFormats:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("0", Decimal("0")),
            ("516", Decimal("516")),
            ("-9.13", Decimal("-9.13")),
            ("+9.13", Decimal("9.13")),
            (".50", Decimal("0.50")),
            ("1,234.56", Decimal("1234.56")),
            ("1,234,567.89", Decimal("1234567.89")),
            ("1,234,567", Decimal("1234567")),
            ("1,234", Decimal("1234")),
            ("1.235", Decimal("1.235")),
            ("1.234,56", Decimal("1234.56")),
            ("1.234.567,89", Decimal("1234567.89")),
            ("1.234.567", Decimal("1234567")),
            ("516,00", Decimal("516.00")),
            ("0,125", Decimal("0.125")),
            ("1234,567", Decimal("1234.567")),
            ("€ 516,00", Decimal("516.00")),
            ("516,00 €", Decimal("516.00")),
            ("-€ 516,00", Decimal("-516.00")),
            ("€ -516,00", Decimal("-516.00")),
            ("EUR 1.234,56", Decimal("1234.56")),
            ("1.234,56 EUR", Decimal("1234.56")),
            ("$1,234.56", Decimal("1234.56")),
            ("USD 1,234.56", Decimal("1234.56")),
            ("CHF 1'234.50", Decimal("1234.50")),
            ("1\u2019234,50", Decimal("1234.50")),
            ("1 234,56", Decimal("1234.56")),
            ("1\u00a0234,56 €", Decimal("1234.56")),
            ("1 234.56", Decimal("1234.56")),
            ("\u221242.50", Decimal("-42.50")),
            ("(123.45)", Decimal("-123.45")),
            ("($1,234.56)", Decimal("-1234.56")),
            ("(€ 516,00)", Decimal("-516.00")),
            ("123,45-", Decimal("-123.45")),
            ("123,45- €", Decimal("-123.45")),
            ("19%", Decimal("19")),
            ("7,7 %", Decimal("7.7")),
            ("-10%", Decimal("-10")),
        ],
    )
    def test_valid_formatted_strings(self, raw: str, expected: Decimal) -> None:
        assert parse_decimal(raw) == expected

    def test_explicit_decimal_separator_override(self) -> None:
        assert parse_decimal("1,234", decimal_sep=",") == Decimal("1.234")
        assert parse_decimal("1.234", decimal_sep=",") == Decimal("1234")
        assert parse_decimal("1,234", decimal_sep=".") == Decimal("1234")
        assert parse_decimal("1.234", decimal_sep=".") == Decimal("1.234")

    @pytest.mark.parametrize(
        "bad_str",
        [
            "",
            "   ",
            "abc",
            "EUR",
            "€",
            "-",
            ".",
            ",",
            "12.",
            "12,",
            "1e5",
            "NaN",
            "Infinity",
            "12 34",
            "1,23.45",
            "1.23,45",
            "1,2,3",
            "1.2.3",
            "0.000,50",
            "1'234 567",
            "€ 19%",
            "19%%",
            "(-12.34)",
            "-12.34-",
            "EUR 100 USD",
            "FOO 100.00",
        ],
    )
    def test_rejects_unparseable_strings(self, bad_str: str) -> None:
        with pytest.raises(ValueError):
            parse_decimal(bad_str)

    def test_rejects_invalid_decimal_sep_argument(self) -> None:
        with pytest.raises(ValueError, match="decimal_sep"):
            parse_decimal("10", decimal_sep=";")  # type: ignore[arg-type]

    def test_explicit_decimal_sep_conflicts(self) -> None:
        with pytest.raises(ValueError):
            parse_decimal("1.234,56", decimal_sep=".")
        with pytest.raises(ValueError):
            parse_decimal("1,234.56", decimal_sep=",")
        with pytest.raises(ValueError):
            parse_decimal("1.234.567", decimal_sep=".")
        with pytest.raises(ValueError):
            parse_decimal("1,234,567", decimal_sep=",")
