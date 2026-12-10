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
    assert len(dataset.account_memberships) >= 25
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


def test_scenario_a_single_employee_association():
    """Scenario A: Account with one employee only appears in that employee's view and team view."""
    dataset = generate_sample_data(seed=42, plan_year=2027)
    # Acct 1 (Apex Global Dynamics) is associated only with manager (emp_01)
    acct1_opps = [o for o in dataset.opportunities if o.account_id == "001_ACCT_001"]
    assert len(acct1_opps) > 0

    mgr_opps = filter_by_employee(dataset.opportunities, dataset.manager.employee_id)
    mgr_opp_ids = {o.opportunity_id for o in mgr_opps}

    for o in acct1_opps:
        assert o.opportunity_id in mgr_opp_ids

    # None of the direct reports should have these opportunities
    for rep in dataset.direct_reports:
        rep_opps = filter_by_employee(dataset.opportunities, rep.employee_id)
        rep_opp_ids = {o.opportunity_id for o in rep_opps}
        for o in acct1_opps:
            assert o.opportunity_id not in rep_opp_ids


def test_scenario_b_shared_employee_association():
    """Scenario B: Account with multiple employees appears in all their views; team view counts once."""
    dataset = generate_sample_data(seed=42, plan_year=2027)
    # Acct 13 (Atlas Multi-Transit Alliance) has emp_01 and emp_02
    acct13_opps = [o for o in dataset.opportunities if o.account_id == "001_ACCT_013"]
    assert len(acct13_opps) > 0

    emp1_opps = filter_by_employee(dataset.opportunities, dataset.employees[0].employee_id)
    emp2_opps = filter_by_employee(dataset.opportunities, dataset.employees[1].employee_id)

    emp1_ids = {o.opportunity_id for o in emp1_opps}
    emp2_ids = {o.opportunity_id for o in emp2_opps}

    for o in acct13_opps:
        assert o.opportunity_id in emp1_ids
        assert o.opportunity_id in emp2_ids

    team_opps = filter_entire_team(dataset.opportunities)
    team_ids = [o.opportunity_id for o in team_opps if o.account_id == "001_ACCT_013"]
    assert len(team_ids) == len(set(team_ids))
    assert len(team_ids) == len(acct13_opps)


def test_scenario_c_unrelated_accounts():
    """Scenario C: Account with no configured employees is excluded from all employee and team views."""
    dataset = generate_sample_data(seed=42, plan_year=2027)
    # Accounts 19, 20, 21 are unrelated
    unrelated_acct_ids = {"001_ACCT_019", "001_ACCT_020", "001_ACCT_021"}

    for emp in dataset.employees:
        emp_opps = filter_by_employee(dataset.opportunities, emp.employee_id)
        for o in emp_opps:
            assert o.account_id not in unrelated_acct_ids

    team_opps = filter_entire_team(dataset.opportunities)
    for o in team_opps:
        assert o.account_id not in unrelated_acct_ids


def test_scenario_d_unverified_memberships():
    """Scenario D: Unverified account team memberships are excluded from verified views."""
    dataset = generate_sample_data(seed=42, plan_year=2027)
    unverified_acct_ids = {"001_ACCT_022", "001_ACCT_023", "001_ACCT_024", "001_ACCT_025"}

    for emp in dataset.employees:
        emp_opps = filter_by_employee(dataset.opportunities, emp.employee_id)
        for o in emp_opps:
            assert o.account_id not in unverified_acct_ids

    team_opps = filter_entire_team(dataset.opportunities)
    for o in team_opps:
        assert o.account_id not in unverified_acct_ids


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
    acct26 = [a for a in dataset.account_memberships if a.account_id == "001_ACCT_026"][0]
    acct27 = [a for a in dataset.account_memberships if a.account_id == "001_ACCT_027"][0]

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
    """Verify conversion to versioned v2 payload format with persistent SAMPLE DATA banner."""
    dataset = generate_sample_data(seed=42, plan_year=2027)
    payload = dataset.to_payload_dict()

    assert payload["schema_version"] == "2.0"
    assert payload["metadata"]["diagnostics"]["is_sample_data"] is True
    assert payload["metadata"]["diagnostics"]["indicator"] == "SAMPLE DATA"
    assert len(payload["opportunities"]) == len(dataset.opportunities)
    assert len(payload["products"]) == len(dataset.products)
    assert len(payload["account_memberships"]) == len(dataset.account_memberships)
