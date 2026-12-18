"""Milestone 4 view-model tests: six views, financial integration, filters, tables, quality.

Two kinds of reference are used:
* the synthetic baseline reported by scripts/verify_metrics.py (fixed seed 42), and
* the small hand-calculated fixture in tests/minifix.py (independent arithmetic).
"""
from __future__ import annotations

import pytest

from dashboard import viewmodel as vm
from dashboard.classification import update_classification
from dashboard.datasets import TEAM_ENTITY_ID, load_sample_dataset
from dashboard.metrics import AmountBasis, calculate_employee_metrics, calculate_team_metrics
from dashboard.models import TargetConfig
from minifix import A, B, make_ds, make_opps

TOTAL, SEC = AmountBasis.TOTAL, AmountBasis.SECURITY

# REVISED deterministic baseline (M5.1R): FY2027, Total basis, synthetic seed 42.
# Membership is now opportunity-level (Opportunity Team). The 125 opportunities, their amounts, stages,
# dates and products are unchanged from M4; only who is a verified member of each opportunity changed,
# so per-employee and Entire Team figures are re-baselined (see MILESTONE_5_HANDOFF.md).
BASELINE = {
    "emp_01": dict(opps=15, accounts=7, open=24_760_720, qualified=18_807_720, won=0, target=10_000_000),
    "emp_02": dict(opps=19, accounts=8, open=15_365_280, qualified=13_091_280, won=3_604_150, target=8_000_000),
    "emp_03": dict(opps=27, accounts=11, open=20_524_000, qualified=10_717_000, won=10_054_450, target=8_000_000),
    "emp_04": dict(opps=18, accounts=9, open=13_284_000, qualified=9_029_000, won=3_981_150, target=8_000_000),
    "emp_05": dict(opps=16, accounts=7, open=11_062_000, qualified=7_903_000, won=4_994_150, target=None),
    TEAM_ENTITY_ID: dict(opps=69, accounts=21, open=58_031_600, qualified=43_693_600, won=18_613_600, target=40_000_000),
}
TEAM_QUARTERS = {"Q1": 15_173_000, "Q2": 20_723_600, "Q3": 14_332_000, "Q4": 7_803_000}


# --------------------------------------------------------------------------- six views
def test_six_views_with_manager_default(sample_ds):
    opts = vm.view_options(sample_ds)
    assert len(opts) == 6
    assert opts[0].label == "Jordan Miller — My View"
    assert [o.label for o in opts[1:]] == ["Taylor Vance", "Morgan Reed", "Sam Casey", "Riley Harper", "Entire Team"]
    assert opts[-1].is_team and opts[-1].view_id == TEAM_ENTITY_ID
    assert vm.default_view_id(sample_ds) == "emp_01"
    assert vm.valid_view_id(sample_ds, None) == "emp_01"
    assert vm.valid_view_id(sample_ds, "not_a_view") == "emp_01"
    assert vm.valid_view_id(sample_ds, "emp_03") == "emp_03"
    assert vm.valid_view_id(sample_ds, TEAM_ENTITY_ID) == TEAM_ENTITY_ID


def test_sample_dataset_scale_and_labels(sample_ds):
    assert sample_ds.is_sample and sample_ds.source == "sample"
    assert len(sample_ds.opportunities) == 125
    assert len({o.account_id for o in sample_ds.opportunities}) == 28
    assert sum(len(o.products) for o in sample_ds.opportunities) == 206
    assert [e.display_name for e in sample_ds.employees] == [
        "Jordan Miller", "Taylor Vance", "Morgan Reed", "Sam Casey", "Riley Harper"]


@pytest.mark.parametrize("view_id", list(BASELINE))
def test_view_metrics_match_verified_baseline(sample_ds, view_id):
    exp = BASELINE[view_id]
    m = vm.annual_metrics(sample_ds, view_id, TOTAL)
    assert m.opportunity_count == exp["opps"]
    assert m.account_count == exp["accounts"]
    assert m.open_pipeline == exp["open"]
    assert m.qualified_pipeline == exp["qualified"]
    assert m.closed_won_value == exp["won"]
    assert m.annual_pipeline_target == exp["target"]


@pytest.mark.parametrize("view_id", list(BASELINE))
def test_view_metrics_equal_milestone3_engine(sample_ds, view_id):
    """The dashboard adapter must not change a single engine figure."""
    if view_id == TEAM_ENTITY_ID:
        ref = calculate_team_metrics(sample_ds.opportunities, sample_ds.target_configs.get(view_id),
                                     sample_ds.employee_ids, plan_year=sample_ds.plan_year, basis=TOTAL)
    else:
        ref = calculate_employee_metrics(view_id, view_id, sample_ds.opportunities,
                                         sample_ds.target_configs.get(view_id), sample_ds.plan_year, basis=TOTAL)
    m = vm.annual_metrics(sample_ds, view_id, TOTAL)
    for field in ("opportunity_count", "account_count", "open_pipeline", "qualified_pipeline", "closed_won_value",
                  "closed_lost_value", "weighted_pipeline", "pipeline_target_attainment", "remaining_pipeline_target_gap",
                  "pipeline_coverage", "win_rate", "security_pipeline", "oem_pipeline"):
        assert getattr(m, field) == getattr(ref, field), field
    assert {q: x.open_pipeline for q, x in m.quarterly.items()} == {q: x.open_pipeline for q, x in ref.quarterly.items()}


def test_entire_team_is_deduplicated_not_summed(sample_ds):
    result = vm.comparison(sample_ds, TOTAL)
    indiv = sum(m.open_pipeline for m in result.employee_metrics)
    assert round(indiv, 2) == 84_996_000
    assert result.team_metrics.open_pipeline == 58_031_600
    assert round(indiv - result.team_metrics.open_pipeline, 2) == 26_964_400
    team_ids = [o.opportunity_id for o in vm.scope_for_view(sample_ds, TEAM_ENTITY_ID)]
    assert len(team_ids) == len(set(team_ids))
    assert sum(m.opportunity_count for m in result.employee_metrics) > result.team_metrics.opportunity_count


def test_team_target_is_independent_and_not_the_sum(sample_ds):
    result = vm.comparison(sample_ds, TOTAL)
    assert result.team_metrics.annual_pipeline_target == 40_000_000
    assert sum(m.annual_pipeline_target or 0 for m in result.employee_metrics) != 40_000_000  # 10+8+8+(derived 8)+none


def test_team_quarterly_baseline(sample_ds):
    m = vm.annual_metrics(sample_ds, TEAM_ENTITY_ID, TOTAL)
    assert {q: x.open_pipeline for q, x in m.quarterly.items()} == TEAM_QUARTERS


@pytest.mark.parametrize("view_id", list(BASELINE))
@pytest.mark.parametrize("basis", [TOTAL, SEC])
def test_annual_and_quarterly_reconcile(sample_ds, view_id, basis):
    m = vm.annual_metrics(sample_ds, view_id, basis)
    assert vm.reconcile_annual_quarterly(m) == {"opportunities": 0, "open_pipeline": 0, "qualified_pipeline": 0, "closed_won": 0}


def test_shared_opportunity_in_several_individual_views_but_once_in_team(sample_ds):
    shared = [o for o in sample_ds.opportunities if len([i for i in o.matched_employee_ids if i in sample_ds.employee_ids]) > 1]
    assert shared, "sample data must contain shared opportunities"
    s = shared[0]
    appearing = [e for e in sample_ds.employee_ids if s in vm.scope_for_view(sample_ds, e)]
    assert len(appearing) >= 2
    assert sum(1 for o in vm.scope_for_view(sample_ds, TEAM_ENTITY_ID) if o.opportunity_id == s.opportunity_id) == 1


# --------------------------------------------------------------------------- hand-calculated fixture
def test_mini_fixture_employee_a():
    ds = make_ds()
    m = vm.annual_metrics(ds, A, TOTAL)
    assert (m.opportunity_count, m.account_count) == (3, 2)           # O1, O2, O3 in FY2027 (O7 is 2026)
    assert m.open_pipeline == 1_500_000
    assert m.qualified_pipeline == 1_500_000
    assert m.closed_won_value == 300_000
    assert m.annual_pipeline_target == 2_000_000
    assert m.pipeline_target_attainment == 75.0
    assert m.remaining_pipeline_target_gap == 500_000
    assert m.pipeline_coverage == 3.0                                    # 1.5M / 500k quota
    assert m.associated_closed_won_proxy == 60.0                         # 300k / 500k quota
    assert m.win_rate == 100.0
    q = {k: v for k, v in m.quarterly.items()}
    assert (q["Q1"].opportunity_count, q["Q1"].open_pipeline, q["Q1"].closed_won_value) == (2, 1_000_000, 300_000)
    assert q["Q1"].quarterly_pipeline_target == 1_000_000 and q["Q1"].pipeline_target_attainment == 100.0
    assert (q["Q2"].open_pipeline, q["Q2"].quarterly_pipeline_target) == (500_000, 500_000)
    assert q["Q3"].open_pipeline == 0 and q["Q3"].quarterly_pipeline_target is None
    assert q["Q3"].pipeline_target_attainment is None and q["Q3"].pipeline_target_gap is None


def test_mini_fixture_employee_b_and_team():
    ds = make_ds()
    b = vm.annual_metrics(ds, B, TOTAL)
    assert (b.opportunity_count, b.account_count) == (4, 4)
    assert b.open_pipeline == 1_200_000          # O1 + O4 (O6 unknown stage excluded)
    assert b.qualified_pipeline == 1_000_000     # Prospecting is open but not qualified
    assert b.closed_lost_value == 100_000
    assert b.annual_pipeline_target is None and b.pipeline_target_attainment is None and b.remaining_pipeline_target_gap is None
    team = vm.annual_metrics(ds, TEAM_ENTITY_ID, TOTAL)
    assert (team.opportunity_count, team.account_count) == (6, 5)
    assert team.open_pipeline == 1_700_000       # deduplicated: O1 counted once
    assert team.open_pipeline == 1_500_000 + 1_200_000 - 1_000_000
    assert team.annual_pipeline_target == 5_000_000
    assert team.pipeline_target_attainment == 34.0
    assert team.remaining_pipeline_target_gap == 3_300_000
    assert team.win_rate == 50.0


def test_mini_fixture_security_and_oem():
    ds = make_ds()
    a = vm.annual_metrics(ds, A, SEC)
    assert a.open_pipeline == 600_000 and a.closed_won_value == 300_000
    assert a.oem_pipeline == 500_000
    b = vm.annual_metrics(ds, B, SEC)
    assert b.open_pipeline == 600_000            # O4 (failed extraction) is unavailable, NOT counted as zero or as Total
    kp = {k.key: k for k in vm.build_kpis(ds, B, b, vm.scope_for_view(ds, B), SEC, vm.collection_status(ds))["primary"]}
    assert "partial" in kp["open"].status


def test_zero_denominator_and_missing_targets_are_not_failures():
    ds = make_ds(targets={A: TargetConfig(A, 2027, annual_quota=0.0, annual_pipeline_target=0.0, pipeline_coverage_multiplier=None)})
    m = vm.annual_metrics(ds, A, TOTAL)
    assert m.pipeline_target_attainment is None and m.pipeline_coverage is None
    assert m.associated_closed_won_proxy is None
    kp = {k.key: k for k in vm.build_kpis(ds, A, m, vm.scope_for_view(ds, A), TOTAL, vm.collection_status(ds))["primary"]}
    assert kp["attainment"].raw is None and kp["attainment"].value != "0.0%"


def test_unconfigured_target_renders_as_not_configured():
    ds = make_ds()
    m = vm.annual_metrics(ds, B, TOTAL)
    kp = {k.key: k for k in vm.build_kpis(ds, B, m, vm.scope_for_view(ds, B), TOTAL, vm.collection_status(ds))["primary"]}
    assert kp["target"].value == "Not configured" and kp["target"].status == "not_configured"
    assert kp["attainment"].value == "N/A" and kp["gap"].value == "N/A"
    rows = vm.quarterly_rows(m)
    assert all(r.target is None and r.target_text == "Not configured" for r in rows)


def test_attainment_not_capped_and_gap_wording():
    ds = make_ds(targets={A: TargetConfig(A, 2027, annual_quota=500_000, annual_pipeline_target=1_000_000, pipeline_coverage_multiplier=None)})
    m = vm.annual_metrics(ds, A, TOTAL)
    assert m.pipeline_target_attainment == 150.0
    assert "above target" in vm.describe_gap(m.remaining_pipeline_target_gap).lower()
    assert "remaining" in vm.describe_gap(500_000).lower()
    assert vm.describe_gap(None).startswith("N/A")


def test_official_quota_unavailable_and_proxy_is_labelled(sample_ds):
    m = vm.annual_metrics(sample_ds, "emp_01", TOTAL)
    assert m.official_quota_attainment is None
    assert vm.official_quota_text(m) == "Unavailable — verified sales credit not provided."
    assert "NOT official quota attainment" in vm.proxy_text(m)
    assert vm.proxy_text(vm.annual_metrics(sample_ds, "emp_05", TOTAL)).startswith("N/A")
    # Pipeline over target must never be presented as quota achievement.
    kp = vm.build_kpis(sample_ds, "emp_05", m, vm.scope_for_view(sample_ds, "emp_05"), TOTAL, vm.collection_status(sample_ds))
    assert not any("quota attainment" in k.label.lower() for k in kp["primary"] + kp["secondary"])


def test_kpis_state_currency_period_and_partial_labelling(sample_ds):
    collection = vm.collection_status(sample_ds)
    assert collection.code == "partial"
    m = vm.annual_metrics(sample_ds, "emp_02", TOTAL)
    kpis = vm.build_kpis(sample_ds, "emp_02", m, vm.scope_for_view(sample_ds, "emp_02"), TOTAL, collection)
    by = {k.key: k for k in kpis["primary"]}
    for key in ("open", "qualified", "won"):
        assert "CAD" in by[key].note and "FY2027" in by[key].note
        assert "partial" in by[key].note.lower() and by[key].status == "partial"
    assert [k.key for k in kpis["primary"]] == ["opps", "accounts", "open", "qualified", "won", "target", "attainment", "gap"]
    assert {k.key for k in kpis["secondary"]} >= {"weighted", "coverage", "security", "oem", "winrate"}


def test_complete_collection_labels_complete_total():
    ds = make_ds(opps=[o for o in make_opps() if o.opportunity_id in ("O1", "O2", "O3")])
    c = vm.collection_status(ds)
    assert c.code == "complete" and c.is_complete
    m = vm.annual_metrics(ds, A, TOTAL)
    kp = {k.key: k for k in vm.build_kpis(ds, A, m, vm.scope_for_view(ds, A), TOTAL, c)["primary"]}
    assert kp["open"].status == "complete" and "Complete total" in kp["open"].note


def test_verified_zero_vs_unavailable():
    opps = [o for o in make_opps() if o.opportunity_id in ("O3", "O4")]   # A: closed won only; B: failed products
    ds = make_ds(opps=opps)
    a = vm.annual_metrics(ds, A, TOTAL)
    kp = {k.key: k for k in vm.build_kpis(ds, A, a, vm.scope_for_view(ds, A), TOTAL, vm.collection_status(ds))["primary"]}
    assert kp["open"].status in ("verified_zero", "partial") and kp["open"].value != "Unavailable"
    b = vm.annual_metrics(ds, B, SEC)
    kb = {k.key: k for k in vm.build_kpis(ds, B, b, vm.scope_for_view(ds, B), SEC, vm.collection_status(ds))["primary"]}
    assert kb["open"].status == "unavailable" and kb["open"].value == "Unavailable"


# --------------------------------------------------------------------------- filters
def test_membership_scope_is_applied_before_filters_and_owner_does_not_change_membership():
    ds = make_ds()
    scope_b = vm.scope_for_view(ds, B)
    f = vm.AnalyticalFilters(owners=("Quinn",))
    assert sorted(o.opportunity_id for o in vm.apply_filters(scope_b, f)) == ["O4"]     # O2/O7 are Quinn's but not B's
    assert sorted(o.opportunity_id for o in vm.apply_filters(vm.scope_for_view(ds, A), f)) == ["O2", "O7"]
    assert [o.opportunity_id for o in scope_b if o.opportunity_id == "O2"] == []


def test_each_filter_individually():
    ds = make_ds()
    scope = vm.scope_for_view(ds, TEAM_ENTITY_ID)
    ids = lambda f: sorted(o.opportunity_id for o in vm.apply_filters(scope, f))
    assert ids(vm.AnalyticalFilters()) == ["O1", "O2", "O3", "O4", "O5", "O6", "O7"]
    assert ids(vm.AnalyticalFilters(quarters=("2027 Q1",))) == ["O1", "O3"]
    assert ids(vm.AnalyticalFilters(quarters=("2026 Q4",))) == ["O7"]
    assert ids(vm.AnalyticalFilters(accounts=("ACC1",))) == ["O1", "O3"]
    assert ids(vm.AnalyticalFilters(stages=("Closed Won", "Closed Lost"))) == ["O3", "O5"]
    assert ids(vm.AnalyticalFilters(owners=("Pat",))) == ["O1", "O3", "O5", "O6"]
    assert ids(vm.AnalyticalFilters(quarters=("2027 Q1",), owners=("Pat",), stages=("Proposal",))) == ["O1"]


def test_filter_options_follow_the_employee_view_and_prune_incompatible_selection():
    ds = make_ds()
    opts_a = vm.filter_options(vm.scope_for_view(ds, A))
    opts_b = vm.filter_options(vm.scope_for_view(ds, B))
    assert "Closed Won" in opts_a.stages and "Closed Won" not in opts_b.stages
    assert "Quinn" in opts_a.owners and "Pat" in opts_a.owners
    sel = vm.AnalyticalFilters(stages=("Closed Won",), accounts=("ACC2",), quarters=("2027 Q1",))
    pruned = vm.prune_filters(sel, opts_b)
    assert pruned.stages == () and pruned.accounts == () and pruned.quarters == ("2027 Q1",)
    assert vm.prune_filters(sel, opts_a) == sel


def test_describe_filters_and_reset():
    ds = make_ds()
    opts = vm.filter_options(vm.scope_for_view(ds, A))
    f = vm.AnalyticalFilters(accounts=("ACC1",), stages=("Proposal",))
    assert f.is_active
    text = "; ".join(vm.describe_filters(f, opts))
    assert "Acme" in text and "Proposal" in text
    assert not vm.AnalyticalFilters().is_active and vm.describe_filters(vm.AnalyticalFilters(), opts) == []


def test_filtered_metrics_never_present_a_subset_as_annual_plan_performance():
    ds = make_ds()
    m, filtered = vm.filtered_metrics(ds, A, TOTAL, vm.AnalyticalFilters(quarters=("2027 Q2",)))
    assert [o.opportunity_id for o in filtered] == ["O2"]
    assert m.open_pipeline == 500_000
    assert m.annual_pipeline_target is None and m.pipeline_target_attainment is None   # target is for the full year only
    annual = vm.annual_metrics(ds, A, TOTAL)
    assert annual.open_pipeline == 1_500_000 and annual.pipeline_target_attainment == 75.0


def test_year_filter_changes_plan_year_scope():
    ds = make_ds()
    ds.plan_year = 2026
    m = vm.annual_metrics(ds, A, TOTAL)
    assert m.open_pipeline == 700_000 and m.opportunity_count == 1
    assert m.annual_pipeline_target is None     # targets are year specific (2027 config does not apply)


def test_basis_switching_changes_amounts_consistently():
    ds = make_ds()
    scope = vm.scope_for_view(ds, A)
    tot, _ = vm.sum_amounts(scope, TOTAL)
    sec, _ = vm.sum_amounts(scope, SEC)
    assert tot == 2_500_000
    assert sec == 900_000          # O1 600k + O3 300k Security; O2 (OEM only) and O7 contribute verified zero
    cd_t = dict(vm.chart_data(scope, TOTAL)["quarter"])
    cd_s = dict(vm.chart_data(scope, SEC)["quarter"])
    assert cd_t["2027 Q1"] == 1_300_000 and cd_s["2027 Q1"] == 900_000
    assert "2027 Q2" in cd_t and "2027 Q2" not in cd_s     # zero Security amounts are not plotted


def test_unconverted_currency_keeps_record_but_excludes_cad_amount():
    ds = make_ds()
    o6 = [o for o in vm.scope_for_view(ds, B) if o.opportunity_id == "O6"]
    table = vm.opportunity_table(ds, o6, TOTAL)
    assert len(table) == 1
    assert table.loc[0, "Original amount"] == 50_000 and table.loc[0, "Original currency"] == "USD"
    assert table.loc[0, "Total (CAD)"] is None or table["Total (CAD)"].isna().all()
    assert "no verified CAD conversion" in table.loc[0, "Amount status"]
    sub = vm.table_subtotals(o6, TOTAL)
    assert sub.selected_total == 0 and sub.unavailable_count == 1 and sub.count == 1


def test_unknown_stage_is_not_treated_as_open():
    ds = make_ds()
    assert vm.unmapped_stage_names(vm.scope_for_view(ds, B)) == ["Weird Stage"]
    b = vm.annual_metrics(ds, B, TOTAL)
    assert b.open_pipeline == 1_200_000 and b.closed_won_value == 0
    sub = vm.table_subtotals(vm.scope_for_view(ds, B), TOTAL)
    assert sub.unknown_stage_amount == 0 and sub.reconciles


# --------------------------------------------------------------------------- opportunity table / subtotals
@pytest.mark.parametrize("view_id", list(BASELINE))
@pytest.mark.parametrize("basis", [TOTAL, SEC])
def test_table_subtotals_reconcile_with_engine(sample_ds, view_id, basis):
    scope = [o for o in vm.scope_for_view(sample_ds, view_id)
             if vm.parse_close_date_quarter(o.close_date)[0] == sample_ds.plan_year]
    sub = vm.table_subtotals(scope, basis)
    m = vm.annual_metrics(sample_ds, view_id, basis)
    assert sub.reconciles
    assert sub.open_amount == m.open_pipeline
    assert sub.won_amount == m.closed_won_value
    assert sub.lost_amount == m.closed_lost_value
    table = vm.opportunity_table(sample_ds, scope, basis)
    assert len(table) == len(scope) == len(set(table["Opportunity ID"]))
    assert round(table["Amount (selected basis)"].sum(), 2) == sub.selected_total


def test_table_has_membership_context_and_sorting_does_not_change_data():
    ds = make_ds()
    scope = vm.scope_for_view(ds, TEAM_ENTITY_ID)
    t = vm.opportunity_table(ds, scope, TOTAL)
    for col in vm.TABLE_DEFAULT_COLUMNS + vm.TABLE_OPTIONAL_COLUMNS:
        assert col in t.columns, col
    assert t.loc[t["Opportunity ID"] == "O1", "Associated employees"].item() == "Alex Alpha, Blair Beta"
    before = t.copy()
    s = t.sort_values("Amount (selected basis)", ascending=False)
    assert len(s) == len(before) and sorted(s["Opportunity ID"]) == sorted(before["Opportunity ID"])
    assert s["Amount (selected basis)"].sum() == before["Amount (selected basis)"].sum()


def test_empty_employee_view():
    ds = make_ds(opps=[o for o in make_opps() if o.opportunity_id == "O3"])    # B has nothing
    scope = vm.scope_for_view(ds, B)
    assert scope == []
    m = vm.annual_metrics(ds, B, TOTAL)
    assert m.opportunity_count == 0 and m.open_pipeline == 0
    assert vm.opportunity_table(ds, scope, TOTAL).empty
    assert vm.chart_data(scope, TOTAL) == {"quarter": [], "stage": [], "owner": [], "month": [], "account": []}
    assert vm.table_subtotals(scope, TOTAL).count == 0


# --------------------------------------------------------------------------- charts, plan, comparison
def test_original_analytics_series_present_and_consistent():
    ds = make_ds()
    scope = vm.scope_for_view(ds, A)
    cd = vm.chart_data(scope, TOTAL)
    assert set(cd) == {"quarter", "stage", "owner", "month", "account"}
    for key in ("quarter", "stage", "owner", "month"):
        assert round(sum(v for _, v in cd[key]), 2) == 2_500_000    # O1+O2+O3+O7
    assert dict(cd["owner"]) == {"Pat": 1_300_000, "Quinn": 1_200_000}
    assert dict(cd["month"])["2027-02"] == 1_000_000
    assert len(cd["account"]) <= 10 and cd["account"][0] == ("Acme", 1_300_000)


def test_plan_to_make_plan_uses_only_open_qualified_deals():
    ds = make_ds()
    scope = vm.scope_for_view(ds, TEAM_ENTITY_ID)
    m = vm.annual_metrics(ds, TEAM_ENTITY_ID, TOTAL)
    plan = {p.quarter: p for p in vm.plan_to_make_plan(scope, m, 2027, TOTAL)}
    assert [d.number for d in plan["Q1"].deals] == ["L1"]               # closed-won O3 is NOT a target deal
    assert plan["Q1"].deals[0].oem == 0.0 and plan["Q2"].deals[0].oem == 500_000
    assert plan["Q3"].deals == []                                          # Prospecting (O4) is open but not qualified
    for q in vm.QUARTERS:
        assert plan[q].qualified_total == m.quarterly[q].qualified_pipeline
    assert "not been confirmed" in vm.qualified_stage_assumption_text()


def test_comparison_rows_and_sorting(sample_ds):
    result = vm.comparison(sample_ds, TOTAL)
    rows = vm.comparison_rows(sample_ds, result, vm.collection_status(sample_ds), "emp_02")
    assert len(rows) == 6 and rows[-1]["_view_id"] == TEAM_ENTITY_ID and "deduplicated" in rows[-1]["Employee"].lower()
    assert [r["Selected"] for r in rows].count("◀ Selected") == 1 and rows[1]["Selected"]
    riley = next(r for r in rows if r["_view_id"] == "emp_05")
    assert riley["Pipeline target"] == "N/A" and riley["Pipeline attainment"] == "N/A" and riley["Target status"] == "Target not configured"
    assert all(r["Official quota attainment"] == "Unavailable" for r in rows)
    assert all(r["Data"] == "Partial collection" for r in rows)
    srt = vm.sort_comparison_rows(rows, "Open pipeline", True)
    assert srt[-1]["_view_id"] == TEAM_ENTITY_ID
    opens = [r["_sort"]["Open pipeline"] for r in srt[:-1]]
    assert opens == sorted(opens, reverse=True)
    assert vm.view_id_from_selection([2], rows) == rows[2]["_view_id"]
    assert vm.view_id_from_selection([], rows) is None and vm.view_id_from_selection([99], rows) is None


def test_comparison_uses_plan_year_scope_without_account_filters():
    """Comparison is documented as plan-year, unfiltered: one employee's filter is never applied to the others."""
    ds = make_ds()
    result = vm.comparison(ds, TOTAL)
    by = {m.entity_id: m for m in result.employee_metrics}
    assert by[A].open_pipeline == 1_500_000 and by[B].open_pipeline == 1_200_000
    assert result.team_metrics.open_pipeline == 1_700_000


# --------------------------------------------------------------------------- classification / OEM / partial products
def test_classification_change_updates_security_and_oem_consistently():
    ds = make_ds()
    scope = vm.scope_for_view(ds, A)
    before_sec = vm.annual_metrics(ds, A, SEC, scope).open_pipeline
    assert before_sec == 600_000
    # Re-classify SecProd as not security but OEM, and OemProd as security.
    from dashboard.classification import Classification, apply_classification
    cls = update_classification(Classification(), {"SecProd": {"security": False, "oem": True},
                                                   "OemProd": {"security": True, "oem": False},
                                                   "OtherProd": {"security": False, "oem": False}})
    ds2 = make_ds(opps=apply_classification(make_opps(), cls))
    m = vm.annual_metrics(ds2, A, SEC)
    assert m.open_pipeline == 500_000          # only OemProd (O2) is Security now
    assert m.oem_pipeline == 600_000           # SecProd on O1 is now OEM (independent flags)
    assert vm.annual_metrics(ds2, A, TOTAL).open_pipeline == 1_500_000   # Total basis is unaffected


def test_partial_product_extraction_is_flagged_not_zero():
    ds = make_ds()
    q = vm.collection_quality(ds)
    assert q.product_extraction_failures_count == 1
    o4 = [o for o in ds.opportunities if o.opportunity_id == "O4"]
    t = vm.opportunity_table(ds, o4, SEC)
    assert t["Amount (selected basis)"].isna().all() and "product extraction failed" in t.loc[0, "Amount status"]
    sub = vm.table_subtotals(o4, SEC)
    assert sub.unavailable_count == 1 and sub.selected_total == 0


# --------------------------------------------------------------------------- data quality
def test_collection_vs_scoped_diagnostics():
    ds = make_ds()
    coll = vm.collection_quality(ds)
    scoped_b = vm.scoped_quality(ds, B, vm.scope_for_view(ds, B))
    scoped_a = vm.scoped_quality(ds, A, vm.scope_for_view(ds, A))
    assert coll.unknown_stage_count == 1 and scoped_b.unknown_stage_count == 1 and scoped_a.unknown_stage_count == 0
    assert coll.unconverted_currencies_count == 1 and scoped_a.unconverted_currencies_count == 0
    labels = [l for l, _ in vm.quality_rows(coll)]
    for needed in ("Total discovered opportunities", "Verified relevant opportunities", "Verified unrelated opportunities",
                   "Unverified memberships (opportunities)", "Conflicting duplicate records", "Unknown stages",
                   "Missing close dates", "Missing monetary amounts", "Unconverted currencies", "Missing probabilities (open)",
                   "Product extraction failures", "Unclassified product lines", "Missing target configurations"):
        assert needed in labels


def test_partial_collection_flagged_and_failed_status(sample_ds):
    c = vm.collection_status(sample_ds)
    assert c.code == "partial" and c.totals_are_partial and "known partial" in c.detail.lower()
    assert vm.collection_status(make_ds(completion="failed")).code == "failed"
    assert vm.collection_status(make_ds(completion="stopped")).code == "failed"


def test_unverified_memberships_are_not_attributed_to_employees(sample_ds):
    cq = vm.collection_quality(sample_ds)
    assert cq.unverified_opportunities == 27  # 10 unverified + 6 denied + 6 parse + 5 timeout (M5.1R opportunity-level mix; was 20)
    in_views = {o.opportunity_id for e in sample_ds.employee_ids for o in vm.scope_for_view(sample_ds, e)}
    unverified = {o.opportunity_id for o in sample_ds.opportunities if not o.verification_status.is_verified}
    assert unverified and not (unverified & in_views)


def test_sample_diagnostics_match_baseline(sample_ds):
    cq = vm.collection_quality(sample_ds)
    assert cq.unconverted_currencies_count == 7
    assert cq.unknown_stage_count == 5
    assert cq.product_extraction_failures_count == 6
    assert cq.missing_target_configs_count == 1
    assert cq.conflicting_duplicate_records == 2


# --------------------------------------------------------------------------- formatting
def test_formatting():
    assert vm.fmt_cad(1234567) == "$1,234,567"
    assert vm.fmt_cad(None) == "N/A"
    assert vm.fmt_pct(None) == "N/A" and vm.fmt_pct(178.66) == "178.7%"
    assert vm.fmt_multiple(7.1456) == "7.15x" and vm.fmt_multiple(None) == "N/A"
