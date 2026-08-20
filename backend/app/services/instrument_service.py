"""Instrument resolution (README 6.1 STEP 1).

Match order is ISIN -> scheme_code -> symbol+name. Nothing else. When no key
matches we create a **provisional** instrument with ``is_unmapped = True`` and
``asset_class = unclassified`` -- README section 17 is explicit that an unknown
instrument must never be silently classified as equity.
"""
from __future__ import annotations

from typing import Any, Iterable
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import AssetClass, InstrumentType
from app.models.instrument import Instrument

__all__ = ["resolve", "resolve_many", "MatchResult", "enrich"]


class MatchResult:
    """How an instrument was resolved, so the ingestion report can say so."""

    __slots__ = ("instrument", "matched_on", "created")

    def __init__(self, instrument: Instrument, matched_on: str, created: bool) -> None:
        self.instrument = instrument
        self.matched_on = matched_on
        self.created = created

    def as_dict(self) -> dict[str, Any]:
        return {
            "instrument_id": str(self.instrument.id),
            "name": self.instrument.name,
            "isin": self.instrument.isin,
            "matched_on": self.matched_on,
            "created": self.created,
            "is_unmapped": self.instrument.is_unmapped,
        }


def _clean(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


async def _by_isin(db: AsyncSession, isin: str) -> Instrument | None:
    stmt = select(Instrument).where(func.upper(Instrument.isin) == isin.upper()).limit(1)
    return (await db.execute(stmt)).scalar_one_or_none()


async def _by_scheme_code(db: AsyncSession, scheme_code: str) -> Instrument | None:
    stmt = select(Instrument).where(Instrument.scheme_code == scheme_code).limit(1)
    return (await db.execute(stmt)).scalar_one_or_none()


async def _by_symbol_and_name(
    db: AsyncSession, symbol: str | None, name: str | None
) -> Instrument | None:
    if not symbol and not name:
        return None
    clauses = []
    if symbol:
        clauses.append(func.upper(Instrument.symbol) == symbol.upper())
    if name:
        clauses.append(func.lower(Instrument.name) == name.lower())
    if not clauses:
        return None
    # Require both when both were supplied, so "HDFC Bank" never grabs a fund.
    stmt = select(Instrument)
    if symbol and name:
        stmt = stmt.where(*clauses)
    else:
        stmt = stmt.where(or_(*clauses))
    return (await db.execute(stmt.limit(1))).scalar_one_or_none()


def enrich(instrument: Instrument, row: dict[str, Any]) -> bool:
    """Fill blanks on a matched instrument from the file; never overwrite.

    Master data wins over an uploaded CAS -- an advisor's spreadsheet should not
    be able to silently reclassify a security the admin has curated.
    """
    changed = False
    for column, key in (
        ("sub_category", "sub_category"),
        ("sector", "sector"),
        ("industry", "industry"),
        ("amc_or_issuer", "amc_or_issuer"),
        ("benchmark_name", "benchmark_name"),
        ("scheme_code", "scheme_code"),
        ("symbol", "symbol"),
        ("isin", "isin"),
    ):
        incoming = _clean(row.get(key))
        if incoming and not getattr(instrument, column, None):
            setattr(instrument, column, incoming)
            changed = True
    return changed


async def resolve(db: AsyncSession, row: dict[str, Any]) -> MatchResult:
    """Resolve one parsed row to an instrument, creating a provisional if needed."""
    isin = _clean(row.get("isin"))
    scheme_code = _clean(row.get("scheme_code"))
    symbol = _clean(row.get("symbol"))
    name = _clean(row.get("name"))

    if isin:
        found = await _by_isin(db, isin)
        if found is not None:
            enrich(found, row)
            return MatchResult(found, "isin", False)
    if scheme_code:
        found = await _by_scheme_code(db, scheme_code)
        if found is not None:
            enrich(found, row)
            return MatchResult(found, "scheme_code", False)
    found = await _by_symbol_and_name(db, symbol, name)
    if found is not None:
        enrich(found, row)
        return MatchResult(found, "symbol_name", False)
    return await _create_provisional(db, row)


async def _create_provisional(db: AsyncSession, row: dict[str, Any]) -> MatchResult:
    """No match: a provisional row, explicitly flagged, never guessed into equity."""
    isin = _clean(row.get("isin"))
    scheme_code = _clean(row.get("scheme_code"))
    symbol = _clean(row.get("symbol"))
    name = _clean(row.get("name"))
    declared_type = _clean(row.get("instrument_type"))
    declared_class = _clean(row.get("asset_class"))
    try:
        instrument_type = InstrumentType(declared_type) if declared_type else None
    except ValueError:
        instrument_type = None
    try:
        asset_class = AssetClass(declared_class) if declared_class else None
    except ValueError:
        asset_class = None

    unmapped = instrument_type is None or asset_class is None
    # ``instruments.instrument_type`` is NOT NULL and the enum has no "unknown"
    # member, so an undeclared row gets a structural placeholder chosen by key
    # shape (a scheme code means a fund). That placeholder is inert: because
    # ``is_unmapped`` is set, ``taxonomy.resolve_asset_class`` short-circuits to
    # ``Unclassified`` and no rule can read it as equity exposure.
    placeholder_type = InstrumentType.MUTUAL_FUND if scheme_code else InstrumentType.EQUITY
    instrument = Instrument(
        isin=isin,
        scheme_code=scheme_code,
        symbol=symbol,
        name=name or isin or scheme_code or symbol or "Unknown instrument",
        instrument_type=instrument_type or placeholder_type,
        asset_class=asset_class or AssetClass.UNCLASSIFIED,
        sub_category=_clean(row.get("sub_category")),
        sector=_clean(row.get("sector")),
        industry=_clean(row.get("industry")),
        amc_or_issuer=_clean(row.get("amc_or_issuer")),
        benchmark_name=_clean(row.get("benchmark_name")),
        currency="INR",
        is_unmapped=unmapped,
        is_active=True,
    )
    db.add(instrument)
    await db.flush()
    return MatchResult(instrument, "created", True)


class InstrumentIndex:
    """Every candidate instrument for one file, keyed the three ways we match.

    Resolving row by row costs three round trips per holding; a 200-line CAS
    would be 600 queries against a remote Postgres. One prefetch collapses that
    to a single query, and the same precedence still applies in memory.
    """

    __slots__ = ("by_isin", "by_scheme_code", "by_symbol", "by_name")

    def __init__(self) -> None:
        self.by_isin: dict[str, Instrument] = {}
        self.by_scheme_code: dict[str, Instrument] = {}
        self.by_symbol: dict[str, Instrument] = {}
        self.by_name: dict[str, Instrument] = {}

    def add(self, instrument: Instrument) -> None:
        if instrument.isin:
            self.by_isin.setdefault(instrument.isin.upper(), instrument)
        if instrument.scheme_code:
            self.by_scheme_code.setdefault(instrument.scheme_code, instrument)
        if instrument.symbol:
            self.by_symbol.setdefault(instrument.symbol.upper(), instrument)
        if instrument.name:
            self.by_name.setdefault(instrument.name.lower(), instrument)

    def lookup(self, row: dict[str, Any]) -> tuple[Instrument | None, str]:
        isin = _clean(row.get("isin"))
        if isin and (found := self.by_isin.get(isin.upper())):
            return found, "isin"
        scheme_code = _clean(row.get("scheme_code"))
        if scheme_code and (found := self.by_scheme_code.get(scheme_code)):
            return found, "scheme_code"
        symbol = _clean(row.get("symbol"))
        name = _clean(row.get("name"))
        if symbol and name:
            # Both supplied: require both, so "HDFC Bank" never grabs a fund.
            found = self.by_symbol.get(symbol.upper())
            if found is not None and (found.name or "").lower() == name.lower():
                return found, "symbol_name"
            return None, ""
        if symbol and (found := self.by_symbol.get(symbol.upper())):
            return found, "symbol_name"
        if name and (found := self.by_name.get(name.lower())):
            return found, "symbol_name"
        return None, ""


async def build_index(
    db: AsyncSession, rows: Iterable[dict[str, Any]]
) -> InstrumentIndex:
    isins, scheme_codes, symbols, names = set(), set(), set(), set()
    for row in rows:
        if value := _clean(row.get("isin")):
            isins.add(value.upper())
        if value := _clean(row.get("scheme_code")):
            scheme_codes.add(value)
        if value := _clean(row.get("symbol")):
            symbols.add(value.upper())
        if value := _clean(row.get("name")):
            names.add(value.lower())

    index = InstrumentIndex()
    clauses = []
    if isins:
        clauses.append(func.upper(Instrument.isin).in_(sorted(isins)))
    if scheme_codes:
        clauses.append(Instrument.scheme_code.in_(sorted(scheme_codes)))
    if symbols:
        clauses.append(func.upper(Instrument.symbol).in_(sorted(symbols)))
    if names:
        clauses.append(func.lower(Instrument.name).in_(sorted(names)))
    if not clauses:
        return index

    result = await db.execute(select(Instrument).where(or_(*clauses)))
    for instrument in result.scalars().unique().all():
        index.add(instrument)
    return index


async def resolve_with_index(
    db: AsyncSession, row: dict[str, Any], index: InstrumentIndex
) -> MatchResult:
    """One row against a prefetched index; creates a provisional on a miss."""
    found, matched_on = index.lookup(row)
    if found is not None:
        enrich(found, row)
        index.add(found)
        return MatchResult(found, matched_on, False)
    match = await _create_provisional(db, row)
    index.add(match.instrument)
    return match


async def resolve_many(
    db: AsyncSession, rows: Iterable[dict[str, Any]]
) -> list[MatchResult]:
    rows = list(rows)
    index = await build_index(db, rows)
    return [await resolve_with_index(db, row, index) for row in rows]


async def get_many(db: AsyncSession, instrument_ids: list[UUID]) -> dict[UUID, Instrument]:
    if not instrument_ids:
        return {}
    stmt = select(Instrument).where(Instrument.id.in_(instrument_ids))
    return {i.id: i for i in (await db.execute(stmt)).scalars().all()}
