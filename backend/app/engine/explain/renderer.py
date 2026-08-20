"""Template hydration and the evidence payload (README 6.1 step 7 + 7.4).

Every number an advisor reads comes through :mod:`app.utils.money`, so the
screen, the PDF and the API render the identical sentence:

    "Financial services makes up 42.0% of the portfolio (₹8,40,000) against the
     configured 30% sector concentration limit for a Moderate risk profile.
     Excess exposure: 12.0 pp ≈ ₹2,40,000."
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any

from app.core.constants import DISCLAIMER, ObservedUnit
from app.engine.contracts import (
    ZERO,
    InvestorContext,
    PortfolioContext,
    ResolvedConfig,
    RuleFinding,
)
from app.engine.explain.templates import (
    ACTION_TEMPLATES,
    EXPLANATION_TEMPLATES,
    TITLE_TEMPLATES,
    WHY_TEMPLATES,
    assert_conversational,
)
from app.utils.hashing import insight_fingerprint
from app.utils.money import (
    format_compact_rupees,
    format_indian_number,
    format_pct,
    format_pp,
    format_rupees,
)

__all__ = [
    "render_explanation",
    "render_action",
    "render_title",
    "build_evidence",
    "build_template_values",
    "compact_rupees_tight",
    "trimmed_pct",
    "RenderedInsight",
    "render",
]


class _SafeDict(dict):
    """Leave an unknown placeholder visible instead of raising mid-render."""

    def __missing__(self, key: str) -> str:  # pragma: no cover - defensive
        return "{" + key + "}"


def compact_rupees_tight(value: Any) -> str:
    """``format_compact_rupees`` without the space: '₹2.4 L' -> '₹2.4L'.

    README's demo copy reads "~₹2.4L"; the shared formatter is still the single
    source of the number itself.
    """
    return format_compact_rupees(value).replace(" ", "")


def trimmed_pct(value: Any) -> str:
    """'30.0%' -> '30%' for a configured threshold; observed values keep the .0."""
    rendered = format_pct(value)
    return rendered[:-3] + "%" if rendered.endswith(".0%") else rendered


def _iso(moment: datetime | date | None) -> str | None:
    if moment is None:
        return None
    if isinstance(moment, datetime):
        aware = moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)
        return aware.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return moment.isoformat()


def _jsonable(value: Any) -> Any:
    if isinstance(value, (datetime, date)):
        return _iso(value)
    if isinstance(value, dict):
        return {k: _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    return value


# ---------------------------------------------------------------------------
# Template values
# ---------------------------------------------------------------------------
def build_template_values(
    finding: RuleFinding,
    investor: InvestorContext,
    ctx: PortfolioContext | None = None,
) -> dict[str, Any]:
    """Merge the rule's own values with the formatted defaults every template gets."""
    observed_pct_source = finding.template_values.get("observed_pct_value")
    if observed_pct_source is None and finding.observed_unit == ObservedUnit.PCT:
        observed_pct_source = finding.observed_value

    values: dict[str, Any] = {
        "rule_code": finding.rule_code,
        "dimension": str(finding.dimension),
        "dimension_value": finding.dimension_value,
        "risk_category": str(investor.risk_category).title(),
        "investor_name": investor.full_name,
        "observed_value": finding.observed_value,
        "observed_pct": format_pct(observed_pct_source) if observed_pct_source is not None else "",
        "observed_amount": format_rupees(finding.observed_amount),
        "observed_compact": compact_rupees_tight(finding.observed_amount),
        "observed_count": format_indian_number(finding.observed_value),
        "threshold_value": finding.threshold_value,
        "threshold_pct": trimmed_pct(finding.threshold_value),
        "threshold_amount": format_rupees(finding.threshold_value),
        "threshold_count": format_indian_number(finding.threshold_value),
        "breach_pp": format_pp(finding.breach_magnitude),
        "breach_value": finding.breach_magnitude,
        "affected_amount": format_rupees(finding.affected_amount),
        "affected_compact": compact_rupees_tight(finding.affected_amount),
        "portfolio_value": format_rupees(
            ctx.total_current_value if ctx is not None else ZERO
        ),
        "source_scope": finding.threshold_source_scope,
    }

    # Rule-supplied values win, but percentages/amounts among them get formatted.
    for key, raw in finding.template_values.items():
        if key in {"band_min", "band_max", "min_weight_pct"}:
            values[key] = trimmed_pct(raw)
        elif key == "drift_pp":
            values[key] = format_pp(raw)
        elif key == "effective_holdings":
            values[key] = f"{Decimal(str(raw)).quantize(Decimal('0.1'))}"
        elif key == "hhi":
            values[key] = f"{Decimal(str(raw)).quantize(Decimal('0.001'))}"
        elif key == "threshold_amount_value":
            values["threshold_amount"] = format_rupees(raw)
        elif key == "observed_pct_value":
            continue
        else:
            values[key] = raw
    return values


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------
def render_explanation(finding: RuleFinding, values: dict[str, Any], template: str = "") -> str:
    tpl = template or EXPLANATION_TEMPLATES.get(finding.rule_code, "")
    if not tpl:
        return f"{finding.dimension_value}: {finding.observed_value}."
    return tpl.format_map(_SafeDict(values))


def render_action(finding: RuleFinding, values: dict[str, Any], template: str = "") -> str:
    tpl = template or ACTION_TEMPLATES.get(finding.rule_code, "")
    if not tpl:
        return "Review this finding with the client."
    text = tpl.format_map(_SafeDict(values))
    # README 17: conversation prompts only, never directives.
    assert_conversational(text)
    return text


def render_title(finding: RuleFinding, values: dict[str, Any]) -> str:
    tpl = TITLE_TEMPLATES.get(finding.rule_code)
    if not tpl:
        return finding.title or finding.rule_code.replace("_", " ").title()
    return tpl.format_map(_SafeDict(values))


def build_evidence(
    finding: RuleFinding,
    cfg: ResolvedConfig,
    *,
    computed_at: datetime,
    config_fingerprint: str,
) -> dict[str, Any]:
    """The README 7.4 payload, key for key."""
    return {
        "rule_code": finding.rule_code,
        "dimension": str(finding.dimension),
        "dimension_value": finding.dimension_value,
        "observed": {
            "value": finding.observed_value,
            "unit": str(finding.observed_unit),
            "amount": finding.observed_amount,
        },
        "threshold": {
            "value": finding.threshold_value,
            "unit": str(finding.observed_unit),
            "operator": str(finding.threshold_operator),
            "source_scope": finding.threshold_source_scope,
            "config_version": cfg.config_version,
        },
        "breach": {
            "magnitude_pp": finding.breach_magnitude,
            "excess_amount": finding.affected_amount,
        },
        "contributing_holdings": [
            {
                "holding_id": str(c.holding_id),
                "name": c.name,
                "value": c.value,
                "weight": c.weight_pct,
            }
            for c in finding.contributing_holdings
        ],
        "why": WHY_TEMPLATES.get(finding.rule_code, ""),
        "computed_at": _iso(computed_at),
        "config_fingerprint": config_fingerprint,
        # Rule-specific extras and the standing product disclaimer.
        "detail": _jsonable(finding.evidence),
        "disclaimer": DISCLAIMER,
    }


class RenderedInsight:
    """What the explainer produced for one finding."""

    __slots__ = ("explanation", "action", "title", "evidence", "fingerprint")

    def __init__(
        self,
        explanation: str,
        action: str,
        title: str,
        evidence: dict[str, Any],
        fingerprint: str,
    ) -> None:
        self.explanation = explanation
        self.action = action
        self.title = title
        self.evidence = evidence
        self.fingerprint = fingerprint


def render(
    finding: RuleFinding,
    cfg: ResolvedConfig,
    investor: InvestorContext,
    ctx: PortfolioContext | None = None,
    *,
    computed_at: datetime,
    config_fingerprint: str,
    explanation_template: str = "",
    action_template: str = "",
) -> RenderedInsight:
    """Hydrate both templates and build the evidence payload for one finding."""
    values = build_template_values(finding, investor, ctx)
    return RenderedInsight(
        explanation=render_explanation(finding, values, explanation_template),
        action=render_action(finding, values, action_template),
        title=render_title(finding, values),
        evidence=build_evidence(
            finding, cfg, computed_at=computed_at, config_fingerprint=config_fingerprint
        ),
        fingerprint=insight_fingerprint(
            finding.rule_code, str(finding.dimension), finding.dimension_value
        ),
    )
