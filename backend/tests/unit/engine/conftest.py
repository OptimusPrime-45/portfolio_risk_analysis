"""Fixture builders for the engine unit tests.

Everything here is a plain dataclass factory: the engine is pure, so a test needs
no database, no app and no event loop. The README demo portfolios are built from
the same helpers as the ad-hoc ones, so a demo assertion and a rule assertion
cannot drift apart.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any, Iterable, Mapping, Sequence

import pytest

from app.core.constants import (
    AssetClass,
    InstrumentType,
    RiskCategory,
    RuleCode,
    ScopeType,
    Segment,
)
from app.engine.config_resolver import resolve_config
from app.engine.contracts import (
    EngineConfig,
    FundConstituent,
    HoldingRow,
    InstrumentRef,
    InvestorContext,
    PortfolioContext,
    ResolvedConfig,
)
from app.engine.defaults import DEFAULT_SCORING_SETTINGS, default_rule_rows
from app.engine.pipeline import prepare_context

AS_OF = date(2026, 8, 20)
NOW = datetime(2026, 8, 20, 10, 14, 22, tzinfo=timezone.utc)
ADVISOR_ID = "advisor-1"
INVESTOR_ID = "investor-1"


def D(value: Any) -> Decimal:
    return Decimal(str(value))


# ---------------------------------------------------------------------------
# Instruments and holdings
# ---------------------------------------------------------------------------
def make_instrument(
    name: str,
    *,
    instrument_type: InstrumentType = InstrumentType.EQUITY,
    asset_class: AssetClass = AssetClass.EQUITY,
    sector: str | None = None,
    sub_category: str | None = None,
    amc: str | None = None,
    instrument_id: str | None = None,
    isin: str | None = None,
    benchmark_name: str | None = None,
    is_unmapped: bool = False,
) -> InstrumentRef:
    return InstrumentRef(
        id=instrument_id or f"inst-{name.lower().replace(' ', '-')}",
        name=name,
        instrument_type=instrument_type,
        asset_class=asset_class,
        isin=isin,
        sub_category=sub_category,
        sector=sector,
        amc_or_issuer=amc,
        benchmark_name=benchmark_name,
        is_unmapped=is_unmapped,
    )


def make_holding(
    name: str,
    value: Any,
    *,
    instrument: InstrumentRef | None = None,
    price: Any = 100,
    avg_cost_price: Any | None = None,
    invested_value: Any | None = None,
    holding_since: date | None = None,
    price_date: date | None = None,
    holding_id: str | None = None,
    folio_number: str | None = None,
    **instrument_kwargs: Any,
) -> HoldingRow:
    """A holding worth exactly ``value``; units are derived from ``price``."""
    ref = instrument or make_instrument(name, **instrument_kwargs)
    current_value = D(value)
    unit_price = D(price)
    units = current_value / unit_price if unit_price > 0 else D(0)
    # Default: cost basis equal to price, i.e. a flat 0% return, unless the test
    # explicitly asks for something else (or for a missing cost basis).
    if avg_cost_price is not None:
        cost = D(avg_cost_price)
    elif invested_value is not None:
        cost = D(invested_value) / units if units > 0 else unit_price
    else:
        cost = unit_price

    return HoldingRow(
        id=holding_id or f"hold-{name.lower().replace(' ', '-')}",
        instrument=ref,
        units=units,
        current_price=unit_price,
        current_value=current_value,
        invested_value=D(invested_value) if invested_value is not None else D(0),
        avg_cost_price=cost,
        price_date=price_date,
        holding_since=holding_since,
        folio_number=folio_number,
    )


def make_holding_without_cost(name: str, value: Any, **kwargs: Any) -> HoldingRow:
    """A holding with no ``avg_cost_price`` -- return-based rules must skip it."""
    holding = make_holding(name, value, **kwargs)
    holding.avg_cost_price = None
    holding.invested_value = D(0)
    return holding


def make_fund(
    name: str,
    value: Any,
    *,
    sub_category: str = "flexi cap",
    amc: str | None = None,
    **kwargs: Any,
) -> HoldingRow:
    return make_holding(
        name,
        value,
        instrument_type=InstrumentType.MUTUAL_FUND,
        asset_class=AssetClass.EQUITY,
        sub_category=sub_category,
        amc=amc,
        **kwargs,
    )


def make_liquid_fund(name: str, value: Any, *, amc: str | None = None, **kwargs: Any) -> HoldingRow:
    return make_holding(
        name,
        value,
        instrument_type=InstrumentType.MUTUAL_FUND,
        asset_class=AssetClass.CASH,
        sub_category="liquid",
        amc=amc,
        **kwargs,
    )


def make_constituent(
    fund: HoldingRow, underlying: str, weight_pct: Any, *, sector: str | None = None
) -> FundConstituent:
    return FundConstituent(
        fund_instrument_id=fund.instrument.id,
        underlying_name=underlying,
        weight_pct=D(weight_pct),
        underlying_isin=f"ISIN-{underlying.upper().replace(' ', '')}",
        sector=sector,
    )


# ---------------------------------------------------------------------------
# Contexts
# ---------------------------------------------------------------------------
def make_ctx(
    holdings: Sequence[HoldingRow] = (),
    *,
    cash: Any = 0,
    as_of: date = AS_OF,
    constituents: Iterable[FundConstituent] = (),
    snapshot_id: str = "snap-1",
    portfolio_id: str = "pf-1",
) -> PortfolioContext:
    return PortfolioContext(
        snapshot_id=snapshot_id,
        portfolio_id=portfolio_id,
        as_of_date=as_of,
        holdings=list(holdings),
        cash_balance=D(cash),
        fund_constituents=list(constituents),
    )


def prepared_ctx(*args: Any, **kwargs: Any) -> PortfolioContext:
    """``make_ctx`` followed by normalise + metric build."""
    return prepare_context(make_ctx(*args, **kwargs))


def make_investor(
    *,
    risk_category: RiskCategory = RiskCategory.MODERATE,
    segment: Segment = Segment.AFFLUENT,
    investor_id: str = INVESTOR_ID,
    advisor_id: str = ADVISOR_ID,
    full_name: str = "Ramesh Iyer",
    model_portfolio: Any = None,
) -> InvestorContext:
    return InvestorContext(
        id=investor_id,
        full_name=full_name,
        risk_category=risk_category,
        segment=segment,
        advisor_id=advisor_id,
        client_code="CL-001",
        model_portfolio=model_portfolio,
    )


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
def override_row(
    rule_code: str,
    params: Mapping[str, Any],
    *,
    scope_type: ScopeType = ScopeType.INVESTOR,
    scope_ref_key: Any = None,
    scope_ref_id: Any = INVESTOR_ID,
    version: int = 1,
    priority_weight: int | None = None,
    min_opportunity_amount: Any | None = None,
    is_enabled: bool | None = None,
) -> dict[str, Any]:
    return {
        "rule_code": str(rule_code),
        "rule_definition_id": f"def-{str(rule_code).lower()}",
        "rule_config_id": f"cfg-{scope_type.value}-{str(rule_code).lower()}",
        "scope_type": scope_type.value,
        "scope_ref_key": scope_ref_key,
        "scope_ref_id": scope_ref_id,
        "params": dict(params),
        "priority_weight": priority_weight,
        "min_opportunity_amount": min_opportunity_amount,
        "is_enabled": is_enabled,
        "version": version,
    }


def build_config(
    investor: InvestorContext | None = None,
    *,
    overrides: Mapping[str, Mapping[str, Any]] | None = None,
    extra_rows: Sequence[Mapping[str, Any]] = (),
    scoring: Any = None,
) -> EngineConfig:
    """Full default config for an investor, plus optional investor-scope overrides."""
    investor = investor or make_investor()
    rows = list(default_rule_rows())
    for code, params in (overrides or {}).items():
        rows.append(override_row(code, params))
    rows.extend(dict(r) for r in extra_rows)
    return resolve_config(
        rows, scoring or DEFAULT_SCORING_SETTINGS, investor, advisor_id=investor.advisor_id
    )


def cfg_for(config: EngineConfig, rule_code: str | RuleCode) -> ResolvedConfig:
    return config.rules[str(rule_code)]


# ---------------------------------------------------------------------------
# README demo portfolios (section 14)
# ---------------------------------------------------------------------------
def demo1_sector_concentration() -> PortfolioContext:
    """₹20,00,000 moderate book with 42% in financial services.

    The remaining ₹8,60,000 sits in a flexi-cap fund with no sector data, so the
    ``Unclassified`` sector bucket is 43% -- *larger* than the genuine 42%
    financial-services exposure. The rule must ignore it.
    """
    holdings = [
        make_holding("HDFC Bank", 420000, sector="Financial services"),
        make_holding("ICICI Bank", 260000, sector="Financial services"),
        make_holding("SBI Cards", 160000, sector="Financial services"),
        make_holding("Infosys", 300000, sector="Information Technology"),
        make_fund("Parag Parikh Flexi Cap Fund", 860000, amc="PPFAS"),
    ]
    return prepare_context(make_ctx(holdings))


def demo2_idle_cash() -> PortfolioContext:
    """₹21,00,000 book: ₹2,00,000 cash + ₹2,20,000 liquid fund = ₹4,20,000 idle."""
    holdings = [
        make_holding("HDFC Bank", 400000, sector="Financial services"),
        make_holding("Infosys", 380000, sector="Information Technology"),
        make_fund("Axis Bluechip Fund", 900000, sub_category="large cap", amc="Axis"),
        make_liquid_fund("SBI Liquid Fund", 220000, amc="SBI"),
    ]
    return prepare_context(make_ctx(holdings, cash=200000))


def demo3_allocation_mismatch() -> PortfolioContext:
    """Conservative investor holding 68% equity on a ₹20,00,000 book."""
    holdings = [
        make_holding("HDFC Bank", 500000, sector="Financial services"),
        make_holding("Infosys", 400000, sector="Information Technology"),
        make_fund("Axis Bluechip Fund", 460000, sub_category="large cap", amc="Axis"),
        make_holding(
            "SBI Corporate Bond Fund",
            440000,
            instrument_type=InstrumentType.MUTUAL_FUND,
            asset_class=AssetClass.DEBT,
            sub_category="corporate bond",
            amc="SBI",
        ),
        make_liquid_fund("ICICI Liquid Fund", 200000, amc="ICICI"),
    ]
    return prepare_context(make_ctx(holdings))


def demo4_single_stock() -> PortfolioContext:
    """₹20,00,000 book with one stock at 31%."""
    holdings = [
        make_holding("Reliance Industries", 620000, sector="Energy"),
        make_holding("HDFC Bank", 280000, sector="Financial services"),
        make_holding("Infosys", 240000, sector="Information Technology"),
        make_fund("Axis Bluechip Fund", 560000, sub_category="large cap", amc="Axis"),
        make_holding(
            "SBI Corporate Bond Fund",
            300000,
            instrument_type=InstrumentType.MUTUAL_FUND,
            asset_class=AssetClass.DEBT,
            sub_category="corporate bond",
            amc="SBI",
        ),
    ]
    return prepare_context(make_ctx(holdings))


# ---------------------------------------------------------------------------
# pytest fixtures
# ---------------------------------------------------------------------------
@pytest.fixture
def investor() -> InvestorContext:
    return make_investor()


@pytest.fixture
def conservative_investor() -> InvestorContext:
    return make_investor(risk_category=RiskCategory.CONSERVATIVE)


@pytest.fixture
def config(investor: InvestorContext) -> EngineConfig:
    return build_config(investor)


@pytest.fixture
def conservative_config(conservative_investor: InvestorContext) -> EngineConfig:
    return build_config(conservative_investor)
