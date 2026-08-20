from typing import List
from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_db, require_admin
from app.models.user import User
from app.schemas.admin import (
    AdminAdvisorUserResponse,
    AdminUserCreateRequest,
)
from app.services.admin_user_service import AdminUserService

router = APIRouter(
    prefix="/admin/users",
    tags=["Admin - Users"],
)


@router.get(
    "",
    response_model=List[AdminAdvisorUserResponse],
    summary="Get advisors and investor assignments",
)
async def list_admin_users(
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> List[AdminAdvisorUserResponse]:
    """
    Return all advisor users, their branch profiles, and assigned investors.
    Restricted to admin users only.
    """
    return await AdminUserService.list_advisors(db=db)


@router.post(
    "",
    response_model=AdminAdvisorUserResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create an advisor user and manage investor assignments",
)
async def create_admin_user(
    data: AdminUserCreateRequest,
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> AdminAdvisorUserResponse:
    """
    Create a new advisor user with hashed credentials and optionally assign investors.
    Restricted to admin users only.
    """
    ip_address = request.client.host if request.client else None
    return await AdminUserService.create_user(
        db=db,
        data=data,
        actor_user_id=current_user.id,
        ip_address=ip_address,
    )
