"""Tests for core data models and verification states (Milestone 2).

All test data uses fictional names.
"""
import pytest
from dashboard.models import (
    AccountMembership,
    CollectionMetadata,
    Employee,
    EmployeeRole,
    MembershipVerificationStatus,
    Opportunity,
    ProductLine,
    TargetConfig,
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
