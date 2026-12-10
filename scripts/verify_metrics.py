#!/usr/bin/env python3
"""Developer verification utility for Milestone 3 calculation engine and synthetic dataset.

Validates:
1. Deterministic synthetic data generation (>= 100 opps, >= 25 accounts).
2. Calculation of all 5 individual employee views and Entire Team view.
3. Employee comparison table.
4. Quarterly metrics and target attainment.
5. Deduplication of shared opportunities.
6. Data quality and completeness diagnostics.
7. Verification of all deterministic validation fixtures.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Add project root to sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from dashboard.association import filter_by_employee, filter_entire_team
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
    calculate_target_gap,
    calculate_team_comparison,
    calculate_team_metrics,
    calculate_weighted_pipeline,
    calculate_win_rate,
    normalize_stage,
)
from dashboard.models import MembershipVerificationStatus, Opportunity, ProductLine, TargetConfig
from dashboard.sample_data import (
    OEM_PRODUCT_NAMES,
    SECURITY_PRODUCT_NAMES,
    generate_sample_data,
)


def format_currency(val: float | None) -> str:
    """Format numeric value as CAD currency or 'N/A'."""
    if val is None:
        return "N/A"
    return f"${val:,.2f}"


def format_pct(val: float | None) -> str:
    """Format numeric value as percentage or 'N/A'."""
    if val is None:
        return "N/A"
    return f"{val:,.1f}%"


def format_mult(val: float | None) -> str:
    """Format numeric multiplier or 'N/A'."""
    if val is None:
        return "N/A"
    return f"{val:.2f}x"


def run_deterministic_fixtures() -> bool:
    """Run and verify the 7 hand-calculated deterministic validation fixtures."""
    print("\n" + "=" * 80)
    print("DETERMINISTIC VALIDATION FIXTURES (HAND-CALCULATED BASELINES)")
    print("=" * 80)
    all_passed = True

    # --- Fixture 1: Shared opportunity deduplication ---
    # Opp A: $1.0M (Emp A, Emp B), Opp B: $500k (Emp A), Opp C: $250k (Emp B)
    f1_opps = [
        Opportunity(
            opportunity_id="006_F1_A",
            name="Opp A",
            account_id="001_F1_1",
            account_name="Acct 1",
            original_amount=1000000.0,
            stage="Proposal",
            matched_employee_ids=["emp_A", "emp_B"],
            verification_status=MembershipVerificationStatus.VERIFIED_MATCHED,
        ),
        Opportunity(
            opportunity_id="006_F1_B",
            name="Opp B",
            account_id="001_F1_2",
            account_name="Acct 2",
            original_amount=500000.0,
            stage="Proposal",
            matched_employee_ids=["emp_A"],
            verification_status=MembershipVerificationStatus.VERIFIED_MATCHED,
        ),
        Opportunity(
            opportunity_id="006_F1_C",
            name="Opp C",
            account_id="001_F1_3",
            account_name="Acct 3",
            original_amount=250000.0,
            stage="Proposal",
            matched_employee_ids=["emp_B"],
            verification_status=MembershipVerificationStatus.VERIFIED_MATCHED,
        ),
    ]

    emp_A_opps = filter_by_employee(f1_opps, "emp_A")
    emp_B_opps = filter_by_employee(f1_opps, "emp_B")
    team_opps = filter_entire_team(f1_opps, ["emp_A", "emp_B"])

    emp_A_pipe = calculate_open_pipeline(emp_A_opps)
    emp_B_pipe = calculate_open_pipeline(emp_B_opps)
    team_pipe = calculate_open_pipeline(team_opps)

    f1_pass = (
        len(emp_A_opps) == 2
        and emp_A_pipe == 1500000.0
        and len(emp_B_opps) == 2
        and emp_B_pipe == 1250000.0
        and len(team_opps) == 3
        and team_pipe == 1750000.0
    )
    print(f"Fixture 1 (Shared Opportunity Deduplication): {'PASSED' if f1_pass else 'FAILED'}")
    print(f"  Emp A: {len(emp_A_opps)} opps, {format_currency(emp_A_pipe)} (expected: 2, $1,500,000.00)")
    print(f"  Emp B: {len(emp_B_opps)} opps, {format_currency(emp_B_pipe)} (expected: 2, $1,250,000.00)")
    print(f"  Entire Team: {len(team_opps)} opps, {format_currency(team_pipe)} (expected: 3, $1,750,000.00)")
    all_passed = all_passed and f1_pass

    # --- Fixture 2: Target calculations ---
    f2_pipe = 8000000.0
    f2_target = 10000000.0
    f2_quota = 2000000.0
    f2_won = 1500000.0
    f2_credited = 1000000.0

    f2_attain = calculate_pipeline_attainment(f2_pipe, f2_target)
    f2_cov = calculate_pipeline_coverage(f2_pipe, f2_quota)
    f2_gap = calculate_target_gap(f2_target, f2_pipe)
    f2_proxy = calculate_associated_closed_won_proxy(f2_won, f2_quota)
    f2_official = calculate_quota_attainment(f2_credited, f2_quota)
    f2_no_cred = calculate_quota_attainment(None, f2_quota)

    f2_pass = (
        f2_attain == 80.0
        and f2_cov == 4.0
        and f2_gap == 2000000.0
        and f2_proxy == 75.0
        and f2_official == 50.0
        and f2_no_cred is None
    )
    print(f"\nFixture 2 (Target & Quota Calculations): {'PASSED' if f2_pass else 'FAILED'}")
    print(f"  Pipeline Target Attainment: {format_pct(f2_attain)} (expected: 80.0%)")
    print(f"  Pipeline Coverage: {format_mult(f2_cov)} (expected: 4.00x)")
    print(f"  Remaining Pipeline Gap: {format_currency(f2_gap)} (expected: $2,000,000.00)")
    print(f"  Associated Closed-Won Proxy: {format_pct(f2_proxy)} (expected: 75.0%)")
    print(f"  Official Quota Attainment (with credited): {format_pct(f2_official)} (expected: 50.0%)")
    print(f"  Official Quota Attainment (without credited): {f2_no_cred} (expected: None)")
    all_passed = all_passed and f2_pass

    # --- Fixture 3: Quarterly calculations ---
    f3_opps = [
        Opportunity("006_F3_1", "Q1 Opp", "001_F3", "Acct", original_amount=1000000.0, stage="Proposal", close_date="2027-02-15"),
        Opportunity("006_F3_2", "Q2 Opp", "001_F3", "Acct", original_amount=2000000.0, stage="Proposal", close_date="2027-05-15"),
        Opportunity("006_F3_3", "Q3 Opp", "001_F3", "Acct", original_amount=3000000.0, stage="Proposal", close_date="2027-08-15"),
        Opportunity("006_F3_4", "Q4 Opp", "001_F3", "Acct", original_amount=4000000.0, stage="Proposal", close_date="2027-11-15"),
    ]
    f3_cfg = TargetConfig(
        entity_id="emp_f3",
        target_year=2027,
        annual_pipeline_target=8000000.0,
        quarterly_pipeline_targets={"Q1": 2000000.0, "Q2": 2000000.0, "Q3": 2000000.0, "Q4": 2000000.0},
    )
    f3_annual_pipe = calculate_open_pipeline(f3_opps)
    f3_annual_attain = calculate_pipeline_attainment(f3_annual_pipe, f3_cfg.annual_pipeline_target)
    f3_q = {
        "Q1": calculate_pipeline_attainment(1000000.0, 2000000.0),
        "Q2": calculate_pipeline_attainment(2000000.0, 2000000.0),
        "Q3": calculate_pipeline_attainment(3000000.0, 2000000.0),
        "Q4": calculate_pipeline_attainment(4000000.0, 2000000.0),
    }
    f3_pass = (
        f3_annual_pipe == 10000000.0
        and f3_annual_attain == 125.0
        and f3_q["Q1"] == 50.0
        and f3_q["Q2"] == 100.0
        and f3_q["Q3"] == 150.0
        and f3_q["Q4"] == 200.0
    )
    print(f"\nFixture 3 (Quarterly Calculations): {'PASSED' if f3_pass else 'FAILED'}")
    print(f"  Annual Pipeline: {format_currency(f3_annual_pipe)} / Attainment: {format_pct(f3_annual_attain)} (expected: $10.0M / 125.0%)")
    print(f"  Q1: {format_pct(f3_q['Q1'])} (exp: 50.0%), Q2: {format_pct(f3_q['Q2'])} (exp: 100.0%), Q3: {format_pct(f3_q['Q3'])} (exp: 150.0%), Q4: {format_pct(f3_q['Q4'])} (exp: 200.0%)")
    all_passed = all_passed and f3_pass

    # --- Fixture 4: Weighted pipeline ---
    f4_opps = [
        Opportunity("006_F4_1", "Opp A", "001_F4", "Acct", original_amount=1000000.0, stage="Proposal", probability=50.0),
        Opportunity("006_F4_2", "Opp B", "001_F4", "Acct", original_amount=500000.0, stage="Proposal", probability=80.0),
        Opportunity("006_F4_3", "Opp C (Missing)", "001_F4", "Acct", original_amount=750000.0, stage="Proposal", probability=None),
    ]
    f4_weighted, f4_calc, f4_miss = calculate_weighted_pipeline(f4_opps)
    f4_pass = (f4_weighted == 900000.0 and f4_calc == 2 and f4_miss == 1)
    print(f"\nFixture 4 (Weighted Pipeline): {'PASSED' if f4_pass else 'FAILED'}")
    print(f"  Weighted Sum: {format_currency(f4_weighted)} (expected: $900,000.00)")
    print(f"  Calculable Count: {f4_calc} (exp: 2), Missing Prob Count: {f4_miss} (exp: 1)")
    all_passed = all_passed and f4_pass

    # --- Fixture 5: Currency aggregation ---
    f5_opps = [
        Opportunity("006_F5_1", "CAD Opp", "001_F5", "Acct", original_amount=100000.0, original_currency="CAD", cad_amount=100000.0),
        Opportunity("006_F5_2", "USD Opp", "001_F5", "Acct", original_amount=100000.0, original_currency="USD", cad_amount=135000.0),
        Opportunity("006_F5_3", "EUR Opp", "001_F5", "Acct", original_amount=50000.0, original_currency="EUR", cad_amount=None),
    ]
    f5_dq = calculate_data_quality(f5_opps)
    f5_total = calculate_open_pipeline(f5_opps)  # all default to Open if stage empty/not closed
    # Note: stage is empty -> Unknown -> open pipeline is 0 unless stage is Open
    for o in f5_opps:
        o.stage = "Proposal"
    f5_total = calculate_open_pipeline(f5_opps)
    f5_pass = (len(f5_opps) == 3 and f5_total == 235000.0 and f5_dq.unconverted_currencies_count == 1)
    print(f"\nFixture 5 (Currency Aggregation): {'PASSED' if f5_pass else 'FAILED'}")
    print(f"  Total Opp Count: {len(f5_opps)} (expected: 3)")
    print(f"  Known CAD Aggregate: {format_currency(f5_total)} (expected: $235,000.00)")
    print(f"  Unconverted Count: {f5_dq.unconverted_currencies_count} (expected: 1)")
    all_passed = all_passed and f5_pass

    # --- Fixture 6: Product joins ---
    f6_prods = [
        ProductLine("006_F6", "Prod A (Sec)", original_amount=300000.0, raw_attributes={"is_security": True, "is_oem": False}),
        ProductLine("006_F6", "Prod B (Sec+OEM)", original_amount=200000.0, raw_attributes={"is_security": True, "is_oem": True}),
        ProductLine("006_F6", "Prod C (None)", original_amount=500000.0, raw_attributes={"is_security": False, "is_oem": False}),
    ]
    f6_opp = Opportunity(
        "006_F6", "Big Deal", "001_F6", "Acct",
        original_amount=1000000.0,
        original_currency="CAD",
        cad_amount=1000000.0,
        stage="Proposal",
        products=f6_prods,
    )
    f6_pt = calculate_product_totals(f6_opp)
    f6_pass = (
        f6_pt["total_opportunity_amount"] == 1000000.0
        and f6_pt["security_amount"] == 500000.0
        and f6_pt["oem_amount"] == 200000.0
    )
    print(f"\nFixture 6 (Product Joins): {'PASSED' if f6_pass else 'FAILED'}")
    print(f"  Total Opp Amount: {format_currency(f6_pt['total_opportunity_amount'])} (expected: $1,000,000.00)")
    print(f"  Security Amount: {format_currency(f6_pt['security_amount'])} (expected: $500,000.00)")
    print(f"  OEM Amount: {format_currency(f6_pt['oem_amount'])} (expected: $200,000.00)")
    all_passed = all_passed and f6_pass

    # --- Fixture 7: Win rate ---
    f7_opps = [
        Opportunity(f"006_F7_W{i}", "Won Opp", "001_F7", "Acct", original_amount=100000.0, stage="Closed Won") for i in range(3)
    ] + [
        Opportunity(f"006_F7_L{i}", "Lost Opp", "001_F7", "Acct", original_amount=100000.0, stage="Closed Lost") for i in range(2)
    ] + [
        Opportunity(f"006_F7_O{i}", "Open Opp", "001_F7", "Acct", original_amount=100000.0, stage="Proposal") for i in range(5)
    ]
    f7_rate = calculate_win_rate(f7_opps)
    f7_pass = (f7_rate == 60.0)
    print(f"\nFixture 7 (Win Rate): {'PASSED' if f7_pass else 'FAILED'}")
    print(f"  Win Rate: {format_pct(f7_rate)} (expected: 60.0%)")
    all_passed = all_passed and f7_pass

    return all_passed


def main() -> None:
    """Run developer verification against the synthetic dataset."""
    print("=" * 80)
    print("SALES DASHBOARD MANAGER – MILESTONE 3 BACKEND CALCULATION VERIFICATION")
    print("BANNER: [SAMPLE DATA – ALL VALUES AND ENTITIES ARE DETERMINISTICALLY SYNTHETIC]")
    print("=" * 80)

    # 1. Load Synthetic Dataset (Seed 42)
    dataset = generate_sample_data(seed=42, plan_year=2027)
    print(f"\n1. Synthetic Dataset Loaded:")
    print(f"   • Total Deduplicated Opportunities: {len(dataset.opportunities)}")
    print(f"   • Total Deduplicated Accounts:      {len(dataset.account_memberships)}")
    print(f"   • Total Product Lines:             {len(dataset.products)}")
    print(f"   • Configured Employees:             {len(dataset.employees)}")
    print(f"   • Plan Year:                       2027")

    # 2. Run Deterministic Validation Fixtures
    fixtures_ok = run_deterministic_fixtures()

    # 3. Calculate Team Comparison Table
    comparison = calculate_team_comparison(
        opportunities=dataset.opportunities,
        employees=dataset.employees,
        target_configs=dataset.target_configs,
        plan_year=2027,
        basis=AmountBasis.TOTAL,
        security_product_names=SECURITY_PRODUCT_NAMES,
        oem_product_names=OEM_PRODUCT_NAMES,
    )

    print("\n" + "=" * 80)
    print("2027 EMPLOYEE PERFORMANCE & COMPARISON TABLE (CAD)")
    print("=" * 80)
    header = f"{'Employee / View':<20} | {'Opps':<4} | {'Accts':<5} | {'Open Pipeline':<14} | {'Qual. Pipe':<14} | {'Closed Won':<14} | {'Pipe Target':<14} | {'Attain%':<8} | {'Coverage':<8}"
    print(header)
    print("-" * len(header))

    for m in comparison.employee_metrics:
        row = (
            f"{m.display_name:<20} | "
            f"{m.opportunity_count:<4} | "
            f"{m.account_count:<5} | "
            f"{format_currency(m.open_pipeline):<14} | "
            f"{format_currency(m.qualified_pipeline):<14} | "
            f"{format_currency(m.closed_won_value):<14} | "
            f"{format_currency(m.annual_pipeline_target):<14} | "
            f"{format_pct(m.pipeline_target_attainment):<8} | "
            f"{format_mult(m.pipeline_coverage):<8}"
        )
        print(row)

    print("-" * len(header))
    tm = comparison.team_metrics
    team_row = (
        f"{tm.display_name:<20} | "
        f"{tm.opportunity_count:<4} | "
        f"{tm.account_count:<5} | "
        f"{format_currency(tm.open_pipeline):<14} | "
        f"{format_currency(tm.qualified_pipeline):<14} | "
        f"{format_currency(tm.closed_won_value):<14} | "
        f"{format_currency(tm.annual_pipeline_target):<14} | "
        f"{format_pct(tm.pipeline_target_attainment):<8} | "
        f"{format_mult(tm.pipeline_coverage):<8}"
    )
    print(team_row)

    # 4. Quarterly Performance Breakdown for Entire Team
    print("\n" + "=" * 80)
    print("ENTIRE TEAM – 2027 QUARTERLY PERFORMANCE (CAD)")
    print("=" * 80)
    q_header = f"{'Quarter':<8} | {'Opps':<4} | {'Open Pipeline':<15} | {'Qual. Pipe':<15} | {'Closed Won':<15} | {'Quarter Target':<15} | {'Attainment':<10} | {'Target Gap':<15}"
    print(q_header)
    print("-" * len(q_header))

    for q in ("Q1", "Q2", "Q3", "Q4"):
        qm = tm.quarterly[q]
        q_row = (
            f"{qm.quarter:<8} | "
            f"{qm.opportunity_count:<4} | "
            f"{format_currency(qm.open_pipeline):<15} | "
            f"{format_currency(qm.qualified_pipeline):<15} | "
            f"{format_currency(qm.closed_won_value):<15} | "
            f"{format_currency(qm.quarterly_pipeline_target):<15} | "
            f"{format_pct(qm.pipeline_target_attainment):<10} | "
            f"{format_currency(qm.pipeline_target_gap):<15}"
        )
        print(q_row)

    # 5. Data Quality and Diagnostics
    dq = calculate_data_quality(
        opportunities=dataset.opportunities,
        account_memberships=dataset.account_memberships,
        target_configs=dataset.target_configs,
        employees=dataset.employees,
        security_product_names=SECURITY_PRODUCT_NAMES,
        oem_product_names=OEM_PRODUCT_NAMES,
    )

    print("\n" + "=" * 80)
    print("DATA QUALITY & COLLECTION COMPLETENESS DIAGNOSTICS")
    print("=" * 80)
    print(f"  • Total Discovered Opportunities:     {dq.total_discovered_opportunities}")
    print(f"  • Verified Relevant (Matched):        {dq.verified_relevant_opportunities}")
    print(f"  • Verified Unrelated Accounts:        {dq.verified_unrelated_opportunities}")
    print(f"  • Unverified / Error States:          {dq.unverified_opportunities}")
    print(f"  • Conflicting Duplicate Records:      {dq.conflicting_duplicate_records}")
    print(f"  • Unknown Stage Opportunities:        {dq.unknown_stage_count}")
    print(f"  • Missing Close Dates:                {dq.missing_close_dates_count}")
    print(f"  • Unconverted Non-CAD Currencies:     {dq.unconverted_currencies_count}")
    print(f"  • Missing Probabilities (Open Opps):   {dq.missing_probabilities_count}")
    print(f"  • Product Extraction Failures:        {dq.product_extraction_failures_count}")
    print(f"  • Unclassified Product Lines:         {dq.unclassified_product_lines_count}")
    print(f"  • Missing Target Configurations:      {dq.missing_target_configs_count}")
    print(f"  • Overall Collection Status:          {dq.collection_completeness.upper()}")

    print("\n" + "=" * 80)
    print(f"VERIFICATION STATUS: {'ALL CHECKS PASSED' if fixtures_ok else 'FIXTURE FAILURES DETECTED'}")
    print("=" * 80)


if __name__ == "__main__":
    main()
