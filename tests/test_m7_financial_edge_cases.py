"""M7.1 - financial edge cases (deterministic, fictional data only).

The governing rule: information that is unavailable is never treated as zero, and a verified empty result is
distinguished from an incomplete or unavailable dataset.
"""
from __future__ import annotations

import json

import pandas as pd
import pytest

from m7_support import A, B, C, EMPLOYEES, STAMP, line, matcher, opp_row, opportunity, parse, payload, product_row, scope_block, team_row
from minifix import make_ds
from dashboard import paths
from dashboard import viewmodel as vm
from dashboard.association import filter_entire_team
from dashboard.classification import product_summary
from dashboard.config import parse_payload
from dashboard.datasets import (
    DashboardDataset,
    STATUS_ERROR,
    STATUS_MEMBERSHIP_UNAVAILABLE,
    STATUS_NO_DATA,
    STATUS_OK,
    STATUS_SETUP_REQUIRED,
    TEAM_ENTITY_ID,
    load_production_dataset,
)
from dashboard.metrics import (
    AmountBasis,
    StageCategory,
    calculate_average_opportunity_value,
    calculate_data_quality,
    calculate_pipeline_attainment,
    calculate_pipeline_coverage,
    calculate_product_totals,
    calculate_quota_attainment,
    calculate_scope_metrics,
    calculate_target_gap,
    calculate_weighted_pipeline,
    get_opportunity_cad_amount,
    normalize_stage,
    resolve_pipeline_target,
)
from dashboard.models import (
    CadenceCollectionScope,
    CollectionMetadata,
    MembershipVerificationStatus as MV,
    Opportunity,
    ProductLine,
    TargetConfig,
)

TOTAL, SECURITY = AmountBasis.TOTAL, AmountBasis.SECURITY
EA, EB = "emp_a", "emp_b"          # employees of the minifix dataset


def _ds(opps, targets=None, **kw):
    """minifix dataset with a verified complete scope; targets default to none configured."""
    return make_ds(opps, targets={} if targets is None else targets, **kw)


def _view(opps, *, view=EA, basis=TOTAL, targets=None, **kw):
    ds = _ds(opps, targets, **kw)
    scope = vm.scope_for_view(ds, view)
    m = vm.annual_metrics(ds, view, basis, scope)
    collection = vm.collection_status(ds)
    kpis = vm.build_kpis(ds, view, m, scope, basis, collection)
    return ds, m, {k.key: k for k in kpis["primary"] + kpis["secondary"]}


def _scope_metrics(opps, cfg=None, basis=TOTAL, year=2027):
    return calculate_scope_metrics("x", "X", opps, target_config=cfg, plan_year=year, basis=basis)


def _o(oid, amount=100_000.0, **kw):
    kw.setdefault("members", [EA])
    return opportunity(oid, amount, **kw)


# =========================================================================== parsing: unavailable is not zero
def test_missing_opportunity_amount_is_none_not_zero():
    opps, *_ = parse([opp_row("O1", None)], [])
    o = opps[0]
    assert o.original_amount is None and o.cad_amount is None
    assert get_opportunity_cad_amount(o, TOTAL) is None


def test_genuine_zero_amount_is_a_verified_zero_not_missing():
    opps, *_ = parse([opp_row("O1", 0.0)], [])
    o = opps[0]
    assert o.original_amount == 0.0 and o.cad_amount == 0.0
    assert get_opportunity_cad_amount(o, TOTAL) == 0.0


@pytest.mark.parametrize("raw, expected", [("1,250,000", 1_250_000.0), ("$5,000.50", 5_000.5), (7, 7.0), ("0", 0.0),
                                           ("abc", None), ("", None), ("   ", None), (None, None), (True, None)])
def test_amount_text_is_parsed_without_inventing_a_value(raw, expected):
    row = opp_row("O1", None, cad=None)
    row["original_amount"] = raw
    row["original_currency"] = "CAD"
    assert parse([row], [])[0][0].original_amount == expected


def test_missing_or_blank_currency_is_unknown_never_assumed_cad():
    for currency in (None, "", "   "):
        row = opp_row("O1", 500.0, cad=None)
        row["original_currency"] = currency
        o = parse([row], [])[0][0]
        assert o.original_currency == "" and o.cad_amount is None
        assert get_opportunity_cad_amount(o, TOTAL) is None
    row = opp_row("O1", 500.0, cad=None)
    del row["original_currency"]
    assert get_opportunity_cad_amount(parse([row], [])[0][0], TOTAL) is None


def test_lowercase_cad_currency_is_normalised_and_an_explicit_conversion_is_honoured():
    o = parse([opp_row("O1", 900.0, currency="cad", cad=None)], [])[0][0]
    assert o.original_currency == "CAD" and get_opportunity_cad_amount(o, TOTAL) == 900.0
    o = parse([opp_row("O1", 100.0, currency="USD", cad=135.0)], [])[0][0]
    assert get_opportunity_cad_amount(o, TOTAL) == 135.0


@pytest.mark.parametrize("raw, expected", [(0, 0.0), (0.0, 0.0), ("0", 0.0), ("0%", 0.0), (50, 50.0), ("62.5 %", 62.5),
                                           (None, None), ("abc", None), ("", None)])
def test_probability_zero_is_kept_and_invalid_probability_is_missing(raw, expected):
    row = opp_row("O1", probability=None)
    if raw is not None:
        row["probability"] = raw
    assert parse([row], [])[0][0].probability == expected


def test_legacy_probability_field_names_are_read_without_losing_a_zero():
    row = opp_row("O1", probability=None)
    row["Probability (%)"] = 0
    assert parse([row], [])[0][0].probability == 0.0


def test_product_line_without_conversion_is_unconverted_not_cad():
    opps, products, *_ = parse(
        [opp_row("O1", 100.0, product_extraction_status="extracted")], [],
        [product_row("O1", "P", 40.0, currency="EUR", cad=None), product_row("O1", "Q", 60.0)],
    )
    eur, cad = products
    assert eur.original_currency == "EUR" and eur.cad_amount is None
    assert cad.cad_amount == 60.0


def test_product_line_without_an_amount_is_unavailable_not_zero():
    row = product_row("O1", "P", None, cad=None)
    row["original_currency"] = "CAD"
    _opps, products, *_ = parse([opp_row("O1", 100.0, product_extraction_status="extracted")], [], [row])
    assert products[0].original_amount is None and products[0].cad_amount is None


def test_product_line_with_no_currency_is_never_assumed_cad():
    row = product_row("O1", "P", 40.0, cad=None)
    del row["original_currency"]
    _o, products, *_ = parse([opp_row("O1", 100.0, product_extraction_status="extracted")], [], [row])
    assert products[0].cad_amount is None


# =========================================================================== targets: missing vs zero
def test_missing_target_gives_unavailable_attainment_and_gap_never_zero_or_an_error():
    m = _scope_metrics([_o("O1")], None)
    assert (m.annual_pipeline_target, m.pipeline_target_source) == (None, "unavailable")
    assert m.pipeline_target_attainment is None and m.remaining_pipeline_target_gap is None
    assert m.pipeline_coverage is None and m.associated_closed_won_proxy is None
    q = m.quarterly["Q1"]
    assert (q.quarterly_pipeline_target, q.pipeline_target_attainment, q.pipeline_target_gap) == (None, None, None)


def test_target_config_without_any_target_values_is_still_unavailable():
    m = _scope_metrics([_o("O1")], TargetConfig(EA, 2027, pipeline_coverage_multiplier=None))
    assert m.annual_pipeline_target is None and m.pipeline_target_attainment is None


def test_zero_target_does_not_divide_by_zero_and_attainment_is_unavailable():
    cfg = TargetConfig(EA, 2027, annual_pipeline_target=0.0, quarterly_pipeline_targets={"Q1": 0.0, "Q2": None, "Q3": None, "Q4": None})
    m = _scope_metrics([_o("O1", 250_000.0)], cfg)
    assert m.annual_pipeline_target == 0.0 and m.pipeline_target_source == "configured"
    assert m.pipeline_target_attainment is None                       # 250,000 / 0 is undefined, not 0% and not infinite
    assert m.remaining_pipeline_target_gap == -250_000.0              # an explicit zero target: everything is "above target"
    q1 = m.quarterly["Q1"]
    assert q1.quarterly_pipeline_target == 0.0 and q1.pipeline_target_attainment is None
    assert m.quarterly["Q2"].quarterly_pipeline_target is None


def test_zero_or_missing_quota_gives_no_coverage_and_no_proxy():
    for quota in (None, 0.0):
        cfg = TargetConfig(EA, 2027, annual_quota=quota, annual_pipeline_target=1_000_000.0)
        m = _scope_metrics([_o("O1", stage="Closed Won"), _o("O2")], cfg)
        assert m.pipeline_coverage is None and m.associated_closed_won_proxy is None
    assert calculate_pipeline_coverage(1.0, -5.0) is None and calculate_pipeline_attainment(1.0, -5.0) is None


def test_zero_quota_derived_target_is_zero_with_no_attainment():
    m = _scope_metrics([_o("O1")], TargetConfig(EA, 2027, annual_quota=0.0, pipeline_coverage_multiplier=4.0))
    assert m.pipeline_target_source == "derived" and m.annual_pipeline_target == 0.0
    assert m.pipeline_target_attainment is None


@pytest.mark.parametrize("multiplier", [None, 0.0])
def test_quota_without_a_coverage_multiplier_derives_no_target(multiplier):
    target, source = resolve_pipeline_target(TargetConfig(EA, 2027, annual_quota=500_000.0, pipeline_coverage_multiplier=multiplier))
    assert (target, source) == (None, "unavailable")


def test_quarterly_target_can_be_derived_from_a_quarterly_quota_only_with_a_multiplier():
    cfg = TargetConfig(EA, 2027, quarterly_quotas={"Q1": 100_000.0, "Q2": None, "Q3": None, "Q4": None}, pipeline_coverage_multiplier=3.0)
    assert resolve_pipeline_target(cfg, "Q1") == (300_000.0, "derived")
    assert resolve_pipeline_target(cfg, "Q2") == (None, "unavailable")


def test_target_for_another_year_is_not_applied():
    ds = _ds([_o("O1")], {EA: TargetConfig(EA, 2026, annual_pipeline_target=1_000_000.0)})
    assert vm.target_for_view(ds, EA) is None


def test_kpis_distinguish_not_configured_from_a_configured_zero_target():
    _ds1, _m1, none = _view([_o("O1")])
    assert none["target"].value == "Not configured" and none["target"].status == "not_configured"
    assert (none["attainment"].value, none["gap"].value) == ("N/A", "N/A")
    _ds2, _m2, zero = _view([_o("O1")], targets={EA: TargetConfig(EA, 2027, annual_pipeline_target=0.0)})
    assert zero["target"].value == "$0" and zero["target"].status == "complete"
    assert zero["attainment"].value == "N/A"                          # defined target, undefined ratio
    assert vm.describe_gap(None).startswith("N/A") and vm.describe_gap(0.0) == "At target"


def test_comparison_table_shows_missing_targets_as_unavailable_not_zero():
    ds = _ds([_o("O1", members=[EA, EB])])
    rows = vm.comparison_rows(ds, vm.comparison(ds, TOTAL), vm.collection_status(ds), EA)
    assert len(rows) == 3
    for r in rows:
        assert (r["Pipeline target"], r["Pipeline attainment"], r["Coverage"]) == ("N/A", "N/A", "N/A")
        assert r["Target status"] == "Target not configured" and r["Official quota attainment"] == "Unavailable"


# =========================================================================== credited sales
def test_missing_verified_credited_sales_means_official_attainment_is_unavailable():
    m = _scope_metrics([_o("O1", stage="Closed Won")], TargetConfig(EA, 2027, annual_quota=500_000.0))
    assert m.verified_credited_sales is None and m.official_quota_attainment is None
    assert vm.official_quota_text(m) == vm.OFFICIAL_QUOTA_UNAVAILABLE
    assert m.associated_closed_won_proxy == 20.0                      # the proxy exists but is never substituted
    assert "NOT official" in vm.proxy_text(m)


def test_verified_zero_credited_sales_is_a_real_zero_percent():
    m = _scope_metrics([], TargetConfig(EA, 2027, annual_quota=500_000.0, verified_credited_sales=0.0))
    assert m.verified_credited_sales == 0.0 and m.official_quota_attainment == 0.0
    assert vm.official_quota_text(m).startswith("0.0%")


def test_credited_sales_without_a_quota_cannot_produce_attainment():
    for quota in (None, 0.0):
        m = _scope_metrics([], TargetConfig(EA, 2027, annual_quota=quota, verified_credited_sales=120_000.0))
        assert m.official_quota_attainment is None
        assert vm.official_quota_text(m) == "Unavailable — annual sales quota not configured."
    assert calculate_quota_attainment(None, 100.0) is None and calculate_quota_attainment(50.0, 100.0) == 50.0


def test_closed_won_value_is_never_used_as_credited_sales():
    cfg = TargetConfig(EA, 2027, annual_quota=1_000_000.0)
    m = _scope_metrics([_o("O1", 900_000.0, stage="Closed Won")], cfg)
    assert m.closed_won_value == 900_000.0 and m.official_quota_attainment is None


# =========================================================================== missing amounts
def test_missing_amount_is_excluded_from_totals_and_flagged_partial_while_zero_stays_a_value():
    opps = [_o("O1", 100_000.0), _o("O2", None), _o("O3", 0.0)]
    ds, m, kpis = _view(opps)
    assert m.open_pipeline == 100_000.0 and m.opportunity_count == 3
    assert vm.sum_amounts(opps, TOTAL) == (100_000.0, 1)
    assert calculate_average_opportunity_value(opps) == 50_000.0      # (100k + 0) / 2: the missing amount is not a zero
    k = kpis["open"]
    assert k.status == "partial" and "1 opportunity amount(s) unavailable" in k.note
    assert calculate_data_quality(opps).missing_amounts_count == 1


def test_opportunity_with_only_a_zero_amount_is_a_verified_zero():
    _ds1, m, kpis = _view([_o("O1", 0.0)])
    assert m.open_pipeline == 0.0 and kpis["open"].status == "verified_zero" and kpis["open"].raw == 0.0


def test_all_amounts_missing_is_unavailable_not_zero():
    _ds1, _m, kpis = _view([_o("O1", None), _o("O2", None)])
    k = kpis["open"]
    assert k.status == "unavailable" and k.value == "Unavailable" and k.raw is None
    assert calculate_average_opportunity_value([_o("O1", None)]) is None


def test_missing_amount_stays_blank_in_the_table_with_a_reason():
    ds = _ds([_o("O1", None), _o("O2", 0.0), _o("O3", 5_000.0)])
    df = vm.opportunity_table(ds, ds.opportunities, TOTAL).set_index("Opportunity ID")
    assert pd.isna(df.loc["O1", "Total (CAD)"]) and df.loc["O1", "Amount status"] == "Unavailable — amount not provided"
    assert df.loc["O2", "Total (CAD)"] == 0.0 and df.loc["O2", "Amount status"] == ""
    assert df.loc["O3", "Total (CAD)"] == 5_000.0
    sub = vm.table_subtotals(ds.opportunities, TOTAL)
    assert (sub.selected_total, sub.unavailable_count, sub.reconciles) == (5_000.0, 1, True)


def test_missing_amounts_do_not_create_chart_points():
    data = vm.chart_data([_o("O1", None), _o("O2", 70_000.0, stage="Negotiation")], TOTAL)
    assert data["stage"] == [("Negotiation", 70_000.0)]


def test_missing_amount_does_not_create_a_plan_deal_or_weighted_value():
    opps = [_o("O1", None, stage="Proposal"), _o("O2", 200_000.0, stage="Proposal", probability=50.0)]
    m = _scope_metrics(opps)
    plan = vm.plan_to_make_plan(opps, m, 2027, TOTAL)
    assert [d.number for d in plan[0].deals] == ["O2"]
    assert calculate_weighted_pipeline(opps) == (100_000.0, 1, 0)


# =========================================================================== unknown stages
def test_unknown_stages_are_excluded_from_open_won_lost_and_win_rate_but_reconcile_in_the_table():
    opps = [_o("O1", 100_000.0, stage="Proposal"), _o("O2", 200_000.0, stage="Closed Won"), _o("O3", 100_000.0, stage="Closed Lost"),
            _o("O4", 50_000.0, stage="Weird Stage"), _o("O5", 25_000.0, stage=""), _o("O6", 10_000.0, stage="closed-won?")]
    ds, m, _k = _view(opps)
    assert (m.open_pipeline, m.closed_won_value, m.closed_lost_value) == (100_000.0, 200_000.0, 100_000.0)
    assert m.win_rate == 50.0                                          # by count; unknown stages do not enter it
    assert [normalize_stage(o.stage) for o in opps[3:]] == [StageCategory.UNKNOWN] * 3
    sub = vm.table_subtotals(opps, TOTAL)
    assert sub.unknown_stage_amount == 85_000.0 and sub.reconciles
    assert calculate_data_quality(opps).unknown_stage_count == 3
    assert {"Weird Stage", "closed-won?"} <= set(vm.unmapped_stage_names(opps))


def test_only_unknown_stages_give_no_win_rate_rather_than_zero():
    m = _scope_metrics([_o("O1", stage="Mystery")])
    assert m.win_rate is None and m.open_pipeline == 0.0 and m.opportunity_count == 1


def test_unknown_stage_is_reported_in_collection_diagnostics_without_changing_totals():
    note = " ".join(calculate_data_quality([_o("O1", stage="Mystery")]).diagnostics_notes)
    assert "unmapped stage" in note


# =========================================================================== close dates
@pytest.mark.parametrize("close", [None, "", "garbage", "2027-13-01", "27-01-05", "Q1 2027"])
def test_missing_or_invalid_close_date_is_excluded_from_plan_year_and_quarter_totals(close):
    o = _o("O1", 100_000.0, close=close)
    m = _scope_metrics([o])
    assert m.opportunity_count == 0 and m.open_pipeline == 0.0
    assert all(q.opportunity_count == 0 for q in m.quarterly.values())
    assert vm.quarter_label(o) == vm.NO_CLOSE_DATE and vm.month_label(o) is None
    assert calculate_data_quality([o]).missing_close_dates_count == 1


def test_close_dates_without_a_valid_date_are_still_visible_and_filterable():
    opps = [_o("O1", close=None), _o("O2", close="garbage"), _o("O3", close="2027/04/05"), _o("O4", close="2027-07-01T10:00:00Z")]
    ds, m, _k = _view(opps)
    assert m.opportunity_count == 2 and [q.opportunity_count for q in m.quarterly.values()] == [0, 1, 1, 0]
    assert all(v == 0 for v in vm.reconcile_annual_quarterly(m).values())
    f = vm.AnalyticalFilters(quarters=(vm.NO_CLOSE_DATE,))
    assert [o.opportunity_id for o in vm.apply_filters(ds.opportunities, f)] == ["O1", "O2"]
    assert vm.filter_options(ds.opportunities).quarters[-1] == vm.NO_CLOSE_DATE
    assert calculate_data_quality(opps).missing_close_dates_count == 2


# =========================================================================== probabilities
def test_missing_probability_is_not_zero_but_a_zero_probability_is():
    opps = [_o("O1", 100_000.0, probability=50.0), _o("O2", 100_000.0, probability=0.0), _o("O3", 100_000.0, probability=None),
            _o("O4", 100_000.0, probability=-5.0)]
    weighted, calc, missing = calculate_weighted_pipeline(opps)
    assert (weighted, calc, missing) == (50_000.0, 2, 2)              # O2 contributes a real $0, O3/O4 are not calculable
    _ds1, m, kpis = _view(opps)
    assert m.weighted_pipeline == 50_000.0 and m.weighted_coverage_ratio == 0.5
    assert kpis["weighted"].status == "partial" and "50% of open opps have a probability" in kpis["weighted"].note
    assert calculate_data_quality(opps).missing_probabilities_count == 1     # only the genuinely missing one; -5 is invalid, 0 is valid


def test_all_probabilities_present_including_zero_is_complete_coverage():
    _ds1, m, kpis = _view([_o("O1", probability=0.0), _o("O2", probability=100.0)])
    assert m.weighted_coverage_ratio == 1.0 and kpis["weighted"].status == "complete"


def test_probability_is_not_applied_to_closed_or_unavailable_amounts():
    opps = [_o("O1", 100_000.0, stage="Closed Won", probability=None), _o("O2", None, probability=None)]
    assert calculate_weighted_pipeline(opps) == (0.0, 0, 0)
    assert calculate_data_quality(opps).missing_probabilities_count == 1    # only the open one is checked


# =========================================================================== mixed currencies
def _mixed():
    return [
        _o("O1", 100_000.0, probability=50.0),
        _o("O2", 50_000.0, currency="EUR", probability=50.0),                         # no verified conversion
        _o("O3", 80_000.0, currency="USD", cad=108_000.0, probability=50.0),          # verified conversion supplied
    ]


def test_unconverted_currency_is_unavailable_and_only_verified_conversions_are_summed():
    opps = _mixed()
    assert [get_opportunity_cad_amount(o, TOTAL) for o in opps] == [100_000.0, None, 108_000.0]
    ds, m, kpis = _view(opps)
    assert m.open_pipeline == 208_000.0                                # 50,000 EUR is not added, converted, or counted as 50,000 CAD
    assert m.weighted_pipeline == 104_000.0 and m.weighted_coverage_ratio == 1.0
    assert m.average_opportunity_value == 104_000.0
    assert kpis["open"].status == "partial" and "1 opportunity amount(s) unavailable" in kpis["open"].note
    dq = calculate_data_quality(opps)
    assert dq.unconverted_currencies_count == 1 and dq.missing_amounts_count == 0 and dq.collection_completeness != "complete"
    assert "non-CAD" in " ".join(dq.diagnostics_notes)


def test_mixed_currencies_make_the_collection_partial_and_the_table_names_the_currency():
    ds = _ds(_mixed())
    assert vm.collection_status(ds).code == "partial"
    df = vm.opportunity_table(ds, ds.opportunities, TOTAL).set_index("Opportunity ID")
    assert df.loc["O2", "Amount status"] == "Unavailable — no verified CAD conversion (EUR)"
    assert df.loc["O3", "Original currency"] == "USD" and df.loc["O3", "Total (CAD)"] == 108_000.0


def test_only_unconverted_amounts_is_unavailable_not_zero():
    _ds1, m, kpis = _view([_o("O1", 50_000.0, currency="EUR")])
    assert m.open_pipeline == 0.0                                      # the float total cannot hold "unknown" ...
    k = kpis["open"]
    assert k.status == "unavailable" and k.value == "Unavailable" and k.raw is None   # ... so the card must not show it


def test_a_zero_non_cad_amount_without_a_conversion_is_not_a_verified_cad_zero():
    o = _o("O1", 0.0, currency="EUR")
    assert get_opportunity_cad_amount(o, TOTAL) is None


def test_currency_gaps_are_collection_level_gaps_in_the_whole_dataset_but_not_in_other_views():
    opps = [_o("O1", 100_000.0, members=[EA]), _o("O2", 50_000.0, currency="EUR", members=[EB])]
    ds = _ds(opps)
    assert vm.collection_status(ds).code == "partial"                  # collection-level: something in the payload is incomplete
    _d, m_a, k_a = _view(opps, view=EA)
    assert m_a.open_pipeline == 100_000.0 and k_a["open"].status == "partial"   # collection partial -> every total is "known partial"


# =========================================================================== duplicate product lines
def _prod_payload(products, total=100_000.0):
    return parse([opp_row("O1", total, product_extraction_status="extracted")], [team_row("O1", names=["Alex Alpha"])], products)


def test_identical_repeated_product_line_is_counted_once():
    sec = dict(is_security=True, is_oem=False)
    opps, products, _m, meta = _prod_payload([product_row("O1", "Sec", 100_000.0, product_id="L1", **sec),
                                              product_row("O1", "Sec", 100_000.0, product_id="L1", **sec)])
    assert len(opps[0].products) == 1 and len(products) == 1
    assert meta.diagnostics["duplicate_product_lines_ignored"] == 1
    t = calculate_product_totals(opps[0])
    assert t["security_amount"] == 100_000.0 and t["reconciliation_difference"] == 0.0
    assert get_opportunity_cad_amount(opps[0], SECURITY) == 100_000.0


def test_repeated_product_line_across_snapshots_does_not_double_security():
    sec = dict(is_security=True, is_oem=False)
    rows = [opp_row("O1", 100_000.0, periods=["NQ"], product_extraction_status="extracted"),
            opp_row("O1", 100_000.0, periods=["NQ+1"], product_extraction_status="extracted")]
    opps, *_ = parse(rows, [team_row("O1", names=["Alex Alpha"])], [product_row("O1", "Sec", 100_000.0, product_id="L1", **sec)] * 2)
    assert len(opps) == 1 and len(opps[0].products) == 1
    assert get_opportunity_cad_amount(opps[0], SECURITY) <= get_opportunity_cad_amount(opps[0], TOTAL)


def test_conflicting_repeated_product_line_keeps_the_first_and_flags_the_opportunity():
    sec = dict(is_security=True, is_oem=False)
    opps, *_ = _prod_payload([product_row("O1", "Sec", 60_000.0, product_id="L1", **sec),
                              product_row("O1", "Sec", 90_000.0, product_id="L1", **sec)])
    o = opps[0]
    assert len(o.products) == 1 and o.products[0].original_amount == 60_000.0
    assert any("Conflicting duplicate product line 'L1'" in c for c in o.conflicts)
    dq = calculate_data_quality(opps)
    assert dq.conflicting_duplicate_records == 1 and dq.collection_completeness != "complete"


def test_distinct_product_lines_with_the_same_name_are_both_kept():
    sec = dict(is_security=True, is_oem=False)
    opps, *_ = _prod_payload([product_row("O1", "Sec", 40_000.0, product_id="L1", **sec),
                              product_row("O1", "Sec", 60_000.0, product_id="L2", **sec)])
    assert len(opps[0].products) == 2 and get_opportunity_cad_amount(opps[0], SECURITY) == 100_000.0


def test_same_line_id_on_different_opportunities_is_not_a_duplicate():
    rows = [opp_row("O1", 100.0, product_extraction_status="extracted"), opp_row("O2", 100.0, product_extraction_status="extracted")]
    opps, products, *_ = parse(rows, [], [product_row("O1", "P", 100.0, product_id="L1"), product_row("O2", "P", 100.0, product_id="L1")])
    assert len(products) == 2 and all(len(o.products) == 1 for o in opps)


def test_product_lines_without_a_line_id_cannot_be_deduplicated_but_the_overstatement_is_exposed():
    sec = dict(is_security=True, is_oem=False)
    opps, products, *_ = _prod_payload([product_row("O1", "Sec", 100_000.0, **sec), product_row("O1", "Sec", 100_000.0, **sec)])
    assert len(products) == 2
    t = calculate_product_totals(opps[0])
    assert t["total_opportunity_amount"] == 100_000.0 and t["security_amount"] == 200_000.0
    assert t["reconciliation_difference"] == 100_000.0                 # the mismatch with the opportunity total is visible


def test_product_line_total_that_disagrees_with_the_opportunity_amount_is_reported():
    sec = dict(is_security=True, is_oem=False)
    opps, *_ = _prod_payload([product_row("O1", "Sec", 30_000.0, product_id="L1", **sec)], total=100_000.0)
    assert calculate_product_totals(opps[0])["reconciliation_difference"] == 70_000.0


# =========================================================================== unclassified products
def test_unclassified_product_is_not_silently_security_and_marks_the_totals_partial():
    p = ProductLine("O1", "Mystery Product", 100_000.0, "CAD", 100_000.0)          # no is_security / is_oem decision
    o = _o("O1", 100_000.0, products=[p])
    t = calculate_product_totals(o)
    assert t["unclassified_line_count"] == 1 and t["completeness"] == "partial"
    assert t["security_amount"] == 0.0 and t["oem_amount"] == 0.0                   # documented: unclassified is not Security
    assert calculate_data_quality([o]).unclassified_product_lines_count == 1


def test_security_and_oem_kpis_are_partial_not_complete_when_open_products_are_unclassified():
    p = ProductLine("O1", "Mystery Product", 100_000.0, "CAD", 100_000.0)
    _ds1, m, kpis = _view([_o("O1", 100_000.0, products=[p])])
    assert m.security_pipeline == 0.0
    for key in ("security", "oem"):
        assert kpis[key].status == "partial" and "unclassified" in kpis[key].note
    assert kpis["open"].status == "complete"                                        # the Total basis is unaffected


def test_classified_products_keep_security_and_oem_kpis_complete():
    ps = [line("O1", "Sec", 60_000.0, security=True, oem=False), line("O1", "Other", 40_000.0, security=False, oem=False)]
    _ds1, _m, kpis = _view([_o("O1", 100_000.0, products=ps)])
    assert kpis["security"].status == "complete" and kpis["oem"].status == "verified_zero"


def test_unclassified_lines_are_counted_in_the_classification_review_list():
    from dashboard.classification import Classification
    o = _o("O1", 100_000.0, products=[line("O1", "Brand New Product", 100_000.0)])
    cls = Classification()
    assert cls.status("Brand New Product") == "NEW"
    rows = product_summary([o], cls)
    assert rows[0]["Status"] == "NEW" and rows[0]["Lines"] == 1


# =========================================================================== Total vs Security-only
def _sec_opps():
    return [
        _o("O1", 1_000_000.0, products=[line("O1", "Sec", 600_000.0, security=True, oem=False), line("O1", "Svc", 400_000.0, security=False, oem=False)]),
        _o("O2", 500_000.0, products=[line("O2", "Oem", 500_000.0, security=False, oem=True)]),
        _o("O3", 200_000.0, extraction="failed"),
    ]


def test_total_and_security_only_amounts_are_different_bases():
    opps = _sec_opps()
    assert [get_opportunity_cad_amount(o, TOTAL) for o in opps] == [1_000_000.0, 500_000.0, 200_000.0]
    assert [get_opportunity_cad_amount(o, SECURITY) for o in opps] == [600_000.0, 0.0, None]
    total = _scope_metrics(opps, basis=TOTAL)
    sec = _scope_metrics(opps, basis=SECURITY)
    assert total.open_pipeline == 1_700_000.0 and sec.open_pipeline == 600_000.0
    assert total.security_pipeline == sec.security_pipeline == 600_000.0              # Security pipeline is basis-independent


def test_security_amount_is_unavailable_not_zero_when_product_extraction_failed():
    _ds1, _m, kpis = _view(_sec_opps(), basis=SECURITY)
    k = kpis["security"]
    assert k.status == "partial" and "1 opportunity amount(s) unavailable" in k.note and k.raw == 600_000.0
    only_failed = [_o("O3", 200_000.0, extraction="failed")]
    assert _view(only_failed)[2]["security"].status == "unavailable"
    for status in ("pending", "failed"):
        assert get_opportunity_cad_amount(_o("O9", 1.0, extraction=status), SECURITY) is None
    assert get_opportunity_cad_amount(_o("O9", 1.0, extraction="empty"), SECURITY) == 0.0   # verified: no product lines exist


def test_cybersecurity_offering_scope_does_not_make_an_opportunity_security_revenue():
    ds = _ds(_sec_opps())
    rows = dict(vm.scope_rows(ds))
    assert rows["Observed Offering Market"] == "Cybersecurity"
    assert rows["Offering scope vs Security amounts"] == vm.SECURITY_BASIS_NOTE
    oem_only = ds.opportunities[1]
    assert get_opportunity_cad_amount(oem_only, SECURITY) == 0.0 and get_opportunity_cad_amount(oem_only, TOTAL) == 500_000.0


def test_security_and_oem_may_overlap_and_are_not_additive():
    o = _o("O1", 100_000.0, products=[line("O1", "Both", 100_000.0, security=True, oem=True)])
    t = calculate_product_totals(o)
    assert t["security_amount"] == 100_000.0 and t["oem_amount"] == 100_000.0


def test_unconverted_security_line_makes_security_unavailable_not_a_smaller_total():
    ps = [line("O1", "Sec", 40_000.0, security=True, oem=False, currency="EUR"),
          line("O1", "Other", 60_000.0, security=False, oem=False)]
    o = _o("O1", 100_000.0, products=ps)
    assert get_opportunity_cad_amount(o, SECURITY) is None
    t = calculate_product_totals(o)
    assert t["security_amount"] is None and t["unavailable_line_count"] == 1 and t["completeness"] == "partial"
    _ds1, m, kpis = _view([o])
    assert m.security_pipeline == 0.0 and kpis["security"].status == "unavailable" and kpis["security"].raw is None


def test_unconverted_non_security_line_does_not_hide_a_known_security_amount():
    ps = [line("O1", "Sec", 60_000.0, security=True, oem=False), line("O1", "Other", 40_000.0, security=False, oem=False, currency="EUR")]
    o = _o("O1", 100_000.0, products=ps)
    t = calculate_product_totals(o)
    assert t["security_amount"] == 60_000.0 and t["unavailable_line_count"] == 1
    assert t["completeness"] == "partial"


def test_unconverted_oem_line_makes_oem_unavailable():
    o = _o("O1", 100_000.0, products=[line("O1", "Oem", 100_000.0, security=False, oem=True, currency="USD")])
    assert calculate_product_totals(o)["oem_amount"] is None
    assert _view([o])[2]["oem"].status == "unavailable"


def test_missing_security_line_amount_is_unavailable_not_zero():
    ps = [ProductLine("O1", "Sec", None, "CAD", None, raw_attributes={"is_security": True, "is_oem": False})]
    o = _o("O1", 100_000.0, products=ps)
    assert get_opportunity_cad_amount(o, SECURITY) is None
    assert calculate_product_totals(o)["unavailable_line_count"] == 1


def test_product_lines_with_a_missing_amount_do_not_enter_the_reconciliation_sum():
    ps = [line("O1", "A", 60_000.0, security=True, oem=False),
          ProductLine("O1", "B", None, "CAD", None, raw_attributes={"is_security": False, "is_oem": False})]
    t = calculate_product_totals(_o("O1", 100_000.0, products=ps))
    assert t["reconciliation_difference"] == 0.0 and t["completeness"] == "partial"    # unknown difference is not asserted


def test_opportunity_without_a_total_amount_has_unavailable_total_but_known_security():
    o = _o("O1", None, products=[line("O1", "Sec", 25_000.0, security=True, oem=False)])
    t = calculate_product_totals(o)
    assert t["total_opportunity_amount"] is None and t["security_amount"] == 25_000.0


# =========================================================================== empty datasets
def test_empty_scope_gives_defined_empty_metrics_not_errors():
    m = _scope_metrics([], TargetConfig(EA, 2027, annual_quota=500_000.0, annual_pipeline_target=1_000_000.0))
    assert (m.opportunity_count, m.account_count, m.open_pipeline, m.weighted_pipeline) == (0, 0, 0.0, 0.0)
    assert m.win_rate is None and m.average_opportunity_value is None
    assert m.pipeline_target_attainment == 0.0 and m.remaining_pipeline_target_gap == 1_000_000.0 and m.pipeline_coverage == 0.0
    assert m.weighted_coverage_ratio == 1.0
    assert calculate_data_quality([]).total_discovered_opportunities == 0 and calculate_data_quality([]).collection_completeness == "complete"
    assert filter_entire_team([], [EA, EB]) == []
    assert vm.table_subtotals([], TOTAL).reconciles and vm.chart_data([], TOTAL)["stage"] == []


def _employee_dataset(opps, meta, status=STATUS_OK, **kw):
    return DashboardDataset(source="production", status=status, employees=[A, B, C], opportunities=opps, metadata=meta, plan_year=2027, **kw)


def test_verified_empty_collection_is_a_complete_verified_zero():
    opps, *_, meta = parse([], [], scope=scope_block())
    ds = _employee_dataset(opps, meta)
    status = vm.collection_status(ds)
    assert status.code == "complete" and status.is_complete and not status.totals_are_partial and not ds.has_opportunity_data
    m = vm.annual_metrics(ds, TEAM_ENTITY_ID, TOTAL)
    kpis = {k.key: k for k in vm.build_kpis(ds, TEAM_ENTITY_ID, m, vm.scope_for_view(ds, TEAM_ENTITY_ID), TOTAL, status)["primary"]}
    assert kpis["opps"].value == "0" and kpis["open"].status == "verified_zero" and kpis["open"].value == "$0"


@pytest.mark.parametrize("make, code", [
    (lambda: DashboardDataset(source="production", status=STATUS_NO_DATA, employees=[A]), "no_data"),
    (lambda: DashboardDataset(source="production", status=STATUS_ERROR, status_message="unreadable", employees=[A]), "failed"),
    (lambda: DashboardDataset(source="production", status=STATUS_SETUP_REQUIRED, status_message="setup"), "setup_required"),
    (lambda: DashboardDataset(source="production", status=STATUS_MEMBERSHIP_UNAVAILABLE, status_message="legacy", employees=[A]),
     "membership_unavailable"),
])
def test_unavailable_dataset_is_never_reported_as_a_complete_empty_result(make, code):
    status = vm.collection_status(make())
    assert status.code == code and not status.is_complete


@pytest.mark.parametrize("scope, completion, code", [
    (None, "completed", "partial"),                                                      # scope metadata not reported
    (scope_block(market="US BU"), "completed", "partial"),                               # filters mismatched
    (scope_block(quarters="omit"), "completed", "partial"),                              # filters not all observed
    (scope_block(completeness="partial"), "completed", "partial"),                       # scope collection incomplete
    (scope_block(), "partial", "partial"),
    (scope_block(), "stopped", "failed"),
    (scope_block(), "failed", "failed"),
])
def test_empty_but_unverified_or_incomplete_collection_is_not_a_verified_empty_result(scope, completion, code):
    opps, *_, meta = parse([], [], scope=scope, completion=completion)
    ds = _employee_dataset(opps, meta)
    status = vm.collection_status(ds)
    assert status.code == code and not status.is_complete
    m = vm.annual_metrics(ds, TEAM_ENTITY_ID, TOTAL)
    k = {x.key: x for x in vm.build_kpis(ds, TEAM_ENTITY_ID, m, [], TOTAL, status)["primary"]}["open"]
    assert k.status != "verified_zero" and k.status != "complete"


def test_stored_payloads_distinguish_verified_empty_from_missing_legacy_and_unreadable(write_production_employees):
    write_production_employees()
    assert load_production_dataset(2027).status == STATUS_NO_DATA                       # nothing received
    target = paths.production_payload_file()

    target.write_text(json.dumps(payload([], [], scope=scope_block())))
    ds = load_production_dataset(2027)
    assert ds.status == STATUS_OK and vm.collection_status(ds).code == "complete" and ds.opportunities == []

    target.write_text(json.dumps(payload([], [], scope=scope_block(), completion="partial")))
    assert vm.collection_status(load_production_dataset(2027)).code == "partial"

    target.write_text("[]")                                                             # legacy empty list
    assert load_production_dataset(2027).status == STATUS_MEMBERSHIP_UNAVAILABLE

    target.write_text("{not json")
    ds = load_production_dataset(2027)
    assert ds.status == STATUS_ERROR and vm.collection_status(ds).code == "failed"


def test_employee_with_no_scope_is_a_verified_zero_only_when_nothing_is_unverified():
    verified_for_b = [_o("O1", 100_000.0, members=[EB])]
    _ds1, m, kpis = _view(verified_for_b, view=EA)
    assert m.opportunity_count == 0 and kpis["opps"].value == "0" and kpis["open"].status == "verified_zero"

    unverified = Opportunity("O2", "Deal O2", "ACC", "Acme", "Pat", "Proposal", 100_000.0, close_date="2027-03-01", probability=50,
                             verification_status=MV.UNVERIFIED)
    ds, m, kpis = _view([unverified], view=EA)
    assert m.opportunity_count == 0                                                     # unverified records never join an employee
    assert vm.collection_status(ds).code == "partial" and kpis["open"].status == "partial"
    assert vm.collection_quality(ds).unverified_opportunities == 1


def test_entire_team_view_with_only_unverified_records_is_empty_but_partial():
    unverified = Opportunity("O2", "Deal O2", "ACC", "Acme", "Pat", "Proposal", 100_000.0, close_date="2027-03-01", probability=50,
                             verification_status=MV.UNVERIFIED)
    ds, m, kpis = _view([unverified], view=TEAM_ENTITY_ID)
    assert m.opportunity_count == 0 and kpis["open"].status == "partial"
    assert vm.collection_status(ds).totals_are_partial


def test_missing_scope_metadata_alone_makes_non_empty_totals_known_partial():
    ds = make_ds([_o("O1")], targets={})
    ds.metadata = CollectionMetadata(completion_status="completed", cadence_scope=None)
    m = vm.annual_metrics(ds, EA, TOTAL)
    status = vm.collection_status(ds)
    k = {x.key: x for x in vm.build_kpis(ds, EA, m, vm.scope_for_view(ds, EA), TOTAL, status)["primary"]}["open"]
    assert status.code == "partial" and k.status == "partial" and "collection is partial" in k.note


# =========================================================================== regression guards
def test_money_formatting_never_renders_unavailable_as_zero():
    assert vm.fmt_cad(None) == "N/A" and vm.fmt_pct(None) == "N/A" and vm.fmt_multiple(None) == "N/A"
    assert vm.fmt_cad(0.0) == "$0" and vm.fmt_pct(0.0) == "0.0%" and vm.fmt_multiple(0.0) == "0.00x"


def test_calculation_functions_reject_missing_targets_without_raising():
    assert calculate_pipeline_attainment(10.0, None) is None and calculate_target_gap(None, 10.0) is None
    assert calculate_pipeline_attainment(10.0, 0.0) is None


def test_sample_dataset_baseline_is_unchanged_by_unavailable_data_handling():
    from dashboard.datasets import load_sample_dataset
    ds = load_sample_dataset(2027)
    m = vm.annual_metrics(ds, TEAM_ENTITY_ID, TOTAL)
    assert m.opportunity_count > 0 and all(o.original_amount is not None for o in ds.opportunities)
    assert vm.collection_status(ds).code in ("partial", "complete")


def test_report_payload_carries_a_missing_amount_as_null_not_zero():
    from dashboard.report import row_for
    row = row_for(_o("O1", None), [EA])
    assert row["oa"] is None and row["t"] is None
    assert row_for(_o("O2", 0.0), [EA])["oa"] == 0.0


# =========================================================================== classification editor and duplicate-conflict wording (M7.2)
def test_classification_editor_total_never_counts_an_unavailable_line_as_zero():
    from dashboard.classification import Classification
    ps = [line("O1", "Mixed", 50_000.0), line("O1", "Mixed", 40_000.0, currency="EUR"),
          line("O1", "Known", 30_000.0), line("O1", "Known", 20_000.0, currency="USD", cad=27_000.0)]
    rows = {r["Product"]: r for r in product_summary([_o("O1", 100_000.0, products=ps)], Classification())}
    assert rows["Mixed"]["Total"] is None and rows["Mixed"]["Lines"] == 2     # one unconverted line: unavailable, not $50,000
    assert rows["Known"]["Total"] == 57_000.0                                # converted lines are summed normally


def test_duplicate_conflict_message_names_an_unavailable_amount_instead_of_none():
    from dashboard.association import deduplicate_opportunities
    known, missing = _o("O1", 100_000.0), _o("O1", 100_000.0)
    missing.original_amount = None
    missing.cad_amount = None
    _deduplicated, conflicts = deduplicate_opportunities([known, missing])
    assert [c["type"] for c in conflicts] == ["amount_conflict"]               # still conservatively flagged
    assert "unavailable" in conflicts[0]["message"] and "None" not in conflicts[0]["message"]
