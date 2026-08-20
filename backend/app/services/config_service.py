"""Governance service: versioned scoped thresholds, model portfolios, scoring,
and the impact preview behind Demo Scenario 5.

This module is the **seam between the admin console and the pure engine**. It
does three jobs and nothing else:

1. Translate ``rule_configs`` + ``rule_definitions`` ORM rows into the plain-dict
   ``rule_rows`` shape :func:`app.engine.config_resolver.resolve_config`
   documents (:func:`load_rule_rows`). The engine never sees SQLAlchemy.
2. Write configuration **immutably**: a threshold change is a new row with
   ``version = previous + 1``, chained to its predecessor through
   ``superseded_by_id``. Nothing is ever destructively updated, so a historical
   insight can still cite the exact threshold that produced it.
3. Record every write in ``audit_logs`` with before/after JSON.

Two spec details are load-bearing and worth stating up front.

**``params_json`` is a partial override.** Only the keys the admin actually set
are persisted. The resolver merges key by key, so an investor-scope row that
carries ``{"max_sector_pct": 40}`` still inherits ``max_single_instrument_pct``
from ``risk_category`` and everything else from ``global``. Persisting a full
copy of the defaults would silently freeze an investor at today's global values.

**``is_enabled`` doubles as "this row is in force".** The database carries a
partial unique index (``uq_rule_configs_active_scoped``) allowing exactly one
``is_enabled = true`` row per ``(rule_definition_id, scope_type, scope_ref_key)``,
which is the spec's uniqueness rule. Superseding therefore retires the previous
row by clearing that flag before the successor is inserted. A *retired* row is
``superseded_by_id IS NOT NULL``; a deliberately *disabled* scope is the current
row (``superseded_by_id IS NULL``) with ``is_enabled = false``. Resolution only
ever looks at current rows, so retirement can never turn a rule off by accident.
"""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any, Iterable, Mapping, Sequence
from uuid import UUID

from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.constants import (
    DISCLAIMER,
    AssetClass,
    AuditAction,
    RiskCategory,
    Role,
    ScopeType,
    Segment,
    Severity,
)
from app.core.exceptions import ConflictError, NotFoundError, PermissionDeniedError, ValidationError
from app.engine.config_resolver import resolve_config, scope_label
from app.engine.contracts import (
    AllocationBand,
    EngineConfig,
    FundConstituent,
    HoldingRow,
    InstrumentRef,
    InvestorContext,
    ModelPortfolioRef,
    PortfolioContext,
)
from app.engine.contracts import ScoringSettings as EngineScoringSettings
from app.engine.contracts import SeverityBandDef
from app.engine.defaults import DEFAULT_MIN_OPPORTUNITY_AMOUNT, DEFAULT_SCORING_SETTINGS
from app.models.audit import AuditLog
from app.models.config import (
    ModelAllocation,
    ModelPortfolio,
    RuleConfig,
    RuleDefinition,
    ScoringSettings,
    SeverityBand,
)
from app.models.insight import Insight
from app.models.instrument import FundHolding, Instrument
from app.models.investor import Investor
from app.models.portfolio import Holding, Portfolio, PortfolioSnapshot
from app.models.user import User

__all__ = [
    "ALLOCATION_TOLERANCE",
    "load_rule_rows",
    "load_scoring_settings",
    "load_engine_config",
    "rule_row_from_config",
    "get_rule_definition",
    "list_rule_definitions",
    "current_configs_for_rule",
    "config_history_for_rule",
    "filter_and_validate_params",
    "assert_scope_writable",
    "upsert_rule_config",
    "soft_delete_rule_definition",
    "record_audit",
    "validate_allocation_bands",
    "get_active_scoring_settings",
    "get_severity_bands",
    "preview_impact",
    "build_portfolio_context",
    "build_investor_context",
    "ZERO",
]

ZERO = Decimal("0")

#: Σ target_pct must land on 100 within this tolerance (README 9.3 constraint).
ALLOCATION_TOLERANCE = Decimal("0.01")

#: Scopes an advisor may ever write, even with the delegation flag set.
ADVISOR_WRITABLE_SCOPES = frozenset({ScopeType.INVESTOR})


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------
def _dec(value: Any, default: Decimal = ZERO) -> Decimal:
    if value is None:
        return default
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        return default


def _enum_value(value: Any) -> Any:
    return value.value if hasattr(value, "value") else value


def _jsonable(value: Any) -> Any:
    """Coerce to something ``JSONB`` accepts (Decimal/UUID/datetime -> str)."""
    if isinstance(value, Decimal):
        return format(value.normalize(), "f")
    if isinstance(value, (UUID, datetime)):
        return str(value)
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    if hasattr(value, "value"):
        return value.value
    return value


def _is_admin(user: Any) -> bool:
    return _enum_value(getattr(user, "role", None)) == Role.ADMIN.value


def _normalise_scope(
    scope_type: ScopeType | str,
    scope_ref_key: str | None,
    scope_ref_id: UUID | str | None,
) -> tuple[str, str | None, UUID | None]:
    """Canonical (scope_type, scope_ref_key, scope_ref_id) triple.

    ``global`` carries no reference at all. ``advisor`` / ``investor`` are keyed
    by id and mirror it into ``scope_ref_key`` so the partial unique index -- which
    only covers ``scope_ref_key`` -- still enforces one live row per scope.
    """
    scope = ScopeType(_enum_value(scope_type))
    if scope is ScopeType.GLOBAL:
        return scope.value, None, None

    if scope in (ScopeType.ADVISOR, ScopeType.INVESTOR):
        if scope_ref_id is None:
            if not scope_ref_key:
                raise ValidationError(
                    f"scope_type '{scope.value}' requires scope_ref_id",
                    details={"scope_type": scope.value},
                )
            scope_ref_id = scope_ref_key
        ref_id = scope_ref_id if isinstance(scope_ref_id, UUID) else UUID(str(scope_ref_id))
        return scope.value, str(ref_id), ref_id

    # risk_category / segment are keyed by their enum value.
    if not scope_ref_key:
        raise ValidationError(
            f"scope_type '{scope.value}' requires scope_ref_key",
            details={"scope_type": scope.value},
        )
    key = str(scope_ref_key)
    allowed = {
        ScopeType.RISK_CATEGORY: {r.value for r in RiskCategory},
        ScopeType.SEGMENT: {s.value for s in Segment},
    }[scope]
    if key not in allowed:
        raise ValidationError(
            f"'{key}' is not a valid {scope.value}",
            details={"allowed": sorted(allowed), "got": key},
        )
    return scope.value, key, None


# ---------------------------------------------------------------------------
# Rule definitions
# ---------------------------------------------------------------------------
async def get_rule_definition(db: AsyncSession, code: str) -> RuleDefinition:
    result = await db.execute(select(RuleDefinition).where(RuleDefinition.code == str(code)))
    definition = result.scalar_one_or_none()
    if definition is None:
        raise NotFoundError(f"Rule '{code}' not found")
    return definition


async def list_rule_definitions(
    db: AsyncSession, *, include_inactive: bool = True
) -> list[RuleDefinition]:
    stmt: Select = select(RuleDefinition).order_by(RuleDefinition.code)
    if not include_inactive:
        stmt = stmt.where(RuleDefinition.is_active.is_(True))
    return list((await db.execute(stmt)).scalars().all())


def filter_and_validate_params(
    definition: RuleDefinition | Mapping[str, Any], params: Mapping[str, Any]
) -> dict[str, Any]:
    """Keep only the keys this rule understands, and bounds-check them.

    Returns the **partial** override, never a merged copy of the defaults: the
    resolver is what does the merging, and persisting a full copy would freeze
    the investor at today's global values.
    """
    schema = (
        definition.get("param_schema_json")
        if isinstance(definition, Mapping)
        else definition.param_schema_json
    ) or {}
    code = (
        definition.get("code") if isinstance(definition, Mapping) else definition.code
    )

    cleaned: dict[str, Any] = {}
    unknown: list[str] = []
    out_of_range: list[dict[str, Any]] = []

    for key, value in dict(params).items():
        if schema and key not in schema:
            unknown.append(key)
            continue
        if value is None:
            # An explicit null means "stop overriding this key", so it is simply
            # not persisted; the resolver then falls back to the parent scope.
            continue
        spec = schema.get(key) if isinstance(schema, Mapping) else None
        if isinstance(spec, Mapping) and isinstance(value, (int, float, str, Decimal)):
            numeric = _dec(value, default=None) if not isinstance(value, bool) else None
            if numeric is not None:
                low, high = spec.get("min"), spec.get("max")
                if low is not None and numeric < _dec(low):
                    out_of_range.append({"param": key, "value": value, "min": low, "max": high})
                    continue
                if high is not None and numeric > _dec(high):
                    out_of_range.append({"param": key, "value": value, "min": low, "max": high})
                    continue
        cleaned[key] = _jsonable(value)

    if unknown or out_of_range:
        problems: dict[str, Any] = {"rule_code": code}
        if unknown:
            problems["unknown_params"] = sorted(unknown)
            problems["allowed_params"] = sorted(schema)
        if out_of_range:
            problems["out_of_range"] = out_of_range
        raise ValidationError(
            f"Invalid parameters for rule '{code}'", details=problems
        )
    return cleaned


# ---------------------------------------------------------------------------
# Config reads
# ---------------------------------------------------------------------------
def _current_config_filter():
    """Only rows that are still in force: nothing has superseded them."""
    return RuleConfig.superseded_by_id.is_(None)


async def current_configs_for_rule(
    db: AsyncSession, rule_definition_id: UUID
) -> list[RuleConfig]:
    stmt = (
        select(RuleConfig)
        .where(RuleConfig.rule_definition_id == rule_definition_id, _current_config_filter())
        .order_by(RuleConfig.scope_type, RuleConfig.scope_ref_key, RuleConfig.version.desc())
    )
    return list((await db.execute(stmt)).scalars().all())


async def config_history_for_rule(
    db: AsyncSession, rule_definition_id: UUID
) -> list[RuleConfig]:
    """Every row ever written for this rule, newest version first per scope."""
    stmt = (
        select(RuleConfig)
        .where(RuleConfig.rule_definition_id == rule_definition_id)
        .order_by(
            RuleConfig.scope_type,
            RuleConfig.scope_ref_key,
            RuleConfig.version.desc(),
        )
    )
    return list((await db.execute(stmt)).scalars().all())


async def find_current_config(
    db: AsyncSession,
    rule_definition_id: UUID,
    scope_type: str,
    scope_ref_key: str | None,
) -> RuleConfig | None:
    """The single live row for one (rule, scope) pair, if any."""
    stmt = select(RuleConfig).where(
        RuleConfig.rule_definition_id == rule_definition_id,
        RuleConfig.scope_type == ScopeType(scope_type),
        _current_config_filter(),
    )
    stmt = (
        stmt.where(RuleConfig.scope_ref_key.is_(None))
        if scope_ref_key is None
        else stmt.where(RuleConfig.scope_ref_key == scope_ref_key)
    )
    rows = list((await db.execute(stmt.order_by(RuleConfig.version.desc()))).scalars().all())
    return rows[0] if rows else None


def rule_row_from_config(config: RuleConfig, rule_code: str) -> dict[str, Any]:
    """One ORM ``rule_configs`` row as the engine's plain-dict ``rule_rows`` entry.

    The shape is fixed by :func:`app.engine.config_resolver.resolve_config`::

        {
            "rule_code":              "SECTOR_CONCENTRATION",
            "rule_definition_id":     UUID,
            "rule_config_id":         UUID,
            "scope_type":             "global" | "risk_category" | "segment"
                                      | "advisor" | "investor",
            "scope_ref_key":          "moderate" | "HNI" | None,
            "scope_ref_id":           UUID | None,
            "params":                 {"max_sector_pct": 30, ...},   # partial
            "priority_weight":        int | None,        # None = inherit
            "min_opportunity_amount": Decimal | None,    # None = inherit
            "is_enabled":             bool | None,       # None = inherit
            "version":                int,
        }

    ``None`` on ``priority_weight`` / ``min_opportunity_amount`` / ``is_enabled``
    means *inherit from the parent scope*, which is why they are passed through
    untouched rather than defaulted here.
    """
    return {
        "rule_code": rule_code,
        "rule_definition_id": config.rule_definition_id,
        "rule_config_id": config.id,
        "scope_type": _enum_value(config.scope_type),
        "scope_ref_key": config.scope_ref_key,
        "scope_ref_id": config.scope_ref_id,
        "params": dict(config.params_json or {}),
        "priority_weight": config.priority_weight,
        "min_opportunity_amount": config.min_opportunity_amount,
        "is_enabled": config.is_enabled,
        "version": config.version,
    }


async def load_rule_rows(
    db: AsyncSession,
    investor: Any,
    advisor_id: UUID | str | None = None,
) -> list[dict[str, Any]]:
    """Every config row that could apply to one investor, in engine shape.

    This is the governance/engine seam: the analysis service calls it, hands the
    result straight to :func:`app.engine.config_resolver.resolve_config`, and the
    engine stays free of SQLAlchemy.

    ``investor`` may be an ORM :class:`~app.models.investor.Investor` or an
    :class:`~app.engine.contracts.InvestorContext`; both expose ``id``,
    ``risk_category``, ``segment`` and ``advisor_id``.

    Only rows still in force are returned (``superseded_by_id IS NULL``). Older
    versions stay in the table for audit and for historical insights to cite, but
    they must never influence a fresh run.

    Rows are pre-filtered in SQL to the five scopes that can match this investor;
    the resolver would ignore the rest anyway, and a firm with thousands of
    investor-scope overrides should not ship them all to Python.
    """
    risk_category = str(_enum_value(getattr(investor, "risk_category", "")))
    segment = str(_enum_value(getattr(investor, "segment", "")))
    investor_id = getattr(investor, "id", None)
    resolved_advisor = advisor_id if advisor_id is not None else getattr(investor, "advisor_id", None)

    scope_clause = (
        (RuleConfig.scope_type == ScopeType.GLOBAL)
        | (
            (RuleConfig.scope_type == ScopeType.RISK_CATEGORY)
            & (RuleConfig.scope_ref_key == risk_category)
        )
        | ((RuleConfig.scope_type == ScopeType.SEGMENT) & (RuleConfig.scope_ref_key == segment))
        | (
            (RuleConfig.scope_type == ScopeType.ADVISOR)
            & (RuleConfig.scope_ref_key == str(resolved_advisor))
        )
        | (
            (RuleConfig.scope_type == ScopeType.INVESTOR)
            & (RuleConfig.scope_ref_key == str(investor_id))
        )
    )

    stmt = (
        select(RuleConfig, RuleDefinition.code)
        .join(RuleDefinition, RuleDefinition.id == RuleConfig.rule_definition_id)
        .where(
            _current_config_filter(),
            RuleDefinition.is_active.is_(True),
            scope_clause,
        )
        .order_by(RuleDefinition.code, RuleConfig.scope_type, RuleConfig.version)
    )
    return [rule_row_from_config(config, code) for config, code in (await db.execute(stmt)).all()]


async def get_severity_bands(db: AsyncSession) -> tuple[SeverityBandDef, ...]:
    rows = list(
        (await db.execute(select(SeverityBand).order_by(SeverityBand.sort_order.desc())))
        .scalars()
        .all()
    )
    if not rows:
        return DEFAULT_SCORING_SETTINGS.bands
    return tuple(
        SeverityBandDef(
            name=Severity(_enum_value(row.name)),
            min_score=_dec(row.min_score),
            max_score=_dec(row.max_score),
            health_deduction=_dec(row.health_deduction),
            colour_token=row.colour_token,
            sort_order=row.sort_order,
        )
        for row in rows
    )


async def get_active_scoring_settings(db: AsyncSession) -> ScoringSettings | None:
    stmt = (
        select(ScoringSettings)
        .where(
            ScoringSettings.is_active.is_(True),
            ScoringSettings.scope_type == ScopeType.GLOBAL,
        )
        .order_by(ScoringSettings.created_at.desc())
    )
    return (await db.execute(stmt)).scalars().first()


async def load_scoring_settings(db: AsyncSession) -> EngineScoringSettings:
    """Scoring weights + severity bands as the engine's frozen dataclass."""
    row = await get_active_scoring_settings(db)
    bands = await get_severity_bands(db)
    if row is None:
        return EngineScoringSettings(
            weight_breach=DEFAULT_SCORING_SETTINGS.weight_breach,
            weight_amount=DEFAULT_SCORING_SETTINGS.weight_amount,
            weight_rule=DEFAULT_SCORING_SETTINGS.weight_rule,
            amount_normalisation_cap=DEFAULT_SCORING_SETTINGS.amount_normalisation_cap,
            max_rule_priority_weight=DEFAULT_SCORING_SETTINGS.max_rule_priority_weight,
            health_formula_version=DEFAULT_SCORING_SETTINGS.health_formula_version,
            bands=bands,
        )
    return EngineScoringSettings(
        weight_breach=_dec(row.weight_breach, DEFAULT_SCORING_SETTINGS.weight_breach),
        weight_amount=_dec(row.weight_amount, DEFAULT_SCORING_SETTINGS.weight_amount),
        weight_rule=_dec(row.weight_rule, DEFAULT_SCORING_SETTINGS.weight_rule),
        amount_normalisation_cap=_dec(
            row.amount_normalisation_cap, DEFAULT_SCORING_SETTINGS.amount_normalisation_cap
        ),
        max_rule_priority_weight=DEFAULT_SCORING_SETTINGS.max_rule_priority_weight,
        health_formula_version=row.health_formula_version or "v1",
        bands=bands,
    )


async def load_engine_config(
    db: AsyncSession,
    investor_ctx: InvestorContext,
    *,
    advisor_id: UUID | str | None = None,
    extra_rows: Sequence[Mapping[str, Any]] | None = None,
) -> EngineConfig:
    """Fully resolved :class:`EngineConfig` for one investor.

    ``extra_rows`` are appended after the persisted rows, which is how
    :func:`preview_impact` evaluates a hypothetical threshold without writing it.
    """
    rows = await load_rule_rows(db, investor_ctx, advisor_id)
    if extra_rows:
        rows = [*rows, *extra_rows]
    scoring = await load_scoring_settings(db)
    return resolve_config(
        rows, scoring, investor_ctx, advisor_id=advisor_id or investor_ctx.advisor_id
    )


# ---------------------------------------------------------------------------
# Authorisation (README section 4 + 17)
# ---------------------------------------------------------------------------
def assert_scope_writable(
    actor: Any,
    scope_type: ScopeType | str,
    *,
    scope_ref_id: UUID | None = None,
    investor: Investor | None = None,
) -> None:
    """Admins write any scope; advisors write investor scope only, when delegated.

    Three separate conditions, each with its own message so the console can tell
    the advisor which one they tripped:

    * role -- global / risk_category / segment / advisor scopes are admin-only;
    * delegation -- ``advisor_profiles.can_override_thresholds`` must be set;
    * ownership -- the investor must be in the advisor's own book.
    """
    scope = ScopeType(_enum_value(scope_type))
    if _is_admin(actor):
        return

    if scope not in ADVISOR_WRITABLE_SCOPES:
        raise PermissionDeniedError(
            "Advisors may only override thresholds at investor scope",
            details={"scope_type": scope.value, "allowed": [s.value for s in ADVISOR_WRITABLE_SCOPES]},
        )

    profile = getattr(actor, "advisor_profile", None)
    if not (profile and profile.can_override_thresholds):
        raise PermissionDeniedError(
            "Threshold overrides are not delegated to this advisor",
            details={"needs": "advisor_profiles.can_override_thresholds"},
        )

    if investor is None:
        raise NotFoundError(f"Investor {scope_ref_id} not found")
    if str(investor.advisor_id) != str(getattr(actor, "id", None)):
        # 404, not 403: a 403 would confirm the client exists in someone else's
        # book (architecture decision 4.7).
        raise NotFoundError(f"Investor {scope_ref_id} not found")


# ---------------------------------------------------------------------------
# Audit
# ---------------------------------------------------------------------------
async def record_audit(
    db: AsyncSession,
    *,
    actor: Any,
    action: AuditAction | str,
    entity_type: str,
    entity_id: UUID,
    before: Mapping[str, Any] | None = None,
    after: Mapping[str, Any] | None = None,
    ip_address: str | None = None,
) -> AuditLog:
    """Append one immutable governance row. Callers must not skip this."""
    log = AuditLog(
        actor_user_id=getattr(actor, "id", actor),
        action=str(_enum_value(action)),
        entity_type=entity_type,
        entity_id=entity_id,
        before_json=_jsonable(dict(before)) if before is not None else None,
        after_json=_jsonable(dict(after)) if after is not None else None,
        ip_address=(ip_address or None) if ip_address is None else ip_address[:45],
    )
    db.add(log)
    return log


def config_audit_payload(config: RuleConfig | None) -> dict[str, Any] | None:
    if config is None:
        return None
    return _jsonable(
        {
            "rule_config_id": config.id,
            "scope_type": _enum_value(config.scope_type),
            "scope_ref_key": config.scope_ref_key,
            "params_json": dict(config.params_json or {}),
            "priority_weight": config.priority_weight,
            "min_opportunity_amount": config.min_opportunity_amount,
            "is_enabled": config.is_enabled,
            "version": config.version,
        }
    )


# ---------------------------------------------------------------------------
# The versioned write
# ---------------------------------------------------------------------------
async def upsert_rule_config(
    db: AsyncSession,
    *,
    rule_code: str,
    actor: Any,
    scope_type: ScopeType | str = ScopeType.GLOBAL,
    scope_ref_key: str | None = None,
    scope_ref_id: UUID | str | None = None,
    params: Mapping[str, Any] | None = None,
    priority_weight: int | None = None,
    min_opportunity_amount: Decimal | None = None,
    is_enabled: bool | None = None,
    ip_address: str | None = None,
    note: str | None = None,
    audit: bool = True,
) -> tuple[RuleConfig, RuleConfig | None]:
    """Write a **new version** of one scoped threshold set. Never updates in place.

    Returns ``(new_config, superseded_config)``.

    The sequence, in one transaction:

    1. authorise the scope for this actor;
    2. validate the params against ``param_schema_json`` and drop unknown keys;
    3. retire the current row -- clear ``is_enabled`` so the partial unique index
       admits the successor, and flush so Postgres sees the gap;
    4. insert the successor at ``version + 1`` with ``effective_from = now``;
    5. chain the predecessor via ``superseded_by_id``;
    6. append an ``audit_logs`` row carrying both states.

    Callers own the commit, so a route can bundle the write with anything else it
    needs to do atomically.
    """
    definition = await get_rule_definition(db, rule_code)
    scope, ref_key, ref_id = _normalise_scope(scope_type, scope_ref_key, scope_ref_id)

    investor: Investor | None = None
    if scope == ScopeType.INVESTOR.value and ref_id is not None:
        investor = await db.get(Investor, ref_id)
        if investor is None:
            raise NotFoundError(f"Investor {ref_id} not found")
    elif scope == ScopeType.ADVISOR.value and ref_id is not None:
        advisor = await db.get(User, ref_id)
        if advisor is None:
            raise NotFoundError(f"Advisor {ref_id} not found")

    assert_scope_writable(actor, scope, scope_ref_id=ref_id, investor=investor)

    clean_params = filter_and_validate_params(definition, params or {})

    previous = await find_current_config(db, definition.id, scope, ref_key)
    before = config_audit_payload(previous)

    if previous is not None:
        # Retire the predecessor first: the partial unique index allows exactly
        # one is_enabled row per (rule, scope, key), so the flag has to be
        # cleared before the successor is inserted.
        previous.is_enabled = False
        await db.flush()

    new_config = RuleConfig(
        rule_definition_id=definition.id,
        scope_type=ScopeType(scope),
        scope_ref_key=ref_key,
        scope_ref_id=ref_id,
        params_json=clean_params,
        priority_weight=priority_weight,
        min_opportunity_amount=min_opportunity_amount,
        is_enabled=True if is_enabled is None else bool(is_enabled),
        version=(previous.version + 1) if previous is not None else 1,
        effective_from=datetime.now(timezone.utc),
        created_by=getattr(actor, "id", actor),
    )
    db.add(new_config)
    await db.flush()

    if previous is not None:
        previous.superseded_by_id = new_config.id
        await db.flush()

    if audit:
        after = config_audit_payload(new_config) or {}
        if note:
            after = {**after, "note": note}
        await record_audit(
            db,
            actor=actor,
            action=AuditAction.RULE_CONFIG_UPDATED,
            entity_type="rule_configs",
            entity_id=new_config.id,
            before=before,
            after=after,
            ip_address=ip_address,
        )
    return new_config, previous


async def soft_delete_rule_definition(
    db: AsyncSession, *, definition: RuleDefinition, actor: Any, ip_address: str | None = None
) -> RuleDefinition:
    """Disable a rule. System rules and rules with history are never hard-deleted.

    README section 17: "Deleting a ``rule_definition`` is soft-only when
    historical insights reference it", and system rules "cannot be deleted, only
    disabled". Both collapse to the same safe behaviour, so this is the only
    delete path the API exposes.
    """
    before = {"code": definition.code, "is_active": definition.is_active}
    definition.is_active = False
    await db.flush()
    await record_audit(
        db,
        actor=actor,
        action=AuditAction.RULE_DEFINITION_UPDATED,
        entity_type="rule_definitions",
        entity_id=definition.id,
        before=before,
        after={"code": definition.code, "is_active": False, "soft_deleted": True},
        ip_address=ip_address,
    )
    return definition


# ---------------------------------------------------------------------------
# Model portfolio validation
# ---------------------------------------------------------------------------
def validate_allocation_bands(bands: Iterable[Any]) -> list[dict[str, Any]]:
    """Σ target == 100 (±0.01) and min <= target <= max per band.

    Raises a 422 naming every offending asset class, because the admin editor
    renders that list inline against the row that is wrong.
    """
    rows = [
        {
            "asset_class": str(_enum_value(getattr(b, "asset_class", None) or b["asset_class"])),
            "min_pct": _dec(getattr(b, "min_pct", None) if hasattr(b, "min_pct") else b["min_pct"]),
            "target_pct": _dec(
                getattr(b, "target_pct", None) if hasattr(b, "target_pct") else b["target_pct"]
            ),
            "max_pct": _dec(getattr(b, "max_pct", None) if hasattr(b, "max_pct") else b["max_pct"]),
        }
        for b in bands
    ]
    if not rows:
        raise ValidationError(
            "A model portfolio needs at least one allocation band",
            details={"allocations": []},
        )

    problems: list[dict[str, Any]] = []
    valid_classes = {a.value for a in AssetClass}
    seen: set[str] = set()
    for row in rows:
        if row["asset_class"] not in valid_classes:
            problems.append({"asset_class": row["asset_class"], "problem": "unknown asset class"})
            continue
        if row["asset_class"] in seen:
            problems.append({"asset_class": row["asset_class"], "problem": "duplicated"})
        seen.add(row["asset_class"])
        if not (row["min_pct"] <= row["target_pct"] <= row["max_pct"]):
            problems.append(
                {
                    "asset_class": row["asset_class"],
                    "problem": "min_pct <= target_pct <= max_pct is violated",
                    "min_pct": str(row["min_pct"]),
                    "target_pct": str(row["target_pct"]),
                    "max_pct": str(row["max_pct"]),
                }
            )

    total = sum((row["target_pct"] for row in rows), ZERO)
    if abs(total - Decimal("100")) > ALLOCATION_TOLERANCE:
        problems.append(
            {
                "problem": "target_pct must sum to 100",
                "total_target_pct": str(total),
                "difference": str(total - Decimal("100")),
            }
        )

    if problems:
        raise ValidationError(
            "Model portfolio allocations are invalid",
            details={"total_target_pct": str(total), "problems": problems},
        )
    return rows


# ---------------------------------------------------------------------------
# Context building (ORM -> pure engine dataclasses)
# ---------------------------------------------------------------------------
def build_investor_context(
    investor: Investor, model_portfolio: ModelPortfolio | None = None
) -> InvestorContext:
    model_ref: ModelPortfolioRef | None = None
    source = model_portfolio if model_portfolio is not None else investor.model_portfolio
    if source is not None:
        model_ref = ModelPortfolioRef(
            id=source.id,
            name=source.name,
            risk_category=RiskCategory(_enum_value(source.risk_category)),
            version=source.version,
            bands=tuple(
                AllocationBand(
                    asset_class=AssetClass(_enum_value(a.asset_class)),
                    min_pct=_dec(a.min_pct),
                    target_pct=_dec(a.target_pct),
                    max_pct=_dec(a.max_pct),
                )
                for a in sorted(source.allocations, key=lambda a: str(_enum_value(a.asset_class)))
            ),
        )
    return InvestorContext(
        id=investor.id,
        full_name=investor.full_name,
        risk_category=RiskCategory(_enum_value(investor.risk_category)),
        segment=Segment(_enum_value(investor.segment)),
        advisor_id=investor.advisor_id,
        client_code=investor.client_code or "",
        age_band=str(_enum_value(investor.age_band)) if investor.age_band else None,
        investment_objective=(
            str(_enum_value(investor.investment_objective))
            if investor.investment_objective
            else None
        ),
        investment_horizon_years=investor.investment_horizon_years,
        model_portfolio=model_ref,
    )


def _instrument_ref(instrument: Instrument) -> InstrumentRef:
    from app.core.constants import InstrumentType

    return InstrumentRef(
        id=instrument.id,
        name=instrument.name,
        instrument_type=InstrumentType(_enum_value(instrument.instrument_type)),
        asset_class=AssetClass(_enum_value(instrument.asset_class)),
        isin=instrument.isin,
        sub_category=instrument.sub_category,
        sector=instrument.sector,
        industry=instrument.industry,
        amc_or_issuer=instrument.amc_or_issuer,
        benchmark_name=instrument.benchmark_name,
        is_unmapped=instrument.is_unmapped,
    )


async def build_portfolio_context(
    db: AsyncSession, snapshot: PortfolioSnapshot
) -> PortfolioContext:
    """A normalised, aggregated :class:`PortfolioContext` for one snapshot.

    Mirrors what the analysis service does on the write path, but reads only --
    the impact preview must never touch a row.
    """
    from app.engine.metrics.aggregator import attach_metrics
    from app.engine.normalisation.normaliser import normalise

    holdings = list(
        (
            await db.execute(
                select(Holding)
                .options(selectinload(Holding.instrument))
                .where(Holding.snapshot_id == snapshot.id)
                .order_by(Holding.created_at, Holding.id)
            )
        )
        .scalars()
        .all()
    )

    rows: list[HoldingRow] = []
    fund_ids: set[UUID] = set()
    for holding in holdings:
        instrument = holding.instrument
        fund_ids.add(instrument.id)
        rows.append(
            HoldingRow(
                id=holding.id,
                instrument=_instrument_ref(instrument),
                units=_dec(holding.units),
                current_price=_dec(holding.current_price),
                current_value=_dec(holding.current_value),
                invested_value=_dec(holding.invested_value),
                avg_cost_price=(
                    _dec(holding.avg_cost_price) if holding.avg_cost_price is not None else None
                ),
                price_date=holding.price_date,
                holding_since=holding.holding_since,
                folio_number=holding.folio_number,
                asset_class_override=holding.asset_class_override,
                sector_override=holding.sector_override,
            )
        )

    constituents: list[FundConstituent] = []
    if fund_ids:
        look_through = list(
            (
                await db.execute(
                    select(FundHolding)
                    .where(FundHolding.fund_instrument_id.in_(fund_ids))
                    .order_by(FundHolding.fund_instrument_id, FundHolding.weight_pct.desc())
                )
            )
            .scalars()
            .all()
        )
        constituents = [
            FundConstituent(
                fund_instrument_id=fh.fund_instrument_id,
                underlying_name=fh.underlying_name,
                weight_pct=_dec(fh.weight_pct),
                underlying_isin=fh.underlying_isin,
                underlying_instrument_id=fh.underlying_instrument_id,
                sector=fh.sector,
            )
            for fh in look_through
        ]

    ctx = PortfolioContext(
        snapshot_id=snapshot.id,
        portfolio_id=snapshot.portfolio_id,
        as_of_date=snapshot.as_of_date,
        holdings=rows,
        cash_balance=ZERO,  # cash arrives as ordinary holdings; do not double count
        fund_constituents=constituents,
    )
    ctx = normalise(ctx)
    attach_metrics(ctx)
    return ctx


# ---------------------------------------------------------------------------
# Impact preview - Demo Scenario 5
# ---------------------------------------------------------------------------
def _run_pipeline():
    """Late-bound handle on the one real pipeline.

    The simulator, the analysis service and this preview must all run the *same*
    engine or they will drift; importing it lazily keeps the admin routes
    importable while the engine package is still being assembled.
    """
    try:
        from app.engine.pipeline import run_pipeline  # type: ignore[attr-defined]

        return run_pipeline
    except ImportError:
        pass
    try:  # some assemblies export it from the package root
        from app.engine import run_pipeline  # type: ignore[attr-defined]

        return run_pipeline
    except ImportError as exc:  # pragma: no cover - surfaced to the operator
        raise ConflictError(
            "The analysis engine pipeline is not available yet, so impact preview "
            "cannot be computed. Thresholds can still be edited and versioned.",
            details={"missing": "app.engine.pipeline.run_pipeline"},
        ) from exc


async def _investors_in_scope(
    db: AsyncSession,
    scope: str,
    ref_key: str | None,
    ref_id: UUID | None,
    limit: int,
) -> list[Investor]:
    stmt = (
        select(Investor)
        .options(
            selectinload(Investor.model_portfolio).selectinload(ModelPortfolio.allocations)
        )
        .where(Investor.is_active.is_(True))
    )
    if scope == ScopeType.RISK_CATEGORY.value:
        stmt = stmt.where(Investor.risk_category == RiskCategory(ref_key))
    elif scope == ScopeType.SEGMENT.value:
        stmt = stmt.where(Investor.segment == Segment(ref_key))
    elif scope == ScopeType.ADVISOR.value:
        stmt = stmt.where(Investor.advisor_id == ref_id)
    elif scope == ScopeType.INVESTOR.value:
        stmt = stmt.where(Investor.id == ref_id)
    stmt = stmt.order_by(Investor.client_code).limit(limit + 1)
    return list((await db.execute(stmt)).scalars().all())


async def _latest_snapshot(db: AsyncSession, investor_id: UUID) -> PortfolioSnapshot | None:
    stmt = (
        select(PortfolioSnapshot)
        .join(Portfolio, Portfolio.id == PortfolioSnapshot.portfolio_id)
        .where(Portfolio.investor_id == investor_id, PortfolioSnapshot.is_latest.is_(True))
        .order_by(Portfolio.is_primary.desc(), PortfolioSnapshot.as_of_date.desc())
    )
    return (await db.execute(stmt)).scalars().first()


async def _open_insight_index(db: AsyncSession, investor_id: UUID) -> dict[str, Insight]:
    """Currently open insights keyed by fingerprint, so the preview can point at
    the very rows the advisor is looking at rather than at abstract findings."""
    from app.core.constants import InsightStatus

    stmt = (
        select(Insight)
        .where(
            Insight.investor_id == investor_id,
            Insight.status.in_(
                [InsightStatus.OPEN, InsightStatus.ACKNOWLEDGED, InsightStatus.SNOOZED]
            ),
        )
        .order_by(Insight.created_at.desc())
    )
    index: dict[str, Insight] = {}
    for insight in (await db.execute(stmt)).scalars().all():
        index.setdefault(insight.insight_fingerprint, insight)
    return index


def _finding_key(scored: Any) -> str:
    from app.utils.hashing import insight_fingerprint

    finding = scored.finding
    return insight_fingerprint(
        finding.rule_code, str(_enum_value(finding.dimension)), finding.dimension_value
    )


def _delta_payload(scored: Any, insight: Insight | None) -> dict[str, Any]:
    finding = scored.finding
    return {
        "insight_fingerprint": _finding_key(scored),
        "insight_id": insight.id if insight is not None else None,
        "rule_code": finding.rule_code,
        "dimension": str(_enum_value(finding.dimension)),
        "dimension_value": finding.dimension_value,
        "severity": _enum_value(scored.severity),
        "observed_value": _dec(finding.observed_value),
        "threshold_value": _dec(finding.threshold_value),
        "affected_amount": _dec(finding.affected_amount),
        "title": finding.title or "",
    }


async def preview_impact(
    db: AsyncSession,
    *,
    rule_code: str,
    actor: Any,
    scope_type: ScopeType | str,
    scope_ref_key: str | None = None,
    scope_ref_id: UUID | str | None = None,
    params: Mapping[str, Any] | None = None,
    priority_weight: int | None = None,
    min_opportunity_amount: Decimal | None = None,
    is_enabled: bool | None = None,
    max_investors: int = 200,
) -> dict[str, Any]:
    """"N insights would change" -- computed against a hypothetical config.

    **Nothing is written.** No ``analysis_run``, no ``insight``, no
    ``rule_config``. The proposed row is synthesised in memory, appended to the
    rows the resolver already sees, and the *same* pure pipeline the real
    analysis uses is run twice per investor -- once with today's config, once with
    the proposal -- over the latest snapshot. The two ``EngineResult`` objects are
    then diffed by ``insight_fingerprint``:

    * present before, absent after  -> **resolved**
    * absent before, present after  -> **added**
    * present in both, band moved   -> **severity change**

    Findings that survive with the same severity are not reported: the console
    only needs what would visibly move. Where a baseline finding matches a
    persisted open insight, its id is attached so the UI can highlight the actual
    card that would disappear.
    """
    definition = await get_rule_definition(db, rule_code)
    scope, ref_key, ref_id = _normalise_scope(scope_type, scope_ref_key, scope_ref_id)

    investor_row: Investor | None = None
    if scope == ScopeType.INVESTOR.value and ref_id is not None:
        investor_row = await db.get(Investor, ref_id)
        if investor_row is None:
            raise NotFoundError(f"Investor {ref_id} not found")
    assert_scope_writable(actor, scope, scope_ref_id=ref_id, investor=investor_row)

    clean_params = filter_and_validate_params(definition, params or {})
    existing = await find_current_config(db, definition.id, scope, ref_key)

    # The hypothetical row: what the scope would hold after the save. Params are
    # merged onto whatever that scope already overrides, exactly as the upsert
    # body would be applied.
    proposed_params = {**dict(existing.params_json or {}), **clean_params} if existing else dict(
        clean_params
    )
    proposed_row = {
        "rule_code": definition.code,
        "rule_definition_id": definition.id,
        "rule_config_id": existing.id if existing else None,
        "scope_type": scope,
        "scope_ref_key": ref_key,
        "scope_ref_id": ref_id,
        "params": proposed_params,
        "priority_weight": priority_weight
        if priority_weight is not None
        else (existing.priority_weight if existing else None),
        "min_opportunity_amount": min_opportunity_amount
        if min_opportunity_amount is not None
        else (existing.min_opportunity_amount if existing else None),
        "is_enabled": is_enabled if is_enabled is not None else (existing.is_enabled if existing else None),
        # One above the row it would replace, so it wins its own scope.
        "version": (existing.version + 1) if existing else 1,
    }

    run_pipeline = _run_pipeline()
    candidates = await _investors_in_scope(db, scope, ref_key, ref_id, max_investors)
    truncated = len(candidates) > max_investors
    candidates = candidates[:max_investors]

    scoring = await load_scoring_settings(db)
    warnings: list[str] = []
    if truncated:
        warnings.append(
            f"Preview capped at {max_investors} investors; the scope holds more."
        )

    per_investor: list[dict[str, Any]] = []
    evaluated = skipped = 0
    total_resolved = total_added = total_severity = 0
    at_risk_before = at_risk_after = ZERO
    health_deltas: list[Decimal] = []
    fingerprint_before = fingerprint_after = ""
    params_before_effective: dict[str, Any] = {}
    params_after_effective: dict[str, Any] = {}

    for investor in candidates:
        snapshot = await _latest_snapshot(db, investor.id)
        if snapshot is None:
            skipped += 1
            continue

        ctx = await build_portfolio_context(db, snapshot)
        if not ctx.is_analysable:
            skipped += 1
            continue

        investor_ctx = build_investor_context(investor)
        base_rows = await load_rule_rows(db, investor, investor.advisor_id)
        base_config = resolve_config(
            base_rows, scoring, investor_ctx, advisor_id=investor.advisor_id
        )
        next_config = resolve_config(
            [*base_rows, proposed_row], scoring, investor_ctx, advisor_id=investor.advisor_id
        )

        if not fingerprint_before:
            fingerprint_before = base_config.fingerprint
            fingerprint_after = next_config.fingerprint
            if definition.code in base_config.rules:
                params_before_effective = dict(base_config.rules[definition.code].params)
            if definition.code in next_config.rules:
                params_after_effective = dict(next_config.rules[definition.code].params)

        # The pipeline deep-copies its input before normalising, so the same
        # context can back both runs and the two results are genuinely
        # comparable - identical holdings, only the config differs.
        before_result = run_pipeline(ctx, investor_ctx, base_config)
        after_result = run_pipeline(ctx, investor_ctx, next_config)

        open_insights = await _open_insight_index(db, investor.id)
        before_map = {_finding_key(s): s for s in before_result.scored}
        after_map = {_finding_key(s): s for s in after_result.scored}

        resolved = [
            _delta_payload(before_map[key], open_insights.get(key))
            for key in sorted(before_map.keys() - after_map.keys())
        ]
        added = [
            _delta_payload(after_map[key], None)
            for key in sorted(after_map.keys() - before_map.keys())
        ]
        severity_changes: list[dict[str, Any]] = []
        for key in sorted(before_map.keys() & after_map.keys()):
            b, a = before_map[key], after_map[key]
            if _enum_value(b.severity) == _enum_value(a.severity):
                continue
            severity_changes.append(
                {
                    "insight_fingerprint": key,
                    "insight_id": (open_insights.get(key).id if open_insights.get(key) else None),
                    "rule_code": b.finding.rule_code,
                    "dimension_value": b.finding.dimension_value,
                    "severity_before": _enum_value(b.severity),
                    "severity_after": _enum_value(a.severity),
                    "threshold_before": _dec(b.finding.threshold_value),
                    "threshold_after": _dec(a.finding.threshold_value),
                    "affected_amount_before": _dec(b.finding.affected_amount),
                    "affected_amount_after": _dec(a.finding.affected_amount),
                    "priority_score_before": _dec(b.priority_score),
                    "priority_score_after": _dec(a.priority_score),
                }
            )

        health_before = _dec(before_result.health.score) if before_result.health else None
        health_after = _dec(after_result.health.score) if after_result.health else None
        health_delta = (
            (health_after - health_before)
            if health_before is not None and health_after is not None
            else None
        )
        if health_delta is not None:
            health_deltas.append(health_delta)

        at_risk_before += _dec(before_result.total_amount_at_risk)
        at_risk_after += _dec(after_result.total_amount_at_risk)
        total_resolved += len(resolved)
        total_added += len(added)
        total_severity += len(severity_changes)
        evaluated += 1

        base_rule_cfg = base_config.rules.get(definition.code)
        next_rule_cfg = next_config.rules.get(definition.code)
        threshold_key = next(iter(clean_params), None)

        if resolved or added or severity_changes:
            per_investor.append(
                {
                    "investor_id": investor.id,
                    "client_code": investor.client_code,
                    "full_name": investor.full_name,
                    "risk_category": _enum_value(investor.risk_category),
                    "segment": _enum_value(investor.segment),
                    "advisor_id": investor.advisor_id,
                    "insights_before": len(before_map),
                    "insights_after": len(after_map),
                    "insights_resolved": resolved,
                    "insights_added": added,
                    "severity_changes": severity_changes,
                    "health_score_before": health_before,
                    "health_score_after": health_after,
                    "health_score_delta": health_delta,
                    "amount_at_risk_before": _dec(before_result.total_amount_at_risk),
                    "amount_at_risk_after": _dec(after_result.total_amount_at_risk),
                    "threshold_before": (
                        _dec(base_rule_cfg.get(threshold_key))
                        if base_rule_cfg and threshold_key
                        else None
                    ),
                    "threshold_after": (
                        _dec(next_rule_cfg.get(threshold_key))
                        if next_rule_cfg and threshold_key
                        else None
                    ),
                }
            )

    if evaluated == 0 and skipped:
        warnings.append("No investor in this scope has an analysable snapshot yet.")

    average_delta = (
        (sum(health_deltas, ZERO) / Decimal(len(health_deltas))).quantize(Decimal("0.01"))
        if health_deltas
        else ZERO
    )

    return {
        "rule_code": definition.code,
        "scope_label": scope_label(scope, ref_key, ref_id),
        "persisted": False,
        "investors_in_scope": len(candidates),
        "investors_evaluated": evaluated,
        "investors_skipped": skipped,
        "insights_resolved": total_resolved,
        "insights_added": total_added,
        "severity_changes_count": total_severity,
        "net_insight_change": total_added - total_resolved,
        "total_amount_at_risk_before": at_risk_before,
        "total_amount_at_risk_after": at_risk_after,
        "total_amount_at_risk_delta": at_risk_after - at_risk_before,
        "average_health_score_delta": average_delta,
        "config_fingerprint_before": fingerprint_before,
        "config_fingerprint_after": fingerprint_after,
        "params_before": _jsonable(params_before_effective),
        "params_after": _jsonable(params_after_effective),
        "summary": _impact_summary(total_resolved, total_added, total_severity, evaluated),
        "per_investor": per_investor,
        "warnings": warnings,
    }


def _impact_summary(resolved: int, added: int, severity: int, evaluated: int) -> str:
    """The sentence the console renders verbatim above the diff table."""
    if evaluated == 0:
        return "No portfolios in this scope could be evaluated."
    parts: list[str] = []
    if resolved:
        parts.append(f"{resolved} insight{'s' if resolved != 1 else ''} would resolve")
    if added:
        parts.append(f"{added} insight{'s' if added != 1 else ''} would appear")
    if severity:
        parts.append(f"severity mix changes on {severity}")
    if not parts:
        return f"No change across {evaluated} portfolio{'s' if evaluated != 1 else ''}."
    return ", ".join(parts) + f" across {evaluated} portfolio{'s' if evaluated != 1 else ''}."


# ---------------------------------------------------------------------------
# Small read helpers the routes share
# ---------------------------------------------------------------------------
async def rule_fired_counts(db: AsyncSession) -> dict[UUID, tuple[int, int]]:
    """``rule_definition_id -> (insights ever produced, insights currently open)``."""
    from app.core.constants import InsightStatus

    stmt = select(
        Insight.rule_definition_id,
        func.count(Insight.id),
        func.count(Insight.id).filter(Insight.status == InsightStatus.OPEN),
    ).group_by(Insight.rule_definition_id)
    return {row[0]: (row[1], row[2]) for row in (await db.execute(stmt)).all()}


async def config_counts(db: AsyncSession) -> dict[UUID, int]:
    stmt = (
        select(RuleConfig.rule_definition_id, func.count(RuleConfig.id))
        .where(_current_config_filter())
        .group_by(RuleConfig.rule_definition_id)
    )
    return {row[0]: row[1] for row in (await db.execute(stmt)).all()}


def default_min_opportunity_amount() -> Decimal:
    return Decimal(DEFAULT_MIN_OPPORTUNITY_AMOUNT)


def disclaimer() -> str:
    return DISCLAIMER


async def load_model_portfolio(db: AsyncSession, model_id: UUID) -> ModelPortfolio:
    stmt = (
        select(ModelPortfolio)
        .options(selectinload(ModelPortfolio.allocations))
        .where(ModelPortfolio.id == model_id)
    )
    model = (await db.execute(stmt)).scalars().first()
    if model is None:
        raise NotFoundError(f"Model portfolio {model_id} not found")
    return model


def model_portfolio_payload(model: ModelPortfolio) -> dict[str, Any]:
    allocations = sorted(model.allocations, key=lambda a: str(_enum_value(a.asset_class)))
    return {
        "id": model.id,
        "name": model.name,
        "risk_category": _enum_value(model.risk_category),
        "description": model.description,
        "version": model.version,
        "is_active": model.is_active,
        "created_by": model.created_by,
        "allocations": [
            {
                "asset_class": _enum_value(a.asset_class),
                "min_pct": _dec(a.min_pct),
                "target_pct": _dec(a.target_pct),
                "max_pct": _dec(a.max_pct),
            }
            for a in allocations
        ],
        "total_target_pct": sum((_dec(a.target_pct) for a in allocations), ZERO),
    }


def replace_allocations(
    model: ModelPortfolio,
    bands: Sequence[Mapping[str, Any]],
    *,
    id_factory: Any = None,
) -> None:
    """Swap a model's bands wholesale, after :func:`validate_allocation_bands`.

    ``id_factory(asset_class) -> UUID`` lets the seeds mint deterministic band
    ids so a truncate-and-reseed reproduces the database byte for byte. The API
    leaves it unset and takes ordinary random keys.
    """
    model.allocations.clear()
    for band in bands:
        asset_class = AssetClass(str(_enum_value(band["asset_class"])))
        allocation = ModelAllocation(
            asset_class=asset_class,
            min_pct=_dec(band["min_pct"]),
            target_pct=_dec(band["target_pct"]),
            max_pct=_dec(band["max_pct"]),
        )
        if id_factory is not None:
            allocation.id = id_factory(asset_class.value)
        model.allocations.append(allocation)
