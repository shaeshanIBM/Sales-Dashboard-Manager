"""Tests for financial calculation engine and metrics module (Milestone 3).

Validates:
- Stage normalization and qualified pipeline eligibility.
- Currency normalization and missing conversion handling.
- Open, qualified, closed-won, closed-lost, and weighted pipeline calculations.
- Win rate, average opportunity value, and account counts.
- Pipeline coverage, target attainment, and target gap calculations.
- Official quota attainment vs associated closed-won proxy.
- Security and OEM product calculations, overlaps, and joins.
- Quarterly and annual performance aggregation and reconciliation.
- Team comparison engine and Entire Team deduplication.
- Data quality and completeness reporting.
- Empty views and boundary edge cases.
"""
from __future__ import annotations

import pytest
from dashboard.metrics import (
    AmountBasis,
    StageCategory,
    calculate_associated_closed_won_proxy,
    calculate_average_opportunity_value,
    calculate_closed_lost,
    calculate_closed_won,
    calculate_data_quality,
    calculate_employee_metrics,
    calculate_open_pipeline,
    calculate_pipeline_attainment,
    calculate_pipeline_coverage,
    calculate_product_totals,
    calculate_qualified_pipeline,
    calculate_quota_attainment,
    calculate_quarterly_metrics,
    calculate_target_gap,
    calculate_team_comparison,
    calculate_team_metrics,
    calculate_weighted_pipeline,
    calculate_win_rate,
    get_opportunity_cad_amount,
    is_stage_qualified,
    normalize_stage,
    parse_close_date_quarter,
    resolve_pipeline_target,
)
from dashboard.models import (
    Employee,
    EmployeeRole,
    MembershipVerificationStatus,
    Opportunity,
    ProductLine,
    TargetConfig,
)
from dashboard.sample_data import (
    OEM_PRODUCT_NAMES,
    SECURITY_PRODUCT_NAMES,
    generate_empty_employee_fixture,
    generate_sample_data,
)


def test_stage_normalization():
    """Verify explicit stage mapping without broad substring matching."""
    # Open stages
    assert normalize_stage("Prospecting") == StageCategory.OPEN
    assert normalize_stage("Qualify") == StageCategory.OPEN
    assert normalize_stage("Qualification") == StageCategory.OPEN
    assert normalize_stage("Proposal") == StageCategory.OPEN
    assert normalize_stage("Negotiation") == StageCategory.OPEN

    # Closed Won
    assert normalize_stage("Won") == StageCategory.CLOSED_WON
    assert normalize_stage("Closed Won") == StageCategory.CLOSED_WON
    assert normalize_stage("closed_won") == StageCategory.CLOSED_WON

    # Closed Lost
    assert normalize_stage("Lost") == StageCategory.CLOSED_LOST
    assert normalize_stage("Closed Lost") == StageCategory.CLOSED_LOST
    assert normalize_stage("closed_lost") == StageCategory.CLOSED_LOST

    # Unknown stages (must NOT be silently treated as open)
    assert normalize_stage("Executive Review") == StageCategory.UNKNOWN
    assert normalize_stage("Postponed") == StageCategory.UNKNOWN
    assert normalize_stage("") == StageCategory.UNKNOWN
    assert normalize_stage(None) == StageCategory.UNKNOWN


def test_qualified_stage_eligibility():
    """Verify qualified pipeline eligibility rules."""
    assert is_stage_qualified("Qualification") is True
    assert is_stage_qualified("Qualify") is True
    assert is_stage_qualified("Proposal") is True
    assert is_stage_qualified("Negotiation") is True

    # Open but not qualified
    assert is_stage_qualified("Prospecting") is False

    # Closed stages are not open qualified pipeline
    assert is_stage_qualified("Closed Won") is False
    assert is_stage_qualified("Closed Lost") is False
    assert is_stage_qualified("Unknown Stage") is False


def test_parse_close_date_quarter():
    """Verify quarter assignment from close dates."""
    assert parse_close_date_quarter("2027-01-15") == (2027, "Q1")
    assert parse_close_date_quarter("2027-03-31") == (2027, "Q1")
    assert parse_close_date_quarter("2027-04-01") == (2027, "Q2")
    assert parse_close_date_quarter("2027-06-30") == (2027, "Q2")
    assert parse_close_date_quarter("2027-07-01") == (2027, "Q3")
    assert parse_close_date_quarter("2027-09-30") == (2027, "Q3")
    assert parse_close_date_quarter("2027-10-01") == (2027, "Q4")
    assert parse_close_date_quarter("2027-12-31") == (2027, "Q4")

    # Invalid dates
    assert parse_close_date_quarter(None) == (None, None)
    assert parse_close_date_quarter("") == (None, None)
    assert parse_close_date_quarter("invalid-date") == (None, None)


def test_currency_normalization_cad_and_non_cad():
    """Verify CAD conversion availability and unconverted amount exclusion."""
    cad_opp = Opportunity("006_CAD", "CAD Deal", "001", "Acct", original_amount=100000.0, original_currency="CAD")
    usd_opp = Opportunity("006_USD", "USD Deal", "001", "Acct", original_amount=100000.0, original_currency="USD", cad_amount=135000.0)
    eur_opp = Opportunity("006_EUR", "EUR Deal", "001", "Acct", original_amount=50000.0, original_currency="EUR", cad_amount=None)

    assert get_opportunity_cad_amount(cad_opp, AmountBasis.TOTAL) == 100000.0
    assert get_opportunity_cad_amount(usd_opp, AmountBasis.TOTAL) == 135000.0
    assert get_opportunity_cad_amount(eur_opp, AmountBasis.TOTAL) is None


def test_open_and_qualified_pipeline_calculations():
    """Verify open and qualified pipeline calculations."""
    opps = [
        Opportunity("1", "Opp 1", "001", "A", original_amount=100000.0, stage="Prospecting"),     # Open, not qual
        Opportunity("2", "Opp 2", "001", "A", original_amount=200000.0, stage="Proposal"),        # Open, qual
        Opportunity("3", "Opp 3", "001", "A", original_amount=300000.0, stage="Negotiation"),     # Open, qual
        Opportunity("4", "Opp 4", "001", "A", original_amount=400000.0, stage="Closed Won"),      # Won
        Opportunity("5", "Opp 5", "001", "A", original_amount=500000.0, stage="Closed Lost"),     # Lost
    ]

    open_pipe = calculate_open_pipeline(opps)
    qual_pipe = calculate_qualified_pipeline(opps)
    won_val = calculate_closed_won(opps)
    lost_val = calculate_closed_lost(opps)

    assert open_pipe == 600000.0    # 100k + 200k + 300k
    assert qual_pipe == 500000.0    # 200k + 300k
    assert won_val == 400000.0      # 400k
    assert lost_val == 500000.0     # 500k


def test_weighted_pipeline_with_missing_probability():
    """Verify weighted pipeline calculates accurately and tracks missing probabilities."""
    opps = [
        Opportunity("1", "Opp 1", "001", "A", original_amount=1000000.0, stage="Proposal", probability=50.0),
        Opportunity("2", "Opp 2", "001", "A", original_amount=500000.0, stage="Proposal", probability=80.0),
        Opportunity("3", "Opp 3", "001", "A", original_amount=250000.0, stage="Proposal", probability=None),
    ]

    weighted_sum, calc_count, miss_count = calculate_weighted_pipeline(opps)
    assert weighted_sum == 900000.0   # (1.0M * 0.5) + (500k * 0.8) = 500k + 400k
    assert calc_count == 2
    assert miss_count == 1


def test_win_rate_calculation_and_zero_denominator():
    """Verify win rate calculation and safe handling when no closed deals exist."""
    opps = [
        Opportunity("1", "Won 1", "001", "A", stage="Closed Won"),
        Opportunity("2", "Won 2", "001", "A", stage="Closed Won"),
        Opportunity("3", "Lost 1", "001", "A", stage="Closed Lost"),
        Opportunity("4", "Open 1", "001", "A", stage="Proposal"),
    ]
    # Won 2 / (Won 2 + Lost 1) = 2/3 = 66.67%
    assert calculate_win_rate(opps) == 66.67

    # Zero denominator
    open_only = [Opportunity("1", "Open 1", "001", "A", stage="Proposal")]
    assert calculate_win_rate(open_only) is None


def test_average_opportunity_value():
    """Verify average opportunity value excludes missing amounts from denominator."""
    opps = [
        Opportunity("1", "CAD 1", "001", "A", original_amount=100000.0, original_currency="CAD", cad_amount=100000.0),
        Opportunity("2", "CAD 2", "001", "A", original_amount=200000.0, original_currency="CAD", cad_amount=200000.0),
        Opportunity("3", "EUR Unconv", "001", "A", original_amount=50000.0, original_currency="EUR", cad_amount=None),
    ]
    # Average of valid 2 CAD deals: (100k + 200k) / 2 = 150k
    assert calculate_average_opportunity_value(opps) == 150000.0


def test_pipeline_coverage_and_attainment():
    """Verify coverage, attainment, attainment above 100%, and gap calculations."""
    pipe = 12000000.0
    quota = 2000000.0
    target = 10000000.0

    cov = calculate_pipeline_coverage(pipe, quota)
    attain = calculate_pipeline_attainment(pipe, target)
    gap = calculate_target_gap(target, pipe)

    assert cov == 6.0         # 12M / 2M = 6x
    assert attain == 120.0    # 12M / 10M = 120% (not capped)
    assert gap == -2000000.0  # above target


def test_zero_and_missing_target_handling():
    """Verify target metrics handle zero or missing targets without throwing exceptions."""
    pipe = 5000000.0

    assert calculate_pipeline_coverage(pipe, None) is None
    assert calculate_pipeline_coverage(pipe, 0.0) is None
    assert calculate_pipeline_attainment(pipe, None) is None
    assert calculate_pipeline_attainment(pipe, 0.0) is None
    assert calculate_target_gap(None, pipe) is None


def test_official_quota_attainment_vs_associated_proxy():
    """Verify official quota attainment requires credited sales; proxy uses closed-won."""
    closed_won = 1500000.0
    quota = 2000000.0
    credited = 1000000.0

    # Official quota attainment with verified credited sales
    assert calculate_quota_attainment(credited, quota) == 50.0

    # Official quota attainment without credited sales returns None
    assert calculate_quota_attainment(None, quota) is None

    # Associated closed-won proxy (explicitly labeled as proxy)
    assert calculate_associated_closed_won_proxy(closed_won, quota) == 75.0


def test_security_and_oem_calculations_and_overlap():
    """Verify Security and OEM calculations support independent overlapping classifications."""
    prods = [
        ProductLine("006_1", "Security Only", original_amount=300000.0, raw_attributes={"is_security": True, "is_oem": False}),
        ProductLine("006_1", "Both Sec and OEM", original_amount=200000.0, raw_attributes={"is_security": True, "is_oem": True}),
        ProductLine("006_1", "Neither", original_amount=500000.0, raw_attributes={"is_security": False, "is_oem": False}),
    ]
    opp = Opportunity(
        opportunity_id="006_1",
        name="Multi-Product Deal",
        account_id="001",
        account_name="Acct",
        original_amount=1000000.0,
        original_currency="CAD",
        cad_amount=1000000.0,
        stage="Proposal",
        products=prods,
    )

    p_totals = calculate_product_totals(opp)
    assert p_totals["total_opportunity_amount"] == 1000000.0
    assert p_totals["security_amount"] == 500000.0   # 300k + 200k
    assert p_totals["oem_amount"] == 200000.0        # 200k
    assert p_totals["product_line_count"] == 3
    assert p_totals["classified_line_count"] == 3
    assert p_totals["unclassified_line_count"] == 0

    # Test Security AmountBasis on opportunity
    sec_pipe = get_opportunity_cad_amount(opp, AmountBasis.SECURITY)
    assert sec_pipe == 500000.0


def test_target_derivation_from_quota_and_multiplier():
    """Verify target derivation when direct pipeline target is None."""
    target_cfg = TargetConfig(
        entity_id="emp_derived",
        target_year=2027,
        annual_quota=2000000.0,
        annual_pipeline_target=None,
        pipeline_coverage_multiplier=4.0,
    )

    resolved_target, source = resolve_pipeline_target(target_cfg)
    assert resolved_target == 8000000.0
    assert source == "derived"


def test_quarterly_and_annual_reconciliation():
    """Verify quarterly pipeline sums exactly reconcile with annual pipeline."""
    dataset = generate_sample_data(seed=42, plan_year=2027)

    tm = calculate_team_metrics(
        opportunities=dataset.opportunities,
        target_config=dataset.target_configs.get("team_entire"),
        plan_year=2027,
        basis=AmountBasis.TOTAL,
    )

    q_sum = (
        tm.quarterly["Q1"].open_pipeline
        + tm.quarterly["Q2"].open_pipeline
        + tm.quarterly["Q3"].open_pipeline
        + tm.quarterly["Q4"].open_pipeline
    )
    assert round(q_sum, 2) == round(tm.open_pipeline, 2)


def test_empty_employee_view_calculations():
    """Scenario J: Verify empty employee views calculate without exceptions."""
    opps, emp, target = generate_empty_employee_fixture()

    m = calculate_employee_metrics(
        employee_id=emp.employee_id,
        display_name=emp.display_name,
        opportunities=opps,
        target_config=target,
        plan_year=2027,
    )

    assert m.opportunity_count == 0
    assert m.account_count == 0
    assert m.open_pipeline == 0.0
    assert m.closed_won_value == 0.0
    assert m.win_rate is None
    assert m.average_opportunity_value is None
    assert m.pipeline_coverage == 0.0
    assert m.pipeline_target_attainment == 0.0
    assert m.remaining_pipeline_target_gap == 4000000.0


def test_team_comparison_engine():
    """Verify team comparison engine returns valid results for all 5 employees and team."""
    dataset = generate_sample_data(seed=42, plan_year=2027)

    comp = calculate_team_comparison(
        opportunities=dataset.opportunities,
        employees=dataset.employees,
        target_configs=dataset.target_configs,
        plan_year=2027,
        basis=AmountBasis.TOTAL,
    )

    assert len(comp.employee_metrics) == 5
    assert comp.team_metrics.entity_id == "team_entire"

    # Verify team pipeline is less than the sum of individual pipelines (due to deduplication of shared deals)
    indiv_sum = sum(m.open_pipeline for m in comp.employee_metrics)
    assert comp.team_metrics.open_pipeline < indiv_sum


def test_data_quality_report():
    """Verify structured data quality diagnostics report all expected categories."""
    dataset = generate_sample_data(seed=42, plan_year=2027)

    dq = calculate_data_quality(
        opportunities=dataset.opportunities,
        account_memberships=dataset.account_memberships,
        target_configs=dataset.target_configs,
        employees=dataset.employees,
    )

    assert dq.total_discovered_opportunities >= 100
    assert dq.verified_relevant_opportunities > 0
    assert dq.verified_unrelated_opportunities > 0
    assert dq.unverified_opportunities > 0
    assert dq.unconverted_currencies_count > 0
    assert dq.collection_completeness in ("complete", "partial", "degraded")
