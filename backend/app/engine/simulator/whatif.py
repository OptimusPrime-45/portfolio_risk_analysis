"""What-if simulator (README section 15, "the engine is pure -> feed it a copy").

``apply_changes`` deep-copies the context and applies a list of changes; the
input context is never mutated, so the caller can simulate against a live
snapshot without persisting anything. ``simulate`` then runs the pipeline twice
and hands the UI a before/after pair to diff.

A change is a plain dict::

    {"action": "sell",     "holding_id": ...,    "amount": 250000}
    {"action": "sell",     "instrument_id": ..., "amount": 250000}   # or "all"
    {"action": "buy",      "instrument_id": ..., "amount": 100000}
    {"action": "set_cash", "amount": 50000}

Selling adds the proceeds to cash; buying draws them from cash.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Any, Mapping, Sequence

from app.engine.contracts import (
    ZERO,
    EngineConfig,
    EngineResult,
    HoldingRow,
    InvestorContext,
    Money,
    PortfolioContext,
)
from app.engine.normalisation.normaliser import quantise_money
from app.engine.pipeline import run_pipeline

__all__ = ["apply_changes", "simulate", "SimulationResult", "SimulationError"]


class SimulationError(ValueError):
    """A change referenced something the portfolio does not hold."""


@dataclass
class SimulationResult:
    """Before/after pair plus the deltas the UI actually renders."""

    before: EngineResult
    after: EngineResult
    changes: list[dict[str, Any]] = field(default_factory=list)

    @property
    def health_before(self) -> Decimal:
        return self.before.health.score if self.before.health else ZERO

    @property
    def health_after(self) -> Decimal:
        return self.after.health.score if self.after.health else ZERO

    @property
    def health_delta(self) -> Decimal:
        return self.health_after - self.health_before

    @property
    def resolved_fingerprints(self) -> list[str]:
        """Insights that existed before and are gone after."""
        after = {s.fingerprint for s in self.after.scored}
        return sorted(s.fingerprint for s in self.before.scored if s.fingerprint not in after)

    @property
    def new_fingerprints(self) -> list[str]:
        before = {s.fingerprint for s in self.before.scored}
        return sorted(s.fingerprint for s in self.after.scored if s.fingerprint not in before)

    @property
    def amount_at_risk_delta(self) -> Money:
        return quantise_money(
            Decimal(str(self.after.total_amount_at_risk))
            - Decimal(str(self.before.total_amount_at_risk))
        )

    def summary(self) -> dict[str, Any]:
        return {
            "health_before": self.health_before,
            "health_after": self.health_after,
            "health_delta": self.health_delta,
            "insights_before": len(self.before.scored),
            "insights_after": len(self.after.scored),
            "resolved": self.resolved_fingerprints,
            "introduced": self.new_fingerprints,
            "amount_at_risk_before": self.before.total_amount_at_risk,
            "amount_at_risk_after": self.after.total_amount_at_risk,
            "amount_at_risk_delta": self.amount_at_risk_delta,
        }


def _amount(change: Mapping[str, Any], available: Money) -> Money:
    raw = change.get("amount")
    if raw is None or (isinstance(raw, str) and raw.lower() in {"all", "full", "*"}):
        return available
    value = Decimal(str(raw))
    return value if value >= ZERO else ZERO


def _find(ctx: PortfolioContext, change: Mapping[str, Any]) -> HoldingRow:
    holding_id = change.get("holding_id")
    instrument_id = change.get("instrument_id")
    for holding in ctx.holdings:
        if holding_id is not None and str(holding.id) == str(holding_id):
            return holding
        if instrument_id is not None and str(holding.instrument.id) == str(instrument_id):
            return holding
    raise SimulationError(
        f"no holding matches {change!r}; simulate against instruments the client holds"
    )


def _rescale(holding: HoldingRow, new_value: Money) -> None:
    """Move a position to ``new_value``, keeping units and cost basis coherent."""
    old_value = Decimal(str(holding.current_value))
    holding.current_value = quantise_money(new_value)
    if old_value > ZERO:
        ratio = Decimal(str(holding.current_value)) / old_value
        holding.units = Decimal(str(holding.units)) * ratio
        if holding.invested_value > ZERO:
            holding.invested_value = quantise_money(
                Decimal(str(holding.invested_value)) * ratio
            )
    elif holding.current_price and holding.current_price > ZERO:
        holding.units = Decimal(str(holding.current_value)) / Decimal(
            str(holding.current_price)
        )


def apply_changes(
    ctx: PortfolioContext, changes: Sequence[Mapping[str, Any]]
) -> PortfolioContext:
    """Return a deep copy of ``ctx`` with the changes applied. Never mutates input."""
    out = copy.deepcopy(ctx)

    for change in changes or []:
        action = str(change.get("action", "")).lower()

        if action == "set_cash":
            out.cash_balance = quantise_money(Decimal(str(change.get("amount", 0))))
            continue

        if action == "sell":
            holding = _find(out, change)
            amount = min(_amount(change, holding.current_value), holding.current_value)
            _rescale(holding, Decimal(str(holding.current_value)) - amount)
            out.cash_balance = quantise_money(Decimal(str(out.cash_balance)) + amount)
            if holding.current_value <= ZERO:
                out.holdings = [h for h in out.holdings if h is not holding]
            continue

        if action == "buy":
            holding = _find(out, change)
            amount = _amount(change, out.cash_balance)
            if amount > out.cash_balance:
                raise SimulationError(
                    f"buying {amount} exceeds the available cash balance {out.cash_balance}"
                )
            _rescale(holding, Decimal(str(holding.current_value)) + amount)
            holding.invested_value = quantise_money(
                Decimal(str(holding.invested_value)) + amount
            )
            out.cash_balance = quantise_money(Decimal(str(out.cash_balance)) - amount)
            continue

        raise SimulationError(f"unsupported simulator action {action!r}")

    return out


def simulate(
    ctx: PortfolioContext,
    investor: InvestorContext,
    config: EngineConfig,
    changes: Sequence[Mapping[str, Any]],
    *,
    now: datetime | None = None,
) -> SimulationResult:
    """Run the pipeline before and after the changes, in memory only."""
    before = run_pipeline(ctx, investor, config, now=now)
    after = run_pipeline(apply_changes(ctx, changes), investor, config, now=now)
    return SimulationResult(before=before, after=after, changes=[dict(c) for c in changes or []])
