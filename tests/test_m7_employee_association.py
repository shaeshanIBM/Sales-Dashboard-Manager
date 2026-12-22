"""M7.1 regression and edge cases: employee association and Entire Team deduplication.

Deterministic, fictional data only (see tests/m7_support.py). Membership is authoritative solely from each
opportunity's own verified Opportunity Team; it is never inferred from the account, the owner, or siblings.
"""
from __future__ import annotations

import pytest

from m7_support import A, B, C, EMPLOYEES, by_id, matcher, opp_row, opportunity, parse, team_row
from dashboard import viewmodel as vm
from dashboard.association import (
    apply_opportunity_memberships,
    deduplicate_opportunities,
    deduplicate_opportunity_memberships,
    filter_by_employee,
    filter_entire_team,
)
from dashboard.config import parse_payload
from dashboard.membership import EmployeeMatcher, normalize_name
from dashboard.metrics import AmountBasis, calculate_data_quality, calculate_employee_metrics, calculate_team_metrics
from dashboard.models import Employee, EmployeeRole, MembershipVerificationStatus as MV, OpportunityMembership
from dashboard.sample_data import generate_membership_regression_fixture

TOTAL = AmountBasis.TOTAL
IDS = [e.employee_id for e in EMPLOYEES]


def _scope_ids(opps):
    return sorted(o.opportunity_id for o in opps)


def _open(opps, employee_id=None):
    if employee_id is None:
        return calculate_team_metrics(opps, None, IDS, plan_year=2027, basis=TOTAL).open_pipeline
    return calculate_employee_metrics(employee_id, employee_id, opps, None, 2027, basis=TOTAL).open_pipeline


# --------------------------------------------------------------------------- one / many employees
def test_opportunity_associated_with_exactly_one_employee():
    opps, *_ = parse([opp_row("O1", 100_000.0)], [team_row("O1", names=["Alex Alpha", "Casey Outsider"], ids=["emp_a"])])
    o = opps[0]
    assert o.verification_status == MV.VERIFIED_MATCHED and o.matched_employee_ids == ["emp_a"]
    assert _scope_ids(filter_by_employee(opps, "emp_a")) == ["O1"]
    assert filter_by_employee(opps, "emp_b") == [] and filter_by_employee(opps, "emp_c") == []
    assert _scope_ids(filter_entire_team(opps, IDS)) == ["O1"]
    assert (_open(opps, "emp_a"), _open(opps, "emp_b"), _open(opps)) == (100_000.0, 0.0, 100_000.0)


def test_opportunity_associated_with_multiple_employees_is_counted_once_for_the_team():
    opps, *_ = parse([opp_row("O1", 100_000.0)], [team_row("O1", names=["Alex Alpha", "Blair Beta", "Chloé Dubois"])])
    assert by_id(opps)["O1"].matched_employee_ids == ["emp_a", "emp_b", "emp_c"]
    for emp in IDS:
        assert _scope_ids(filter_by_employee(opps, emp)) == ["O1"]
    team = filter_entire_team(opps, IDS)
    assert len(team) == 1
    assert [_open(opps, e) for e in IDS] == [100_000.0] * 3
    assert _open(opps) == 100_000.0                       # not 300,000


def test_multiple_opportunities_on_one_account_have_independent_membership():
    rows = [opp_row(f"O{i}", amt, account="001_SHARED") for i, amt in enumerate([100_000.0, 200_000.0, 400_000.0, 800_000.0], 1)]
    teams = [
        team_row("O1", names=["Alex Alpha"]),
        team_row("O2", names=["Alex Alpha", "Blair Beta"]),
        team_row("O3", status=MV.VERIFIED_NO_MATCH, names=["Casey Outsider"]),
        team_row("O4", status=MV.UNVERIFIED),
    ]
    opps, *_ = parse(rows, teams)
    assert {o.account_id for o in opps} == {"001_SHARED"}
    assert _scope_ids(filter_by_employee(opps, "emp_a")) == ["O1", "O2"]
    assert _scope_ids(filter_by_employee(opps, "emp_b")) == ["O2"]
    assert _scope_ids(filter_entire_team(opps, IDS)) == ["O1", "O2"]
    assert (_open(opps, "emp_a"), _open(opps, "emp_b"), _open(opps)) == (300_000.0, 200_000.0, 300_000.0)
    team = calculate_team_metrics(opps, None, IDS, plan_year=2027, basis=TOTAL)
    assert team.account_count == 1                         # one account, counted once


def test_membership_is_never_copied_to_a_sibling_opportunity_on_the_same_account():
    rows = [opp_row("O1", account="001_SHARED"), opp_row("O2", account="001_SHARED")]
    teams = [team_row("O1", names=["Alex Alpha"], account_id="001_SHARED", account_name="Fictional Account")]
    opps, *_ = parse(rows, teams)
    o = by_id(opps)
    assert o["O1"].matched_employee_ids == ["emp_a"]
    assert o["O2"].matched_employee_ids == [] and o["O2"].verification_status == MV.UNVERIFIED
    assert _scope_ids(filter_by_employee(opps, "emp_a")) == ["O1"]


def test_owner_name_alone_never_associates_an_employee():
    row = opp_row("O1")
    row["owner"] = "Alex Alpha"
    opps, *_ = parse([row], [team_row("O1", status=MV.VERIFIED_NO_MATCH, names=["Casey Outsider"])])
    assert opps[0].owner == "Alex Alpha" and opps[0].matched_employee_ids == []
    assert filter_by_employee(opps, "emp_a") == [] and filter_entire_team(opps, IDS) == []


def test_same_account_acceptance_fixture_still_yields_1_75_million_for_the_team():
    """The M5.1R acceptance fixture is preserved: Emp A 2 / 1.5M, Emp B 2 / 1.25M, Entire Team 3 unique / 1.75M."""
    payload, mgr, reports, mt = generate_membership_regression_fixture()
    opps, *_ = parse_payload(payload, mt)
    a, b = mgr.employee_id, reports[0].employee_id
    ma = calculate_employee_metrics(a, "a", opps, None, 2027, basis=TOTAL)
    mb = calculate_employee_metrics(b, "b", opps, None, 2027, basis=TOTAL)
    mt_ = calculate_team_metrics(opps, None, [a, b], plan_year=2027, basis=TOTAL)
    assert (ma.opportunity_count, ma.open_pipeline) == (2, 1_500_000.0)
    assert (mb.opportunity_count, mb.open_pipeline) == (2, 1_250_000.0)
    assert (mt_.opportunity_count, mt_.open_pipeline, mt_.account_count) == (3, 1_750_000.0, 1)
    assert calculate_data_quality(opps, employees=[mgr, reports[0]]).collection_completeness == "partial"


# --------------------------------------------------------------------------- no match
def test_opportunities_without_matching_employees_are_verified_unrelated_not_unverified():
    rows = [opp_row("O1"), opp_row("O2")]
    teams = [team_row("O1", status=MV.VERIFIED_NO_MATCH, names=["Casey Outsider", "Dana Other"]),
             team_row("O2", status=MV.VERIFIED_EMPTY)]
    opps, *_ = parse(rows, teams)
    assert {o.verification_status for o in opps} == {MV.VERIFIED_NO_MATCH, MV.VERIFIED_EMPTY}
    assert all(o.matched_employee_ids == [] for o in opps)
    assert filter_entire_team(opps, IDS) == []
    dq = calculate_data_quality(opps, employees=EMPLOYEES)
    assert (dq.verified_relevant_opportunities, dq.verified_unrelated_opportunities, dq.unverified_opportunities) == (0, 2, 0)
    assert dq.collection_completeness == "complete"        # verified-unrelated is a real, complete answer


def test_unrelated_names_that_merely_contain_a_configured_name_do_not_match():
    names = ["Alex", "Alpha", "Alex Alpha Jr", "Alexander Alpha", "Alex Alpha-Smith", "Blair", "Dr. Blair Beta", "Chloe"]
    opps, *_ = parse([opp_row("O1")], [team_row("O1", names=names)])
    assert opps[0].matched_employee_ids == [] and opps[0].verification_status == MV.VERIFIED_NO_MATCH


# --------------------------------------------------------------------------- unverified membership
@pytest.mark.parametrize("status", [MV.UNVERIFIED, MV.ACCESS_DENIED, MV.TIMEOUT, MV.PARSING_ERROR, MV.LEGACY_UNAVAILABLE])
def test_unverified_or_error_membership_never_grants_association_even_with_claimed_ids(status):
    opps, *_ = parse([opp_row("O1")], [team_row("O1", status=status, names=["Alex Alpha"], ids=["emp_a"])])
    o = opps[0]
    assert not o.verification_status.is_verified and o.matched_employee_ids == []
    assert filter_by_employee(opps, "emp_a") == [] and filter_entire_team(opps, IDS) == []


def test_missing_membership_record_leaves_the_opportunity_unverified():
    opps, *_ = parse([opp_row("O1")], [])
    assert opps[0].verification_status == MV.UNVERIFIED and opps[0].membership_source is None
    assert filter_entire_team(opps, IDS) == []
    dq = calculate_data_quality(opps, employees=EMPLOYEES)
    assert dq.unverified_opportunities == 1 and dq.verified_unrelated_opportunities == 0
    assert dq.collection_completeness == "degraded"        # nothing verified at all


@pytest.mark.parametrize("source", ["account_team", "opportunity_owner", "", "OPPORTUNITY_TEAM"])
def test_membership_from_any_source_other_than_the_opportunity_team_is_not_accepted(source):
    opps, *_ = parse([opp_row("O1")], [team_row("O1", names=["Alex Alpha"], ids=["emp_a"], source=source)])
    assert opps[0].verification_status == MV.UNVERIFIED and opps[0].matched_employee_ids == []
    assert filter_by_employee(opps, "emp_a") == []


def test_unknown_or_missing_verification_status_is_unverified_not_assumed_verified():
    for status in ("verified", "VERIFIED_MATCHED", None, ""):
        rec = team_row("O1", names=["Alex Alpha"], ids=["emp_a"])
        rec["verification_status"] = status
        opps, *_ = parse([opp_row("O1")], [rec])
        assert opps[0].verification_status == MV.UNVERIFIED and filter_entire_team(opps, IDS) == []


def test_unverified_opportunities_make_totals_partial_and_remain_distinct_from_verified_unrelated():
    rows = [opp_row("O1", 100_000.0), opp_row("O2", 50_000.0), opp_row("O3", 25_000.0)]
    teams = [team_row("O1", names=["Alex Alpha"]), team_row("O2", status=MV.VERIFIED_NO_MATCH, names=["Casey Outsider"]),
             team_row("O3", status=MV.TIMEOUT)]
    opps, *_ = parse(rows, teams)
    dq = calculate_data_quality(opps, employees=EMPLOYEES)
    assert (dq.verified_relevant_opportunities, dq.verified_unrelated_opportunities, dq.unverified_opportunities) == (1, 1, 1)
    assert dq.collection_completeness == "partial"
    assert _open(opps) == 100_000.0                         # the unverified 25,000 is not guessed in


def test_a_configured_employee_id_in_the_payload_is_never_trusted_over_the_names():
    opps, *_ = parse([opp_row("O1")], [team_row("O1", names=["Casey Outsider"], ids=["emp_a"])])
    assert opps[0].matched_employee_ids == [] and opps[0].verification_status == MV.VERIFIED_NO_MATCH
    assert filter_by_employee(opps, "emp_a") == []


# --------------------------------------------------------------------------- ambiguous / conflicting identity
def test_claimed_ids_for_a_different_employee_are_replaced_by_the_name_derived_match():
    opps, *_ = parse([opp_row("O1")], [team_row("O1", names=["Blair Beta"], ids=["emp_a"])])
    assert opps[0].matched_employee_ids == ["emp_b"]
    assert filter_by_employee(opps, "emp_a") == [] and _scope_ids(filter_by_employee(opps, "emp_b")) == ["O1"]


def test_contradictory_verified_claims_without_names_become_parsing_errors():
    cases = [
        team_row("O1", status=MV.VERIFIED_MATCHED, ids=[]),                            # matched, nobody matched
        team_row("O1", status=MV.VERIFIED_MATCHED, ids=["emp_unknown"]),               # matched, id not configured
        team_row("O1", status=MV.VERIFIED_NO_MATCH, ids=["emp_a"]),                    # no-match, but ids supplied
        team_row("O1", status=MV.VERIFIED_EMPTY, ids=["emp_a"]),                       # empty, but ids supplied
    ]
    for rec in cases:
        opps, _products, memberships, _meta = parse([opp_row("O1")], [rec])
        assert opps[0].verification_status == MV.PARSING_ERROR, rec
        assert opps[0].matched_employee_ids == [] and filter_entire_team(opps, IDS) == []
        assert memberships[0].diagnostics and "parsing error" in memberships[0].diagnostics.lower()


def test_status_is_rederived_from_names_when_the_claim_disagrees_with_the_evidence():
    # claimed "verified_empty" but a configured employee is listed -> the visible names win; the disagreement is recorded
    opps, _products, memberships, _meta = parse([opp_row("O1")], [team_row("O1", status=MV.VERIFIED_EMPTY, names=["Alex Alpha"])])
    assert opps[0].verification_status == MV.VERIFIED_MATCHED and opps[0].matched_employee_ids == ["emp_a"]
    assert "re-derived" in memberships[0].diagnostics


def test_membership_record_for_an_unknown_opportunity_is_ignored():
    opps, *_ = parse([opp_row("O1")], [team_row("O1", status=MV.VERIFIED_NO_MATCH), team_row("GHOST", names=["Alex Alpha"])])
    assert [o.opportunity_id for o in opps] == ["O1"] and filter_entire_team(opps, IDS) == []


def test_two_membership_records_for_one_opportunity_merge_without_losing_verified_members():
    opps, _products, memberships, _meta = parse([opp_row("O1")], [
        team_row("O1", names=["Alex Alpha"]), team_row("O1", names=["Blair Beta"])])
    assert opps[0].matched_employee_ids == ["emp_a", "emp_b"] and len(memberships) == 1


def test_verified_record_wins_over_a_conflicting_unverified_record_and_conflict_is_reported():
    merged, conflicts = deduplicate_opportunity_memberships([
        OpportunityMembership("O1", ["Alex Alpha"], ["emp_a"], MV.VERIFIED_MATCHED, source="opportunity_team"),
        OpportunityMembership("O1", [], [], MV.TIMEOUT, source="opportunity_team"),
    ])
    assert merged["O1"].verification_status == MV.VERIFIED_MATCHED and merged["O1"].matched_employee_ids == ["emp_a"]
    assert [c["type"] for c in conflicts] == ["membership_status_conflict"]
    # the reverse order produces the same outcome
    merged2, _ = deduplicate_opportunity_memberships([
        OpportunityMembership("O1", [], [], MV.TIMEOUT, source="opportunity_team"),
        OpportunityMembership("O1", ["Alex Alpha"], ["emp_a"], MV.VERIFIED_MATCHED, source="opportunity_team"),
    ])
    assert merged2["O1"].matched_employee_ids == ["emp_a"] and merged2["O1"].verification_status == MV.VERIFIED_MATCHED


def test_a_wrong_source_record_never_overrides_a_verified_opportunity_team_record():
    merged, _ = deduplicate_opportunity_memberships([
        OpportunityMembership("O1", ["Alex Alpha"], ["emp_a"], MV.VERIFIED_MATCHED, source="opportunity_team"),
        OpportunityMembership("O1", ["Blair Beta"], ["emp_b"], MV.VERIFIED_MATCHED, source="account_team"),
    ])
    assert merged["O1"].matched_employee_ids == ["emp_a"]


def test_configuration_with_conflicting_names_or_aliases_is_rejected_not_guessed():
    with pytest.raises(ValueError, match="conflict"):
        EmployeeMatcher([Employee("e1", "Pat Quinn", EmployeeRole.MANAGER), Employee("e2", "PAT  QUINN")])
    with pytest.raises(ValueError, match="conflict"):
        EmployeeMatcher([Employee("e1", "Pat Quinn", aliases=["P. Shared"]), Employee("e2", "Sam Reed", aliases=["p. shared"])])
    with pytest.raises(ValueError, match="Duplicate employee identifier"):
        EmployeeMatcher([Employee("e1", "Pat Quinn"), Employee("e1", "Sam Reed")])
    with pytest.raises(ValueError, match="empty or whitespace"):
        EmployeeMatcher([Employee("e1", "   ")])
    # a repeated alias on the SAME employee is harmless
    assert EmployeeMatcher([Employee("e1", "Pat Quinn", aliases=["P. Quinn", "p. quinn"])]).match_name("P. QUINN").employee_id == "e1"


# --------------------------------------------------------------------------- duplicate names and name variants
@pytest.mark.parametrize("raw, expected", [
    ("Alex Alpha", "emp_a"), ("ALEX ALPHA", "emp_a"), ("  alex   alpha  ", "emp_a"), ("Alex\u00a0Alpha", "emp_a"),
    ("Alex\tAlpha", "emp_a"), ("A. Alpha", "emp_a"), ("a.  alpha", "emp_a"),
    ("Blaire Beta", "emp_b"), ("BLAIRE BETA", "emp_b"), ("Blair Beta", "emp_b"),
    ("Chloé Dubois", "emp_c"), ("Chloe Dubois", "emp_c"), ("CHLOÉ DUBOIS", "emp_c"),
    ("Chlo\u0065\u0301 Dubois", "emp_c"),                      # decomposed accent (NFD)
])
def test_configured_name_variants_resolve_to_one_employee(raw, expected):
    assert matcher().match_name(raw).employee_id == expected
    opps, *_ = parse([opp_row("O1")], [team_row("O1", names=["Casey Outsider", raw])])
    assert opps[0].matched_employee_ids == [expected]


def test_one_person_listed_under_several_name_variants_is_one_association():
    names = ["Alex Alpha", "A. Alpha", "ALEX ALPHA", "alex alpha"]
    opps, *_ = parse([opp_row("O1")], [team_row("O1", names=names)])
    assert opps[0].matched_employee_ids == ["emp_a"]
    assert len(filter_entire_team(opps, IDS)) == 1 and _open(opps) == 100_000.0


def test_two_different_people_sharing_a_non_configured_name_do_not_match():
    # Duplicate names of unconfigured people are indistinguishable by text only; they never become an employee.
    opps, *_ = parse([opp_row("O1")], [team_row("O1", names=["Casey Outsider", "Casey Outsider"])])
    assert opps[0].matched_employee_ids == [] and opps[0].verification_status == MV.VERIFIED_NO_MATCH


def test_normalize_name_is_idempotent_and_tolerates_missing_values():
    assert normalize_name(None) == "" and normalize_name("   ") == ""
    once = normalize_name("  ÉLODIE   Côté ")
    assert once == "elodie cote" and normalize_name(once) == once


def test_lookup_by_unknown_or_blank_names_returns_none():
    m = matcher()
    assert m.match_name(None) is None and m.match_name("") is None and m.match_name("Alex") is None
    assert m.match_employee_ids(["", "  ", "Nobody Here"]) == []


# --------------------------------------------------------------------------- entire team deduplication
def test_entire_team_deduplicates_an_opportunity_repeated_in_the_raw_list():
    one = opportunity("O1", 100_000.0, members=["emp_a", "emp_b"])
    team = filter_entire_team([one, one, opportunity("O1", 100_000.0, members=["emp_a", "emp_b"])], IDS)
    assert len(team) == 1
    t = calculate_team_metrics([one, one, one], None, IDS, plan_year=2027, basis=TOTAL)
    assert (t.opportunity_count, t.open_pipeline) == (1, 100_000.0)


def test_entire_team_is_not_the_sum_of_the_employee_views():
    rows = [opp_row("O1", 100_000.0), opp_row("O2", 200_000.0), opp_row("O3", 400_000.0)]
    teams = [team_row("O1", names=["Alex Alpha", "Blair Beta"]), team_row("O2", names=["Blair Beta", "Chloé Dubois"]),
             team_row("O3", names=["Alex Alpha", "Chloé Dubois"])]
    opps, *_ = parse(rows, teams)
    per_employee = {e: _open(opps, e) for e in IDS}
    assert per_employee == {"emp_a": 500_000.0, "emp_b": 300_000.0, "emp_c": 600_000.0}
    assert sum(per_employee.values()) == 1_400_000.0
    assert _open(opps) == 700_000.0                         # each opportunity once
    counts = {e: calculate_employee_metrics(e, e, opps, None, 2027, basis=TOTAL).opportunity_count for e in IDS}
    assert sum(counts.values()) == 6 and calculate_team_metrics(opps, None, IDS, plan_year=2027, basis=TOTAL).opportunity_count == 3


def test_entire_team_only_includes_configured_employees_when_a_subset_is_requested():
    opps, *_ = parse([opp_row("O1"), opp_row("O2")], [team_row("O1", names=["Alex Alpha"]), team_row("O2", names=["Blair Beta"])])
    assert _scope_ids(filter_entire_team(opps, ["emp_a"])) == ["O1"]
    assert _scope_ids(filter_entire_team(opps, ["emp_a", "emp_b"])) == ["O1", "O2"]
    assert filter_entire_team(opps, []) == []
    assert filter_by_employee(opps, "") == [] and filter_by_employee(opps, "emp_unknown") == []


def test_entire_team_excludes_every_unverified_and_unrelated_opportunity():
    teams = [team_row("O1", names=["Alex Alpha"]), team_row("O2", status=MV.VERIFIED_NO_MATCH, names=["Casey Outsider"]),
             team_row("O3", status=MV.VERIFIED_EMPTY), team_row("O4", status=MV.ACCESS_DENIED)]
    opps, *_ = parse([opp_row(f"O{i}") for i in range(1, 6)], teams)         # O5 has no record at all
    assert _scope_ids(filter_entire_team(opps, IDS)) == ["O1"]


def test_entire_team_deduplicates_duplicate_snapshots_after_parsing_and_keeps_period_history():
    rows = [opp_row("O1", periods=["NQ"]), opp_row("O1", periods=["NQ+1"]), opp_row("O1", periods=["NQ+3"])]
    opps, *_ = parse(rows, [team_row("O1", names=["Alex Alpha"])])
    assert len(opps) == 1 and opps[0].collection_periods == ["NQ", "NQ+1", "NQ+3"]
    assert _open(opps) == 100_000.0 and _open(opps, "emp_a") == 100_000.0


def test_deduplication_unions_members_from_duplicate_domain_records_and_reports_conflicts():
    first = opportunity("O1", 100_000.0, members=["emp_a"], account="001_A")
    second = opportunity("O1", 150_000.0, members=["emp_b"], account="001_B")
    merged, conflicts = deduplicate_opportunities([first, second])
    assert len(merged) == 1 and merged[0].matched_employee_ids == ["emp_a", "emp_b"]
    assert {c["type"] for c in conflicts} == {"account_conflict", "amount_conflict"}
    assert merged[0].conflicts and merged[0].original_amount == 100_000.0          # amounts are not summed
    assert calculate_data_quality(merged, employees=EMPLOYEES).collection_completeness == "partial"


def test_apply_memberships_ignores_account_and_owner_and_only_matches_the_opportunity_id():
    o1, o2 = opportunity("O1", status=MV.UNVERIFIED), opportunity("O2", status=MV.UNVERIFIED)
    memberships = {"O1": OpportunityMembership("O1", ["Alex Alpha"], ["emp_a"], MV.VERIFIED_MATCHED,
                                               account_id=o2.account_id, account_name=o2.account_name)}
    out = {o.opportunity_id: o for o in apply_opportunity_memberships([o1, o2], memberships)}
    assert out["O1"].matched_employee_ids == ["emp_a"] and out["O2"].matched_employee_ids == []
    assert out["O2"].verification_status == MV.UNVERIFIED


def test_view_scopes_use_the_same_association_rules_as_the_engine(write_production_employees):
    """The dashboard layer (view model) returns exactly what the association filters return."""
    from dashboard.datasets import DashboardDataset, STATUS_OK, TEAM_ENTITY_ID
    rows = [opp_row("O1"), opp_row("O2"), opp_row("O3")]
    teams = [team_row("O1", names=["Alex Alpha", "Blair Beta"]), team_row("O2", names=["Blair Beta"]),
             team_row("O3", status=MV.UNVERIFIED)]
    opps, *_ = parse(rows, teams)
    ds = DashboardDataset(source="production", status=STATUS_OK, employees=[A, B, C], opportunities=opps)
    assert _scope_ids(vm.scope_for_view(ds, "emp_a")) == ["O1"]
    assert _scope_ids(vm.scope_for_view(ds, "emp_b")) == ["O1", "O2"]
    assert vm.scope_for_view(ds, "emp_c") == []
    assert _scope_ids(vm.scope_for_view(ds, TEAM_ENTITY_ID)) == ["O1", "O2"]
