"""Config scope resolution (README section 6.1 step 4 + 7.3).

Five scopes, least to most specific::

    global  <  risk_category  <  segment  <  advisor  <  investor

Merging is **key by key**, never whole-object replace, so an investor override
that sets only ``max_sector_pct`` still inherits ``max_single_instrument_pct``
from the risk-category row and everything else from global. Every key remembers
which scope won, in ``ResolvedConfig.param_sources``.


Input shape
-----------
``rule_rows`` is a plain list of dicts -- **not** ORM objects; the engine never
imports SQLAlchemy. A service maps ``rule_configs`` joined to ``rule_definitions``
onto this shape::

    {
        "rule_code":            "SECTOR_CONCENTRATION",   # required
        "rule_definition_id":   UUID | str | None,
        "rule_config_id":       UUID | str | None,
        "scope_type":           "global" | "risk_category" | "segment"
                                | "advisor" | "investor",
        "scope_ref_key":        "moderate" | "HNI" | None,  # for keyed scopes
        "scope_ref_id":         UUID | str | None,          # for advisor/investor
        "params":               {"max_sector_pct": 30, ...},
        "priority_weight":      8    | None,   # None = inherit
        "min_opportunity_amount": "25000" | None,
        "is_enabled":           True | None,
        "version":              3,
    }

Rows that do not apply to this investor are ignored. When several rows share the
same scope for the same rule, the highest ``version`` wins (that is the current
row; older versions are retained for audit, per README section 17 governance).


Fingerprint
-----------
``config_fingerprint`` is a SHA-256 over the fully resolved *effective values* --
every rule's params, priority weight, minimum amount and enabled flag, plus the
scoring weights and severity bands. Row ids and versions are deliberately
excluded so the same thresholds always hash the same across environments, while
any threshold change always changes the hash.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Any, Iterable, Mapping, Sequence

from app.core.constants import SCOPE_PRECEDENCE, ScopeType
from app.engine.contracts import (
    EngineConfig,
    InvestorContext,
    Money,
    ResolvedConfig,
    ScoringSettings,
    SeverityBandDef,
)
from app.engine.defaults import (
    DEFAULT_MIN_OPPORTUNITY_AMOUNT,
    DEFAULT_PRIORITY_WEIGHTS,
    DEFAULT_SCORING_SETTINGS,
)
from app.utils.hashing import stable_hash

__all__ = [
    "resolve_config",
    "resolve_rule_config",
    "scope_label",
    "config_fingerprint",
    "PRIORITY_WEIGHT_KEY",
    "MIN_AMOUNT_KEY",
    "ENABLED_KEY",
]

PRIORITY_WEIGHT_KEY = "priority_weight"
MIN_AMOUNT_KEY = "min_opportunity_amount"
ENABLED_KEY = "is_enabled"


# ---------------------------------------------------------------------------
# Scope matching
# ---------------------------------------------------------------------------
def scope_label(scope_type: str, scope_ref_key: Any = None, scope_ref_id: Any = None) -> str:
    """``"global"`` / ``"risk_category:moderate"`` / ``"investor:<id>"``."""
    scope = str(scope_type)
    if scope == ScopeType.GLOBAL.value:
        return ScopeType.GLOBAL.value
    ref = scope_ref_key if scope_ref_key not in (None, "") else scope_ref_id
    return f"{scope}:{ref}" if ref not in (None, "") else scope


def _row_matches(
    row: Mapping[str, Any],
    scope: ScopeType,
    investor: InvestorContext,
    advisor_id: Any,
) -> bool:
    if str(row.get("scope_type")) != scope.value:
        return False
    key = row.get("scope_ref_key")
    ref_id = row.get("scope_ref_id")

    if scope is ScopeType.GLOBAL:
        return True
    if scope is ScopeType.RISK_CATEGORY:
        return str(key) == str(investor.risk_category)
    if scope is ScopeType.SEGMENT:
        return str(key) == str(investor.segment)
    if scope is ScopeType.ADVISOR:
        target = advisor_id if advisor_id is not None else investor.advisor_id
        return str(ref_id) == str(target) or (key is not None and str(key) == str(target))
    if scope is ScopeType.INVESTOR:
        return str(ref_id) == str(investor.id) or (
            key is not None and str(key) == str(investor.id)
        )
    return False  # pragma: no cover - SCOPE_PRECEDENCE is exhaustive


def _winning_row(rows: Sequence[Mapping[str, Any]]) -> Mapping[str, Any]:
    """Highest version wins when one scope has several rows for one rule."""
    return max(rows, key=lambda r: (int(r.get("version") or 0),))


# ---------------------------------------------------------------------------
# Per-rule resolution
# ---------------------------------------------------------------------------
def resolve_rule_config(
    rule_code: str,
    rows: Iterable[Mapping[str, Any]],
    investor: InvestorContext,
    *,
    advisor_id: Any = None,
    default_min_opportunity_amount: Money | str = DEFAULT_MIN_OPPORTUNITY_AMOUNT,
) -> ResolvedConfig | None:
    """Merge one rule's rows across the scope ladder. ``None`` if nothing applies."""
    rows = list(rows)
    params: dict[str, Any] = {}
    sources: dict[str, str] = {}

    priority_weight = DEFAULT_PRIORITY_WEIGHTS.get(rule_code, 5)
    min_amount = Decimal(str(default_min_opportunity_amount))
    enabled = True

    rule_definition_id: Any = None
    rule_config_id: Any = None
    config_version = 1
    source_scope = ScopeType.GLOBAL.value
    matched_any = False

    for scope in SCOPE_PRECEDENCE:  # least -> most specific; later wins
        matching = [r for r in rows if _row_matches(r, scope, investor, advisor_id)]
        if not matching:
            continue
        row = _winning_row(matching)
        matched_any = True
        label = scope_label(
            row.get("scope_type"), row.get("scope_ref_key"), row.get("scope_ref_id")
        )
        source_scope = label

        for key, value in (row.get("params") or {}).items():
            if value is None:
                continue  # an explicit null means "inherit", not "unset"
            params[key] = value
            sources[key] = label

        if row.get("priority_weight") is not None:
            priority_weight = int(row["priority_weight"])
            sources[PRIORITY_WEIGHT_KEY] = label
        if row.get("min_opportunity_amount") is not None:
            min_amount = Decimal(str(row["min_opportunity_amount"]))
            sources[MIN_AMOUNT_KEY] = label
        if row.get("is_enabled") is not None:
            enabled = bool(row["is_enabled"])
            sources[ENABLED_KEY] = label

        if row.get("rule_definition_id") is not None:
            rule_definition_id = row["rule_definition_id"]
        if row.get("rule_config_id") is not None:
            rule_config_id = row["rule_config_id"]
        if row.get("version") is not None:
            config_version = int(row["version"])

    if not matched_any:
        return None

    return ResolvedConfig(
        rule_code=rule_code,
        params=params,
        priority_weight=priority_weight,
        min_opportunity_amount=min_amount,
        is_enabled=enabled,
        param_sources=sources,
        rule_config_id=rule_config_id,
        rule_definition_id=rule_definition_id,
        config_version=config_version,
        source_scope=source_scope,
    )


# ---------------------------------------------------------------------------
# Fingerprint
# ---------------------------------------------------------------------------
def _band_payload(band: SeverityBandDef) -> dict[str, Any]:
    return {
        "name": str(band.name),
        "min_score": band.min_score,
        "max_score": band.max_score,
        "health_deduction": band.health_deduction,
        "colour_token": band.colour_token,
    }


def config_fingerprint(
    rules: Mapping[str, ResolvedConfig], scoring: ScoringSettings
) -> str:
    """SHA-256 over every effective threshold, weight and band.

    Deliberately excludes row ids and config versions: identical thresholds must
    fingerprint identically, and any threshold change must move the hash.
    """
    payload = {
        "rules": {
            code: {
                "params": cfg.params,
                "priority_weight": cfg.priority_weight,
                "min_opportunity_amount": cfg.min_opportunity_amount,
                "is_enabled": cfg.is_enabled,
            }
            for code, cfg in sorted(rules.items())
        },
        "scoring": {
            "weight_breach": scoring.weight_breach,
            "weight_amount": scoring.weight_amount,
            "weight_rule": scoring.weight_rule,
            "amount_normalisation_cap": scoring.amount_normalisation_cap,
            "max_rule_priority_weight": scoring.max_rule_priority_weight,
            "health_formula_version": scoring.health_formula_version,
            "bands": [_band_payload(b) for b in scoring.bands],
        },
    }
    return stable_hash(payload)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
def _coerce_scoring(scoring: ScoringSettings | Mapping[str, Any] | None) -> ScoringSettings:
    if scoring is None:
        return DEFAULT_SCORING_SETTINGS
    if isinstance(scoring, ScoringSettings):
        return scoring if scoring.bands else ScoringSettings(
            weight_breach=scoring.weight_breach,
            weight_amount=scoring.weight_amount,
            weight_rule=scoring.weight_rule,
            amount_normalisation_cap=scoring.amount_normalisation_cap,
            max_rule_priority_weight=scoring.max_rule_priority_weight,
            health_formula_version=scoring.health_formula_version,
            bands=DEFAULT_SCORING_SETTINGS.bands,
        )
    bands = scoring.get("bands") or DEFAULT_SCORING_SETTINGS.bands
    return ScoringSettings(
        weight_breach=Decimal(str(scoring.get("weight_breach", "0.40"))),
        weight_amount=Decimal(str(scoring.get("weight_amount", "0.40"))),
        weight_rule=Decimal(str(scoring.get("weight_rule", "0.20"))),
        amount_normalisation_cap=Decimal(str(scoring.get("amount_normalisation_cap", "1000000"))),
        max_rule_priority_weight=int(scoring.get("max_rule_priority_weight", 10)),
        health_formula_version=str(scoring.get("health_formula_version", "v1")),
        bands=tuple(bands),
    )


def resolve_config(
    rule_rows: Sequence[Mapping[str, Any]],
    scoring: ScoringSettings | Mapping[str, Any] | None,
    investor: InvestorContext,
    *,
    advisor_id: Any = None,
) -> EngineConfig:
    """Resolve every rule for one investor and fingerprint the result."""
    settings = _coerce_scoring(scoring)

    by_code: dict[str, list[Mapping[str, Any]]] = {}
    for row in rule_rows:
        code = str(row.get("rule_code"))
        if not code or code == "None":
            continue
        by_code.setdefault(code, []).append(row)

    resolved: dict[str, ResolvedConfig] = {}
    for code, rows in by_code.items():
        cfg = resolve_rule_config(code, rows, investor, advisor_id=advisor_id)
        if cfg is not None:
            resolved[code] = cfg

    return EngineConfig(
        rules=resolved,
        scoring=settings,
        fingerprint=config_fingerprint(resolved, settings),
    )
