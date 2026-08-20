"""Background task bodies.

FastAPI ``BackgroundTasks`` runs these after the response is sent, on the same
event loop. Each opens its **own** session -- the request-scoped session is
already closed by then, and reusing it would blow up on the first query.
"""
from __future__ import annotations

from uuid import UUID

from app.core.constants import TriggerType
from app.core.logging import get_logger
from app.db.session import AsyncSessionLocal

logger = get_logger(__name__)

__all__ = ["analyse_snapshot", "run_batch", "generate_report"]


async def analyse_snapshot(
    snapshot_id: UUID,
    triggered_by: UUID,
    trigger_type: str = TriggerType.MANUAL.value,
    batch_run_id: UUID | None = None,
    existing_run_id: UUID | None = None,
) -> None:
    from app.services import analysis_service

    async with AsyncSessionLocal() as db:
        try:
            await analysis_service.run_analysis(
                db,
                snapshot_id,
                triggered_by,
                trigger_type=TriggerType(trigger_type),
                batch_run_id=batch_run_id,
                existing_run_id=existing_run_id,
            )
        except Exception:  # already recorded on the run row where possible
            logger.exception("Background analysis failed for snapshot %s", snapshot_id)


async def run_batch(batch_id: UUID, triggered_by: UUID) -> None:
    from app.services import batch_service

    try:
        await batch_service.execute_batch(batch_id, triggered_by)
    except Exception:
        logger.exception("Background batch %s failed", batch_id)


async def generate_report(
    report_request: dict,
    user_id: UUID,
) -> None:  # pragma: no cover - reports are generated inline today
    logger.info("generate_report task invoked for %s", report_request)
