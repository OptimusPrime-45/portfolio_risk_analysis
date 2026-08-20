import uuid
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.core.security import create_access_token
from app.models.user import User
from app.models.investor import Investor
from app.schemas.investor import InvestorCreate
from app.services.investor_service import InvestorService
from app.db.session import get_db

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

    assert db_session.add.call_count == 2  # Investor and primary Portfolio
    assert db_session.flush.called
    assert db_session.commit.called
    assert investor.client_code == "INV-202"
    assert investor.advisor_id == advisor_id


from fastapi import HTTPException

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
