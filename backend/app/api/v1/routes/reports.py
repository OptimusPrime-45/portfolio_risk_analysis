import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.schemas.report import ReportCreate, ReportResponse
from app.services.report_service import (
    create_report,
    generate_report_bg,
    get_report,
)

router = APIRouter(tags=["Reports"])


# Mock user dependency
async def get_current_user():
    return uuid.uuid4()


@router.post(
    "",
    response_model=ReportResponse,
    summary="Generate a PDF report",
    status_code=status.HTTP_202_ACCEPTED,
)
async def generate_report(
    request: ReportCreate,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    user_id: uuid.UUID = Depends(get_current_user),
) -> ReportResponse:
    """
    Creates a report in the database with a 'queued' status and hands off PDF rendering to a background task. 
    Returns a 202 Accepted.
    """
    report = await create_report(db=db, user_id=user_id, request=request)
    
    background_tasks.add_task(
        generate_report_bg, 
        report_id=report.id, 
    )
    
    return report


@router.get(
    "/{report_id}",
    response_model=ReportResponse,
    summary="Get status and details of a report",
    status_code=status.HTTP_200_OK,
)
async def get_report_status(
    report_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    user_id: uuid.UUID = Depends(get_current_user),
) -> ReportResponse:
    """
    Retrieves the status and file_path of a PDF report generation job.
    """
    return await get_report(db=db, report_id=report_id)
