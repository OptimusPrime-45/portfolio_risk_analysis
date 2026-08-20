import uuid
from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.core.security import create_access_token
from app.models.config import (
    ModelAllocation,
    ModelPortfolio,
    RuleConfig,
    RuleDefinition,
    ScoringSetting,
    SeverityBand,
)
from app.models.audit import AuditLog
from app.models.user import User
from app.models.advisor_profile import AdvisorProfile
from app.models.investor import Investor
from app.db.session import get_db

client = TestClient(app)


@pytest.fixture
def admin_user():
    return User(
        id=uuid.uuid4(),
        email="admin@example.com",
        full_name="Admin User",
        role="admin",
        is_active=True,
    )


@pytest.fixture
def advisor_user():
    return User(
        id=uuid.uuid4(),
        email="advisor@example.com",
        full_name="Advisor User",
        role="advisor",
        is_active=True,
    )


@pytest.fixture
def mock_db_with_admin(admin_user):
    async def _mock():
        session = AsyncMock()
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = admin_user
        session.execute = AsyncMock(return_value=mock_result)
        yield session
    return _mock


# ===========================================================================
# 1. POST /api/v1/admin/rules
# ===========================================================================

def test_create_rule_unauthenticated():
    res = client.post("/api/v1/admin/rules", json={"code": "TEST"})
    assert res.status_code == 401


def test_create_rule_as_advisor_forbidden(advisor_user):
    token = create_access_token(user_id=str(advisor_user.id), role="advisor")

    async def mock_get_db():
        session = AsyncMock()
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = advisor_user
        session.execute = AsyncMock(return_value=mock_result)
        yield session

    app.dependency_overrides[get_db] = mock_get_db
    try:
        res = client.post(
            "/api/v1/admin/rules",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "code": "CUSTOM_RULE",
                "name": "Custom Rule",
                "insight_type": "risk",
                "dimension": "sector",
                "explanation_template": "Test template",
                "action_template": "Test action",
            },
        )
        assert res.status_code == 403
    finally:
        app.dependency_overrides.clear()


def test_create_rule_as_admin_success(admin_user):
    token = create_access_token(user_id=str(admin_user.id), role="admin")

    created_rule = RuleDefinition(
        id=uuid.uuid4(),
        code="CUSTOM_RULE_1",
        name="Custom Rule 1",
        description="A custom rule",
        insight_type="risk",
        dimension="sector",
        default_params_json={"threshold": 25},
        param_schema_json={},
        explanation_template="Explanation",
        action_template="Action",
        default_priority_weight=3,
        is_system=False,
        is_active=True,
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
    )

    async def mock_get_db():
        session = AsyncMock()
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = admin_user
        session.execute = AsyncMock(return_value=mock_result)
        session.commit = AsyncMock()
        yield session

    app.dependency_overrides[get_db] = mock_get_db
    try:
        with patch("app.repositories.config_repo.ConfigRepository.get_rule_definition_by_code", new_callable=AsyncMock) as mock_get:
            mock_get.return_value = None
            with patch("app.repositories.config_repo.ConfigRepository.create_rule_definition", new_callable=AsyncMock) as mock_create:
                mock_create.return_value = created_rule
                res = client.post(
                    "/api/v1/admin/rules",
                    headers={"Authorization": f"Bearer {token}"},
                    json={
                        "code": "CUSTOM_RULE_1",
                        "name": "Custom Rule 1",
                        "description": "A custom rule",
                        "insight_type": "risk",
                        "dimension": "sector",
                        "default_params_json": {"threshold": 25},
                        "explanation_template": "Explanation",
                        "action_template": "Action",
                        "default_priority_weight": 3,
                    },
                )
                assert res.status_code == 201
                data = res.json()
                assert data["code"] == "CUSTOM_RULE_1"
                assert data["name"] == "Custom Rule 1"
    finally:
        app.dependency_overrides.clear()


def test_create_rule_duplicate_code_conflict(admin_user):
    token = create_access_token(user_id=str(admin_user.id), role="admin")

    existing_rule = RuleDefinition(
        id=uuid.uuid4(),
        code="SECTOR_CONCENTRATION",
        name="Sector Concentration",
        insight_type="risk",
        dimension="sector",
        explanation_template="T",
        action_template="A",
    )

    async def mock_get_db():
        session = AsyncMock()
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = admin_user
        session.execute = AsyncMock(return_value=mock_result)
        yield session

    app.dependency_overrides[get_db] = mock_get_db
    try:
        with patch("app.repositories.config_repo.ConfigRepository.get_rule_definition_by_code", new_callable=AsyncMock) as mock_get:
            mock_get.return_value = existing_rule
            res = client.post(
                "/api/v1/admin/rules",
                headers={"Authorization": f"Bearer {token}"},
                json={
                    "code": "SECTOR_CONCENTRATION",
                    "name": "Sector Concentration",
                    "insight_type": "risk",
                    "dimension": "sector",
                    "explanation_template": "T",
                    "action_template": "A",
                },
            )
            assert res.status_code == 409
    finally:
        app.dependency_overrides.clear()


# ===========================================================================
# 2. GET /api/v1/admin/rules/{code}/configs & 3. PUT /api/v1/admin/rules/{code}/configs
# ===========================================================================

def test_get_rule_configs_success(admin_user):
    token = create_access_token(user_id=str(admin_user.id), role="admin")
    rule_id = uuid.uuid4()
    rule = RuleDefinition(
        id=rule_id,
        code="SECTOR_CONCENTRATION",
        name="Sector Concentration",
        insight_type="risk",
        dimension="sector",
        explanation_template="T",
        action_template="A",
    )
    config = RuleConfig(
        id=uuid.uuid4(),
        rule_definition_id=rule_id,
        scope_type="global",
        params_json={"max_sector_pct": 30},
        version=1,
        is_enabled=True,
        created_by=admin_user.id,
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
        effective_from=datetime.now(timezone.utc),
    )

    async def mock_get_db():
        session = AsyncMock()
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = admin_user
        session.execute = AsyncMock(return_value=mock_result)
        yield session

    app.dependency_overrides[get_db] = mock_get_db
    try:
        with patch("app.repositories.config_repo.ConfigRepository.get_rule_definition_by_code", new_callable=AsyncMock) as mock_get_rule:
            mock_get_rule.return_value = rule
            with patch("app.repositories.config_repo.ConfigRepository.get_rule_configs", new_callable=AsyncMock) as mock_get_configs:
                mock_get_configs.return_value = [config]
                res = client.get(
                    "/api/v1/admin/rules/SECTOR_CONCENTRATION/configs",
                    headers={"Authorization": f"Bearer {token}"},
                )
                assert res.status_code == 200
                data = res.json()
                assert data["rule_code"] == "SECTOR_CONCENTRATION"
                assert len(data["items"]) == 1
                assert data["items"][0]["version"] == 1
    finally:
        app.dependency_overrides.clear()


def test_put_rule_config_versions_correctly(admin_user):
    token = create_access_token(user_id=str(admin_user.id), role="admin")
    rule_id = uuid.uuid4()
    rule = RuleDefinition(
        id=rule_id,
        code="SECTOR_CONCENTRATION",
        name="Sector Concentration",
        default_priority_weight=5,
        insight_type="risk",
        dimension="sector",
        explanation_template="T",
        action_template="A",
    )
    old_config = RuleConfig(
        id=uuid.uuid4(),
        rule_definition_id=rule_id,
        scope_type="global",
        params_json={"max_sector_pct": 30},
        version=1,
        is_enabled=True,
        created_by=admin_user.id,
        effective_from=datetime.now(timezone.utc),
    )
    new_config = RuleConfig(
        id=uuid.uuid4(),
        rule_definition_id=rule_id,
        scope_type="global",
        params_json={"max_sector_pct": 25},
        version=2,
        is_enabled=True,
        created_by=admin_user.id,
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
        effective_from=datetime.now(timezone.utc),
    )

    async def mock_get_db():
        session = AsyncMock()
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = admin_user
        session.execute = AsyncMock(return_value=mock_result)
        session.commit = AsyncMock()
        yield session

    app.dependency_overrides[get_db] = mock_get_db
    try:
        with patch("app.repositories.config_repo.ConfigRepository.get_rule_definition_by_code", new_callable=AsyncMock) as mock_get_rule:
            mock_get_rule.return_value = rule
            with patch("app.repositories.config_repo.ConfigRepository.get_active_rule_config_for_scope", new_callable=AsyncMock) as mock_get_active:
                mock_get_active.return_value = old_config
                with patch("app.repositories.config_repo.ConfigRepository.create_rule_config", new_callable=AsyncMock) as mock_create:
                    mock_create.return_value = new_config
                    res = client.put(
                        "/api/v1/admin/rules/SECTOR_CONCENTRATION/configs",
                        headers={"Authorization": f"Bearer {token}"},
                        json={
                            "scope_type": "global",
                            "params_json": {"max_sector_pct": 25},
                            "is_enabled": True,
                        },
                    )
                    assert res.status_code == 200
                    data = res.json()
                    assert data["version"] == 2
                    assert data["params_json"] == {"max_sector_pct": 25}
                    assert old_config.superseded_by_id == new_config.id
    finally:
        app.dependency_overrides.clear()


# ===========================================================================
# 4. GET & 5. PUT /api/v1/admin/model-portfolios
# ===========================================================================

def test_get_model_portfolios(admin_user):
    token = create_access_token(user_id=str(admin_user.id), role="admin")
    mp_id = uuid.uuid4()
    now = datetime.now(timezone.utc)
    mp = ModelPortfolio(
        id=mp_id,
        name="Aggressive Model",
        risk_category="aggressive",
        description="High growth",
        version=1,
        is_active=True,
        created_by=admin_user.id,
        created_at=now,
        updated_at=now,
        allocations=[
            ModelAllocation(
                id=uuid.uuid4(),
                model_portfolio_id=mp_id,
                asset_class="Equity",
                min_pct=Decimal("70"),
                target_pct=Decimal("80"),
                max_pct=Decimal("90"),
                created_at=now,
                updated_at=now,
            ),
            ModelAllocation(
                id=uuid.uuid4(),
                model_portfolio_id=mp_id,
                asset_class="Debt",
                min_pct=Decimal("10"),
                target_pct=Decimal("20"),
                max_pct=Decimal("30"),
                created_at=now,
                updated_at=now,
            ),
        ],
    )

    async def mock_get_db():
        session = AsyncMock()
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = admin_user
        session.execute = AsyncMock(return_value=mock_result)
        yield session

    app.dependency_overrides[get_db] = mock_get_db
    try:
        with patch("app.repositories.config_repo.ConfigRepository.get_all_model_portfolios", new_callable=AsyncMock) as mock_get:
            mock_get.return_value = [mp]
            res = client.get(
                "/api/v1/admin/model-portfolios",
                headers={"Authorization": f"Bearer {token}"},
            )
            assert res.status_code == 200
            data = res.json()
            assert len(data) == 1
            assert data[0]["name"] == "Aggressive Model"
            assert len(data[0]["allocations"]) == 2
    finally:
        app.dependency_overrides.clear()


def test_put_model_portfolios_validation_error(admin_user):
    token = create_access_token(user_id=str(admin_user.id), role="admin")
    mp_id = uuid.uuid4()
    mp = ModelPortfolio(
        id=mp_id,
        name="Balanced Model",
        risk_category="moderate",
        version=1,
        created_by=admin_user.id,
        allocations=[],
    )

    async def mock_get_db():
        session = AsyncMock()
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = admin_user
        session.execute = AsyncMock(return_value=mock_result)
        yield session

    app.dependency_overrides[get_db] = mock_get_db
    try:
        with patch("app.repositories.config_repo.ConfigRepository.get_model_portfolio", new_callable=AsyncMock) as mock_get:
            mock_get.return_value = mp
            # Target percentages sum to 90 != 100
            res = client.put(
                "/api/v1/admin/model-portfolios",
                headers={"Authorization": f"Bearer {token}"},
                json={
                    "model_portfolio_id": str(mp_id),
                    "allocations": [
                        {"asset_class": "Equity", "min_pct": 50, "target_pct": 60, "max_pct": 70},
                        {"asset_class": "Debt", "min_pct": 20, "target_pct": 30, "max_pct": 40},
                    ],
                },
            )
            assert res.status_code == 400
            assert "must sum to 100" in res.json()["detail"]
    finally:
        app.dependency_overrides.clear()


# ===========================================================================
# 6. GET & 7. PUT /api/v1/admin/scoring
# ===========================================================================

def test_get_scoring_config(admin_user):
    token = create_access_token(user_id=str(admin_user.id), role="admin")
    setting = ScoringSetting(
        id=uuid.uuid4(),
        scope_type="global",
        weight_breach=Decimal("0.40"),
        weight_amount=Decimal("0.40"),
        weight_rule=Decimal("0.20"),
        amount_normalisation_cap=Decimal("1000000"),
        health_formula_version="v1",
        is_active=True,
    )
    band = SeverityBand(
        id=uuid.uuid4(),
        name="Critical",
        min_score=Decimal("80"),
        max_score=Decimal("100"),
        health_deduction=Decimal("25"),
        colour_token="red",
        sort_order=1,
    )

    async def mock_get_db():
        session = AsyncMock()
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = admin_user
        session.execute = AsyncMock(return_value=mock_result)
        yield session

    app.dependency_overrides[get_db] = mock_get_db
    try:
        with patch("app.repositories.config_repo.ConfigRepository.get_global_scoring_setting", new_callable=AsyncMock) as mock_setting:
            mock_setting.return_value = setting
            with patch("app.repositories.config_repo.ConfigRepository.get_severity_bands", new_callable=AsyncMock) as mock_bands:
                mock_bands.return_value = [band]
                res = client.get(
                    "/api/v1/admin/scoring",
                    headers={"Authorization": f"Bearer {token}"},
                )
                assert res.status_code == 200
                data = res.json()
                assert float(data["settings"]["weight_breach"]) == 0.40
                assert len(data["severity_bands"]) == 1
    finally:
        app.dependency_overrides.clear()


def test_put_scoring_config_invalid_weights_sum(admin_user):
    token = create_access_token(user_id=str(admin_user.id), role="admin")

    async def mock_get_db():
        session = AsyncMock()
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = admin_user
        session.execute = AsyncMock(return_value=mock_result)
        yield session

    app.dependency_overrides[get_db] = mock_get_db
    try:
        # Sum = 0.5 + 0.5 + 0.5 = 1.5 != 1.0
        res = client.put(
            "/api/v1/admin/scoring",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "settings": {
                    "weight_breach": 0.5,
                    "weight_amount": 0.5,
                    "weight_rule": 0.5,
                    "amount_normalisation_cap": 1000000,
                    "health_formula_version": "v1",
                }
            },
        )
        assert res.status_code == 400
        assert "weights must sum to 1.0" in res.json()["detail"]
    finally:
        app.dependency_overrides.clear()


# ===========================================================================
# 8. GET & 9. POST /api/v1/admin/users
# ===========================================================================

def test_get_admin_users(admin_user, advisor_user):
    token = create_access_token(user_id=str(admin_user.id), role="admin")
    advisor_user.advisor_profile = AdvisorProfile(
        user_id=advisor_user.id,
        employee_code="ADV-001",
        branch="Mumbai",
        segment_focus="affluent",
        can_override_thresholds=True,
    )
    advisor_user.investors = [
        Investor(
            id=uuid.uuid4(),
            advisor_id=advisor_user.id,
            client_code="INV-100",
            full_name="Rohit Sharma",
            risk_category="aggressive",
            segment="affluent",
            is_active=True,
        )
    ]

    async def mock_get_db():
        session = AsyncMock()
        mock_admin_res = MagicMock()
        mock_admin_res.scalar_one_or_none.return_value = admin_user

        mock_users_res = MagicMock()
        mock_users_res.scalars.return_value.all.return_value = [advisor_user]

        session.execute = AsyncMock(side_effect=[mock_admin_res, mock_users_res])
        yield session

    app.dependency_overrides[get_db] = mock_get_db
    try:
        res = client.get(
            "/api/v1/admin/users",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert res.status_code == 200
        data = res.json()
        assert len(data) == 1
        assert data[0]["email"] == "advisor@example.com"
        assert data[0]["advisor_profile"]["employee_code"] == "ADV-001"
        assert len(data[0]["investors"]) == 1
        assert "password_hash" not in data[0]
    finally:
        app.dependency_overrides.clear()


def test_create_admin_user_success(admin_user):
    token = create_access_token(user_id=str(admin_user.id), role="admin")

    async def mock_get_db():
        session = AsyncMock()
        mock_admin_res = MagicMock()
        mock_admin_res.scalar_one_or_none.return_value = admin_user

        # No duplicate user/code
        mock_dup_res = MagicMock()
        mock_dup_res.scalar_one_or_none.return_value = None

        session.execute = AsyncMock(side_effect=[mock_admin_res, mock_dup_res, mock_dup_res])
        session.commit = AsyncMock()
        yield session

    app.dependency_overrides[get_db] = mock_get_db
    try:
        res = client.post(
            "/api/v1/admin/users",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "email": "new_advisor@example.com",
                "password": "SecurePassword123!",
                "full_name": "New Advisor",
                "role": "advisor",
                "employee_code": "ADV-099",
                "branch": "Delhi",
                "segment_focus": "HNI",
            },
        )
        assert res.status_code == 201
        data = res.json()
        assert data["email"] == "new_advisor@example.com"
        assert data["advisor_profile"]["branch"] == "Delhi"
        assert "password_hash" not in data
    finally:
        app.dependency_overrides.clear()


# ===========================================================================
# 10. POST /api/v1/admin/rules/{code}/preview-impact
# ===========================================================================

def test_preview_rule_impact(admin_user):
    token = create_access_token(user_id=str(admin_user.id), role="admin")
    rule = RuleDefinition(
        id=uuid.uuid4(),
        code="SECTOR_CONCENTRATION",
        name="Sector Concentration",
        default_params_json={"max_sector_pct": 30},
        insight_type="risk",
        dimension="sector",
        explanation_template="T",
        action_template="A",
    )

    async def mock_get_db():
        session = AsyncMock()
        mock_admin_res = MagicMock()
        mock_admin_res.scalar_one_or_none.return_value = admin_user

        mock_rule_res = MagicMock()
        mock_rule_res.scalar_one_or_none.return_value = rule

        mock_active_cfg = MagicMock()
        mock_active_cfg.scalar_one_or_none.return_value = None

        mock_snaps = MagicMock()
        mock_snaps.scalars.return_value.all.return_value = []

        session.execute = AsyncMock(side_effect=[mock_admin_res, mock_rule_res, mock_active_cfg, mock_snaps])
        yield session

    app.dependency_overrides[get_db] = mock_get_db
    try:
        res = client.post(
            "/api/v1/admin/rules/SECTOR_CONCENTRATION/preview-impact",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "params_json": {"max_sector_pct": 20},
            },
        )
        assert res.status_code == 200
        data = res.json()
        assert data["rule_code"] == "SECTOR_CONCENTRATION"
        assert data["proposed_configuration"] == {"max_sector_pct": 20}
        assert "affected_portfolios" in data
        assert "insights_would_change" in data
    finally:
        app.dependency_overrides.clear()


# ===========================================================================
# 11. GET /api/v1/admin/audit-logs
# ===========================================================================

def test_get_audit_logs(admin_user):
    token = create_access_token(user_id=str(admin_user.id), role="admin")
    audit_entry = AuditLog(
        id=uuid.uuid4(),
        actor_user_id=admin_user.id,
        action="CREATE_RULE",
        entity_type="rule_definition",
        entity_id=uuid.uuid4(),
        after_json={"code": "TEST"},
        created_at=datetime.now(timezone.utc),
    )

    async def mock_get_db():
        session = AsyncMock()
        mock_admin_res = MagicMock()
        mock_admin_res.scalar_one_or_none.return_value = admin_user

        mock_count_res = MagicMock()
        mock_count_res.scalars.return_value.all.return_value = [audit_entry]

        mock_items_res = MagicMock()
        mock_items_res.scalars.return_value.all.return_value = [audit_entry]

        session.execute = AsyncMock(side_effect=[mock_admin_res, mock_count_res, mock_items_res])
        yield session

    app.dependency_overrides[get_db] = mock_get_db
    try:
        res = client.get(
            "/api/v1/admin/audit-logs",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert res.status_code == 200
        data = res.json()
        assert data["total"] == 1
        assert len(data["items"]) == 1
        assert data["items"][0]["action"] == "CREATE_RULE"
    finally:
        app.dependency_overrides.clear()
