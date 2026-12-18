"""Tests for employee opportunity association, filtering, and deduplication (Milestone 2, revised in M5.1R
for opportunity-level Opportunity Team membership).

All test data uses fictional names and synthetic identifiers.
"""
import pytest
from dashboard.association import (
    accounts_from_opportunities,
    apply_opportunity_memberships,
    deduplicate_accounts,
    deduplicate_opportunities,
    deduplicate_opportunity_memberships,
    filter_by_employee,
    filter_entire_team,
)
from dashboard.models import (
    MEMBERSHIP_SOURCE_OPPORTUNITY_TEAM,
    AccountRecord,
    MembershipVerificationStatus,
    Opportunity,
    OpportunityMembership,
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


def _team(oid, names=(), ids=(), status=MembershipVerificationStatus.VERIFIED_MATCHED, source=MEMBERSHIP_SOURCE_OPPORTUNITY_TEAM):
    return OpportunityMembership(opportunity_id=oid, raw_member_names=list(names), matched_employee_ids=list(ids),
                                 verification_status=status, extracted_at="2027-01-15T12:00:00Z", source=source)


def test_apply_opportunity_memberships_uses_each_opportunitys_own_team():
    """Membership is matched by opportunity record ID only (REVISED in M5.1R: was account-level inheritance)."""
    opp1 = Opportunity(opportunity_id="006_01", name="Acme Deal 1", account_id="001_01", account_name="Acme Corp", original_amount=100000.0)
    opp2 = Opportunity(opportunity_id="006_02", name="Acme Deal 2", account_id="001_01", account_name="Acme Corp", original_amount=50000.0)
    opp3 = Opportunity(opportunity_id="006_03", name="Acme Deal 3", account_id="001_01", account_name="Acme Corp", original_amount=20000.0)
    opp4 = Opportunity(opportunity_id="006_04", name="No team record", account_id="001_01", account_name="Acme Corp", original_amount=10000.0)
    memberships = {
        "006_01": _team("006_01", ids=["emp_01", "emp_02"]),
        "006_02": _team("006_02", ids=[], status=MembershipVerificationStatus.VERIFIED_NO_MATCH),
        "006_03": _team("006_03", ids=["emp_02"]),
    }
    out = apply_opportunity_memberships([opp1, opp2, opp3, opp4], memberships)

    assert out[0].matched_employee_ids == ["emp_01", "emp_02"] and out[0].verification_status == MembershipVerificationStatus.VERIFIED_MATCHED
    assert out[1].matched_employee_ids == [] and out[1].verification_status == MembershipVerificationStatus.VERIFIED_NO_MATCH
    assert out[2].matched_employee_ids == ["emp_02"]                       # same account, different team
    assert out[3].matched_employee_ids == [] and out[3].verification_status == MembershipVerificationStatus.UNVERIFIED
    assert all(o.membership_source == MEMBERSHIP_SOURCE_OPPORTUNITY_TEAM for o in out[:3])
    assert out[3].membership_source is None


def test_a_verified_sibling_never_verifies_another_opportunity_on_the_same_account():
    verified = Opportunity(opportunity_id="006_01", name="V", account_id="001_01", account_name="Acme")
    sibling = Opportunity(opportunity_id="006_02", name="S", account_id="001_01", account_name="Acme")
    out = apply_opportunity_memberships([verified, sibling], {"006_01": _team("006_01", ids=["emp_01"])})
    assert filter_by_employee(out, "emp_01") == [out[0]]
    assert out[1].verification_status == MembershipVerificationStatus.UNVERIFIED


def test_membership_from_another_source_never_verifies():
    opp = Opportunity(opportunity_id="006_01", name="Deal", account_id="001_01", account_name="Acme")
    out = apply_opportunity_memberships([opp], {"006_01": _team("006_01", ids=["emp_01"], source="account_team")})
    assert out[0].matched_employee_ids == [] and out[0].verification_status == MembershipVerificationStatus.UNVERIFIED
    assert filter_by_employee(out, "emp_01") == []


def test_unverified_record_cannot_grant_employee_ids():
    opp = Opportunity(opportunity_id="006_01", name="Deal", account_id="001_01", account_name="Acme")
    out = apply_opportunity_memberships([opp], {"006_01": _team("006_01", ids=["emp_01"], status=MembershipVerificationStatus.TIMEOUT)})
    assert out[0].matched_employee_ids == [] and out[0].verification_status == MembershipVerificationStatus.TIMEOUT


def test_explicit_error_states_survive_without_a_membership_record():
    opp = Opportunity(opportunity_id="006_01", name="Deal", account_id="001_01", account_name="Acme",
                      verification_status=MembershipVerificationStatus.ACCESS_DENIED,
                      matched_employee_ids=["emp_99"])
    out = apply_opportunity_memberships([opp], {})
    assert out[0].verification_status == MembershipVerificationStatus.ACCESS_DENIED and out[0].matched_employee_ids == []


def test_opportunity_owner_alone_does_not_establish_inclusion():
    """Owner is not a team member: only the Opportunity Team grants inclusion."""
    opp = Opportunity(
        opportunity_id="006_01",
        name="Initech Expansion",
        account_id="001_01",
        account_name="Initech",
        owner="Emp 01 Display Name",  # Emp 01 owns the opportunity but is NOT on its Opportunity Team
        original_amount=50000.0,
    )
    associated = apply_opportunity_memberships([opp], {"006_01": _team("006_01", ids=["emp_02"])})

    assert filter_by_employee(associated, "emp_01") == []
    assert len(filter_by_employee(associated, "emp_02")) == 1


def test_deduplicate_opportunity_memberships_merges_by_opportunity_id():
    merged, conflicts = deduplicate_opportunity_memberships([
        _team("006_01", names=["A"], ids=["emp_01"]),
        _team("006_01", names=["B"], ids=["emp_02"]),
        _team("006_02", status=MembershipVerificationStatus.TIMEOUT),
        _team("006_02", ids=["emp_01"]),                       # a later verified record wins over a timeout
    ])
    assert merged["006_01"].matched_employee_ids == ["emp_01", "emp_02"]
    assert merged["006_02"].verification_status == MembershipVerificationStatus.VERIFIED_MATCHED
    assert [c["type"] for c in conflicts] == ["membership_status_conflict"]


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
    """Accounts are metadata only; two accounts may share a display name."""
    deduped, conflicts = deduplicate_accounts([AccountRecord("001_AAA", "IBM Corp"), AccountRecord("001_BBB", "IBM Corp"),
                                               AccountRecord("001_AAA", "IBM Corp")])
    assert set(deduped) == {"001_AAA", "001_BBB"} and conflicts == []


def test_accounts_are_derived_from_opportunities_not_membership():
    opps = [Opportunity("006_1", "a", "001_X", "Same Name"), Opportunity("006_2", "b", "001_X", "Same Name"),
            Opportunity("006_3", "c", "001_Y", "Same Name")]
    assert sorted(a.account_id for a in accounts_from_opportunities(opps)) == ["001_X", "001_Y"]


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
