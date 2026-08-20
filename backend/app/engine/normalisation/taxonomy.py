"""Instrument taxonomy: instrument_type -> asset_class, scheme -> sub_category.

Pure lookup tables plus small resolvers. README section 17 is explicit that an
instrument we cannot map buckets as ``Unclassified`` and is *never* silently
classified as equity, so every resolver here fails into ``Unclassified`` rather
than into a default asset class.
"""
from __future__ import annotations

from app.core.constants import AssetClass, InstrumentType

__all__ = [
    "UNCLASSIFIED",
    "ASSET_CLASS_BY_INSTRUMENT_TYPE",
    "ASSET_CLASS_BY_SUB_CATEGORY",
    "LIQUID_SUB_CATEGORIES",
    "SUB_CATEGORY_ALIASES",
    "normalise_key",
    "resolve_asset_class",
    "resolve_sub_category",
    "resolve_sector",
    "resolve_amc",
    "is_cash_like",
    "is_fund_like",
]

UNCLASSIFIED = "Unclassified"


def normalise_key(value: str | None) -> str:
    """Lower-case, collapse separators: 'Large Cap' / 'large_cap' -> 'large cap'."""
    if not value:
        return ""
    cleaned = str(value).strip().lower().replace("_", " ").replace("-", " ")
    return " ".join(cleaned.split())


#: The coarse mapping README step 2 asks for.
ASSET_CLASS_BY_INSTRUMENT_TYPE: dict[InstrumentType, AssetClass] = {
    InstrumentType.EQUITY: AssetClass.EQUITY,
    InstrumentType.ETF: AssetClass.EQUITY,
    InstrumentType.BOND: AssetClass.DEBT,
    InstrumentType.FD: AssetClass.DEBT,
    InstrumentType.CASH: AssetClass.CASH,
    # mutual_fund is deliberately absent: the scheme sub-category decides.
}

#: Scheme sub-category -> asset class. Keys are ``normalise_key`` outputs.
ASSET_CLASS_BY_SUB_CATEGORY: dict[str, AssetClass] = {
    # Equity schemes
    "large cap": AssetClass.EQUITY,
    "mid cap": AssetClass.EQUITY,
    "small cap": AssetClass.EQUITY,
    "flexi cap": AssetClass.EQUITY,
    "multi cap": AssetClass.EQUITY,
    "large and mid cap": AssetClass.EQUITY,
    "focused": AssetClass.EQUITY,
    "value": AssetClass.EQUITY,
    "contra": AssetClass.EQUITY,
    "elss": AssetClass.EQUITY,
    "sectoral": AssetClass.EQUITY,
    "thematic": AssetClass.EQUITY,
    "index": AssetClass.EQUITY,
    "international": AssetClass.EQUITY,
    # Debt schemes
    "gilt": AssetClass.DEBT,
    "corporate bond": AssetClass.DEBT,
    "banking and psu": AssetClass.DEBT,
    "credit risk": AssetClass.DEBT,
    "short duration": AssetClass.DEBT,
    "medium duration": AssetClass.DEBT,
    "long duration": AssetClass.DEBT,
    "dynamic bond": AssetClass.DEBT,
    "floater": AssetClass.DEBT,
    "target maturity": AssetClass.DEBT,
    # Cash equivalents -- see LIQUID_SUB_CATEGORIES below
    "liquid": AssetClass.CASH,
    "liquid fund": AssetClass.CASH,
    "overnight": AssetClass.CASH,
    "money market": AssetClass.CASH,
    "ultra short duration": AssetClass.CASH,
    "arbitrage": AssetClass.CASH,
    # Hybrid
    "aggressive hybrid": AssetClass.HYBRID,
    "conservative hybrid": AssetClass.HYBRID,
    "balanced advantage": AssetClass.HYBRID,
    "dynamic asset allocation": AssetClass.HYBRID,
    "multi asset allocation": AssetClass.HYBRID,
    "equity savings": AssetClass.HYBRID,
    # Commodity / alternate
    "gold": AssetClass.COMMODITY,
    "gold etf": AssetClass.COMMODITY,
    "silver": AssetClass.COMMODITY,
    "reit": AssetClass.ALTERNATE,
    "invit": AssetClass.ALTERNATE,
    "aif": AssetClass.ALTERNATE,
    "pms": AssetClass.ALTERNATE,
}

#: Sub-categories that behave like cash for the IDLE_CASH rule.
#:
#: NOTE (resolved ambiguity): README's model-allocation table has a ``Cash`` band
#: and the IDLE_CASH rule counts "cash + liquid balance". Treating liquid and
#: overnight schemes as the ``cash`` asset class keeps those two consistent --
#: an advisor who parks ₹4L in a liquid fund sees it once, in cash, in both.
LIQUID_SUB_CATEGORIES: frozenset[str] = frozenset(
    {"liquid", "liquid fund", "overnight", "money market", "ultra short duration", "arbitrage"}
)

#: Free-text spellings we see in CAS files, mapped onto canonical sub-categories.
SUB_CATEGORY_ALIASES: dict[str, str] = {
    "largecap": "large cap",
    "midcap": "mid cap",
    "smallcap": "small cap",
    "flexicap": "flexi cap",
    "multicap": "multi cap",
    "liquid scheme": "liquid",
    "money mkt": "money market",
    "ultra short term": "ultra short duration",
    "tax saver": "elss",
    "equity linked savings scheme": "elss",
    "gilt fund": "gilt",
    "corporate bond fund": "corporate bond",
    "balanced": "aggressive hybrid",
}


def canonical_sub_category(raw: str | None) -> str:
    key = normalise_key(raw)
    return SUB_CATEGORY_ALIASES.get(key, key)


def resolve_asset_class(
    instrument_type: InstrumentType | str | None,
    sub_category: str | None = None,
    *,
    override: str | None = None,
    is_unmapped: bool = False,
    declared: AssetClass | str | None = None,
) -> str:
    """Best asset class for an instrument, ``Unclassified`` when unknowable.

    Precedence: per-holding override > sub-category map > instrument-type map >
    the asset class declared on the instrument master > ``Unclassified``.
    """
    if override:
        return normalise_key(override).replace(" ", "_") or AssetClass.UNCLASSIFIED.value
    if is_unmapped:
        return AssetClass.UNCLASSIFIED.value

    sub_key = canonical_sub_category(sub_category)
    if sub_key in ASSET_CLASS_BY_SUB_CATEGORY:
        return ASSET_CLASS_BY_SUB_CATEGORY[sub_key].value

    if instrument_type is not None:
        try:
            itype = InstrumentType(str(instrument_type))
        except ValueError:
            itype = None
        if itype is not None and itype in ASSET_CLASS_BY_INSTRUMENT_TYPE:
            return ASSET_CLASS_BY_INSTRUMENT_TYPE[itype].value

    if declared is not None:
        declared_value = str(declared)
        if declared_value and declared_value != AssetClass.UNCLASSIFIED.value:
            return declared_value

    return AssetClass.UNCLASSIFIED.value


#: Words that stay upper-cased when a sub-category is rendered for display.
ACRONYMS: frozenset[str] = frozenset({"elss", "psu", "reit", "invit", "aif", "pms", "etf"})


def resolve_sub_category(sub_category: str | None) -> str:
    """Title-cased canonical sub-category, or ``Unclassified``."""
    key = canonical_sub_category(sub_category)
    if not key:
        return UNCLASSIFIED
    return " ".join(
        word.upper() if word in ACRONYMS else word.capitalize() for word in key.split()
    )


def resolve_sector(sector: str | None, *, override: str | None = None) -> str:
    value = (override or sector or "").strip()
    return value or UNCLASSIFIED


def resolve_amc(amc_or_issuer: str | None) -> str:
    value = (amc_or_issuer or "").strip()
    return value or UNCLASSIFIED


def is_cash_like(asset_class: str, sub_category: str | None) -> bool:
    """True for cash balances, liquid funds and other cash equivalents."""
    if asset_class == AssetClass.CASH.value:
        return True
    return canonical_sub_category(sub_category) in LIQUID_SUB_CATEGORIES


def is_fund_like(instrument_type: InstrumentType | str | None) -> bool:
    return str(instrument_type) in (InstrumentType.MUTUAL_FUND.value, InstrumentType.ETF.value)
