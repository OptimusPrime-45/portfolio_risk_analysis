import uuid
from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.core.security import create_access_token
from app.db.session import get_db
from app.models.analysis import AnalysisRun, PortfolioMetric
from app.models.insight import Insight
from app.models.investor import Investor
from app.models.portfolio import Portfolio, PortfolioSnapshot
from app.models.user import User

client = TestClient(app)


def test_get_analysis_run_unauthenticated():
    response = client.get(f"/api/v1/analysis-runs/{uuid.uuid4()}")
    assert response.status_code == 401
    assert response.json()["detail"] == "Not authenticated"


def test_get_analysis_run_success():
    advisor_id = uuid.uuid4()
    mock_advisor = User(
        id=advisor_id,
        email="advisor@example.com",
        full_name="Advisor Test",
        role="advisor",
        is_active=True,
    )
    token = create_access_token(user_id=str(advisor_id), role="advisor")
    
    investor = Investor(
        id=uuid.uuid4(),
        advisor_id=advisor_id,
        client_code="INV-001",
        full_name="Alice Smith",
        risk_category="moderate",
        segment="affluent",
        is_active=True,
    )
    
    portfolio = Portfolio(
        id=uuid.uuid4(),
        investor_id=investor.id,
        name="Primary",
        source="cas_upload",
        base_currency="INR",
        investor=investor,
    )
    
    snapshot = PortfolioSnapshot(
        id=uuid.uuid4(),
        portfolio_id=portfolio.id,
        as_of_date=datetime.now(timezone.utc).date(),
        total_invested_value=Decimal("1800000.00"),
        total_current_value=Decimal("2000000.00"),
        total_unrealised_gain=Decimal("200000.00"),
        cash_balance=Decimal("0.00"),
        holdings_count=5,
        is_latest=True,
        metrics=[
            PortfolioMetric(
                id=uuid.uuid4(),
                snapshot_id=uuid.uuid4(),
                dimension_type="sector",
                dimension_value="Financial Services",
                invested_value=Decimal("800000.00"),
                current_value=Decimal("840000.00"),
                weight_pct=Decimal("42.0000"),
                holdings_count=3,
            )
        ]
    )
    
    run_id = uuid.uuid4()
    run = AnalysisRun(
        id=run_id,
        portfolio_id=portfolio.id,
        snapshot_id=snapshot.id,
        triggered_by=advisor_id,
        trigger_type="manual",
        config_fingerprint="abc123hash",
        status="success",
        started_at=datetime.now(timezone.utc),
        completed_at=datetime.now(timezone.utc),
        duration_ms=45,
        insights_count=1,
        total_amount_at_risk=Decimal("240000.00"),
        total_opportunity_amount=Decimal("0.00"),
        health_score=Decimal("92.00"),
        portfolio=portfolio,
        snapshot=snapshot,
        created_at=datetime.now(timezone.utc),
    )

    async def mock_get_db():
        session = AsyncMock()
        mock_user_res = MagicMock()
        mock_user_res.scalar_one_or_none.return_value = mock_advisor
        mock_user_res.scalars.return_value.first.return_value = None
        session.execute = AsyncMock(return_value=mock_user_res)
        yield session

    app.dependency_overrides[get_db] = mock_get_db

    try:
        with patch("app.repositories.analysis_repo.AnalysisRepository.get_run_by_id", new_callable=AsyncMock) as mock_get:
            mock_get.return_value = run

            response = client.get(
                f"/api/v1/analysis-runs/{run_id}",
                headers={"Authorization": f"Bearer {token}"},
            )

            assert response.status_code == 200
            data = response.json()
            assert data["run"]["id"] == str(run_id)
            assert data["run"]["status"] == "success"
            assert float(data["run"]["health_score"]) == 92.0
            assert float(data["run"]["total_amount_at_risk"]) == 240000.0
            assert len(data["metrics"]) == 1
            assert data["metrics"][0]["dimension_value"] == "Financial Services"
            assert float(data["metrics"][0]["weight_pct"]) == 42.0
    finally:
        app.dependency_overrides.clear()


def test_compare_analysis_runs():
    advisor_id = uuid.uuid4()
    mock_advisor = User(
        id=advisor_id,
        email="advisor@example.com",
        full_name="Advisor Test",
        role="advisor",
        is_active=True,
    )
    token = create_access_token(user_id=str(advisor_id), role="advisor")
    
    investor = Investor(
        id=uuid.uuid4(),
        advisor_id=advisor_id,
        client_code="INV-001",
        full_name="Alice Smith",
        risk_category="moderate",
        segment="affluent",
        is_active=True,
    )
    portfolio = Portfolio(id=uuid.uuid4(), investor_id=investor.id, name="Primary", source="cas", base_currency="INR", investor=investor)
    
    # Run A: Sector limit 30%, 42% exposure -> 1 High insight, health = 85
    insight_a = Insight(
        id=uuid.uuid4(),
        analysis_run_id=uuid.uuid4(),
        investor_id=investor.id,
        rule_definition_id=uuid.uuid4(),
        rule_config_id=uuid.uuid4(),
        insight_fingerprint="SECTOR_CONCENTRATION:sector:Financial Services",
        insight_type="risk",
        title="Sector Concentration",
        dimension="sector",
        dimension_value="Financial Services",
        observed_value=Decimal("42.0"),
        observed_unit="pct",
        observed_amount=Decimal("840000.00"),
        threshold_value=Decimal("30.0"),
        threshold_operator=">",
        threshold_source_scope="risk_category:moderate",
        breach_magnitude=Decimal("12.0"),
        affected_amount=Decimal("240000.00"),
        priority_score=Decimal("65.00"),
        severity="high",
        explanation_text="Sector limit breached",
        suggested_action="Trim exposure",
        status="open",
        created_at=datetime.now(timezone.utc),
    )
    
    run_a_id = uuid.uuid4()
    run_a = AnalysisRun(
        id=run_a_id,
        portfolio_id=portfolio.id,
        snapshot_id=uuid.uuid4(),
        triggered_by=advisor_id,
        trigger_type="manual",
        config_fingerprint="fingerprint_v1",
        status="success",
        total_amount_at_risk=Decimal("240000.00"),
        total_opportunity_amount=Decimal("0.00"),
        health_score=Decimal("85.00"),
        insights_count=1,
        insights=[insight_a],
        portfolio=portfolio,
        created_at=datetime.now(timezone.utc),
    )

    # Run B: Sector limit 45% (admin changed threshold) -> 0 insights, health = 100
    run_b_id = uuid.uuid4()
    run_b = AnalysisRun(
        id=run_b_id,
        portfolio_id=portfolio.id,
        snapshot_id=uuid.uuid4(),
        triggered_by=advisor_id,
        trigger_type="config_change",
        config_fingerprint="fingerprint_v2",
        status="success",
        total_amount_at_risk=Decimal("0.00"),
        total_opportunity_amount=Decimal("0.00"),
        health_score=Decimal("100.00"),
        insights_count=0,
        insights=[],
        portfolio=portfolio,
        created_at=datetime.now(timezone.utc),
    )

    async def mock_get_db():
        session = AsyncMock()
        mock_user_res = MagicMock()
        mock_user_res.scalar_one_or_none.return_value = mock_advisor
        session.execute = AsyncMock(return_value=mock_user_res)
        yield session

    app.dependency_overrides[get_db] = mock_get_db

    try:
        with patch("app.repositories.analysis_repo.AnalysisRepository.get_run_with_insights", new_callable=AsyncMock) as mock_get:
            def side_effect(rid):
                if rid == run_a_id:
                    return run_a
                elif rid == run_b_id:
                    return run_b
                return None
            mock_get.side_effect = side_effect

            response = client.get(
                f"/api/v1/analysis-runs/compare?base_run_id={run_a_id}&target_run_id={run_b_id}",
                headers={"Authorization": f"Bearer {token}"},
            )

            assert response.status_code == 200
            data = response.json()
            assert float(data["health_score_before"]) == 85.0
            assert float(data["health_score_after"]) == 100.0
            assert float(data["health_score_delta"]) == 15.0  # +15 improvement
            assert float(data["total_amount_at_risk_delta"]) == -240000.0  # ₹2.4L risk resolved
            assert data["config_fingerprint_changed"] is True
            assert len(data["resolved_insights"]) == 1
            assert data["resolved_insights"][0]["dimension_value"] == "Financial Services"
            assert len(data["new_insights"]) == 0
    finally:
        app.dependency_overrides.clear()
