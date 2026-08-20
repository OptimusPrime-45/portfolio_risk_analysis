import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.schemas.batch import BatchRunCreate, BatchRunResponse
from app.services.batch_service import (
    create_batch_run,
    execute_batch_run_bg,
    get_batch_run,
)

router = APIRouter(tags=["Batch Analysis"])


# Mock user dependency
async def get_current_user():
    return uuid.uuid4()


@router.post(
    "/analyse",
    response_model=BatchRunResponse,
    summary="Trigger a firm-wide or book-wide batch analysis run",
    status_code=status.HTTP_202_ACCEPTED,
)
async def analyse_batch(
    request: BatchRunCreate,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    user_id: uuid.UUID = Depends(get_current_user),
) -> BatchRunResponse:
    """
    Creates a batch run in the database with a 'queued' status and hands off the heavy processing to a background task. 
    Returns a 202 Accepted.
    """
    batch_run = await create_batch_run(db=db, user_id=user_id, request=request)
    
    background_tasks.add_task(
        execute_batch_run_bg, 
        batch_id=batch_run.id, 
        user_id=user_id, 
        scope=request.scope.value
    )
    
    return batch_run


@router.get(
    "/{batch_id}",
    response_model=BatchRunResponse,
    summary="Get status and summary of a batch run",
    status_code=status.HTTP_200_OK,
)
async def get_batch_status(
    batch_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    user_id: uuid.UUID = Depends(get_current_user),
) -> BatchRunResponse:
    """
    Retrieves the status, count of processed portfolios, and aggregated summary of a batch run.
    """
    return await get_batch_run(db=db, batch_id=batch_id)
