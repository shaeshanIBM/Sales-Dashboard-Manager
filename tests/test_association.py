"""Tests for employee opportunity association, filtering, and deduplication (Milestone 2).

All test data uses fictional names and synthetic identifiers.
"""
import pytest
from dashboard.association import (
    associate_opportunities,
    deduplicate_accounts,
    deduplicate_opportunities,
    filter_by_employee,
    filter_entire_team,
)
from dashboard.models import (
    AccountMembership,
    MembershipVerificationStatus,
    Opportunity,
    ProductLine,
)


def test_deterministic_deduplication_1_75_million():
    """Verify Section 9 deterministic test case:

    Opportunity A: $1,000,000 CAD, Associated: Emp A & Emp B
    Opportunity B: $500,000 CAD, Associated: Emp A
    Opportunity C: $250,000 CAD, Associated: Emp B

    Expected results:
    - Employee A sees 2 opportunities totaling $1,500,000.
    - Employee B sees 2 opportunities totaling $1,250,000.
    - Entire Team sees 3 unique opportunities totaling $1,750,000.
    """
    emp_a = "emp_a"
    emp_b = "emp_b"

    opp_a = Opportunity(
        opportunity_id="006_A",
        name="Opportunity A",
        account_id="001_A",
        account_name="Account Alpha",
        original_amount=1000000.0,
        cad_amount=1000000.0,
        matched_employee_ids=[emp_a, emp_b],
        verification_status=MembershipVerificationStatus.VERIFIED_MATCHED,
    )
    opp_b = Opportunity(
        opportunity_id="006_B",
        name="Opportunity B",
        account_id="001_B",
        account_name="Account Beta",
        original_amount=500000.0,
        cad_amount=500000.0,
        matched_employee_ids=[emp_a],
        verification_status=MembershipVerificationStatus.VERIFIED_MATCHED,
    )
    opp_c = Opportunity(
        opportunity_id="006_C",
        name="Opportunity C",
        account_id="001_C",
        account_name="Account Gamma",
        original_amount=250000.0,
        cad_amount=250000.0,
        matched_employee_ids=[emp_b],
        verification_status=MembershipVerificationStatus.VERIFIED_MATCHED,
    )

    all_opps = [opp_a, opp_b, opp_c]

    # Filter Employee A
    opps_a = filter_by_employee(all_opps, emp_a)
    assert len(opps_a) == 2
    assert {o.opportunity_id for o in opps_a} == {"006_A", "006_B"}
    total_a = sum(o.cad_amount for o in opps_a)
    assert total_a == 1500000.0

    # Filter Employee B
    opps_b = filter_by_employee(all_opps, emp_b)
    assert len(opps_b) == 2
    assert {o.opportunity_id for o in opps_b} == {"006_A", "006_C"}
    total_b = sum(o.cad_amount for o in opps_b)
    assert total_b == 1250000.0

    # Filter Entire Team
    opps_team = filter_entire_team(all_opps, [emp_a, emp_b])
    assert len(opps_team) == 3
    assert {o.opportunity_id for o in opps_team} == {"006_A", "006_B", "006_C"}
    total_team = sum(o.cad_amount for o in opps_team)
    assert total_team == 1750000.0


def test_associate_opportunities_with_account_membership():
    acct1 = AccountMembership(
        account_id="001_01",
        account_name="Acme Corp",
        matched_employee_ids=["emp_01", "emp_02"],
        verification_status=MembershipVerificationStatus.VERIFIED_MATCHED,
    )
    acct2 = AccountMembership(
        account_id="001_02",
        account_name="Globex Inc",
        matched_employee_ids=[],
        verification_status=MembershipVerificationStatus.VERIFIED_NO_MATCH,
    )
    memberships = {"001_01": acct1, "001_02": acct2}

    opp1 = Opportunity(
        opportunity_id="006_01",
        name="Acme Deal 1",
        account_id="001_01",
        account_name="Acme Corp",
        original_amount=100000.0,
    )
    opp2 = Opportunity(
        opportunity_id="006_02",
        name="Globex Deal 1",
        account_id="001_02",
        account_name="Globex Inc",
        original_amount=50000.0,
    )
    opp3 = Opportunity(
        opportunity_id="006_03",
        name="Unverified Account Deal",
        account_id="001_99",  # Not in memberships
        account_name="Unknown Corp",
        original_amount=20000.0,
    )

    associated = associate_opportunities([opp1, opp2, opp3], memberships)

    # Opp 1 inherits matched employees and verified matched status
    assert associated[0].matched_employee_ids == ["emp_01", "emp_02"]
    assert associated[0].verification_status == MembershipVerificationStatus.VERIFIED_MATCHED

    # Opp 2 inherits empty employees and verified no match status
    assert associated[1].matched_employee_ids == []
    assert associated[1].verification_status == MembershipVerificationStatus.VERIFIED_NO_MATCH

    # Opp 3 is marked unverified
    assert associated[2].matched_employee_ids == []
    assert associated[2].verification_status == MembershipVerificationStatus.UNVERIFIED


def test_opportunity_owner_alone_does_not_establish_inclusion():
    """Rule 5: Opportunity ownership alone does not establish inclusion."""
    acct = AccountMembership(
        account_id="001_01",
        account_name="Initech",
        matched_employee_ids=["emp_02"],  # Emp 02 is on Account Team
        verification_status=MembershipVerificationStatus.VERIFIED_MATCHED,
    )
    opp = Opportunity(
        opportunity_id="006_01",
        name="Initech Expansion",
        account_id="001_01",
        account_name="Initech",
        owner="Emp 01 Display Name",  # Emp 01 owns the opportunity in Salesforce, but is NOT on Account Team
        original_amount=50000.0,
    )
    associated = associate_opportunities([opp], {"001_01": acct})

    # Only emp_02 sees it, NOT emp_01
    assert filter_by_employee(associated, "emp_01") == []
    assert len(filter_by_employee(associated, "emp_02")) == 1


def test_deduplicate_opportunities_preserves_associations():
    opp_copy1 = Opportunity(
        opportunity_id="006_01",
        name="Big Deal",
        account_id="001_01",
        account_name="Acme",
        original_amount=100000.0,
        cad_amount=100000.0,
        matched_employee_ids=["emp_01"],
        verification_status=MembershipVerificationStatus.VERIFIED_MATCHED,
    )
    opp_copy2 = Opportunity(
        opportunity_id="006_01",
        name="Big Deal",
        account_id="001_01",
        account_name="Acme",
        original_amount=100000.0,
        cad_amount=100000.0,
        matched_employee_ids=["emp_02"],
        verification_status=MembershipVerificationStatus.VERIFIED_MATCHED,
    )

    deduped, conflicts = deduplicate_opportunities([opp_copy1, opp_copy2])
    assert len(deduped) == 1
    assert deduped[0].matched_employee_ids == ["emp_01", "emp_02"]
    assert len(conflicts) == 0


def test_deduplicate_opportunities_flags_conflicts():
    opp_v1 = Opportunity(
        opportunity_id="006_01",
        name="Deal",
        account_id="001_01",
        account_name="Acme",
        original_amount=100000.0,
        cad_amount=100000.0,
    )
    opp_v2 = Opportunity(
        opportunity_id="006_01",
        name="Deal",
        account_id="001_02",  # Conflicting account_id!
        account_name="Acme",
        original_amount=200000.0,  # Conflicting amount!
        cad_amount=200000.0,
    )

    deduped, conflicts = deduplicate_opportunities([opp_v1, opp_v2])
    assert len(deduped) == 1
    assert len(conflicts) == 2
    types = {c["type"] for c in conflicts}
    assert types == {"account_conflict", "amount_conflict"}
    assert len(deduped[0].conflicts) == 2


def test_deduplicate_accounts_identical_names_different_ids():
    """Two different accounts may have identical display names."""
    acct1 = AccountMembership(
        account_id="001_AAA",
        account_name="IBM Corp",
        matched_employee_ids=["emp_01"],
        verification_status=MembershipVerificationStatus.VERIFIED_MATCHED,
    )
    acct2 = AccountMembership(
        account_id="001_BBB",
        account_name="IBM Corp",  # Identical display name, different account_id
        matched_employee_ids=["emp_02"],
        verification_status=MembershipVerificationStatus.VERIFIED_MATCHED,
    )

    deduped, conflicts = deduplicate_accounts([acct1, acct2])
    assert len(deduped) == 2
    assert "001_AAA" in deduped
    assert "001_BBB" in deduped


def test_distinguish_unverified_from_verified_unrelated():
    """Unverified opportunities must be distinguishable from verified unrelated opportunities."""
    unverified_opp = Opportunity(
        opportunity_id="006_U",
        name="Unverified Opp",
        account_id="001_U",
        account_name="Unverified Co",
        verification_status=MembershipVerificationStatus.UNVERIFIED,
    )
    timeout_opp = Opportunity(
        opportunity_id="006_T",
        name="Timeout Opp",
        account_id="001_T",
        account_name="Timeout Co",
        verification_status=MembershipVerificationStatus.TIMEOUT,
    )
    unrelated_opp = Opportunity(
        opportunity_id="006_N",
        name="Verified Unrelated Opp",
        account_id="001_N",
        account_name="Unrelated Co",
        verification_status=MembershipVerificationStatus.VERIFIED_NO_MATCH,
    )

    assert unverified_opp.verification_status.is_unverified_or_error
    assert timeout_opp.verification_status.is_unverified_or_error
    assert not unrelated_opp.verification_status.is_unverified_or_error
    assert unrelated_opp.verification_status.is_verified
