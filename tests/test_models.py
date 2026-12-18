"""Tests for core data models and verification states (Milestone 2).

All test data uses fictional names.
"""
import pytest
from dashboard.models import (
    MEMBERSHIP_SOURCE_OPPORTUNITY_TEAM,
    PAYLOAD_SCHEMA_VERSION,
    CadenceCollectionScope,
    CollectionMetadata,
    Employee,
    EmployeeRole,
    MembershipVerificationStatus,
    Opportunity,
    OpportunityMembership,
    ProductLine,
    QuarterPeriod,
    ScopeVerificationStatus,
    TargetConfig,
    normalize_relative_quarter,
    relative_quarter_offset,
)


def test_membership_verification_status_properties():
    # Verified states
    assert MembershipVerificationStatus.VERIFIED_MATCHED.is_verified
    assert not MembershipVerificationStatus.VERIFIED_MATCHED.is_unverified_or_error

    assert MembershipVerificationStatus.VERIFIED_NO_MATCH.is_verified
    assert not MembershipVerificationStatus.VERIFIED_NO_MATCH.is_unverified_or_error

    assert MembershipVerificationStatus.VERIFIED_EMPTY.is_verified
    assert not MembershipVerificationStatus.VERIFIED_EMPTY.is_unverified_or_error

    # Unverified / Error states
    for status in (
        MembershipVerificationStatus.ACCESS_DENIED,
        MembershipVerificationStatus.TIMEOUT,
        MembershipVerificationStatus.PARSING_ERROR,
        MembershipVerificationStatus.UNVERIFIED,
        MembershipVerificationStatus.LEGACY_UNAVAILABLE,
    ):
        assert not status.is_verified
        assert status.is_unverified_or_error


def test_employee_model_validation():
    # Valid
    emp = Employee(employee_id="emp_01", display_name="Alex Chen", role="manager")
    assert emp.role == EmployeeRole.MANAGER

    # Invalid empty employee_id
    with pytest.raises(ValueError, match="employee_id must be a non-empty string"):
        Employee(employee_id="", display_name="Alex Chen")

    # Invalid empty display_name
    with pytest.raises(ValueError, match="display_name must be a non-empty string"):
        Employee(employee_id="emp_01", display_name="")

    # Invalid role
    with pytest.raises(ValueError, match="Invalid role"):
        Employee(employee_id="emp_01", display_name="Alex Chen", role="executive")


def test_opportunity_model_initialization():
    opp = Opportunity(
        opportunity_id="006_TEST",
        name="Test Deal",
        account_id="001_TEST",
        account_name="Test Account",
        original_amount=100000.0,
    )
    assert opp.cad_amount == 100000.0
    assert opp.verification_status == MembershipVerificationStatus.UNVERIFIED
    assert opp.matched_employee_ids == []
    assert opp.conflicts == []


def test_target_config_defaults():
    tc = TargetConfig(entity_id="team_entire")
    assert tc.target_year == 2027
    assert tc.annual_quota is None
    assert tc.annual_pipeline_target is None
    assert tc.quarterly_quotas == {"Q1": None, "Q2": None, "Q3": None, "Q4": None}
    assert tc.quarterly_pipeline_targets == {"Q1": None, "Q2": None, "Q3": None, "Q4": None}
    assert tc.pipeline_coverage_multiplier == 4.0


# ---------------------------------------------------------------- M5.1R: opportunity-level membership
def test_opportunity_membership_grants_only_when_verified_matched_from_the_opportunity_team():
    ok = OpportunityMembership("006_1", ["Alex"], ["emp_a"], MembershipVerificationStatus.VERIFIED_MATCHED)
    assert ok.source == MEMBERSHIP_SOURCE_OPPORTUNITY_TEAM and ok.grants_membership
    assert not OpportunityMembership("006_1", [], ["emp_a"], MembershipVerificationStatus.TIMEOUT).grants_membership
    assert not OpportunityMembership("006_1", [], [], MembershipVerificationStatus.VERIFIED_NO_MATCH).grants_membership
    assert not OpportunityMembership("006_1", [], ["emp_a"], "verified_matched", source="account_team").grants_membership
    with pytest.raises(ValueError):
        OpportunityMembership("", [], [], MembershipVerificationStatus.UNVERIFIED)


def test_opportunity_defaults_carry_no_membership():
    opp = Opportunity("006_X", "n", "001_X", "acct")
    assert (opp.membership_source, opp.membership_extracted_at, opp.team_roles, opp.collection_periods) == (None, None, {}, [])


def test_current_payload_schema_version_is_3():
    assert PAYLOAD_SCHEMA_VERSION == "3.0" and CollectionMetadata().schema_version == "3.0"


def test_relative_quarter_normalisation_never_guesses():
    assert [normalize_relative_quarter(x) for x in ("NQ", " nq ", "NQ + 1", "nq+3", "NQ+12")] == ["NQ", "NQ", "NQ+1", "NQ+3", "NQ+12"]
    for bad in ("Q1", "FY27 Q3", "NQ-1", "NQ+", "", None, 3):
        assert normalize_relative_quarter(bad) is None
    assert (relative_quarter_offset("NQ"), relative_quarter_offset("NQ + 2"), relative_quarter_offset("Q2")) == (0, 2, None)
    with pytest.raises(ValueError):
        QuarterPeriod("Q3")


def _full_observation():
    return {"ibm_cons_market": "CAN BU", "offering_market": "Cybersecurity", "quarters": ["NQ", "NQ+1", "NQ+2", "NQ+3"]}


def test_scope_defaults_request_the_authoritative_cadence_filters_but_verify_nothing():
    s = CadenceCollectionScope()
    assert (s.source, s.requested_cons_market, s.requested_offering_market) == ("ibm_consulting_cadence", "CAN BU", "Cybersecurity")
    assert s.requested_relative_quarters == ["NQ", "NQ+1", "NQ+2", "NQ+3"]
    assert s.observed_filters == {} and s.verification_status == ScopeVerificationStatus.UNVERIFIED
    assert s.unobserved_filters == ["IBM Cons Market", "Offering Market", "Quarter periods"]
    assert not s.period_mapping_verified and s.spans_multiple_years is None


def test_scope_verification_is_derived_from_observed_filters_only():
    s = CadenceCollectionScope(observed_filters=_full_observation())
    assert s.verification_status == ScopeVerificationStatus.VERIFIED
    partial = CadenceCollectionScope(observed_filters={"ibm_cons_market": "can bu"})
    assert partial.verification_status == ScopeVerificationStatus.PARTIALLY_VERIFIED
    wrong_market = CadenceCollectionScope(observed_filters={**_full_observation(), "offering_market": "Hybrid Cloud"})
    assert wrong_market.verification_status == ScopeVerificationStatus.MISMATCH
    wrong_q = CadenceCollectionScope(observed_filters={**_full_observation(), "quarters": ["NQ", "NQ+1", "NQ+2"]})
    assert wrong_q.verification_status == ScopeVerificationStatus.MISMATCH
    assert CadenceCollectionScope(observed_filters={**_full_observation(), "quarters": ["NQ + 1", "NQ", "NQ+3", "NQ+2"]}).verification_status \
        == ScopeVerificationStatus.VERIFIED


def test_scope_payload_cannot_claim_verification():
    claimed = CadenceCollectionScope().to_dict()
    claimed["scope_verification_status"] = "verified"
    assert CadenceCollectionScope.from_dict(claimed).verification_status == ScopeVerificationStatus.UNVERIFIED


def test_period_mapping_is_unverified_until_actual_periods_are_observed():
    periods = [QuarterPeriod(r, f"Observed {r}", "2027-10-01", "2027-12-31", mapping_verified=True) for r in ("NQ", "NQ+1", "NQ+2")]
    assert not CadenceCollectionScope(periods=periods).period_mapping_verified          # NQ+3 missing
    periods.append(QuarterPeriod("NQ+3", None, None, None, mapping_verified=True))
    assert periods[-1].mapping_verified is False                                          # nothing observed -> not verified
    periods[-1] = QuarterPeriod("NQ+3", "Observed NQ+3", "2028-07-01", "2028-09-30", mapping_verified=True)
    full = CadenceCollectionScope(periods=periods)
    assert full.period_mapping_verified and full.calendar_years_spanned == [2027, 2028] and full.spans_multiple_years is True


def test_scope_round_trips_through_dict():
    s = CadenceCollectionScope(observed_filters=_full_observation(), completeness_status="partial",
                               periods=[QuarterPeriod("NQ", "P1", "2027-01-01", "2027-03-31", True)], collected_at="t")
    back = CadenceCollectionScope.from_dict(s.to_dict())
    assert back.to_dict() == s.to_dict()
