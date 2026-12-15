"""Support running the CLI via ``python -m invoice_arithmetic_check``."""

from __future__ import annotations

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
