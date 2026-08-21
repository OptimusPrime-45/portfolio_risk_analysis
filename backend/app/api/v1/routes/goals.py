import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_db, require_investor_access
from app.core.dependencies import get_current_user
from app.models.investor import Investor
from app.models.user import User
from app.schemas.goal import (
    GoalCreate,
    GoalListResponse,
    GoalResponse,
    GoalUpdate,
)
from app.services.goal_service import GoalService

router = APIRouter(prefix="/investors", tags=["Goals"])


@router.get(
    "/{id}/goals",
    response_model=GoalListResponse,
    summary="List an investor's goals",
)
async def list_goals(
    investor: Annotated[Investor, Depends(require_investor_access)],
    db: Annotated[AsyncSession, Depends(get_db)],
    include_inactive: bool = Query(False),
) -> GoalListResponse:
    """
    Goals for one investor, primary first.

    Ownership is enforced by require_investor_access at the API - an advisor can
    only reach investors in their own book.
    """
    service = GoalService(db)
    return await service.list_goals(
        investor_id=investor.id,
        include_inactive=include_inactive,
    )


@router.post(
    "/{id}/goals",
    response_model=GoalResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Capture a goal during onboarding",
)
async def create_goal(
    data: GoalCreate,
    request: Request,
    investor: Annotated[Investor, Depends(require_investor_access)],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> GoalResponse:
    """
    Create a goal for this investor.

    Returns 409 if the investor already has an active primary goal - the MVP
    ranks on exactly one, so the ambiguity is rejected rather than resolved
    arbitrarily.
    """
    service = GoalService(db)
    ip_address = request.client.host if request.client else None
    return await service.create_goal(
        investor_id=investor.id,
        data=data,
        actor_user_id=current_user.id,
        ip_address=ip_address,
    )


@router.put(
    "/{id}/goals/{goal_id}",
    response_model=GoalResponse,
    summary="Update a goal",
)
async def update_goal(
    goal_id: uuid.UUID,
    data: GoalUpdate,
    request: Request,
    investor: Annotated[Investor, Depends(require_investor_access)],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> GoalResponse:
    service = GoalService(db)
    ip_address = request.client.host if request.client else None
    return await service.update_goal(
        goal_id=goal_id,
        investor_id=investor.id,
        data=data,
        actor_user_id=current_user.id,
        ip_address=ip_address,
    )


@router.delete(
    "/{id}/goals/{goal_id}",
    response_model=GoalResponse,
    summary="Deactivate a goal (soft delete)",
)
async def deactivate_goal(
    goal_id: uuid.UUID,
    request: Request,
    investor: Annotated[Investor, Depends(require_investor_access)],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> GoalResponse:
    """
    Soft delete only - historical analysis runs reference the goal that produced
    their numbers, so a hard delete would orphan them.
    """
    service = GoalService(db)
    ip_address = request.client.host if request.client else None
    return await service.deactivate_goal(
        goal_id=goal_id,
        investor_id=investor.id,
        actor_user_id=current_user.id,
        ip_address=ip_address,
    )
