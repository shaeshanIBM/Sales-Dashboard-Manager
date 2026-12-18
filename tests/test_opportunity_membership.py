"""M5.1R regression: membership is verified per Opportunity Team, never inherited from the account.

The fixture is ONE fictional account with five open CAD opportunities whose Opportunity Teams differ
(dashboard.sample_data.generate_membership_regression_fixture). Expected results are hand-calculated:

    Employee A : A + B           -> 2 opportunities, 1,500,000
    Employee B : A + C           -> 2 opportunities, 1,250,000
    Entire Team: A + B + C       -> 3 unique opportunities, 1,750,000, one associated account
    D (3,000,000, no configured employee) excluded; E (2,000,000, unverifiable) unresolved and excluded
    Collection completeness: PARTIAL
"""
from __future__ import annotations

import copy
import json
from dataclasses import replace

from conftest import _employee_json
from dashboard import paths
from dashboard import viewmodel as vm
from dashboard.association import filter_by_employee, filter_entire_team
from dashboard.config import parse_payload
from dashboard.datasets import STATUS_MEMBERSHIP_UNAVAILABLE, STATUS_OK, TEAM_ENTITY_ID, load_production_dataset
from dashboard.metrics import (
    AmountBasis,
    calculate_data_quality,
    calculate_employee_metrics,
    calculate_team_metrics,
)
from dashboard.models import MembershipVerificationStatus
from dashboard.sample_data import REGRESSION_ACCOUNT_ID, generate_membership_regression_fixture

TOTAL = AmountBasis.TOTAL


def _parsed():
    payload, mgr, reports, matcher = generate_membership_regression_fixture()
    opps, products, memberships, meta = parse_payload(payload, matcher)
    return payload, mgr, reports[0], matcher, opps, memberships, meta


def _ids(opps):
    return sorted(o.opportunity_id.split("_")[-1] for o in opps)


def _inherit_from_account(opps):
    """The SUPERSEDED approach: every opportunity takes the union of its account's members. Used only to prove
    the regression assertions would fail if the implementation ever went back to account inheritance."""
    union = sorted({e for o in opps for e in o.matched_employee_ids})
    return [replace(o, matched_employee_ids=list(union), verification_status=MembershipVerificationStatus.VERIFIED_MATCHED)
            for o in opps]


# --------------------------------------------------------------------------- the required fixture
def test_all_five_opportunities_belong_to_the_same_account():
    *_, opps, _m, _meta = _parsed()
    assert len(opps) == 5 and {o.account_id for o in opps} == {REGRESSION_ACCOUNT_ID}


def test_per_opportunity_membership_from_opportunity_team():
    _p, a, b, _mt, opps, _m, _meta = _parsed()
    by = {o.opportunity_id.split("_")[-1]: o for o in opps}
    assert by["A"].matched_employee_ids == [a.employee_id, b.employee_id]
    assert by["B"].matched_employee_ids == [a.employee_id]
    assert by["C"].matched_employee_ids == [b.employee_id]
    assert by["D"].matched_employee_ids == [] and by["D"].verification_status == MembershipVerificationStatus.VERIFIED_NO_MATCH
    assert by["E"].matched_employee_ids == [] and not by["E"].verification_status.is_verified
    assert all(o.membership_source == "opportunity_team" for o in opps if o.verification_status.is_verified)


def test_employee_a_scope_and_pipeline():
    _p, a, _b, _mt, opps, _m, _meta = _parsed()
    scope = filter_by_employee(opps, a.employee_id)
    assert _ids(scope) == ["A", "B"]
    m = calculate_employee_metrics(a.employee_id, a.display_name, opps, None, 2027, basis=TOTAL)
    assert (m.opportunity_count, m.open_pipeline) == (2, 1_500_000.0)


def test_employee_b_scope_and_pipeline():
    _p, _a, b, _mt, opps, _m, _meta = _parsed()
    assert _ids(filter_by_employee(opps, b.employee_id)) == ["A", "C"]
    m = calculate_employee_metrics(b.employee_id, b.display_name, opps, None, 2027, basis=TOTAL)
    assert (m.opportunity_count, m.open_pipeline) == (2, 1_250_000.0)


def test_entire_team_is_the_deduplicated_union_and_does_not_double_count_the_shared_opportunity():
    _p, a, b, _mt, opps, _m, _meta = _parsed()
    assert _ids(filter_entire_team(opps)) == ["A", "B", "C"]
    t = calculate_team_metrics(opps, None, [a.employee_id, b.employee_id], plan_year=2027, basis=TOTAL)
    assert (t.opportunity_count, t.open_pipeline, t.account_count) == (3, 1_750_000.0, 1)
    ma = calculate_employee_metrics(a.employee_id, "a", opps, None, 2027, basis=TOTAL).open_pipeline
    mb = calculate_employee_metrics(b.employee_id, "b", opps, None, 2027, basis=TOTAL).open_pipeline
    assert ma + mb == 2_750_000.0 and t.open_pipeline == 1_750_000.0       # 1,000,000 shared value is counted once


def test_opportunity_d_is_excluded_and_e_is_unresolved_and_excluded():
    _p, a, b, _mt, opps, _m, _meta = _parsed()
    team = _ids(filter_entire_team(opps))
    assert "D" not in team and "E" not in team
    for emp in (a, b):
        assert not {"D", "E"} & set(_ids(filter_by_employee(opps, emp.employee_id)))
    dq = calculate_data_quality(opps, employees=[a, b])
    assert dq.unverified_opportunities == 1                                 # E is unresolved ...
    assert dq.verified_unrelated_opportunities == 1                         # ... D is verified-but-unrelated
    assert dq.verified_relevant_opportunities == 3


def test_collection_completeness_is_partial():
    _p, a, b, _mt, opps, _m, _meta = _parsed()
    assert calculate_data_quality(opps, employees=[a, b]).collection_completeness == "partial"


def test_the_regression_fails_if_membership_were_inherited_from_the_account():
    """Guard: under account inheritance every figure above would differ, so those assertions would fail."""
    _p, a, b, _mt, opps, _m, _meta = _parsed()
    inherited = _inherit_from_account(opps)
    assert _ids(filter_entire_team(inherited)) == ["A", "B", "C", "D", "E"]
    assert _ids(filter_by_employee(inherited, a.employee_id)) != ["A", "B"]
    t = calculate_team_metrics(inherited, None, [a.employee_id, b.employee_id], plan_year=2027, basis=TOTAL)
    assert t.open_pipeline == 6_750_000.0 != 1_750_000.0
    assert t.opportunity_count == 5 != 3


def test_owner_alone_never_makes_someone_a_member():
    _p, a, b, _mt, opps, _m, _meta = _parsed()
    by = {o.opportunity_id.split("_")[-1]: o for o in opps}
    assert by["B"].owner == b.display_name and b.employee_id not in by["B"].matched_employee_ids
    assert by["D"].owner == a.display_name and a.employee_id not in by["D"].matched_employee_ids
    assert "B" not in _ids(filter_by_employee(opps, b.employee_id))
    assert "D" not in _ids(filter_by_employee(opps, a.employee_id))
    assert "A" in _ids(filter_by_employee(opps, a.employee_id))             # member although a different person owns it


# --------------------------------------------------------------------------- forged / legacy claims
def test_payload_claimed_matches_are_ignored_when_names_do_not_match():
    payload, a, reports, matcher = generate_membership_regression_fixture()
    forged = copy.deepcopy(payload)
    for rec in forged["opportunity_memberships"]:
        if rec["opportunity_id"].endswith("_D"):
            rec["matched_employee_ids"] = [a.employee_id]
            rec["verification_status"] = "verified_matched"
    opps, *_ = parse_payload(forged, matcher)
    assert "D" not in _ids(filter_entire_team(opps))


def test_account_level_payload_is_rejected_even_when_it_looks_complete():
    payload, a, reports, matcher = generate_membership_regression_fixture()
    legacy = copy.deepcopy(payload)
    legacy["schema_version"] = "2.0"
    legacy["account_memberships"] = [{"account_id": REGRESSION_ACCOUNT_ID, "account_name": "x", "raw_member_names": ["Alex Alpha"],
                                      "matched_employee_ids": [a.employee_id], "verification_status": "verified_matched"}]
    opps, *_ = parse_payload(legacy, matcher)
    assert all(o.verification_status == MembershipVerificationStatus.LEGACY_UNAVAILABLE for o in opps)
    assert filter_entire_team(opps) == [] and filter_by_employee(opps, a.employee_id) == []


# --------------------------------------------------------------------------- end to end through the dashboard layer
def _production_dataset_from_fixture(payload):
    payload, a, reports, _matcher = payload
    paths.production_employees_file().write_text(json.dumps(_employee_json([a] + reports)))
    paths.production_payload_file().write_text(json.dumps(payload))
    return load_production_dataset(2027)


def test_dashboard_views_report_the_expected_figures_for_the_regression_account():
    ds = _production_dataset_from_fixture(generate_membership_regression_fixture())
    assert ds.status == STATUS_OK and not ds.is_sample
    got = {}
    for view in ("emp_a", "emp_b", TEAM_ENTITY_ID):
        m = vm.annual_metrics(ds, view, TOTAL)
        got[view] = (m.opportunity_count, m.open_pipeline, m.account_count)
    assert got == {"emp_a": (2, 1_500_000.0, 1), "emp_b": (2, 1_250_000.0, 1), TEAM_ENTITY_ID: (3, 1_750_000.0, 1)}
    status = vm.collection_status(ds)
    assert status.code == "partial" and status.totals_are_partial
    assert vm.collection_quality(ds).collection_completeness == "partial"


def test_same_payload_in_legacy_account_level_form_is_blocked_in_the_dashboard():
    payload, a, reports, matcher = generate_membership_regression_fixture()
    legacy = copy.deepcopy(payload)
    legacy["schema_version"] = "2.0"
    legacy["account_memberships"] = [{"account_id": REGRESSION_ACCOUNT_ID, "raw_member_names": ["Alex Alpha", "Blair Beta"],
                                      "matched_employee_ids": ["emp_a", "emp_b"], "verification_status": "verified_matched"}]
    ds = _production_dataset_from_fixture((legacy, a, reports, matcher))
    assert ds.status == STATUS_MEMBERSHIP_UNAVAILABLE and ds.legacy_opportunity_count == 5
    assert all(vm.scope_for_view(ds, v.view_id) == [] for v in vm.view_options(ds))
    assert vm.annual_metrics(ds, TEAM_ENTITY_ID, TOTAL).open_pipeline == 0
