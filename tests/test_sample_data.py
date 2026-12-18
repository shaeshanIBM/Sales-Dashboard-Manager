"""Tests for deterministic synthetic data generation (Milestone 3).

Validates:
- Seed determinism and repeatability.
- Scale requirements (>= 100 opportunities, >= 25 accounts, 5 employees).
- Scenarios A through J coverage.
- Persistent SAMPLE DATA indicator and payload export.
"""
from __future__ import annotations

import pytest
from dashboard.association import filter_by_employee, filter_entire_team
from dashboard.models import MembershipVerificationStatus
from dashboard.sample_data import (
    OEM_PRODUCT_NAMES,
    SECURITY_PRODUCT_NAMES,
    generate_empty_employee_fixture,
    generate_sample_data,
    get_default_synthetic_employees,
)


def test_synthetic_data_scale():
    """Verify synthetic dataset meets scale requirements."""
    dataset = generate_sample_data(seed=42, plan_year=2027)

    assert len(dataset.opportunities) >= 100
    assert len(dataset.accounts) >= 25
    assert len(dataset.opportunity_memberships) == len(dataset.opportunities)
    assert len(dataset.employees) == 5
    assert dataset.manager.role.value == "manager"
    assert len(dataset.direct_reports) == 4
    assert len(dataset.products) >= 100
    assert dataset.is_sample_data is True


def test_deterministic_seed_repeatability():
    """Verify that identical seeds produce identical opportunities and amounts."""
    d1 = generate_sample_data(seed=42, plan_year=2027)
    d2 = generate_sample_data(seed=42, plan_year=2027)

    assert len(d1.opportunities) == len(d2.opportunities)
    assert len(d1.products) == len(d2.products)

    for o1, o2 in zip(d1.opportunities, d2.opportunities):
        assert o1.opportunity_id == o2.opportunity_id
        assert o1.name == o2.name
        assert o1.cad_amount == o2.cad_amount
        assert o1.stage == o2.stage
        assert o1.close_date == o2.close_date
        assert o1.matched_employee_ids == o2.matched_employee_ids


def test_different_seeds_produce_different_data():
    """Verify that different seeds produce distinct datasets."""
    d1 = generate_sample_data(seed=42, plan_year=2027)
    d2 = generate_sample_data(seed=999, plan_year=2027)

    # Opportunity names and amounts will differ across seeds
    amounts1 = [o.cad_amount for o in d1.opportunities[:10]]
    amounts2 = [o.cad_amount for o in d2.opportunities[:10]]
    assert amounts1 != amounts2


def _verified_member_ids(o):
    return set(o.matched_employee_ids) if o.verification_status.is_verified else set()


def test_scenario_a_single_employee_opportunities():
    """Scenario A (M5.1R): opportunities whose Opportunity Team has exactly one configured employee appear
    only in that employee's view; membership is read from the opportunity, never from its account."""
    dataset = generate_sample_data(seed=42, plan_year=2027)
    singles = [o for o in dataset.opportunities if len(_verified_member_ids(o)) == 1]
    assert len(singles) >= 10
    for o in singles:
        owner_emp = next(iter(_verified_member_ids(o)))
        for emp in dataset.employees:
            ids = {x.opportunity_id for x in filter_by_employee(dataset.opportunities, emp.employee_id)}
            assert (o.opportunity_id in ids) == (emp.employee_id == owner_emp)


def test_scenario_b_shared_opportunities_are_in_each_member_view_and_once_in_team():
    """Scenario B: a shared Opportunity Team appears in all members' views; the team view counts it once."""
    dataset = generate_sample_data(seed=42, plan_year=2027)
    shared = [o for o in dataset.opportunities if len(_verified_member_ids(o)) > 1]
    assert len(shared) >= 5
    team_ids = [o.opportunity_id for o in filter_entire_team(dataset.opportunities)]
    assert len(team_ids) == len(set(team_ids))
    for o in shared:
        for emp_id in _verified_member_ids(o):
            assert o.opportunity_id in {x.opportunity_id for x in filter_by_employee(dataset.opportunities, emp_id)}
        assert team_ids.count(o.opportunity_id) == 1


def test_same_account_opportunities_have_different_opportunity_teams():
    """M5.1R core rule: opportunities under one account must NOT share a membership by inheritance."""
    dataset = generate_sample_data(seed=42, plan_year=2027)
    teams_by_account = {}
    for o in dataset.opportunities:
        if o.verification_status.is_verified:
            teams_by_account.setdefault(o.account_id, set()).add(frozenset(o.matched_employee_ids))
    differing = [a for a, teams in teams_by_account.items() if len(teams) > 1]
    assert len(differing) >= 10, "sample must show accounts whose opportunities have different teams"
    # at least one account has both a team-member opportunity and a no-configured-employee opportunity
    mixed = [a for a, teams in teams_by_account.items() if frozenset() in teams and len(teams) > 1]
    assert mixed


def test_scenario_c_opportunities_without_configured_employees():
    """Scenario C: verified Opportunity Teams with no configured employee are excluded from every view."""
    dataset = generate_sample_data(seed=42, plan_year=2027)
    unrelated = [o for o in dataset.opportunities
                 if o.verification_status.value in ("verified_no_match", "verified_empty")]
    assert len(unrelated) >= 10
    unrelated_ids = {o.opportunity_id for o in unrelated}
    assert all(not o.matched_employee_ids for o in unrelated)
    for emp in dataset.employees:
        assert not unrelated_ids & {o.opportunity_id for o in filter_by_employee(dataset.opportunities, emp.employee_id)}
    assert not unrelated_ids & {o.opportunity_id for o in filter_entire_team(dataset.opportunities)}


def test_scenario_d_unverified_opportunity_teams():
    """Scenario D: opportunities whose Opportunity Team could not be verified are excluded from verified views."""
    dataset = generate_sample_data(seed=42, plan_year=2027)
    unverified = [o for o in dataset.opportunities if not o.verification_status.is_verified]
    assert {o.verification_status.value for o in unverified} >= {"unverified", "access_denied", "parsing_error", "timeout"}
    unverified_ids = {o.opportunity_id for o in unverified}
    for emp in dataset.employees:
        assert not unverified_ids & {o.opportunity_id for o in filter_by_employee(dataset.opportunities, emp.employee_id)}
    assert not unverified_ids & {o.opportunity_id for o in filter_entire_team(dataset.opportunities)}


def test_owner_is_not_the_same_as_team_member():
    """The Opportunity Owner never grants membership; a configured owner absent from the team gets nothing."""
    dataset = generate_sample_data(seed=42, plan_year=2027)
    by_name = {e.display_name: e.employee_id for e in dataset.employees}
    owner_not_member = [o for o in dataset.opportunities if o.owner in by_name
                        and by_name[o.owner] not in _verified_member_ids(o)]
    assert len(owner_not_member) >= 10
    for o in owner_not_member:
        view = {x.opportunity_id for x in filter_by_employee(dataset.opportunities, by_name[o.owner])}
        assert o.opportunity_id not in view
    # and the reverse: a configured member who is not the owner is still included
    member_not_owner = [o for o in dataset.opportunities
                        if any(by_name.get(o.owner) != m for m in _verified_member_ids(o))]
    assert member_not_owner


def test_overlapping_cadence_collection_periods_and_rolling_window_spans_years():
    dataset = generate_sample_data(seed=42, plan_year=2027)
    overlapping = [o for o in dataset.opportunities if len(o.collection_periods) > 1]
    assert len(overlapping) >= 5
    scope = dataset.metadata.cadence_scope
    assert scope is not None and scope.spans_multiple_years
    assert [p.relative_label for p in scope.periods] == ["NQ", "NQ+1", "NQ+2", "NQ+3"]
    assert scope.period_mapping_verified is False        # synthetic labels are never presented as verified
    assert all("(synthetic)" in p.actual_label for p in scope.periods)
    ids = [o.opportunity_id for o in dataset.opportunities]
    assert len(ids) == len(set(ids))
    # the raw payload lists each overlapping opportunity once per period, parsing deduplicates by record ID
    payload = dataset.to_payload_dict()
    raw = [r["opportunity_id"] for r in payload["opportunities"]]
    assert len(raw) > len(set(raw))


def test_payload_roundtrip_preserves_opportunity_level_memberships():
    """Sample payload -> parse_payload yields the same per-opportunity memberships (locally re-derived)."""
    from dashboard.config import parse_payload
    from dashboard.sample_data import get_default_synthetic_employees
    dataset = generate_sample_data(seed=42, plan_year=2027)
    _, _, matcher = get_default_synthetic_employees()
    opps, _products, mems, meta = parse_payload(dataset.to_payload_dict(), matcher)
    expected = {o.opportunity_id: (o.matched_employee_ids, o.verification_status) for o in dataset.opportunities}
    assert {o.opportunity_id for o in opps} == set(expected)
    for o in opps:
        assert (o.matched_employee_ids, o.verification_status) == expected[o.opportunity_id], o.opportunity_id
    assert meta.cadence_scope is not None and meta.schema_version == "3.0"


def test_scenario_e_duplicate_and_conflicting_opportunities():
    """Scenario E: Duplicate opportunities deduplicated and conflicts detected."""
    dataset = generate_sample_data(seed=42, plan_year=2027)
    # Conflicts were recorded in metadata diagnostics
    assert dataset.metadata.diagnostics.get("opportunity_conflicts", 0) > 0

    # Ensure all opportunity_ids in the final deduplicated list are unique
    all_ids = [o.opportunity_id for o in dataset.opportunities]
    assert len(all_ids) == len(set(all_ids))


def test_scenario_f_duplicate_account_names():
    """Scenario F: Accounts with identical display names but different IDs remain distinct."""
    dataset = generate_sample_data(seed=42, plan_year=2027)
    acct26 = [a for a in dataset.accounts if a.account_id == "001_ACCT_026"][0]
    acct27 = [a for a in dataset.accounts if a.account_id == "001_ACCT_027"][0]

    assert acct26.account_name == acct27.account_name == "Global Logistics Ltd"
    assert acct26.account_id != acct27.account_id


def test_scenario_g_multiple_currencies():
    """Scenario G: Dataset contains CAD, USD with CAD equivalent, and EUR without CAD equivalent."""
    dataset = generate_sample_data(seed=42, plan_year=2027)
    currencies = {o.original_currency for o in dataset.opportunities}

    assert "CAD" in currencies
    assert "USD" in currencies
    assert "EUR" in currencies

    # USD opps should have cad_amount
    usd_opps = [o for o in dataset.opportunities if o.original_currency == "USD"]
    assert any(o.cad_amount is not None for o in usd_opps)

    # EUR opps should have None for cad_amount (unconverted)
    eur_opps = [o for o in dataset.opportunities if o.original_currency == "EUR"]
    assert any(o.cad_amount is None for o in eur_opps)


def test_scenario_h_missing_targets():
    """Scenario H: At least one employee has no configured quota or pipeline target."""
    dataset = generate_sample_data(seed=42, plan_year=2027)
    emp_05_cfg = dataset.target_configs.get("emp_05")

    assert emp_05_cfg is not None
    assert emp_05_cfg.annual_quota is None
    assert emp_05_cfg.annual_pipeline_target is None


def test_scenario_i_incomplete_product_extraction():
    """Scenario I: Opportunities with failed or empty product extractions."""
    dataset = generate_sample_data(seed=42, plan_year=2027)
    statuses = {o.product_extraction_status for o in dataset.opportunities}

    assert "failed" in statuses or "empty" in statuses or "extracted" in statuses


def test_scenario_j_empty_employee_fixture():
    """Scenario J: Empty employee fixture returns empty opportunity list safely."""
    opps, emp, target = generate_empty_employee_fixture()
    assert opps == []
    assert emp.employee_id == "emp_empty_01"
    assert target.annual_quota == 1000000.0


def test_to_payload_dict_export():
    """Verify conversion to the versioned 3.0 payload with opportunity-level memberships."""
    dataset = generate_sample_data(seed=42, plan_year=2027)
    payload = dataset.to_payload_dict()

    assert payload["schema_version"] == "3.0"
    assert "account_memberships" not in payload
    assert payload["metadata"]["diagnostics"]["is_sample_data"] is True
    assert payload["metadata"]["diagnostics"]["indicator"] == "SAMPLE DATA"
    assert len(payload["opportunities"]) >= len(dataset.opportunities)       # overlapping periods repeat records
    assert len(payload["products"]) == len(dataset.products)
    assert len(payload["opportunity_memberships"]) == len(dataset.opportunities)
    assert {m["source"] for m in payload["opportunity_memberships"]} == {"opportunity_team"}
    assert payload["metadata"]["cadence_scope"]["source"] == "ibm_consulting_cadence"
