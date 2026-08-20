from typing import Optional
from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_db, require_admin
from app.models.user import User
from app.schemas.rule import (
    RuleCreate,
    RuleDefinitionListResponse,
    RuleDefinitionResponse,
    RuleConfigCreate,
    RuleConfigListResponse,
    RuleConfigResponse,
    RulePreviewImpactRequest,
    RulePreviewImpactResponse,
)
from app.services.config_service import ConfigService

router = APIRouter(
    prefix="/admin/rules",
    tags=["Admin - Rules"],
)


@router.get(
    "",
    response_model=RuleDefinitionListResponse,
    summary="Get the admin rule catalogue",
)
async def list_admin_rules(
    is_active: Optional[bool] = Query(None, description="Filter rules by active status"),
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> RuleDefinitionListResponse:
    """
    Return the catalogue of all rule definitions configured in the engine.
    Restricted to admin users only.
    """
    service = ConfigService(db)
    return await service.list_rules(is_active=is_active)


@router.post(
    "",
    response_model=RuleDefinitionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a custom rule definition",
)
async def create_admin_rule(
    data: RuleCreate,
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> RuleDefinitionResponse:
    """
    Create a new custom rule definition.
    Restricted to admin users only.
    """
    service = ConfigService(db)
    ip_address = request.client.host if request.client else None
    return await service.create_rule(
        data=data,
        actor_user_id=current_user.id,
        ip_address=ip_address,
    )


@router.get(
    "/{code}/configs",
    response_model=RuleConfigListResponse,
    summary="Get all scoped configurations for a rule",
)
async def list_rule_configs(
    code: str,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> RuleConfigListResponse:
    """
    Return all configuration versions for a specified rule code.
    Restricted to admin users only.
    """
    service = ConfigService(db)
    return await service.list_rule_configs(code=code)


@router.put(
    "/{code}/configs",
    response_model=RuleConfigResponse,
    summary="Create or version a scoped rule configuration",
)
async def create_or_version_rule_config(
    code: str,
    data: RuleConfigCreate,
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> RuleConfigResponse:
    """
    Create a new version of a scoped rule configuration.
    Preserves historical versions and updates superseded pointers.
    Restricted to admin users only.
    """
    service = ConfigService(db)
    ip_address = request.client.host if request.client else None
    return await service.create_or_version_rule_config(
        code=code,
        data=data,
        actor_user_id=current_user.id,
        ip_address=ip_address,
    )


@router.post(
    "/{code}/preview-impact",
    response_model=RulePreviewImpactResponse,
    summary="Preview how a rule configuration change would affect insights",
)
async def preview_rule_impact(
    code: str,
    data: RulePreviewImpactRequest,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> RulePreviewImpactResponse:
    """
    Simulate the effect of proposed rule parameters across live portfolio snapshots without persisting changes.
    Restricted to admin users only.
    """
    service = ConfigService(db)
    return await service.preview_rule_impact(
        code=code,
        data=data,
    )
