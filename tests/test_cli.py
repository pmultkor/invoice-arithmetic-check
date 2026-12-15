"""Tests for the invoice-arithmetic-check CLI."""

from __future__ import annotations

import io
import json
from pathlib import Path

import pytest

from invoice_arithmetic_check.cli import main

EXAMPLES_DIR = Path(__file__).resolve().parent.parent / "examples"


def test_cli_valid_invoice_returns_zero(capsys: pytest.CaptureFixture[str]) -> None:
    rc = main([str(EXAMPLES_DIR / "valid_invoice.json")])
    captured = capsys.readouterr()

    assert rc == 0
    assert "Result: OK" in captured.out
    assert "0 MISMATCH, 0 UNCHECKED" in captured.out
    assert captured.err == ""


def test_cli_ocr_decimal_bug_returns_one_text(capsys: pytest.CaptureFixture[str]) -> None:
    rc = main([str(EXAMPLES_DIR / "ocr_decimal_bug.json"), "--format", "text"])
    captured = capsys.readouterr()

    assert rc == 1
    assert "Result: MISMATCH" in captured.out
    assert "[FAIL] line[2]" in captured.out
    assert "delta -903.87" in captured.out
    assert "MISMATCH   line[2].unit_price" in captured.out


def test_cli_ocr_decimal_bug_returns_one_json(capsys: pytest.CaptureFixture[str]) -> None:
    rc = main([str(EXAMPLES_DIR / "ocr_decimal_bug.json"), "--format", "json"])
    captured = capsys.readouterr()

    assert rc == 1
    payload = json.loads(captured.out)
    assert payload["ok"] is False
    assert payload["summary"]["checks_failed"] == 1
    assert payload["summary"]["checks_passed"] == 7
    cells = {cell["cell_id"]: cell for cell in payload["cells"]}
    assert cells["line[2].unit_price"]["status"] == "MISMATCH"
    assert cells["line[2].unit_price"]["value"] == "913"
    assert cells["net_total"]["status"] == "CONFIRMED"


def test_cli_custom_tolerance_flag(capsys: pytest.CaptureFixture[str]) -> None:
    rc_default = main([str(EXAMPLES_DIR / "rounding_edge.json")])
    assert rc_default == 0
    capsys.readouterr()

    rc_strict = main([str(EXAMPLES_DIR / "rounding_edge.json"), "--tolerance", "0.00"])
    captured = capsys.readouterr()
    assert rc_strict == 1
    assert "[FAIL] line[1]" in captured.out


def test_cli_reads_stdin_and_handles_bare_json_numbers(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    raw = json.dumps(
        {
            "lines": [{"quantity": 3, "unit_price": 0.1, "line_total": 0.3}],
            "net_total": 0.3,
        }
    )
    monkeypatch.setattr("sys.stdin", io.StringIO(raw))
    rc = main(["-", "--format", "json", "--tolerance", "0.00"])
    captured = capsys.readouterr()

    assert rc == 0
    payload = json.loads(captured.out)
    assert payload["ok"] is True


def test_cli_invalid_file_and_json_return_two(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    rc_missing = main([str(tmp_path / "missing.json")])
    assert rc_missing == 2
    assert "error:" in capsys.readouterr().err

    bad_json = tmp_path / "bad.json"
    bad_json.write_text("{not valid json", encoding="utf-8")
    rc_bad = main([str(bad_json)])
    assert rc_bad == 2
    assert "error:" in capsys.readouterr().err
