import uuid
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.core.security import create_access_token
from app.models.config import RuleDefinition
from app.models.user import User
from app.db.session import get_db

client = TestClient(app)


@pytest.fixture
def admin_user():
    return User(
        id=uuid.uuid4(),
        email="admin@example.com",
        full_name="Admin Test",
        role="admin",
        is_active=True,
    )


@pytest.fixture
def advisor_user():
    return User(
        id=uuid.uuid4(),
        email="advisor@example.com",
        full_name="Advisor Test",
        role="advisor",
        is_active=True,
    )


@pytest.fixture
def sample_rule():
    return RuleDefinition(
        id=uuid.uuid4(),
        code="SECTOR_CONCENTRATION",
        name="Sector Concentration",
        description="Detects excessive exposure to a single sector.",
        insight_type="risk",
        dimension="sector",
        default_params_json={"max_sector_pct": 30},
        param_schema_json={"type": "object"},
        explanation_template="Sector Concentration detected.",
        action_template="Review sector allocation.",
        default_priority_weight=5,
        is_system=True,
        is_active=True,
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
    )


def test_get_admin_rules_unauthenticated():
    """Unauthenticated users must receive 401."""
    response = client.get("/api/v1/admin/rules")
    assert response.status_code == 401
    assert response.json()["detail"] == "Not authenticated"


def test_get_admin_rules_as_advisor_forbidden(advisor_user):
    """Authenticated non-admin users (e.g. advisor) must receive 403."""
    token = create_access_token(user_id=str(advisor_user.id), role="advisor")

    async def mock_get_db():
        session = AsyncMock()
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = advisor_user
        session.execute = AsyncMock(return_value=mock_result)
        yield session

    app.dependency_overrides[get_db] = mock_get_db
    try:
        response = client.get(
            "/api/v1/admin/rules",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 403
        assert response.json()["detail"] == "Operation not permitted for this role"
    finally:
        app.dependency_overrides.clear()


def test_get_admin_rules_as_admin_success(admin_user, sample_rule):
    """Authenticated admin users must receive 200 with rules list and total count."""
    token = create_access_token(user_id=str(admin_user.id), role="admin")

    async def mock_get_db():
        session = AsyncMock()
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = admin_user
        session.execute = AsyncMock(return_value=mock_result)
        yield session

    app.dependency_overrides[get_db] = mock_get_db
    try:
        with patch(
            "app.repositories.config_repo.ConfigRepository.get_all_rule_definitions",
            new_callable=AsyncMock,
        ) as mock_get_rules:
            mock_get_rules.return_value = [sample_rule]

            response = client.get(
                "/api/v1/admin/rules",
                headers={"Authorization": f"Bearer {token}"},
            )
            assert response.status_code == 200
            data = response.json()
            assert "items" in data
            assert "total" in data
            assert data["total"] == 1
            assert len(data["items"]) == 1

            rule_item = data["items"][0]
            assert rule_item["code"] == "SECTOR_CONCENTRATION"
            assert rule_item["name"] == "Sector Concentration"
            assert rule_item["insight_type"] == "risk"
            assert rule_item["dimension"] == "sector"
            assert rule_item["default_params_json"] == {"max_sector_pct": 30}
            assert rule_item["default_priority_weight"] == 5
            assert rule_item["is_system"] is True
            assert rule_item["is_active"] is True
    finally:
        app.dependency_overrides.clear()


def test_get_admin_rules_empty_catalogue(admin_user):
    """Empty rule catalogue should return 200 with empty items list and 0 total."""
    token = create_access_token(user_id=str(admin_user.id), role="admin")

    async def mock_get_db():
        session = AsyncMock()
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = admin_user
        session.execute = AsyncMock(return_value=mock_result)
        yield session

    app.dependency_overrides[get_db] = mock_get_db
    try:
        with patch(
            "app.repositories.config_repo.ConfigRepository.get_all_rule_definitions",
            new_callable=AsyncMock,
        ) as mock_get_rules:
            mock_get_rules.return_value = []

            response = client.get(
                "/api/v1/admin/rules",
                headers={"Authorization": f"Bearer {token}"},
            )
            assert response.status_code == 200
            data = response.json()
            assert data["items"] == []
            assert data["total"] == 0
    finally:
        app.dependency_overrides.clear()


def test_openapi_schema_contains_admin_rules():
    """Verify OpenAPI documentation contains the exact endpoint."""
    response = client.get("/openapi.json")
    assert response.status_code == 200
    schema = response.json()
    assert "/api/v1/admin/rules" in schema["paths"]
    assert "get" in schema["paths"]["/api/v1/admin/rules"]
