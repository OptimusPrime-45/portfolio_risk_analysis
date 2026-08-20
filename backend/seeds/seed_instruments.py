"""Seed the instruments master and the mutual-fund look-through table.

Two sources, both checked in so the demo is byte-identical across machines:

* every holdings row in ``data/synthetic/*.csv`` becomes an ``instruments`` row;
* ``data/synthetic/fund-lookthrough.csv`` becomes ``fund_holdings``, which is
  what powers ``FUND_OVERLAP`` and mutual-fund sector look-through.

Underlyings named only by the look-through file (TCS inside HDFC Top 100, ITC,
HUL, Kotak Bank, SBI, Jindal Steel) are created too, and each ``fund_holdings``
row is wired to its underlying instrument by id where one exists. Without that
link the overlap computation would fall back to name matching and two spellings
of the same company would read as two different holdings.

``validation-errors-demo.csv`` is deliberately **not** seeded. It exists to prove
that ingestion reports bad rows rather than dropping them, including creating a
provisional ``is_unmapped`` instrument for the unknown structured product - and
pre-seeding those instruments would rob that demo of its point.
"""
from __future__ import annotations

import asyncio
import csv
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any, Iterator

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import AssetClass, InstrumentType
from app.models.instrument import FundHolding, Instrument
from seeds import SYNTHETIC_DIR, dec, detail, seed_session, sid, step

__all__ = [
    "PORTFOLIO_FILES",
    "LOOKTHROUGH_FILE",
    "instrument_key",
    "read_holdings_csv",
    "seed_instruments",
    "main",
]

#: The five portfolio files. ``validation-errors-demo.csv`` is excluded on purpose.
PORTFOLIO_FILES: tuple[str, ...] = (
    "moderate-01-sector-concentration.csv",
    "moderate-02-idle-cash.csv",
    "conservative-01-allocation-mismatch.csv",
    "moderate-04-single-stock-dominance.csv",
    "aggressive-01-amc-and-overlap.csv",
)

LOOKTHROUGH_FILE = "fund-lookthrough.csv"


def instrument_key(isin: str | None, name: str) -> str:
    """Natural key: ISIN when the row has one, otherwise the instrument name.

    Cash lines carry no ISIN, and the same "Savings Account Balance" line appears
    in every demo file - keying on the name is what makes it one shared
    instrument rather than five.
    """
    return (isin or "").strip().upper() or name.strip().upper()


def _clean(value: Any) -> str | None:
    text = (str(value).strip() if value is not None else "")
    return text or None


def read_holdings_csv(path: Path) -> Iterator[dict[str, Any]]:
    """Rows of one holdings CSV, whitespace-trimmed, blanks as ``None``."""
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        for raw in csv.DictReader(handle):
            yield {key: _clean(value) for key, value in raw.items() if key}


def _parse_date(value: str | None) -> date | None:
    if not value:
        return None
    return datetime.strptime(value, "%Y-%m-%d").date()


# ---------------------------------------------------------------------------
# instruments
# ---------------------------------------------------------------------------
def _instrument_spec(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "isin": row.get("isin"),
        "scheme_code": row.get("scheme_code"),
        "symbol": row.get("symbol"),
        "name": row["name"],
        "instrument_type": InstrumentType(row["instrument_type"]),
        "asset_class": AssetClass(row["asset_class"]),
        "sub_category": row.get("sub_category"),
        "sector": row.get("sector"),
        "industry": row.get("industry"),
        "amc_or_issuer": row.get("amc_or_issuer"),
        "benchmark_name": row.get("benchmark_name"),
        "currency": "INR",
        "is_unmapped": False,
        "is_active": True,
    }


async def _upsert_instrument(
    db: AsyncSession, key: str, spec: dict[str, Any]
) -> tuple[Instrument, bool]:
    instrument_id = sid("instrument", key)
    instrument = await db.get(Instrument, instrument_id)
    if instrument is None and spec.get("isin"):
        instrument = (
            await db.execute(select(Instrument).where(Instrument.isin == spec["isin"]))
        ).scalars().first()
    if instrument is None:
        instrument = Instrument(id=instrument_id, **spec)
        db.add(instrument)
        return instrument, True
    for field, value in spec.items():
        if value is not None and getattr(instrument, field) != value:
            setattr(instrument, field, value)
    return instrument, False


async def seed_instruments(db: AsyncSession) -> dict[str, Instrument]:
    """Instruments master + ``fund_holdings``. Returns ``natural key -> instrument``."""
    step("Seeding instruments master and fund look-through")

    registry: dict[str, Instrument] = {}
    created = 0

    for filename in PORTFOLIO_FILES:
        path = SYNTHETIC_DIR / filename
        if not path.exists():
            raise FileNotFoundError(f"Synthetic data file missing: {path}")
        for row in read_holdings_csv(path):
            key = instrument_key(row.get("isin"), row["name"])
            if key in registry:
                continue
            instrument, is_new = await _upsert_instrument(db, key, _instrument_spec(row))
            registry[key] = instrument
            created += int(is_new)

    # Underlyings that only ever appear inside a fund.
    lookthrough_path = SYNTHETIC_DIR / LOOKTHROUGH_FILE
    if not lookthrough_path.exists():
        raise FileNotFoundError(f"Look-through file missing: {lookthrough_path}")
    lookthrough_rows = list(read_holdings_csv(lookthrough_path))

    for row in lookthrough_rows:
        key = instrument_key(row.get("underlying_isin"), row["underlying_name"])
        if key in registry:
            continue
        instrument, is_new = await _upsert_instrument(
            db,
            key,
            {
                "isin": row.get("underlying_isin"),
                "scheme_code": None,
                "symbol": None,
                "name": row["underlying_name"],
                "instrument_type": InstrumentType.EQUITY,
                "asset_class": AssetClass.EQUITY,
                "sub_category": None,
                "sector": row.get("sector"),
                "industry": None,
                "amc_or_issuer": None,
                "benchmark_name": None,
                "currency": "INR",
                "is_unmapped": False,
                "is_active": True,
            },
        )
        registry[key] = instrument
        created += int(is_new)

    await db.flush()
    detail(f"instruments: {len(registry)} total ({created} created this run)")

    # -- fund_holdings ------------------------------------------------------
    fund_rows = 0
    unmatched_funds: set[str] = set()
    for row in lookthrough_rows:
        fund_key = instrument_key(row.get("fund_isin"), row["fund_name"])
        fund = registry.get(fund_key)
        if fund is None:
            unmatched_funds.add(row["fund_name"])
            continue
        underlying_key = instrument_key(row.get("underlying_isin"), row["underlying_name"])
        underlying = registry.get(underlying_key)

        holding_id = sid("fund_holding", f"{fund_key}:{underlying_key}")
        holding = await db.get(FundHolding, holding_id)
        if holding is None:
            holding = FundHolding(
                id=holding_id,
                fund_instrument_id=fund.id,
                underlying_name=row["underlying_name"],
            )
            db.add(holding)
        holding.fund_instrument_id = fund.id
        holding.underlying_instrument_id = underlying.id if underlying is not None else None
        holding.underlying_name = row["underlying_name"]
        holding.underlying_isin = row.get("underlying_isin")
        holding.sector = row.get("sector")
        holding.weight_pct = dec(row["weight_pct"])
        holding.as_of_date = _parse_date(row["as_of_date"])
        fund_rows += 1

    await db.flush()
    funds = {instrument_key(r.get("fund_isin"), r["fund_name"]) for r in lookthrough_rows}
    detail(f"fund_holdings: {fund_rows} constituent rows across {len(funds)} funds")
    if unmatched_funds:
        detail(f"WARNING: look-through rows for unknown funds: {sorted(unmatched_funds)}")
    return registry


async def _main() -> None:
    async with seed_session() as db:
        await seed_instruments(db)


def main() -> None:
    asyncio.run(_main())


if __name__ == "__main__":
    sys.exit(main())
