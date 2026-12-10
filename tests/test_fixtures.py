"""Tests for hand-calculated deterministic validation fixtures (Milestone 3, Section 17).

All expected values are hardcoded in test assertions to ensure independent verification.
"""
from __future__ import annotations

import pytest
from dashboard.association import filter_by_employee, filter_entire_team
from dashboard.metrics import (
    calculate_associated_closed_won_proxy,
    calculate_data_quality,
    calculate_open_pipeline,
    calculate_pipeline_attainment,
    calculate_pipeline_coverage,
    calculate_product_totals,
    calculate_quota_attainment,
    calculate_target_gap,
    calculate_weighted_pipeline,
    calculate_win_rate,
)
from dashboard.models import MembershipVerificationStatus, Opportunity, ProductLine, TargetConfig


def test_fixture_1_shared_opportunity_deduplication():
    """Fixture 1: Shared opportunity deduplication across employees and Entire Team."""
    opp_a = Opportunity(
        opportunity_id="006_F1_A",
        name="Opp A",
        account_id="001_F1_1",
        account_name="Acct 1",
        original_amount=1000000.0,
        original_currency="CAD",
        stage="Proposal",
        matched_employee_ids=["emp_A", "emp_B"],
        verification_status=MembershipVerificationStatus.VERIFIED_MATCHED,
    )
    opp_b = Opportunity(
        opportunity_id="006_F1_B",
        name="Opp B",
        account_id="001_F1_2",
        account_name="Acct 2",
        original_amount=500000.0,
        original_currency="CAD",
        stage="Proposal",
        matched_employee_ids=["emp_A"],
        verification_status=MembershipVerificationStatus.VERIFIED_MATCHED,
    )
    opp_c = Opportunity(
        opportunity_id="006_F1_C",
        name="Opp C",
        account_id="001_F1_3",
        account_name="Acct 3",
        original_amount=250000.0,
        original_currency="CAD",
        stage="Proposal",
        matched_employee_ids=["emp_B"],
        verification_status=MembershipVerificationStatus.VERIFIED_MATCHED,
    )

    all_opps = [opp_a, opp_b, opp_c]

    emp_a_opps = filter_by_employee(all_opps, "emp_A")
    emp_b_opps = filter_by_employee(all_opps, "emp_B")
    team_opps = filter_entire_team(all_opps, ["emp_A", "emp_B"])

    assert len(emp_a_opps) == 2
    assert calculate_open_pipeline(emp_a_opps) == 1500000.0

    assert len(emp_b_opps) == 2
    assert calculate_open_pipeline(emp_b_opps) == 1250000.0

    assert len(team_opps) == 3
    assert calculate_open_pipeline(team_opps) == 1750000.0


def test_fixture_2_target_calculations():
    """Fixture 2: Target, coverage, gap, proxy, and official quota attainment calculations."""
    open_pipe = 8000000.0
    pipe_target = 10000000.0
    sales_quota = 2000000.0
    associated_closed_won = 1500000.0
    verified_credited = 1000000.0

    # Pipeline target attainment: 8M / 10M * 100 = 80%
    assert calculate_pipeline_attainment(open_pipe, pipe_target) == 80.0

    # Pipeline coverage: 8M / 2M = 4x
    assert calculate_pipeline_coverage(open_pipe, sales_quota) == 4.0

    # Remaining target gap: 10M - 8M = 2M
    assert calculate_target_gap(pipe_target, open_pipe) == 2000000.0

    # Associated closed-won proxy: 1.5M / 2M * 100 = 75%
    assert calculate_associated_closed_won_proxy(associated_closed_won, sales_quota) == 75.0

    # Official quota attainment with verified credited sales: 1M / 2M * 100 = 50%
    assert calculate_quota_attainment(verified_credited, sales_quota) == 50.0

    # Official quota attainment without verified credited sales: Unavailable (None)
    assert calculate_quota_attainment(None, sales_quota) is None


def test_fixture_3_quarterly_calculations():
    """Fixture 3: Quarterly pipeline and attainment with $2M quarterly targets."""
    q_targets = {"Q1": 2000000.0, "Q2": 2000000.0, "Q3": 2000000.0, "Q4": 2000000.0}
    q_actuals = {"Q1": 1000000.0, "Q2": 2000000.0, "Q3": 3000000.0, "Q4": 4000000.0}

    annual_actual = sum(q_actuals.values())
    annual_target = sum(q_targets.values())

    assert annual_actual == 10000000.0
    assert annual_target == 8000000.0
    assert calculate_pipeline_attainment(annual_actual, annual_target) == 125.0

    assert calculate_pipeline_attainment(q_actuals["Q1"], q_targets["Q1"]) == 50.0
    assert calculate_pipeline_attainment(q_actuals["Q2"], q_targets["Q2"]) == 100.0
    assert calculate_pipeline_attainment(q_actuals["Q3"], q_targets["Q3"]) == 150.0
    assert calculate_pipeline_attainment(q_actuals["Q4"], q_targets["Q4"]) == 200.0


def test_fixture_4_weighted_pipeline():
    """Fixture 4: Weighted pipeline and missing probability handling."""
    opps = [
        Opportunity("1", "Opp A", "001", "Acct", original_amount=1000000.0, stage="Proposal", probability=50.0),
        Opportunity("2", "Opp B", "001", "Acct", original_amount=500000.0, stage="Proposal", probability=80.0),
        Opportunity("3", "Opp C", "001", "Acct", original_amount=750000.0, stage="Proposal", probability=None),
    ]

    weighted_val, calc_cnt, miss_cnt = calculate_weighted_pipeline(opps)
    # Expected: (1M * 0.5) + (500k * 0.8) = 500k + 400k = $900,000
    assert weighted_val == 900000.0
    assert calc_cnt == 2
    assert miss_cnt == 1


def test_fixture_5_currency_aggregation():
    """Fixture 5: Multi-currency aggregation with CAD, converted USD, and unconverted EUR."""
    opps = [
        Opportunity("1", "CAD Opp", "001", "Acct", original_amount=100000.0, original_currency="CAD", cad_amount=100000.0, stage="Proposal"),
        Opportunity("2", "USD Opp", "001", "Acct", original_amount=100000.0, original_currency="USD", cad_amount=135000.0, stage="Proposal"),
        Opportunity("3", "EUR Opp", "001", "Acct", original_amount=50000.0, original_currency="EUR", cad_amount=None, stage="Proposal"),
    ]

    dq = calculate_data_quality(opps)
    cad_aggregate = calculate_open_pipeline(opps)

    assert len(opps) == 3
    assert cad_aggregate == 235000.0
    assert dq.unconverted_currencies_count == 1
    assert dq.collection_completeness in ("partial", "degraded")


def test_fixture_6_product_joins():
    """Fixture 6: Product joins without opportunity total multiplication."""
    prods = [
        ProductLine("006_F6", "Product A (Sec)", original_amount=300000.0, raw_attributes={"is_security": True, "is_oem": False}),
        ProductLine("006_F6", "Product B (Sec+OEM)", original_amount=200000.0, raw_attributes={"is_security": True, "is_oem": True}),
        ProductLine("006_F6", "Product C (None)", original_amount=500000.0, raw_attributes={"is_security": False, "is_oem": False}),
    ]
    opp = Opportunity(
        opportunity_id="006_F6",
        name="Fixture 6 Deal",
        account_id="001_F6",
        account_name="Acct",
        original_amount=1000000.0,
        original_currency="CAD",
        cad_amount=1000000.0,
        stage="Proposal",
        products=prods,
    )

    pt = calculate_product_totals(opp)
    assert pt["total_opportunity_amount"] == 1000000.0
    assert pt["security_amount"] == 500000.0
    assert pt["oem_amount"] == 200000.0


def test_fixture_7_win_rate():
    """Fixture 7: Win rate calculation with 3 won, 2 lost, and 5 open deals."""
    opps = (
        [Opportunity(f"W_{i}", "Won", "001", "Acct", stage="Closed Won") for i in range(3)]
        + [Opportunity(f"L_{i}", "Lost", "001", "Acct", stage="Closed Lost") for i in range(2)]
        + [Opportunity(f"O_{i}", "Open", "001", "Acct", stage="Proposal") for i in range(5)]
    )

    # Win rate: 3 / (3 + 2) * 100 = 60.0%
    assert calculate_win_rate(opps) == 60.0
