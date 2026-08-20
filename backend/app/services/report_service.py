import asyncio
import uuid
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import AsyncSessionLocal
from app.models.bonus import Report
from app.schemas.report import ReportCreate, ReportResponse


async def create_report(
    db: AsyncSession, user_id: uuid.UUID, request: ReportCreate
) -> ReportResponse:
    report = Report(
        investor_id=request.investor_id,
        analysis_run_id=request.analysis_run_id,
        report_type=request.report_type,
        status="queued",
        generated_by=user_id,
        file_path="",  # Empty string initially
    )
    db.add(report)
    await db.commit()
    await db.refresh(report)
    return ReportResponse.model_validate(report)


async def generate_report_bg(report_id: uuid.UUID):
    """
    Background task to generate a PDF report.
    It provisions its own DB session, updates the status, mocks the PDF generation,
    and updates the file path when done.
    """
    async with AsyncSessionLocal() as session:
        # Fetch the report
        result = await session.execute(
            select(Report).where(Report.id == report_id)
        )
        report = result.scalar_one_or_none()
        
        if not report:
            return

        report.status = "processing"
        await session.commit()

        try:
            # -----------------------------------------------------------------
            # MOCK IMPLEMENTATION (Wait a few seconds to simulate PDF rendering)
            # -----------------------------------------------------------------
            # In a real implementation:
            # 1. Fetch data for `analysis_run_id` (insights, health score, etc.).
            # 2. Feed into a templating engine (e.g. Jinja2 -> WeasyPrint).
            # 3. Save PDF to local filesystem or S3.
            
            await asyncio.sleep(4)  # Simulate PDF generation time
            
            report.file_path = f"/reports/mock_report_{report.id}.pdf"
            report.status = "success"

        except Exception as e:
            report.status = "failed"
            report.file_path = f"error: {str(e)}"
            
        finally:
            report.generated_at = datetime.now(timezone.utc)
            await session.commit()


async def get_report(db: AsyncSession, report_id: uuid.UUID) -> ReportResponse:
    result = await db.execute(
        select(Report).where(Report.id == report_id)
    )
    report = result.scalar_one_or_none()
    
    if not report:
        raise HTTPException(status_code=404, detail="Report not found")
        
    return ReportResponse.model_validate(report)
