import asyncio
import uuid
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import AsyncSessionLocal
from app.models.batch import BatchRun
from app.schemas.batch import BatchRunCreate, BatchRunResponse


async def create_batch_run(
    db: AsyncSession, user_id: uuid.UUID, request: BatchRunCreate
) -> BatchRunResponse:
    batch_run = BatchRun(
        initiated_by=user_id,
        scope=request.scope.value,
        scope_ref_key=request.scope_ref_key,
        status="queued",
    )
    db.add(batch_run)
    await db.commit()
    await db.refresh(batch_run)
    return BatchRunResponse.model_validate(batch_run)


async def execute_batch_run_bg(batch_id: uuid.UUID, user_id: uuid.UUID, scope: str):
    """
    Background task to execute the batch run.
    It provisions its own DB session, updates the status, mocks the fan-out analysis,
    and updates the summary when done.
    """
    async with AsyncSessionLocal() as session:
        # Fetch the batch run
        result = await session.execute(
            select(BatchRun).where(BatchRun.id == batch_id)
        )
        batch = result.scalar_one_or_none()
        
        if not batch:
            return

        batch.status = "running"
        batch.started_at = datetime.now(timezone.utc)
        await session.commit()

        try:
            # -----------------------------------------------------------------
            # MOCK IMPLEMENTATION (Wait a few seconds to simulate work)
            # -----------------------------------------------------------------
            # In a real implementation:
            # 1. We would query `investors` based on the scope (e.g., all investors for this advisor).
            # 2. Iterate through each investor to get their latest portfolio snapshot.
            # 3. Call the core engine `pipeline.run(...)` for each snapshot.
            # 4. Aggregate the results across all runs.
            
            await asyncio.sleep(5)  # Simulate processing time
            
            # Mock results
            batch.investor_count = 15
            batch.completed_count = 15
            batch.failed_count = 0
            batch.summary_json = {
                "top_rules_fired": ["SECTOR_CONCENTRATION", "IDLE_CASH"],
                "total_amount_at_risk": 4200000.0,
                "total_opportunity_amount": 1500000.0,
                "clients_with_idle_cash": 9,
                "clients_breaching_allocation": 6,
            }
            batch.status = "success"

        except Exception as e:
            batch.status = "failed"
            batch.summary_json = {"error": str(e)}
            
        finally:
            batch.completed_at = datetime.now(timezone.utc)
            await session.commit()


async def get_batch_run(db: AsyncSession, batch_id: uuid.UUID) -> BatchRunResponse:
    result = await db.execute(
        select(BatchRun).where(BatchRun.id == batch_id)
    )
    batch = result.scalar_one_or_none()
    
    if not batch:
        raise HTTPException(status_code=404, detail="Batch run not found")
        
    return BatchRunResponse.model_validate(batch)
