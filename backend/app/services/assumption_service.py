import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Dict, List, Optional, Tuple

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.engine.contracts import CapitalMarketAssumptions
from app.models.assumption import AssumptionEntry, AssumptionSet
from app.schemas.assumption import (
    CORRELATION_KEY_SEPARATOR,
    AssumptionSetCreate,
    AssumptionSetListResponse,
    AssumptionSetResponse,
)
from app.services.audit_service import AuditService


class AssumptionService:
    """
    Governance for capital-market assumptions.

    Deliberately mirrors ConfigService.create_or_version_rule_config: never
    update in place, always supersede and version, always audit-log. The
    assumptions ARE the answer to "where did 87% come from?", so an unversioned
    edit would destroy the product's central claim.
    """

    def __init__(self, session: AsyncSession):
        self.session = session

    # -----------------------------------------------------------------------
    # Reads
    # -----------------------------------------------------------------------

    async def list_assumption_sets(self) -> AssumptionSetListResponse:
        stmt = (
            select(AssumptionSet)
            .options(selectinload(AssumptionSet.entries))
            .order_by(AssumptionSet.version.desc())
        )
        result = await self.session.execute(stmt)
        sets = result.scalars().all()
        items = [AssumptionSetResponse.model_validate(s) for s in sets]
        return AssumptionSetListResponse(items=items, total=len(items))

    async def get_active_assumption_set(self) -> Optional[AssumptionSet]:
        stmt = (
            select(AssumptionSet)
            .options(selectinload(AssumptionSet.entries))
            .where(AssumptionSet.is_active.is_(True))
            .order_by(AssumptionSet.version.desc())
        )
        result = await self.session.execute(stmt)
        return result.scalars().first()

    async def get_active_or_404(self) -> AssumptionSet:
        active = await self.get_active_assumption_set()
        if not active:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=(
                    "No active assumption set. Seed one before running analysis - "
                    "goal probability cannot be computed without governed assumptions."
                ),
            )
        return active

    # -----------------------------------------------------------------------
    # Versioned write
    # -----------------------------------------------------------------------

    async def create_or_version_assumption_set(
        self,
        data: AssumptionSetCreate,
        actor_user_id: uuid.UUID,
        ip_address: Optional[str] = None,
    ) -> AssumptionSetResponse:
        """
        Create version N+1 and supersede the current active set.

        The previous row is retained with is_active = False and a
        superseded_by_id pointer, so any historical analysis run can still
        resolve the exact assumptions that produced its numbers.
        """
        now = datetime.now(timezone.utc)
        current_active = await self.get_active_assumption_set()
        new_version = (current_active.version + 1) if current_active else 1

        before_state = None

        try:
            if current_active:
                before_state = {
                    "id": str(current_active.id),
                    "version": current_active.version,
                    "concentration_k": str(current_active.concentration_k),
                    "entries": {
                        e.asset_class: {
                            "expected_return_pct": str(e.expected_return_pct),
                            "volatility_pct": str(e.volatility_pct),
                        }
                        for e in current_active.entries
                    },
                }
                # ORDER MATTERS. uq_assumption_sets_single_active is a partial
                # unique index checked per statement, so the outgoing set must be
                # deactivated and FLUSHED before the incoming active row is
                # inserted - otherwise two active rows exist momentarily and the
                # insert fails.
                current_active.is_active = False
                await self.session.flush()

            new_set = AssumptionSet(
                name=data.name,
                description=data.description,
                version=new_version,
                concentration_k=data.concentration_k,
                correlations_json={k: str(v) for k, v in data.correlations.items()},
                is_active=True,
                effective_from=now,
                created_by=actor_user_id,
            )
            self.session.add(new_set)
            await self.session.flush()

            for entry in data.entries:
                self.session.add(
                    AssumptionEntry(
                        assumption_set_id=new_set.id,
                        asset_class=entry.asset_class,
                        expected_return_pct=entry.expected_return_pct,
                        volatility_pct=entry.volatility_pct,
                    )
                )

            if current_active:
                current_active.superseded_by_id = new_set.id

            await AuditService.log_action(
                db=self.session,
                actor_user_id=actor_user_id,
                action="VERSION_ASSUMPTION_SET",
                entity_type="assumption_set",
                entity_id=new_set.id,
                before_json=before_state,
                after_json={
                    "name": data.name,
                    "version": new_version,
                    "concentration_k": str(data.concentration_k),
                    "entries": {
                        e.asset_class: {
                            "expected_return_pct": str(e.expected_return_pct),
                            "volatility_pct": str(e.volatility_pct),
                        }
                        for e in data.entries
                    },
                    "correlations": {k: str(v) for k, v in data.correlations.items()},
                },
                ip_address=ip_address,
            )

            await self.session.commit()

            await self.session.refresh(new_set, attribute_names=["entries"])
            return AssumptionSetResponse.model_validate(new_set)
        except Exception:
            await self.session.rollback()
            raise

    # -----------------------------------------------------------------------
    # Bridge to the pure scenario engine
    # -----------------------------------------------------------------------

    @staticmethod
    def parse_correlation_key(key: str) -> Tuple[str, str]:
        a, _, b = key.partition(CORRELATION_KEY_SEPARATOR)
        return a, b

    @staticmethod
    def to_capital_market_assumptions(
        assumption_set: AssumptionSet,
    ) -> CapitalMarketAssumptions:
        """
        Convert a persisted assumption set into the engine's pure contract.

        This is the ONLY place the ORM meets the scenario engine. The engine
        never imports a model, which is what keeps app/engine/scenario importable
        with no database running.
        """
        expected_returns: Dict[str, Decimal] = {}
        volatilities: Dict[str, Decimal] = {}
        for entry in assumption_set.entries:
            expected_returns[entry.asset_class] = Decimal(str(entry.expected_return_pct))
            volatilities[entry.asset_class] = Decimal(str(entry.volatility_pct))

        correlations: Dict[Tuple[str, str], Decimal] = {}
        for key, value in (assumption_set.correlations_json or {}).items():
            a, b = AssumptionService.parse_correlation_key(key)
            correlations[(a, b)] = Decimal(str(value))

        return CapitalMarketAssumptions(
            assumption_set_id=str(assumption_set.id),
            version=assumption_set.version,
            expected_returns=expected_returns,
            volatilities=volatilities,
            correlations=correlations,
            concentration_k=Decimal(str(assumption_set.concentration_k)),
        )

    @staticmethod
    def fingerprint_payload(assumption_set: AssumptionSet) -> Dict[str, object]:
        """
        Stable dict describing this assumption set, for TICKET-6 to fold into the
        run's config_fingerprint.

        Changing any assumption must change the fingerprint - that is what makes
        an assumption edit produce a NEW, diffable analysis run rather than
        silently altering an old one.
        """
        return {
            "assumption_set_id": str(assumption_set.id),
            "version": assumption_set.version,
            "concentration_k": str(assumption_set.concentration_k),
            "entries": {
                e.asset_class: [str(e.expected_return_pct), str(e.volatility_pct)]
                for e in sorted(assumption_set.entries, key=lambda x: x.asset_class)
            },
            "correlations": {
                k: str(v)
                for k, v in sorted((assumption_set.correlations_json or {}).items())
            },
        }
