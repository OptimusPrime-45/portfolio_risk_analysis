"""``/admin/rules`` - rule catalogue, scoped threshold versions, impact preview.

Mounted under ``/api/v1/admin`` by ``app/api/v1/router.py``.

Read endpoints and definition edits are admin-only. The one exception is the
config upsert: README section 4 grants an advisor "client-level threshold
override" when the delegation flag is set, so that route admits either role and
hands the decision to
:func:`app.services.config_service.assert_scope_writable`, which enforces role,
delegation and book ownership separately.
"""
from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, status

from app.core.constants import AuditAction, ScopeType
from app.core.dependencies import DbSession, client_ip, get_current_user, require_admin
from app.core.exceptions import ConflictError, ValidationError
from app.engine.config_resolver import scope_label
from app.models.config import RuleDefinition
from app.schemas.admin import (
    ActiveScopeSummary,
    PreviewImpactRequest,
    PreviewImpactResponse,
    RuleConfigUpsert,
    RuleConfigVersion,
    RuleConfigsResponse,
    RuleCreate,
    RuleDetail,
    RuleSummary,
    RuleUpdate,
)
from app.services import config_service as svc

router = APIRouter()


# ---------------------------------------------------------------------------
# Serialisation helpers
# ---------------------------------------------------------------------------
def _scope_label_of(config) -> str:
    return scope_label(
        svc._enum_value(config.scope_type), config.scope_ref_key, config.scope_ref_id
    )


def _active_scope(config) -> ActiveScopeSummary:
    return ActiveScopeSummary(
        rule_config_id=config.id,
        scope_type=svc._enum_value(config.scope_type),
        scope_ref_key=config.scope_ref_key,
        scope_ref_id=config.scope_ref_id,
        scope_label=_scope_label_of(config),
        params_json=dict(config.params_json or {}),
        priority_weight=config.priority_weight,
        min_opportunity_amount=config.min_opportunity_amount,
        is_enabled=config.is_enabled,
        version=config.version,
        effective_from=config.effective_from,
    )


def _config_version(config, rule_code: str, creator_email: str | None = None) -> RuleConfigVersion:
    return RuleConfigVersion(
        id=config.id,
        rule_definition_id=config.rule_definition_id,
        rule_code=rule_code,
        scope_type=svc._enum_value(config.scope_type),
        scope_ref_key=config.scope_ref_key,
        scope_ref_id=config.scope_ref_id,
        scope_label=_scope_label_of(config),
        params_json=dict(config.params_json or {}),
        priority_weight=config.priority_weight,
        min_opportunity_amount=config.min_opportunity_amount,
        is_enabled=config.is_enabled,
        version=config.version,
        effective_from=config.effective_from,
        superseded_by_id=config.superseded_by_id,
        is_current=config.superseded_by_id is None,
        created_by=config.created_by,
        created_by_email=creator_email,
        created_at=config.created_at,
    )


def _summary(
    definition: RuleDefinition,
    scopes: list,
    fired: tuple[int, int],
    config_count: int,
) -> RuleSummary:
    return RuleSummary(
        id=definition.id,
        code=definition.code,
        name=definition.name,
        description=definition.description,
        insight_type=svc._enum_value(definition.insight_type),
        dimension=svc._enum_value(definition.dimension),
        default_params_json=dict(definition.default_params_json or {}),
        default_priority_weight=definition.default_priority_weight,
        is_system=definition.is_system,
        is_active=definition.is_active,
        active_scopes=[_active_scope(c) for c in scopes],
        config_count=config_count,
        fired_count=fired[0],
        open_count=fired[1],
    )


# ---------------------------------------------------------------------------
# Catalogue
# ---------------------------------------------------------------------------
@router.get("/rules", response_model=list[RuleSummary], tags=["admin:rules"])
async def list_rules(
    db: DbSession,
    _admin=Depends(require_admin),
    include_inactive: bool = Query(default=True),
) -> list[RuleSummary]:
    """Rule catalogue with each rule's live scopes and how often it has fired."""
    definitions = await svc.list_rule_definitions(db, include_inactive=include_inactive)
    fired = await svc.rule_fired_counts(db)
    counts = await svc.config_counts(db)

    out: list[RuleSummary] = []
    for definition in definitions:
        scopes = await svc.current_configs_for_rule(db, definition.id)
        out.append(
            _summary(
                definition,
                scopes,
                fired.get(definition.id, (0, 0)),
                counts.get(definition.id, 0),
            )
        )
    return out


@router.post(
    "/rules",
    response_model=RuleDetail,
    status_code=status.HTTP_201_CREATED,
    tags=["admin:rules"],
)
async def create_rule(
    payload: RuleCreate,
    request: Request,
    db: DbSession,
    admin=Depends(require_admin),
) -> RuleDetail:
    """Define a custom (non-system) rule.

    ``is_system`` is forced false: only the seeded catalogue is system-owned, and
    only system rules are protected from deletion.
    """
    from sqlalchemy import select

    existing = (
        await db.execute(select(RuleDefinition).where(RuleDefinition.code == payload.code))
    ).scalar_one_or_none()
    if existing is not None:
        raise ConflictError(
            f"Rule '{payload.code}' already exists", details={"rule_id": str(existing.id)}
        )

    definition = RuleDefinition(
        code=payload.code,
        name=payload.name,
        description=payload.description,
        insight_type=payload.insight_type,
        dimension=payload.dimension,
        default_params_json=svc._jsonable(payload.default_params_json),
        param_schema_json=svc._jsonable(payload.param_schema_json),
        explanation_template=payload.explanation_template,
        action_template=payload.action_template,
        default_priority_weight=payload.default_priority_weight,
        is_system=False,
        is_active=True,
    )
    db.add(definition)
    await db.flush()

    await svc.record_audit(
        db,
        actor=admin,
        action=AuditAction.RULE_DEFINITION_CREATED,
        entity_type="rule_definitions",
        entity_id=definition.id,
        before=None,
        after={
            "code": definition.code,
            "name": definition.name,
            "insight_type": svc._enum_value(definition.insight_type),
            "dimension": svc._enum_value(definition.dimension),
            "default_params_json": definition.default_params_json,
            "default_priority_weight": definition.default_priority_weight,
            "is_system": False,
        },
        ip_address=client_ip(request),
    )

    if payload.seed_global_config and payload.default_params_json:
        await svc.upsert_rule_config(
            db,
            rule_code=definition.code,
            actor=admin,
            scope_type=ScopeType.GLOBAL,
            params=payload.default_params_json,
            priority_weight=payload.default_priority_weight,
            min_opportunity_amount=svc.default_min_opportunity_amount(),
            ip_address=client_ip(request),
            note="Created alongside the rule definition",
        )

    await db.commit()
    await db.refresh(definition)
    return await _detail(db, definition)


async def _detail(db, definition: RuleDefinition) -> RuleDetail:
    fired = await svc.rule_fired_counts(db)
    scopes = await svc.current_configs_for_rule(db, definition.id)
    base = _summary(definition, scopes, fired.get(definition.id, (0, 0)), len(scopes))
    return RuleDetail(
        **base.model_dump(),
        param_schema_json=dict(definition.param_schema_json or {}),
        explanation_template=definition.explanation_template,
        action_template=definition.action_template,
    )


@router.get("/rules/{code}", response_model=RuleDetail, tags=["admin:rules"])
async def get_rule(code: str, db: DbSession, _admin=Depends(require_admin)) -> RuleDetail:
    """One rule plus the ``param_schema_json`` that renders its admin form."""
    definition = await svc.get_rule_definition(db, code)
    return await _detail(db, definition)


@router.patch("/rules/{code}", response_model=RuleDetail, tags=["admin:rules"])
async def update_rule(
    code: str,
    payload: RuleUpdate,
    request: Request,
    db: DbSession,
    admin=Depends(require_admin),
) -> RuleDetail:
    """Enable/disable a rule or edit its copy.

    A system rule can never be deleted, only disabled (``is_active = false``),
    and its ``code``, ``insight_type`` and ``dimension`` are immutable because
    the engine binds to them.
    """
    definition = await svc.get_rule_definition(db, code)
    before = {
        "name": definition.name,
        "description": definition.description,
        "explanation_template": definition.explanation_template,
        "action_template": definition.action_template,
        "default_priority_weight": definition.default_priority_weight,
        "default_params_json": dict(definition.default_params_json or {}),
        "param_schema_json": dict(definition.param_schema_json or {}),
        "is_active": definition.is_active,
    }

    updates = payload.model_dump(exclude_unset=True, exclude_none=True)
    if not updates:
        raise ValidationError("No fields to update")
    for field in ("default_params_json", "param_schema_json"):
        if field in updates:
            updates[field] = svc._jsonable(updates[field])
    for field, value in updates.items():
        setattr(definition, field, value)
    await db.flush()

    await svc.record_audit(
        db,
        actor=admin,
        action=AuditAction.RULE_DEFINITION_UPDATED,
        entity_type="rule_definitions",
        entity_id=definition.id,
        before=before,
        after={**before, **updates, "is_system": definition.is_system},
        ip_address=client_ip(request),
    )
    await db.commit()
    await db.refresh(definition)
    return await _detail(db, definition)


@router.delete("/rules/{code}", response_model=RuleDetail, tags=["admin:rules"])
async def disable_rule(
    code: str,
    request: Request,
    db: DbSession,
    admin=Depends(require_admin),
) -> RuleDetail:
    """Soft delete only. A rule cited by a historical insight must stay
    resolvable, so the delete verb disables rather than removes (README 17)."""
    definition = await svc.get_rule_definition(db, code)
    await svc.soft_delete_rule_definition(
        db, definition=definition, actor=admin, ip_address=client_ip(request)
    )
    await db.commit()
    await db.refresh(definition)
    return await _detail(db, definition)


# ---------------------------------------------------------------------------
# Scoped configs
# ---------------------------------------------------------------------------
@router.get(
    "/rules/{code}/configs", response_model=RuleConfigsResponse, tags=["admin:rules"]
)
async def list_rule_configs(
    code: str,
    db: DbSession,
    _admin=Depends(require_admin),
    include_history: bool = Query(default=True),
) -> RuleConfigsResponse:
    """Every scoped config for a rule, plus the full version chain.

    Superseded rows are returned deliberately: an insight raised last month cites
    the ``rule_config_id`` that produced it, and the console has to be able to
    show that threshold even after it has been replaced.
    """
    from sqlalchemy import select

    from app.models.user import User

    definition = await svc.get_rule_definition(db, code)
    rows = (
        await svc.config_history_for_rule(db, definition.id)
        if include_history
        else await svc.current_configs_for_rule(db, definition.id)
    )

    creator_ids = {r.created_by for r in rows if r.created_by}
    emails: dict[UUID, str] = {}
    if creator_ids:
        emails = {
            uid: email
            for uid, email in (
                await db.execute(select(User.id, User.email).where(User.id.in_(creator_ids)))
            ).all()
        }

    versions = [_config_version(r, definition.code, emails.get(r.created_by)) for r in rows]
    return RuleConfigsResponse(
        rule_code=definition.code,
        rule_definition_id=definition.id,
        default_params_json=dict(definition.default_params_json or {}),
        param_schema_json=dict(definition.param_schema_json or {}),
        current=[v for v in versions if v.is_current],
        history=[v for v in versions if not v.is_current],
    )


@router.put(
    "/rules/{code}/configs", response_model=RuleConfigVersion, tags=["admin:rules"]
)
async def upsert_rule_config(
    code: str,
    payload: RuleConfigUpsert,
    request: Request,
    db: DbSession,
    user=Depends(get_current_user),
) -> RuleConfigVersion:
    """Upsert a scoped threshold - **always a new version**, never an update.

    The predecessor is retired and chained through ``superseded_by_id``, so the
    threshold that produced any historical insight stays queryable. ``params`` is
    stored as the partial override the admin typed, so unrelated keys keep
    inheriting from the parent scope.

    Advisors reach this route only for ``scope_type = investor``, only with
    ``can_override_thresholds`` set, and only inside their own book.
    """
    new_config, _previous = await svc.upsert_rule_config(
        db,
        rule_code=code,
        actor=user,
        scope_type=payload.scope_type,
        scope_ref_key=payload.scope_ref_key,
        scope_ref_id=payload.scope_ref_id,
        params=payload.params,
        priority_weight=payload.priority_weight,
        min_opportunity_amount=payload.min_opportunity_amount,
        is_enabled=payload.is_enabled,
        ip_address=client_ip(request),
        note=payload.note,
    )
    await db.commit()
    await db.refresh(new_config)
    return _config_version(new_config, str(code), getattr(user, "email", None))


# ---------------------------------------------------------------------------
# Impact preview - Demo Scenario 5
# ---------------------------------------------------------------------------
@router.post(
    "/rules/{code}/preview-impact",
    response_model=PreviewImpactResponse,
    tags=["admin:rules"],
)
async def preview_impact(
    code: str,
    payload: PreviewImpactRequest,
    db: DbSession,
    user=Depends(get_current_user),
) -> PreviewImpactResponse:
    """"N insights would change" before the admin commits to the change.

    Resolves the hypothetical config, re-runs the real pipeline in memory over
    every affected investor's latest snapshot, and diffs the two results.
    **Nothing is persisted** - no ``analysis_run``, no ``insight``, no
    ``rule_config``.
    """
    result = await svc.preview_impact(
        db,
        rule_code=code,
        actor=user,
        scope_type=payload.scope_type,
        scope_ref_key=payload.scope_ref_key,
        scope_ref_id=payload.scope_ref_id,
        params=payload.params,
        priority_weight=payload.priority_weight,
        min_opportunity_amount=payload.min_opportunity_amount,
        is_enabled=payload.is_enabled,
        max_investors=payload.max_investors,
    )
    # Read-only by construction; roll back so a stray autoflush can never leak.
    await db.rollback()
    return PreviewImpactResponse.model_validate(result)
