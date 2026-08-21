import uuid
from typing import Annotated
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import (
    get_current_user,
    get_db,
    require_investor_access,
    require_role,
)
from app.models.batch import IngestionJob
from app.models.investor import Investor
from app.models.user import User
from app.schemas.ingestion import IngestionJobResponse, IngestionUploadResponse
from app.services.ingestion_service import IngestionService

router = APIRouter(tags=["Ingestion"])


@router.post(
    "/investors/{id}/portfolios/upload",
    response_model=IngestionUploadResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def upload_cas_portfolio(
    file: UploadFile = File(...),
    investor: Investor = Depends(require_investor_access),
    current_user: User = Depends(require_role(["advisor", "admin", "investor"])),
    db: AsyncSession = Depends(get_db),
):
    """
    Upload synthetic CAS (CSV or JSON) to ingest holdings, normalize taxonomy,
    and generate a new immutable PortfolioSnapshot.
    """
    job, snapshot = await IngestionService.process_cas_upload(
        db=db,
        investor=investor,
        file=file,
        current_user=current_user,
    )

    if snapshot and job.status in {"success", "partial"}:
        try:
            from app.services.analysis_service import AnalysisService
            analysis_service = AnalysisService(db)
            advisor_id_str = str(investor.advisor_id) if investor and investor.advisor_id else str(current_user.id)
            await analysis_service.run_analysis(
                portfolio_id=str(snapshot.portfolio_id),
                advisor_id=advisor_id_str,
                trigger_type="cas_upload",
            )
        except Exception:
            # If analysis fails, snapshot and ingestion job are still persisted
            pass

    return IngestionUploadResponse(
        job_id=job.id,
        snapshot_id=snapshot.id if snapshot else None,
        status=job.status,
        total_rows=job.total_rows,
        valid_rows=job.valid_rows,
        error_rows=job.error_rows,
        errors=job.error_report_json.get("errors", []),
    )


@router.get("/ingestion/{job_id}", response_model=IngestionJobResponse)
async def get_ingestion_report(
    job_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """
    Retrieve validation and error breakdown for a specific ingestion job.
    """
    stmt = select(IngestionJob).where(IngestionJob.id == job_id)
    res = await db.execute(stmt)
    job = res.scalar_one_or_none()

    if not job:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Ingestion job not found",
        )

    # Ownership check
    if current_user.role == "advisor" and job.uploaded_by != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied to this ingestion report",
        )

    return job