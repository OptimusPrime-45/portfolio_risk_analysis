import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_db, require_role
from app.models.user import User
from app.schemas.triage import BatchAnalyseRequest, BatchRunResponse
from app.services.batch_service import BatchService

router = APIRouter(prefix="/batch", tags=["Batch Analysis"])


@router.post(
    "/analyse",
    response_model=BatchRunResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Re-analyse an entire book",
)
async def run_book_analysis(
    data: BatchAnalyseRequest,
    current_user: Annotated[User, Depends(require_role(["advisor", "admin"]))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> BatchRunResponse:
    """
    Analyse every client in scope, synchronously.

    `scope=my_book` covers the caller's own clients; `scope=firm` covers all of
    them and is admin-only (403 from the API otherwise).

    This is the one click behind the demo's closing scene: after the admin
    versions the capital-market assumptions, re-running the book reprojects
    every client against the new set. Because the assumption set is part of the
    run fingerprint, each client gets a NEW run that `compare_analysis_runs` can
    diff against the previous one.

    A failure on one client is recorded in `summary_json.failures` and the
    fan-out continues.
    """
    service = BatchService(db)
    return await service.run_book_analysis(current_user=current_user, scope=data.scope)


@router.get(
    "/{batch_run_id}",
    response_model=BatchRunResponse,
    summary="Fetch a batch run",
)
async def get_batch_run(
    batch_run_id: uuid.UUID,
    current_user: Annotated[User, Depends(require_role(["advisor", "admin"]))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> BatchRunResponse:
    service = BatchService(db)
    return await service.get_batch_run(batch_run_id=batch_run_id, current_user=current_user)
