"""Unit tests for the governance service.

Deliberately **database-free**. Everything asserted here is a pure function of
its inputs: parameter validation, scope authorisation, allocation validation, the
plain-dict shape handed to the engine, and the precedence behaviour that shape
produces once the resolver merges it. A test that needed Neon to prove that
``max_sector_pct`` resolves to 30 for a moderate investor would be testing the
network, not the rule.
"""
from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest

from app.core.constants import AssetClass, RiskCategory, Role, ScopeType, Segment
from app.core.exceptions import NotFoundError, PermissionDeniedError, ValidationError
from app.engine.config_resolver import resolve_config
from app.engine.contracts import InvestorContext
from app.engine.defaults import RULE_DEFINITIONS, default_rule_rows
from app.models.config import RuleConfig
from app.services import config_service as svc

SECTOR = "SECTOR_CONCENTRATION"
SINGLE = "SINGLE_STOCK_CONCENTRATION"
IDLE = "IDLE_CASH"


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------
@pytest.fixture
def sector_definition() -> SimpleNamespace:
    spec = RULE_DEFINITIONS[SECTOR]
    return SimpleNamespace(
        id=uuid4(),
        code=SECTOR,
        param_schema_json=dict(spec["param_schema_json"]),
        default_params_json=dict(spec["default_params_json"]),
    )


@pytest.fixture
def admin() -> SimpleNamespace:
    return SimpleNamespace(id=uuid4(), role=Role.ADMIN, advisor_profile=None)


@pytest.fixture
def delegated_advisor() -> SimpleNamespace:
    return SimpleNamespace(
        id=uuid4(),
        role=Role.ADVISOR,
        advisor_profile=SimpleNamespace(can_override_thresholds=True),
    )


@pytest.fixture
def plain_advisor() -> SimpleNamespace:
    return SimpleNamespace(
        id=uuid4(),
        role=Role.ADVISOR,
        advisor_profile=SimpleNamespace(can_override_thresholds=False),
    )


def moderate_investor(investor_id: UUID | None = None) -> InvestorContext:
    return InvestorContext(
        id=investor_id or uuid4(),
        full_name="Rohit Deshpande",
        risk_category=RiskCategory.MODERATE,
        segment=Segment.AFFLUENT,
        advisor_id=uuid4(),
        client_code="MODERATE-01",
    )


# ---------------------------------------------------------------------------
# Parameter validation
# ---------------------------------------------------------------------------
class TestFilterAndValidateParams:
    def test_keeps_only_known_keys_as_a_partial_override(self, sector_definition):
        cleaned = svc.filter_and_validate_params(sector_definition, {"max_sector_pct": 40})
        # Exactly what the admin typed - not a merged copy of the defaults. This
        # is what lets unrelated keys keep inheriting from the parent scope.
        assert cleaned == {"max_sector_pct": 40}

    def test_unknown_param_is_rejected_and_named(self, sector_definition):
        with pytest.raises(ValidationError) as excinfo:
            svc.filter_and_validate_params(
                sector_definition, {"max_sector_pct": 40, "max_sctor_pct": 40}
            )
        details = excinfo.value.details
        assert details["unknown_params"] == ["max_sctor_pct"]
        assert "max_sector_pct" in details["allowed_params"]

    def test_out_of_range_value_is_rejected_with_its_bounds(self, sector_definition):
        with pytest.raises(ValidationError) as excinfo:
            svc.filter_and_validate_params(sector_definition, {"max_sector_pct": 140})
        problem = excinfo.value.details["out_of_range"][0]
        assert problem["param"] == "max_sector_pct"
        assert problem["max"] == 100

    def test_explicit_null_stops_overriding_rather_than_unsetting(self, sector_definition):
        # None means "inherit from the parent scope", so it is simply not stored.
        assert svc.filter_and_validate_params(sector_definition, {"max_sector_pct": None}) == {}

    def test_decimal_is_persisted_json_safely(self, sector_definition):
        cleaned = svc.filter_and_validate_params(
            sector_definition, {"max_sector_pct": Decimal("32.50")}
        )
        assert cleaned == {"max_sector_pct": "32.5"}

    def test_a_rule_without_a_schema_accepts_anything(self):
        loose = SimpleNamespace(code="CUSTOM_RULE", param_schema_json={})
        assert svc.filter_and_validate_params(loose, {"anything": 1}) == {"anything": 1}


# ---------------------------------------------------------------------------
# Scope authorisation (README section 4 + 17)
# ---------------------------------------------------------------------------
class TestAssertScopeWritable:
    @pytest.mark.parametrize("scope", list(ScopeType))
    def test_admin_may_write_every_scope(self, admin, scope):
        svc.assert_scope_writable(admin, scope, investor=SimpleNamespace(advisor_id=admin.id))

    @pytest.mark.parametrize(
        "scope", [ScopeType.GLOBAL, ScopeType.RISK_CATEGORY, ScopeType.SEGMENT, ScopeType.ADVISOR]
    )
    def test_advisor_is_refused_every_scope_above_investor(self, delegated_advisor, scope):
        with pytest.raises(PermissionDeniedError) as excinfo:
            svc.assert_scope_writable(delegated_advisor, scope)
        assert excinfo.value.details["allowed"] == [ScopeType.INVESTOR.value]

    def test_delegated_advisor_may_write_their_own_client(self, delegated_advisor):
        investor = SimpleNamespace(id=uuid4(), advisor_id=delegated_advisor.id)
        svc.assert_scope_writable(
            delegated_advisor, ScopeType.INVESTOR, scope_ref_id=investor.id, investor=investor
        )

    def test_undelegated_advisor_is_refused_even_for_their_own_client(self, plain_advisor):
        investor = SimpleNamespace(id=uuid4(), advisor_id=plain_advisor.id)
        with pytest.raises(PermissionDeniedError) as excinfo:
            svc.assert_scope_writable(
                plain_advisor, ScopeType.INVESTOR, scope_ref_id=investor.id, investor=investor
            )
        assert excinfo.value.details["needs"] == "advisor_profiles.can_override_thresholds"

    def test_another_advisors_client_reads_as_not_found_not_forbidden(self, delegated_advisor):
        # 404 rather than 403: a 403 would confirm the client code exists in
        # someone else's book (architecture decision 4.7).
        foreign = SimpleNamespace(id=uuid4(), advisor_id=uuid4())
        with pytest.raises(NotFoundError):
            svc.assert_scope_writable(
                delegated_advisor, ScopeType.INVESTOR, scope_ref_id=foreign.id, investor=foreign
            )


# ---------------------------------------------------------------------------
# Scope normalisation
# ---------------------------------------------------------------------------
class TestNormaliseScope:
    def test_global_carries_no_reference(self):
        assert svc._normalise_scope(ScopeType.GLOBAL, "moderate", uuid4()) == (
            "global",
            None,
            None,
        )

    def test_risk_category_requires_a_valid_key(self):
        assert svc._normalise_scope(ScopeType.RISK_CATEGORY, "moderate", None) == (
            "risk_category",
            "moderate",
            None,
        )
        with pytest.raises(ValidationError):
            svc._normalise_scope(ScopeType.RISK_CATEGORY, "medium-ish", None)
        with pytest.raises(ValidationError):
            svc._normalise_scope(ScopeType.RISK_CATEGORY, None, None)

    def test_investor_scope_mirrors_its_id_into_the_key(self):
        investor_id = uuid4()
        scope, key, ref = svc._normalise_scope(ScopeType.INVESTOR, None, investor_id)
        # The partial unique index only covers scope_ref_key, so the id has to be
        # mirrored there for "one live config per scope" to hold.
        assert (scope, key, ref) == ("investor", str(investor_id), investor_id)

    def test_segment_key_is_validated_against_the_enum(self):
        assert svc._normalise_scope(ScopeType.SEGMENT, Segment.HNI.value, None)[1] == "HNI"
        with pytest.raises(ValidationError):
            svc._normalise_scope(ScopeType.SEGMENT, "platinum", None)


# ---------------------------------------------------------------------------
# The engine seam: rule_rows shape
# ---------------------------------------------------------------------------
class TestRuleRowShape:
    def test_shape_matches_what_resolve_config_documents(self):
        definition_id, config_id, investor_id = uuid4(), uuid4(), uuid4()
        config = RuleConfig(
            id=config_id,
            rule_definition_id=definition_id,
            scope_type=ScopeType.INVESTOR,
            scope_ref_key=str(investor_id),
            scope_ref_id=investor_id,
            params_json={"max_sector_pct": 40},
            priority_weight=None,
            min_opportunity_amount=None,
            is_enabled=True,
            version=3,
        )
        row = svc.rule_row_from_config(config, SECTOR)

        assert set(row) == {
            "rule_code",
            "rule_definition_id",
            "rule_config_id",
            "scope_type",
            "scope_ref_key",
            "scope_ref_id",
            "params",
            "priority_weight",
            "min_opportunity_amount",
            "is_enabled",
            "version",
        }
        assert row["scope_type"] == "investor"
        assert row["params"] == {"max_sector_pct": 40}
        assert row["version"] == 3
        # None must survive as None: the resolver reads it as "inherit".
        assert row["priority_weight"] is None
        assert row["min_opportunity_amount"] is None

    def test_params_are_copied_not_aliased(self):
        stored = {"max_sector_pct": 30}
        config = RuleConfig(
            id=uuid4(),
            rule_definition_id=uuid4(),
            scope_type=ScopeType.GLOBAL,
            params_json=stored,
            is_enabled=True,
            version=1,
        )
        row = svc.rule_row_from_config(config, SECTOR)
        row["params"]["max_sector_pct"] = 99
        assert stored["max_sector_pct"] == 30


# ---------------------------------------------------------------------------
# Precedence: the behaviour the seeded rows are supposed to produce
# ---------------------------------------------------------------------------
class TestScopePrecedence:
    def test_moderate_investor_resolves_the_section_16_defaults(self):
        investor = moderate_investor()
        config = resolve_config(default_rule_rows(), None, investor)

        sector = config.rules[SECTOR]
        assert sector.get("max_sector_pct") == 30
        assert sector.source_of("max_sector_pct") == "risk_category:moderate"

        idle = config.rules[IDLE]
        # idle_cash_amount is global per README 16; idle_cash_pct varies by profile.
        assert idle.get("idle_cash_amount") == 200000
        assert idle.source_of("idle_cash_amount") == "global"
        assert idle.get("idle_cash_pct") == 8
        assert idle.source_of("idle_cash_pct") == "risk_category:moderate"

    @pytest.mark.parametrize(
        ("risk_category", "sector_pct", "single_pct"),
        [(RiskCategory.CONSERVATIVE, 25, 10), (RiskCategory.MODERATE, 30, 15), (RiskCategory.AGGRESSIVE, 35, 20)],
    )
    def test_each_risk_profile_gets_its_own_row(self, risk_category, sector_pct, single_pct):
        investor = InvestorContext(
            id=uuid4(),
            full_name="Test",
            risk_category=risk_category,
            segment=Segment.AFFLUENT,
            advisor_id=uuid4(),
        )
        config = resolve_config(default_rule_rows(), None, investor)
        assert config.rules[SECTOR].get("max_sector_pct") == sector_pct
        assert config.rules[SINGLE].get("max_single_instrument_pct") == single_pct

    def test_investor_override_is_merged_key_by_key(self):
        investor = moderate_investor()
        override = {
            "rule_code": SECTOR,
            "rule_definition_id": "def-sector",
            "rule_config_id": "cfg-investor-sector",
            "scope_type": ScopeType.INVESTOR.value,
            "scope_ref_key": str(investor.id),
            "scope_ref_id": investor.id,
            "params": {"max_sector_pct": 40},  # partial: only this key
            "priority_weight": None,
            "min_opportunity_amount": None,
            "is_enabled": None,
            "version": 2,
        }
        config = resolve_config([*default_rule_rows(), override], None, investor)

        sector = config.rules[SECTOR]
        assert sector.get("max_sector_pct") == 40
        assert sector.source_of("max_sector_pct") == f"investor:{investor.id}"
        # Everything the override did not mention still comes from its old scope.
        assert config.rules[SINGLE].get("max_single_instrument_pct") == 15
        assert config.rules[SINGLE].source_of("max_single_instrument_pct") == (
            "risk_category:moderate"
        )
        assert config.rules[IDLE].source_of("idle_cash_amount") == "global"

    def test_changing_a_threshold_moves_the_fingerprint(self):
        investor = moderate_investor()
        rows = default_rule_rows()
        before = resolve_config(rows, None, investor).fingerprint

        bumped = [
            {**row, "params": {**row["params"], "max_sector_pct": 40}}
            if row["rule_code"] == SECTOR and row["scope_ref_key"] == "moderate"
            else row
            for row in rows
        ]
        after = resolve_config(bumped, None, investor).fingerprint
        assert before != after
        # ...and re-resolving the untouched rows reproduces the original hash.
        assert resolve_config(default_rule_rows(), None, investor).fingerprint == before


# ---------------------------------------------------------------------------
# Model portfolio validation
# ---------------------------------------------------------------------------
def band(asset_class: AssetClass, low, target, high) -> dict:
    return {"asset_class": asset_class, "min_pct": low, "target_pct": target, "max_pct": high}


class TestValidateAllocationBands:
    def test_the_moderate_model_from_section_16_is_valid(self):
        rows = svc.validate_allocation_bands(
            [
                band(AssetClass.EQUITY, 40, 55, 65),
                band(AssetClass.DEBT, 25, 35, 45),
                band(AssetClass.CASH, 3, 7, 12),
                band(AssetClass.ALTERNATE, 0, 3, 8),
            ]
        )
        assert sum(r["target_pct"] for r in rows) == Decimal("100")

    def test_a_hundredth_of_a_point_is_tolerated(self):
        svc.validate_allocation_bands(
            [band(AssetClass.EQUITY, 0, "60.005", 100), band(AssetClass.DEBT, 0, "40", 100)]
        )

    def test_targets_that_miss_a_hundred_are_rejected(self):
        with pytest.raises(ValidationError) as excinfo:
            svc.validate_allocation_bands(
                [band(AssetClass.EQUITY, 40, 55, 65), band(AssetClass.DEBT, 25, 30, 45)]
            )
        details = excinfo.value.details
        assert details["total_target_pct"] == "85"
        assert any(p["problem"] == "target_pct must sum to 100" for p in details["problems"])

    def test_an_out_of_order_band_names_its_asset_class(self):
        with pytest.raises(ValidationError) as excinfo:
            svc.validate_allocation_bands(
                [band(AssetClass.EQUITY, 60, 55, 65), band(AssetClass.DEBT, 25, 45, 45)]
            )
        offenders = {
            p["asset_class"] for p in excinfo.value.details["problems"] if "asset_class" in p
        }
        assert offenders == {"equity"}

    def test_an_empty_model_is_rejected(self):
        with pytest.raises(ValidationError):
            svc.validate_allocation_bands([])


# ---------------------------------------------------------------------------
# The sentence the impact preview renders (Demo Scenario 5)
# ---------------------------------------------------------------------------
class TestImpactSummary:
    def test_the_demo_five_sentence(self):
        assert svc._impact_summary(1, 0, 1, 1) == (
            "1 insight would resolve, severity mix changes on 1 across 1 portfolio."
        )

    def test_plurals_agree(self):
        assert svc._impact_summary(0, 3, 0, 12) == "3 insights would appear across 12 portfolios."

    def test_no_change_is_stated_explicitly(self):
        assert svc._impact_summary(0, 0, 0, 5) == "No change across 5 portfolios."

    def test_nothing_evaluated_is_not_reported_as_no_change(self):
        assert svc._impact_summary(0, 0, 0, 0) == "No portfolios in this scope could be evaluated."
