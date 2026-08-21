import uuid
from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.main import app
from app.core.security import create_access_token
from app.db.session import get_db
from app.models.analysis import AnalysisRun
from app.models.investor import Investor
from app.models.portfolio import Portfolio, PortfolioSnapshot
from app.models.user import User
from app.schemas.investor import InvestorCreate, InvestorListItemResponse
from app.services.investor_service import InvestorService

client = TestClient(app)


def test_create_investor_unauthenticated():
    response = client.post(
        "/api/v1/investors",
        json={
            "client_code": "INV-001",
            "full_name": "Unauthenticated User",
            "age_band": "30-45",
            "risk_category": "moderate",
            "segment": "affluent",
        },
    )
    assert response.status_code == 401
    assert response.json()["detail"] == "Not authenticated"


def test_create_investor_as_advisor():
    advisor_id = uuid.uuid4()
    mock_advisor = User(
        id=advisor_id,
        email="advisor@example.com",
        full_name="Advisor User",
        role="advisor",
        is_active=True,
    )

    token = create_access_token(user_id=str(advisor_id), role="advisor")
    now = datetime.now(timezone.utc)

    created_investor = Investor(
        id=uuid.uuid4(),
        advisor_id=advisor_id,
        client_code="INV-101",
        full_name="Jane Doe",
        email="jane@example.com",
        age_band="30-45",
        risk_category="moderate",
        segment="affluent",
        is_active=True,
        created_at=now,
        updated_at=now,
    )

    async def mock_get_db():
        session = AsyncMock()
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = mock_advisor
        session.execute = AsyncMock(return_value=mock_result)
        yield session

    app.dependency_overrides[get_db] = mock_get_db

    try:
        with patch(
            "app.services.investor_service.InvestorService.create_investor",
            new_callable=AsyncMock,
        ) as mock_create:
            mock_create.return_value = created_investor

            response = client.post(
                "/api/v1/investors",
                headers={"Authorization": f"Bearer {token}"},
                json={
                    "client_code": "INV-101",
                    "full_name": "Jane Doe",
                    "email": "jane@example.com",
                    "age_band": "30-45",
                    "risk_category": "moderate",
                    "segment": "affluent",
                },
            )

            assert response.status_code == 201
            data = response.json()
            assert data["client_code"] == "INV-101"
            assert data["full_name"] == "Jane Doe"
            assert data["advisor_id"] == str(advisor_id)
            assert data["age_band"] == "30-45"
            assert data["risk_category"] == "moderate"
            assert data["segment"] == "affluent"
    finally:
        app.dependency_overrides.clear()


def test_list_investors_advisor_scoped():
    advisor_id = uuid.uuid4()
    mock_advisor = User(
        id=advisor_id,
        email="advisor@example.com",
        full_name="Advisor Test",
        role="advisor",
        is_active=True,
    )
    token = create_access_token(user_id=str(advisor_id), role="advisor")

    now = datetime.now(timezone.utc)
    mock_item = InvestorListItemResponse(
        id=uuid.uuid4(),
        advisor_id=advisor_id,
        client_code="CLI-001",
        full_name="Alice Client",
        email="alice@example.com",
        age_band="30-45",
        risk_category="moderate",
        segment="affluent",
        is_active=True,
        created_at=now,
        updated_at=now,
        primary_portfolio_id=uuid.uuid4(),
        total_aum=Decimal("2000000.00"),
        health_score=Decimal("94.50"),
        open_insights_count=2,
        last_analysed_at=now,
        advisor_name="Advisor Test",
    )

    async def mock_get_db():
        session = AsyncMock()
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = mock_advisor
        session.execute = AsyncMock(return_value=mock_result)
        yield session

    app.dependency_overrides[get_db] = mock_get_db

    try:
        with patch("app.services.investor_service.InvestorService.list_investors", new_callable=AsyncMock) as mock_list:
            mock_list.return_value = [mock_item]

            response = client.get(
                "/api/v1/investors",
                headers={"Authorization": f"Bearer {token}"},
            )

            assert response.status_code == 200
            data = response.json()
            assert len(data) == 1
            assert data[0]["client_code"] == "CLI-001"
            assert data[0]["advisor_id"] == str(advisor_id)
            assert float(data[0]["total_aum"]) == 2000000.0
            assert float(data[0]["health_score"]) == 94.50
            assert data[0]["open_insights_count"] == 2
            assert data[0]["advisor_name"] == "Advisor Test"
    finally:
        app.dependency_overrides.clear()


def test_list_investors_admin_firmwide():
    admin_id = uuid.uuid4()
    mock_admin = User(
        id=admin_id,
        email="admin@example.com",
        full_name="Firm Admin",
        role="admin",
        is_active=True,
    )
    token = create_access_token(user_id=str(admin_id), role="admin")

    advisor_a = uuid.uuid4()
    advisor_b = uuid.uuid4()
    now = datetime.now(timezone.utc)

    item1 = InvestorListItemResponse(
        id=uuid.uuid4(),
        advisor_id=advisor_a,
        client_code="CLI-001",
        full_name="Alice",
        age_band="30-45",
        risk_category="moderate",
        segment="affluent",
        is_active=True,
        created_at=now,
        updated_at=now,
        total_aum=Decimal("1500000.00"),
        health_score=Decimal("88.00"),
        advisor_name="Advisor A",
    )
    item2 = InvestorListItemResponse(
        id=uuid.uuid4(),
        advisor_id=advisor_b,
        client_code="CLI-002",
        full_name="Bob",
        age_band="45-60",
        risk_category="conservative",
        segment="HNI",
        is_active=True,
        created_at=now,
        updated_at=now,
        total_aum=Decimal("5000000.00"),
        health_score=Decimal("96.00"),
        advisor_name="Advisor B",
    )

    async def mock_get_db():
        session = AsyncMock()
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = mock_admin
        session.execute = AsyncMock(return_value=mock_result)
        yield session

    app.dependency_overrides[get_db] = mock_get_db

    try:
        with patch("app.services.investor_service.InvestorService.list_investors", new_callable=AsyncMock) as mock_list:
            mock_list.return_value = [item1, item2]

            response = client.get(
                f"/api/v1/investors?advisor_id={advisor_a}",
                headers={"Authorization": f"Bearer {token}"},
            )

            assert response.status_code == 200
            data = response.json()
            assert len(data) == 2
            assert data[0]["client_code"] == "CLI-001"
            assert data[1]["client_code"] == "CLI-002"
    finally:
        app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_investor_service_create_investor_as_advisor():
    advisor_id = uuid.uuid4()
    advisor_user = User(
        id=advisor_id,
        email="advisor@example.com",
        full_name="Advisor User",
        role="advisor",
        is_active=True,
    )

    data = InvestorCreate(
        client_code="INV-202",
        full_name="Alice Smith",
        email="alice@example.com",
        age_band="30-45",
        risk_category="moderate",
        segment="mass",
    )

    db_session = AsyncMock()
    db_session.add = MagicMock()

    # Call service method directly
    investor = await InvestorService.create_investor(
        db=db_session,
        data=data,
        current_user=advisor_user,
    )

    assert db_session.add.call_count >= 2  # Investor, primary Portfolio, Goal, User
    assert db_session.flush.called
    assert db_session.commit.called
    assert investor.client_code == "INV-202"
    assert investor.advisor_id == advisor_id


@pytest.mark.asyncio
async def test_investor_service_create_investor_as_admin_missing_advisor():
    admin_user = User(
        id=uuid.uuid4(),
        email="admin@example.com",
        full_name="Admin User",
        role="admin",
        is_active=True,
    )

    data = InvestorCreate(
        client_code="INV-303",
        full_name="Bob AdminClient",
        age_band="45-60",
        risk_category="conservative",
        segment="HNI",
    )

    db_session = AsyncMock()

    with pytest.raises(HTTPException) as exc_info:
        await InvestorService.create_investor(
            db=db_session,
            data=data,
            current_user=admin_user,
        )

    assert exc_info.value.status_code == 400
    assert exc_info.value.detail == "advisor_id is required when an admin creates an investor"
