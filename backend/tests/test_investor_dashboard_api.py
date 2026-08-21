import uuid
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.core.security import create_access_token
from app.db.session import get_db
from app.models.investor import Investor
from app.models.user import User
from app.schemas.investor_dashboard import (
    AdvisorContactSummary,
    InvestorDashboardResponse,
    InvestorProfileSummary,
    PortfolioOverviewSummary,
)

client = TestClient(app)


def test_investor_dashboard_unauthenticated():
    response = client.get("/api/v1/investor/dashboard")
    assert response.status_code == 401
    assert response.json()["detail"] == "Not authenticated"


def test_investor_dashboard_as_investor_success():
    investor_id = uuid.uuid4()
    user_id = uuid.uuid4()
    advisor_id = uuid.uuid4()

    mock_user = User(
        id=user_id,
        email="ramesh@example.com",
        full_name="Ramesh Sharma",
        role="investor",
        is_active=True,
    )

    mock_investor = Investor(
        id=investor_id,
        advisor_id=advisor_id,
        client_code="DEMO-MOD-01",
        full_name="Ramesh Sharma",
        email="ramesh@example.com",
        age_band="45-55",
        risk_category="moderate",
        investment_objective="growth",
        segment="affluent",
        kyc_status="verified",
        is_active=True,
    )

    expected_response = InvestorDashboardResponse(
        investor=InvestorProfileSummary(
            id=investor_id,
            client_code="DEMO-MOD-01",
            full_name="Ramesh Sharma",
            email="ramesh@example.com",
            risk_category="moderate",
            segment="affluent",
            age_band="45-55",
            kyc_status="verified",
        ),
        advisor=AdvisorContactSummary(
            id=advisor_id,
            full_name="Advisor Demo",
            email="advisor1@example.com",
        ),
        portfolio=PortfolioOverviewSummary(
            portfolio_id=uuid.uuid4(),
            name="Primary Portfolio",
            total_current_value=Decimal("2000000.00"),
            total_invested_value=Decimal("1680000.00"),
            total_unrealised_gain=Decimal("320000.00"),
            absolute_return_pct=Decimal("19.05"),
            cash_balance=Decimal("100000.00"),
            holdings_count=10,
            health_score=Decimal("82.50"),
        ),
    )

    token = create_access_token(user_id=str(user_id), role="investor")

    async def mock_get_db():
        session = AsyncMock()
        mock_user_res = MagicMock()
        mock_user_res.scalar_one_or_none.return_value = mock_user

        mock_inv_res = MagicMock()
        mock_inv_res.scalar_one_or_none.return_value = mock_investor

        session.execute = AsyncMock(side_effect=[mock_user_res, mock_inv_res])
        yield session

    app.dependency_overrides[get_db] = mock_get_db

    try:
        with patch(
            "app.services.investor_dashboard_service.InvestorDashboardService.get_dashboard",
            new_callable=AsyncMock,
        ) as mock_get_dash:
            mock_get_dash.return_value = expected_response

            response = client.get(
                "/api/v1/investor/dashboard",
                headers={"Authorization": f"Bearer {token}"},
            )

            assert response.status_code == 200
            data = response.json()
            assert data["investor"]["client_code"] == "DEMO-MOD-01"
            assert data["investor"]["full_name"] == "Ramesh Sharma"
            assert data["portfolio"]["total_current_value"] == "2000000.00"
            assert data["advisor"]["full_name"] == "Advisor Demo"
    finally:
        app.dependency_overrides.pop(get_db, None)


def test_investor_dashboard_advisor_access_other_client_forbidden():
    adv_id = uuid.uuid4()
    other_adv_id = uuid.uuid4()
    inv_id = uuid.uuid4()

    mock_advisor = User(
        id=adv_id,
        email="advisor1@example.com",
        full_name="Advisor One",
        role="advisor",
        is_active=True,
    )

    # Investor belongs to other_adv_id
    mock_investor = Investor(
        id=inv_id,
        advisor_id=other_adv_id,
        client_code="DEMO-MOD-02",
        full_name="Priya Nair",
        email="priya@example.com",
        age_band="35-45",
        risk_category="moderate",
        segment="affluent",
        kyc_status="verified",
        is_active=True,
    )

    token = create_access_token(user_id=str(adv_id), role="advisor")

    async def mock_get_db():
        session = AsyncMock()
        mock_user_res = MagicMock()
        mock_user_res.scalar_one_or_none.return_value = mock_advisor

        mock_inv_res = MagicMock()
        mock_inv_res.scalar_one_or_none.return_value = mock_investor

        session.execute = AsyncMock(side_effect=[mock_user_res, mock_inv_res])
        yield session

    app.dependency_overrides[get_db] = mock_get_db

    try:
        response = client.get(
            f"/api/v1/investor/dashboard?investor_id={inv_id}",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 403
        assert "Access denied" in response.json()["detail"]
    finally:
        app.dependency_overrides.pop(get_db, None)
