from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_db, require_role
from app.models.user import User
from app.schemas.triage import TriageQueueResponse
from app.services.triage_service import TriageService

router = APIRouter(prefix="/triage-queue", tags=["Triage Queue"])


@router.get(
    "",
    response_model=TriageQueueResponse,
    summary="Advisor book ranked by recoverable goal risk",
)
async def get_triage_queue(
    current_user: Annotated[User, Depends(require_role(["advisor", "admin"]))],
    db: Annotated[AsyncSession, Depends(get_db)],
    limit: int = Query(100, ge=1, le=500),
) -> TriageQueueResponse:
    """
    Rank clients by how much of their goal is recoverable, not by what breached.

    This sits ALONGSIDE `/action-queue`, which keeps the original severity
    ordering. Both are live on purpose: comparing the two orderings over the
    same book is the product's central claim, and it is what the demo shows.

    Clients who cannot be assessed - no goal, no assumptions, no analysis yet -
    come back in a separate `unranked` list with the reason. They are never
    sorted to the bottom of the ranking, because "we cannot assess this client"
    and "this client is fine" must not look the same on screen.

    Advisors see their own book; admins see the firm. Enforced in the query.
    """
    service = TriageService(db)
    return await service.get_triage_queue(current_user=current_user, limit=limit)
