"""Indian-numbering money and percentage formatting."""
from __future__ import annotations

from decimal import Decimal, InvalidOperation

Numeric = int | float | Decimal | str | None

CRORE = Decimal("10000000")
LAKH = Decimal("100000")
THOUSAND = Decimal("1000")


def _dec(value: Numeric) -> Decimal:
    if value is None:
        return Decimal(0)
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return Decimal(0)


def format_indian_number(value: Numeric) -> str:
    """1234567 -> '12,34,567' (2-digit grouping after the first thousand)."""
    d = _dec(value).quantize(Decimal("1"))
    sign = "-" if d < 0 else ""
    digits = str(abs(d))
    if len(digits) <= 3:
        return f"{sign}{digits}"
    head, tail = digits[:-3], digits[-3:]
    parts = []
    while len(head) > 2:
        parts.insert(0, head[-2:])
        head = head[:-2]
    if head:
        parts.insert(0, head)
    return f"{sign}{','.join(parts)},{tail}"


def format_rupees(value: Numeric) -> str:
    """Exact rupee amount: 420000 -> the rupee glyph plus 4,20,000."""
    return f"₹{format_indian_number(value)}"


def format_compact_rupees(value: Numeric) -> str:
    """Headline amount: 420000 -> '4.2 L', 25000000 -> '2.5 Cr'."""
    d = _dec(value)
    sign = "-" if d < 0 else ""
    a = abs(d)
    if a >= CRORE:
        return f"{sign}₹{_trim(a / CRORE)} Cr"
    if a >= LAKH:
        return f"{sign}₹{_trim(a / LAKH)} L"
    if a >= THOUSAND:
        return f"{sign}₹{_trim(a / THOUSAND)} K"
    return f"{sign}₹{format_indian_number(a)}"


def _trim(d: Decimal) -> str:
    """One decimal place, but drop a trailing '.0'."""
    q = d.quantize(Decimal("0.1"))
    return str(q).rstrip("0").rstrip(".") if "." in str(q) else str(q)


def format_pct(value: Numeric, places: int = 1) -> str:
    exp = Decimal(1).scaleb(-places)
    return f"{_dec(value).quantize(exp)}%"


def format_pp(value: Numeric, places: int = 1) -> str:
    """Percentage-point delta: 12.0 -> '12.0 pp'."""
    exp = Decimal(1).scaleb(-places)
    return f"{_dec(value).quantize(exp)} pp"
