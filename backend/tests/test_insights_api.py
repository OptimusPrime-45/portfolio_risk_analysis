import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.core.security import create_access_token
from app.db.session import get_db
from app.models.insight import Insight, InsightAction, InsightHolding
from app.models.instrument import Instrument
from app.models.investor import Investor
from app.models.portfolio import Holding
from app.models.user import User

client = TestClient(app)


def test_list_insights():
    advisor_id = uuid.uuid4()
    mock_advisor = User(
        id=advisor_id,
        email="advisor@example.com",
        full_name="Advisor Test",
        role="advisor",
        is_active=True,
    )
    token = create_access_token(user_id=str(advisor_id), role="advisor")
    
    investor_id = uuid.uuid4()
    insight_id = uuid.uuid4()
    mock_insight = Insight(
        id=insight_id,
        analysis_run_id=uuid.uuid4(),
        investor_id=investor_id,
        rule_definition_id=uuid.uuid4(),
        rule_config_id=uuid.uuid4(),
        insight_fingerprint="SECTOR_CONCENTRATION:sector:Financial Services",
        insight_type="risk",
        title="Sector Concentration",
        dimension="sector",
        dimension_value="Financial Services",
        observed_value=Decimal("42.0000"),
        observed_unit="pct",
        observed_amount=Decimal("840000.00"),
        threshold_value=Decimal("30.0000"),
        threshold_operator=">",
        threshold_source_scope="risk_category:moderate",
        breach_magnitude=Decimal("12.0000"),
        affected_amount=Decimal("240000.00"),
        priority_score=Decimal("65.00"),
        severity="high",
        explanation_text="Sector exposure exceeds limit",
        suggested_action="Discuss trimming exposure",
        status="open",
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
        with patch("app.repositories.insight_repo.InsightRepository.get_insights", new_callable=AsyncMock) as mock_get:
            mock_get.return_value = [mock_insight]

            response = client.get(
                f"/api/v1/insights?severity=high&insight_type=risk",
                headers={"Authorization": f"Bearer {token}"},
            )

            assert response.status_code == 200
            data = response.json()
            assert len(data) == 1
            assert data[0]["id"] == str(insight_id)
            assert data[0]["severity"] == "high"
            assert float(data[0]["affected_amount"]) == 240000.0
    finally:
        app.dependency_overrides.clear()


def test_get_insight_detail():
    advisor_id = uuid.uuid4()
    mock_advisor = User(
        id=advisor_id,
        email="advisor@example.com",
        full_name="Advisor Test",
        role="advisor",
        is_active=True,
    )
    token = create_access_token(user_id=str(advisor_id), role="advisor")
    
    instrument = Instrument(
        id=uuid.uuid4(),
        isin="INE040A01034",
        name="HDFC Bank Ltd",
        instrument_type="equity",
        asset_class="equity",
        sector="Financial Services",
        currency="INR",
        is_active=True,
    )
    holding = Holding(
        id=uuid.uuid4(),
        snapshot_id=uuid.uuid4(),
        instrument_id=instrument.id,
        units=Decimal("250.0"),
        current_price=Decimal("1680.0"),
        price_date=datetime.now(timezone.utc).date(),
        invested_value=Decimal("350000.00"),
        current_value=Decimal("420000.00"),
        unrealised_gain=Decimal("70000.00"),
        absolute_return_pct=Decimal("20.0"),
        weight_pct=Decimal("21.0"),
        instrument=instrument,
    )
    
    insight_holding = InsightHolding(
        id=uuid.uuid4(),
        insight_id=uuid.uuid4(),
        holding_id=holding.id,
        contribution_amount=Decimal("420000.00"),
        contribution_weight_pct=Decimal("21.0000"),
        holding=holding,
    )
    
    insight_id = uuid.uuid4()
    mock_insight = Insight(
        id=insight_id,
        analysis_run_id=uuid.uuid4(),
        investor_id=uuid.uuid4(),
        rule_definition_id=uuid.uuid4(),
        rule_config_id=uuid.uuid4(),
        insight_fingerprint="SECTOR_CONCENTRATION:sector:Financial Services",
        insight_type="risk",
        title="Sector Concentration",
        dimension="sector",
        dimension_value="Financial Services",
        observed_value=Decimal("42.0000"),
        observed_unit="pct",
        observed_amount=Decimal("840000.00"),
        threshold_value=Decimal("30.0000"),
        threshold_operator=">",
        threshold_source_scope="risk_category:moderate",
        breach_magnitude=Decimal("12.0000"),
        affected_amount=Decimal("240000.00"),
        priority_score=Decimal("65.00"),
        severity="high",
        explanation_text="Financial services makes up 42.0% of the portfolio",
        suggested_action="Discuss trimming ~₹2.4L",
        evidence_json={"why": "Sector concentration limit breached"},
        status="open",
        created_at=datetime.now(timezone.utc),
        holdings=[insight_holding],
        actions=[],
    )

    async def mock_get_db():
        session = AsyncMock()
        mock_user_res = MagicMock()
        mock_user_res.scalar_one_or_none.return_value = mock_advisor
        session.execute = AsyncMock(return_value=mock_user_res)
        yield session

    app.dependency_overrides[get_db] = mock_get_db

    try:
        with patch("app.repositories.insight_repo.InsightRepository.get_insight_by_id", new_callable=AsyncMock) as mock_get, \
             patch("app.repositories.insight_repo.InsightRepository.user_can_access_insight", new_callable=AsyncMock) as mock_access:
            mock_get.return_value = mock_insight
            mock_access.return_value = True

            response = client.get(
                f"/api/v1/insights/{insight_id}",
                headers={"Authorization": f"Bearer {token}"},
            )

            assert response.status_code == 200
            data = response.json()
            assert data["id"] == str(insight_id)
            assert data["evidence_json"]["why"] == "Sector concentration limit breached"
            assert len(data["contributing_holdings"]) == 1
            assert data["contributing_holdings"][0]["instrument_name"] == "HDFC Bank Ltd"
            assert float(data["contributing_holdings"][0]["contribution_amount"]) == 420000.0
    finally:
        app.dependency_overrides.clear()


def test_post_insight_action_snooze():
    advisor_id = uuid.uuid4()
    mock_advisor = User(
        id=advisor_id,
        email="advisor@example.com",
        full_name="Advisor Test",
        role="advisor",
        is_active=True,
    )
    token = create_access_token(user_id=str(advisor_id), role="advisor")
    
    insight_id = uuid.uuid4()
    mock_insight = Insight(
        id=insight_id,
        investor_id=uuid.uuid4(),
        status="open",
    )
    
    snooze_time = (datetime.now(timezone.utc) + timedelta(days=7)).isoformat()
    action_record = InsightAction(
        id=uuid.uuid4(),
        insight_id=insight_id,
        advisor_id=advisor_id,
        action_type="snooze",
        note="Client on vacation, re-evaluate next week",
        snooze_until=datetime.fromisoformat(snooze_time),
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
        with patch("app.repositories.insight_repo.InsightRepository.get_insight_by_id", new_callable=AsyncMock) as mock_get, \
             patch("app.repositories.insight_repo.InsightRepository.user_can_access_insight", new_callable=AsyncMock) as mock_access, \
             patch("app.repositories.insight_repo.InsightRepository.apply_action", new_callable=AsyncMock) as mock_apply:
            mock_get.return_value = mock_insight
            mock_access.return_value = True
            mock_apply.return_value = action_record

            response = client.post(
                f"/api/v1/insights/{insight_id}/actions",
                headers={"Authorization": f"Bearer {token}"},
                json={
                    "action_type": "snooze",
                    "note": "Client on vacation, re-evaluate next week",
                    "snooze_until": snooze_time,
                }
            )

            assert response.status_code == 201
            data = response.json()
            assert data["action_type"] == "snooze"
            assert data["note"] == "Client on vacation, re-evaluate next week"
            assert data["advisor_id"] == str(advisor_id)
    finally:
        app.dependency_overrides.clear()


def test_get_action_queue():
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
        client_code="INV-777",
        full_name="Ramesh Kumar",
        risk_category="moderate",
        segment="HNI",
        is_active=True,
    )
    
    insight = Insight(
        id=uuid.uuid4(),
        investor_id=investor.id,
        title="Sector Concentration",
        dimension="sector",
        dimension_value="Financial Services",
        severity="critical",
        priority_score=Decimal("88.50"),
        affected_amount=Decimal("660000.00"),
        explanation_text="Heavy financial concentration",
        suggested_action="Discuss rebalancing ₹6.6L",
        status="open",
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
        with patch("app.repositories.insight_repo.InsightRepository.get_action_queue", new_callable=AsyncMock) as mock_queue:
            mock_queue.return_value = [(insight, investor)]

            response = client.get(
                "/api/v1/action-queue",
                headers={"Authorization": f"Bearer {token}"},
            )

            assert response.status_code == 200
            data = response.json()
            assert len(data) == 1
            item = data[0]
            assert item["client_name"] == "Ramesh Kumar"
            assert item["client_code"] == "INV-777"
            assert item["severity"] == "critical"
            assert float(item["priority_score"]) == 88.50
            assert float(item["affected_amount"]) == 660000.0
            assert item["suggested_action"] == "Discuss rebalancing ₹6.6L"
    finally:
        app.dependency_overrides.clear()
