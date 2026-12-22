"""M7.3 — dashboard performance and financial consistency (regression tests).

Everything here runs on locally generated, deterministic, FICTIONAL datasets (tests/m7_perf_support.py). No test asserts
a wall-clock threshold except one coarse algorithmic-scaling guard that compares two sizes of the same operation on the
same machine. Measured timings live in scripts/benchmark_m7_3.py and MILESTONE_7_HANDOFF.md, not in assertions.

Groups: generator · Entire Team union · annual/quarterly reconciliation · tables vs cards · report scope · amount basis ·
sample/production isolation · cache invalidation · Streamlit AppTest (toggles, fresh data, targets, report signature).
"""
from __future__ import annotations

import contextlib
import json
import os
import tempfile
import time
from dataclasses import replace
from functools import lru_cache
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from dashboard import datasets, paths
from dashboard import viewmodel as vm
from dashboard.association import deduplicate_opportunities, filter_by_employee, filter_entire_team
from dashboard.classification import Classification, save_classification
from dashboard.config import load_target_config, save_target_config
from dashboard.datasets import (
    STATUS_NO_DATA,
    STATUS_OK,
    TEAM_ENTITY_ID,
    clear_dataset_cache,
    dataset_signature,
    load_dataset_cached,
    load_production_dataset,
    load_sample_dataset,
)
from dashboard.metrics import AmountBasis, calculate_employee_metrics, calculate_team_metrics, get_opportunity_cad_amount
from dashboard.models import TargetConfig
from dashboard.report import SCOPE_EMPLOYEE, SCOPE_TEAM, build_report_payload, render_report_html
from m7_perf_support import (
    PLAN_YEAR,
    generate_payload,
    load_synthetic_production,
    prepare_comparison,
    prepare_view,
    write_production_files,
)
from m7_support import opportunity

APP = str(Path(__file__).resolve().parent.parent / "app.py")
SIZES = (100, 500, 1_000)
BASES = (AmountBasis.TOTAL, AmountBasis.SECURITY)
EMP_IDS = [f"emp_p0{i}" for i in range(1, 7)]
ALL_VIEWS = EMP_IDS + [TEAM_ENTITY_ID]


@pytest.fixture(autouse=True)
def _fresh_cache(no_listener):
    """Every test starts with an empty dataset cache and never binds the receiver port."""
    clear_dataset_cache()
    yield
    clear_dataset_cache()


@contextlib.contextmanager
def _scratch_storage():
    old = {k: os.environ.get(k) for k in ("SALES_DASHBOARD_DATA_DIR", "SALES_DASHBOARD_CONFIG_DIR")}
    with tempfile.TemporaryDirectory(prefix="m7_3_tests_") as tmp:
        os.environ["SALES_DASHBOARD_DATA_DIR"] = str(Path(tmp) / "data")
        os.environ["SALES_DASHBOARD_CONFIG_DIR"] = str(Path(tmp) / "config")
        for k in ("SALES_DASHBOARD_DATA_DIR", "SALES_DASHBOARD_CONFIG_DIR"):
            Path(os.environ[k]).mkdir(parents=True)
        try:
            yield
        finally:
            for k, v in old.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v


@lru_cache(maxsize=None)
def _shared(n: int):
    """A loaded dataset per size, built once for the read-only consistency checks (uncached, never mutated)."""
    with _scratch_storage():
        ds, synth = load_synthetic_production(n)
    return ds, synth


def _employee_metrics(ds, vid, basis):
    emp = next(e for e in ds.employees if e.employee_id == vid)
    return calculate_employee_metrics(vid, emp.display_name, ds.opportunities, ds.target_configs.get(vid), ds.plan_year, basis=basis)


def _metrics_for(ds, vid, basis):
    if vid == TEAM_ENTITY_ID:
        return calculate_team_metrics(ds.opportunities, ds.target_configs.get(TEAM_ENTITY_ID), ds.employee_ids, plan_year=ds.plan_year, basis=basis)
    return _employee_metrics(ds, vid, basis)


# --------------------------------------------------------------------------- the generator
def test_generator_is_deterministic_and_seed_sensitive():
    a, b = generate_payload(100), generate_payload(100)
    assert json.dumps(a.payload, sort_keys=True) == json.dumps(b.payload, sort_keys=True)
    assert json.dumps(generate_payload(100, seed=7).payload, sort_keys=True) != json.dumps(a.payload, sort_keys=True)


@pytest.mark.parametrize("n", SIZES)
def test_generated_dataset_loads_to_the_requested_unique_count_and_exercises_the_hard_cases(n):
    ds, synth = _shared(n)
    assert ds.status == STATUS_OK
    assert len(ds.opportunities) == n == synth.unique_opportunities
    assert synth.rows > n                                                       # re-emitted rows were deduplicated
    assert len({o.account_id for o in ds.opportunities}) < n                    # shared accounts
    assert len(ds.employees) == 6
    assert sum(1 for o in ds.opportunities if len(o.matched_employee_ids) > 1) > 0       # overlapping membership
    assert len({p.product_name for o in ds.opportunities for p in o.products}) >= 6      # several product lines
    assert any(o.cad_amount is None for o in ds.opportunities)                  # unavailable amounts exist and stay unavailable


def test_dataset_sizes_reach_5000_unique_opportunities():
    ds, synth = _shared(5_000)
    assert len(ds.opportunities) == 5_000 and synth.rows > 5_000


# --------------------------------------------------------------------------- Entire Team = deduplicated union
@pytest.mark.parametrize("n", SIZES + (5_000,))
def test_entire_team_scope_is_the_deduplicated_union_of_employee_scopes(n):
    ds, _ = _shared(n)
    team = vm.scope_for_view(ds, TEAM_ENTITY_ID)
    team_ids = [o.opportunity_id for o in team]
    assert len(team_ids) == len(set(team_ids))
    per_employee = {e: {o.opportunity_id for o in vm.scope_for_view(ds, e)} for e in EMP_IDS}
    assert set(team_ids) == set().union(*per_employee.values())
    assert len(team_ids) < sum(len(v) for v in per_employee.values())            # overlap exists, so a sum would double count
    assert sorted(team_ids) == sorted(o.opportunity_id for o in filter_entire_team(ds.opportunities, ds.employee_ids))


@pytest.mark.parametrize("basis", BASES)
def test_entire_team_totals_are_not_the_sum_of_employee_totals(basis):
    ds, _ = _shared(1_000)
    team = vm.annual_metrics(ds, TEAM_ENTITY_ID, basis)
    each = [vm.annual_metrics(ds, e, basis) for e in EMP_IDS]
    assert team.opportunity_count < sum(m.opportunity_count for m in each)
    assert team.open_pipeline < sum(m.open_pipeline for m in each)
    assert team.open_pipeline == _metrics_for(ds, TEAM_ENTITY_ID, basis).open_pipeline


def test_deduplication_is_idempotent_and_keeps_every_member():
    ds, _ = _shared(500)
    again, _conf = deduplicate_opportunities(list(ds.opportunities) + list(ds.opportunities))
    assert len(again) == len(ds.opportunities)
    before = {o.opportunity_id: tuple(sorted(o.matched_employee_ids)) for o in ds.opportunities}
    assert {o.opportunity_id: tuple(sorted(o.matched_employee_ids)) for o in again} == before


# --------------------------------------------------------------------------- annual vs quarterly
@pytest.mark.parametrize("n", SIZES + (5_000,))
@pytest.mark.parametrize("basis", BASES)
def test_quarterly_totals_reconcile_with_annual_totals_for_every_view(n, basis):
    ds, _ = _shared(n)
    for vid in ALL_VIEWS:
        m = vm.annual_metrics(ds, vid, basis)
        assert vm.reconcile_annual_quarterly(m) == {"opportunities": 0, "open_pipeline": 0, "qualified_pipeline": 0, "closed_won": 0}, (n, vid, basis)
        assert m.open_pipeline == pytest.approx(sum(r.open_pipeline for r in vm.quarterly_rows(m)), abs=0.011)


# --------------------------------------------------------------------------- dashboard tables vs summary cards
@pytest.mark.parametrize("n", (100, 1_000))
@pytest.mark.parametrize("basis", BASES)
def test_tables_charts_and_cards_reconcile_with_the_summary_metrics(n, basis):
    ds, _ = _shared(n)
    for vid in ALL_VIEWS:
        prep = prepare_view(ds, vid, basis)
        annual, scope = prep["annual"], prep["scope"]
        year_scope = [o for o in scope if vm.parse_close_date_quarter(o.close_date)[0] == ds.plan_year]
        sub = vm.table_subtotals(year_scope, basis)
        # financial summary cards == the table subtotals of the same plan-year scope
        assert sub.open_amount == pytest.approx(annual.open_pipeline, abs=0.011), (vid, basis)
        assert sub.won_amount == pytest.approx(annual.closed_won_value, abs=0.011)
        assert sub.count == annual.opportunity_count
        cards = {k.key: k for k in prep["kpis"]["primary"] + prep["kpis"]["secondary"]}
        assert cards["open"].raw in (None, pytest.approx(annual.open_pipeline))
        assert cards["won"].raw in (None, pytest.approx(annual.closed_won_value))
        assert cards["opps"].value == f"{annual.opportunity_count:,}"
        # the unfiltered table and its subtotals reconcile with each other and with the charts
        table, full = prep["table"], prep["subtotals"]
        assert len(table) == len(prep["filtered"]) == full.count
        assert full.reconciles
        shown = table["Amount (selected basis)"].dropna().sum()
        assert shown == pytest.approx(full.selected_total, abs=0.01 * max(1, len(table)) / 100)
        assert int(table["Amount (selected basis)"].isna().sum()) == full.unavailable_count
        by_stage = sum(v for _, v in prep["charts"]["stage"])
        assert by_stage == pytest.approx(full.selected_total, abs=0.01 * max(1, len(prep["charts"]["stage"])))


@pytest.mark.parametrize("basis", BASES)
def test_comparison_rows_equal_the_individual_views(basis):
    ds, _ = _shared(500)
    comp = prepare_comparison(ds, basis, "emp_p02")
    by_id = {r["_view_id"]: r for r in comp["rows"]}
    assert set(by_id) == set(ALL_VIEWS)
    for vid in ALL_VIEWS:
        m = vm.annual_metrics(ds, vid, basis)
        assert by_id[vid]["Opportunities"] == m.opportunity_count
        assert by_id[vid]["Open pipeline"] == vm.fmt_cad(m.open_pipeline)
        assert by_id[vid]["Qualified pipeline"] == vm.fmt_cad(m.qualified_pipeline)
        assert by_id[vid]["Associated closed-won"] == vm.fmt_cad(m.closed_won_value)


def test_filtered_view_never_applies_targets_and_unfiltered_equals_all_year_scope():
    ds, _ = _shared(500)
    scope = vm.scope_for_view(ds, "emp_p03")
    fm, filtered = vm.filtered_metrics(ds, "emp_p03", AmountBasis.TOTAL, vm.AnalyticalFilters(), scope)
    assert len(filtered) == len(scope) and fm.annual_pipeline_target is None


# --------------------------------------------------------------------------- exported reports reproduce their scope
@pytest.mark.parametrize("basis", BASES)
def test_employee_report_contains_exactly_that_employees_dashboard_scope(basis):
    ds, _ = _shared(500)
    filters = vm.AnalyticalFilters(stages=("Qualification",))
    collection = vm.collection_status(ds)
    for vid in ("emp_p01", "emp_p04"):
        payload = build_report_payload(ds, SCOPE_EMPLOYEE, vid, basis, filters, collection, generated="TEST")
        scope = vm.scope_for_view(ds, vid)
        assert [r["id"] for r in payload["rows"]] == [o.opportunity_id for o in scope]
        assert all(r["e"] == [vid] for r in payload["rows"])
        assert [v["id"] for v in payload["views"]] == [vid] and list(payload["targets"]) == [vid]
        assert payload["init"]["b"] == ("sec" if basis == AmountBasis.SECURITY else "tot")
        assert payload["init"]["s"] == ["Qualification"]
        dumped = json.dumps(payload)
        assert not any(other in dumped for other in EMP_IDS if other != vid)
        assert TEAM_ENTITY_ID not in dumped
        _rows_reproduce_dashboard_figures(ds, payload, vid, basis)


@pytest.mark.parametrize("basis", BASES)
def test_team_report_contains_the_deduplicated_team_scope_and_every_view(basis):
    ds, _ = _shared(500)
    payload = build_report_payload(ds, SCOPE_TEAM, "emp_p02", basis, vm.AnalyticalFilters(), vm.collection_status(ds), generated="TEST")
    ids = [r["id"] for r in payload["rows"]]
    assert ids == [o.opportunity_id for o in vm.scope_for_view(ds, TEAM_ENTITY_ID)] and len(ids) == len(set(ids))
    assert {v["id"] for v in payload["views"]} == set(ALL_VIEWS) == set(payload["targets"])
    assert payload["initialView"] == "emp_p02"
    for vid in ALL_VIEWS:
        member_rows = [r for r in payload["rows"] if vid == TEAM_ENTITY_ID or vid in r["e"]]
        assert len(member_rows) == len(vm.scope_for_view(ds, vid))
        _rows_reproduce_dashboard_figures(ds, payload, vid, basis)


def _rows_reproduce_dashboard_figures(ds, payload, vid, basis):
    """Recompute the plan-year open pipeline and closed-won from the exported rows (what the report's script shows)."""
    key = "sec" if basis == AmountBasis.SECURITY else "t"
    rows = [r for r in payload["rows"] if vid == TEAM_ENTITY_ID or vid in r["e"]]
    metrics = vm.annual_metrics(ds, vid, basis)
    year_rows = [r for r in rows if r["y"] == ds.plan_year]
    open_total = round(sum(r[key] for r in year_rows if r["sc"] == "open" and r[key] is not None), 2)
    won_total = round(sum(r[key] for r in year_rows if r["sc"] == "won" and r[key] is not None), 2)
    assert open_total == pytest.approx(metrics.open_pipeline, abs=0.011), (vid, basis)
    assert won_total == pytest.approx(metrics.closed_won_value, abs=0.011), (vid, basis)
    assert len(year_rows) == metrics.opportunity_count


def test_report_rows_use_the_same_amounts_as_the_dashboard_table():
    ds, _ = _shared(100)
    payload = build_report_payload(ds, SCOPE_TEAM, TEAM_ENTITY_ID, AmountBasis.TOTAL, vm.AnalyticalFilters(), vm.collection_status(ds), generated="T")
    by_id = {o.opportunity_id: o for o in ds.opportunities}
    for r in payload["rows"]:
        assert r["t"] == get_opportunity_cad_amount(by_id[r["id"]], AmountBasis.TOTAL)
        assert r["sec"] == get_opportunity_cad_amount(by_id[r["id"]], AmountBasis.SECURITY)
    html = render_report_html(payload)
    assert "CONFIDENTIAL" in html


# --------------------------------------------------------------------------- amount basis
def test_amount_basis_changes_every_derived_value_consistently_and_never_mixes_results():
    ds, _ = _shared(500)
    cached, _ = _cached_pair(500)
    for vid in ALL_VIEWS:
        tot, sec = vm.annual_metrics(cached, vid, AmountBasis.TOTAL), vm.annual_metrics(cached, vid, AmountBasis.SECURITY)
        assert tot.open_pipeline != sec.open_pipeline
        assert tot.open_pipeline == pytest.approx(vm.annual_metrics(ds, vid, AmountBasis.TOTAL).open_pipeline)
        assert sec.open_pipeline == pytest.approx(vm.annual_metrics(ds, vid, AmountBasis.SECURITY).open_pipeline)
        assert tot.opportunity_count == sec.opportunity_count                         # scope never depends on the basis
    ct, cs = vm.comparison(cached, AmountBasis.TOTAL), vm.comparison(cached, AmountBasis.SECURITY)
    assert ct.team_metrics.open_pipeline != cs.team_metrics.open_pipeline
    assert cs.team_metrics.open_pipeline == pytest.approx(vm.annual_metrics(ds, TEAM_ENTITY_ID, AmountBasis.SECURITY).open_pipeline)
    kt = {k.key: k for k in vm.build_kpis(cached, "emp_p01", vm.annual_metrics(cached, "emp_p01", AmountBasis.TOTAL),
                                           vm.scope_for_view(cached, "emp_p01"), AmountBasis.TOTAL, vm.collection_status(cached))["primary"]}
    ks = {k.key: k for k in vm.build_kpis(cached, "emp_p01", vm.annual_metrics(cached, "emp_p01", AmountBasis.SECURITY),
                                           vm.scope_for_view(cached, "emp_p01"), AmountBasis.SECURITY, vm.collection_status(cached))["primary"]}
    assert "Total opportunity" in kt["open"].note and "Security-only" in ks["open"].note and kt["open"].value != ks["open"].value


def _cached_pair(n):
    """A cached (memoising) dataset and its payload, written to the test's isolated storage."""
    synth = generate_payload(n)
    write_production_files(synth)
    return load_dataset_cached("production", PLAN_YEAR), synth


# --------------------------------------------------------------------------- sample and production isolation
def test_sample_and_production_datasets_are_never_mixed_or_shared():
    sample_a, sample_b = load_dataset_cached("sample", PLAN_YEAR), load_dataset_cached("sample", PLAN_YEAR)
    assert sample_a.is_sample and sample_a is not sample_b and not sample_a.is_cached and sample_a.content_key is None
    prod_empty = load_dataset_cached("production", PLAN_YEAR)                       # nothing configured/received
    assert not prod_empty.is_sample and not prod_empty.opportunities and prod_empty.status != STATUS_OK
    prod, _ = _cached_pair(100)
    assert not prod.is_sample and prod.source == "production" and len(prod.opportunities) == 100
    assert not {o.opportunity_id for o in sample_a.opportunities} & {o.opportunity_id for o in prod.opportunities}
    assert dataset_signature(sample_a) != dataset_signature(prod)


def test_sample_overrides_never_change_or_invalidate_production():
    prod, _ = _cached_pair(100)
    before_key, before_open = prod.content_key, vm.annual_metrics(prod, TEAM_ENTITY_ID, AmountBasis.TOTAL).open_pipeline
    save_classification(paths.sample_classification_file(), Classification())
    save_target_config(paths.sample_targets_file(), {"emp_01": TargetConfig(entity_id="emp_01", target_year=PLAN_YEAR, annual_pipeline_target=1.0)}, PLAN_YEAR)
    again = load_dataset_cached("production", PLAN_YEAR)
    assert again is prod and again.content_key == before_key and datasets.cache_stats["hits"] >= 1
    assert vm.annual_metrics(again, TEAM_ENTITY_ID, AmountBasis.TOTAL).open_pipeline == before_open
    assert not again.target_configs.get("emp_01") and not again.is_sample


def test_production_never_falls_back_to_sample_data_when_the_snapshot_is_removed():
    prod, _ = _cached_pair(100)
    paths.production_payload_file().unlink()
    gone = load_dataset_cached("production", PLAN_YEAR)
    assert gone.status == STATUS_NO_DATA and gone.opportunities == [] and not gone.is_sample and gone is not prod
    assert len(prod.opportunities) == 100                                              # the earlier dataset object is untouched


# --------------------------------------------------------------------------- cache hits and invalidation
def test_unchanged_inputs_are_a_cache_hit_returning_the_same_dataset_and_loading_once(monkeypatch):
    real = datasets.parse_payload
    calls = []
    monkeypatch.setattr(datasets, "parse_payload", lambda *a, **k: calls.append(1) or real(*a, **k))
    write_production_files(generate_payload(100))
    first = load_dataset_cached("production", PLAN_YEAR)
    for _ in range(4):
        assert load_dataset_cached("production", PLAN_YEAR) is first
    assert len(calls) == 1 and datasets.cache_stats["misses"] == 1 and datasets.cache_stats["hits"] == 4


def test_uncached_loads_always_rebuild():
    write_production_files(generate_payload(100))
    a, b = load_production_dataset(PLAN_YEAR), load_production_dataset(PLAN_YEAR)
    assert a is not b and not a.is_cached and a.content_key is None


def test_changed_snapshot_content_invalidates_even_with_identical_size_and_modified_time():
    prod, _ = _cached_pair(100)
    path = paths.production_payload_file()
    stat = path.stat()
    old_id = prod.opportunities[7].opportunity_id
    text = path.read_text()
    new_text = text.replace(f'"{old_id}"', '"' + "Z" * len(old_id) + '"')
    assert new_text != text and len(new_text) == len(text)
    path.write_text(new_text)
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))
    fresh = load_dataset_cached("production", PLAN_YEAR)
    assert fresh is not prod and "Z" * len(old_id) in {o.opportunity_id for o in fresh.opportunities}
    assert old_id not in {o.opportunity_id for o in fresh.opportunities}
    assert dataset_signature(fresh) != dataset_signature(prod)


def test_changed_employee_configuration_classification_targets_and_plan_year_each_invalidate():
    prod, synth = _cached_pair(100)
    key = prod.content_key
    # classification
    path = paths.production_classification_file()
    path.write_text(json.dumps({"security": [], "not_security": [], "oem": [], "not_oem": []}))
    c = load_dataset_cached("production", PLAN_YEAR)
    assert c is not prod and c.content_key != key
    assert vm.annual_metrics(c, TEAM_ENTITY_ID, AmountBasis.SECURITY).open_pipeline != vm.annual_metrics(prod, TEAM_ENTITY_ID, AmountBasis.SECURITY).open_pipeline
    # targets
    cfgs = load_target_config(paths.production_targets_file(), year=PLAN_YEAR)
    cfgs["emp_p01"] = TargetConfig(entity_id="emp_p01", target_year=PLAN_YEAR, annual_quota=1.0, annual_pipeline_target=123_456.0)
    save_target_config(paths.production_targets_file(), cfgs, PLAN_YEAR)
    t = load_dataset_cached("production", PLAN_YEAR)
    assert t is not c and t.target_configs["emp_p01"].annual_pipeline_target == 123_456.0
    assert vm.annual_metrics(t, "emp_p01", AmountBasis.TOTAL).annual_pipeline_target == 123_456.0
    assert vm.annual_metrics(c, "emp_p01", AmountBasis.TOTAL).annual_pipeline_target != 123_456.0
    # employee configuration
    emp_text = paths.production_employees_file().read_text()
    paths.production_employees_file().write_text(emp_text.replace("Avery Quill", "Avery Quilx"))
    e = load_dataset_cached("production", PLAN_YEAR)
    assert e is not t and e.content_key != t.content_key and e.employees[1].display_name == "Avery Quilx"
    # plan year
    y = load_dataset_cached("production", PLAN_YEAR + 1)
    assert y is not e and y.plan_year == PLAN_YEAR + 1 and vm.annual_metrics(y, TEAM_ENTITY_ID, AmountBasis.TOTAL).opportunity_count != \
        vm.annual_metrics(e, TEAM_ENTITY_ID, AmountBasis.TOTAL).opportunity_count


def test_time_dependent_status_is_refreshed_on_every_cache_hit(monkeypatch):
    prod, _ = _cached_pair(100)
    assert prod.last_refresh_failure is None
    monkeypatch.setattr(datasets, "_last_refresh_failure", lambda: {"at": "2027-01-01 00:00", "outcome": "rejected", "reason": "test reason"})
    monkeypatch.setattr(datasets, "_stale_reasons", lambda payload, collected_at, now=None: ["Test staleness."])
    hit = load_dataset_cached("production", PLAN_YEAR)
    assert hit is prod and hit.last_refresh_failure["reason"] == "test reason" and hit.stale_reasons == ["Test staleness."]
    assert any("Latest refresh failed" in text for _lvl, text in vm.refresh_notices(hit))
    monkeypatch.setattr(datasets, "_last_refresh_failure", lambda: None)
    monkeypatch.setattr(datasets, "_stale_reasons", lambda payload, collected_at, now=None: [])
    again = load_dataset_cached("production", PLAN_YEAR)
    assert again is prod and again.last_refresh_failure is None and again.stale_reasons == [] and vm.refresh_notices(again) == []


def test_lru_cache_is_bounded():
    for seed in range(datasets._CACHE_MAX_ENTRIES + 3):
        write_production_files(generate_payload(100, seed=seed + 1))
        load_dataset_cached("production", PLAN_YEAR)
    assert len(datasets._cache) == datasets._CACHE_MAX_ENTRIES


# --------------------------------------------------------------------------- derived-value memo
def test_memoised_values_are_computed_once_and_equal_the_uncached_results(monkeypatch):
    prod, _ = _cached_pair(500)
    real = vm.calculate_team_comparison
    calls = []
    monkeypatch.setattr(vm, "calculate_team_comparison", lambda **k: calls.append(k["basis"]) or real(**k))
    for _ in range(3):
        vm.comparison(prod, AmountBasis.TOTAL)
    vm.comparison(prod, AmountBasis.SECURITY)
    vm.comparison(prod, AmountBasis.SECURITY)
    assert calls == [AmountBasis.TOTAL, AmountBasis.SECURITY]
    plain = replace(prod)                                                              # a copy never shares the memo
    assert not plain.is_cached and plain.derived is prod.derived
    for basis in BASES:
        memo, direct = vm.comparison(prod, basis), vm.comparison(plain, basis)
        assert memo is not direct and memo == direct
        for vid in ALL_VIEWS:
            assert vm.annual_metrics(prod, vid, basis) == vm.annual_metrics(plain, vid, basis)
        assert vm.collection_quality(prod) == vm.collection_quality(plain)
        assert vm.scoped_quality(prod, "emp_p02", vm.scope_for_view(prod, "emp_p02")) == \
            vm.scoped_quality(plain, "emp_p02", vm.scope_for_view(plain, "emp_p02"))


def test_replacing_a_field_of_a_cached_dataset_bypasses_stale_memoised_values():
    prod, _ = _cached_pair(100)
    with_targets = vm.annual_metrics(prod, "emp_p01", AmountBasis.TOTAL)
    assert with_targets.annual_pipeline_target is not None
    prod.target_configs = {}                                                          # a different object: new state token
    assert vm.annual_metrics(prod, "emp_p01", AmountBasis.TOTAL).annual_pipeline_target is None
    assert vm.comparison(prod, AmountBasis.TOTAL).team_metrics.annual_pipeline_target is None
    prod.plan_year = PLAN_YEAR + 1
    assert vm.annual_metrics(prod, "emp_p01", AmountBasis.TOTAL).opportunity_count != with_targets.opportunity_count


def test_a_caller_supplied_scope_is_never_answered_from_the_memo():
    prod, _ = _cached_pair(100)
    full = vm.annual_metrics(prod, "emp_p02", AmountBasis.TOTAL)
    own = vm.scope_for_view(prod, "emp_p02")
    half = vm.annual_metrics(prod, "emp_p02", AmountBasis.TOTAL, own[: len(own) // 2])
    assert half.opportunity_count < full.opportunity_count
    assert vm.annual_metrics(prod, "emp_p02", AmountBasis.TOTAL) is full


# --------------------------------------------------------------------------- coarse algorithmic guard
def _best_of(fn, runs=5):
    best = float("inf")
    for _ in range(runs):
        t0 = time.perf_counter()
        fn()
        best = min(best, time.perf_counter() - t0)
    return best


def test_filter_options_scales_roughly_linearly_with_the_number_of_accounts():
    """Regression guard for the former quadratic duplicate-name count (4x the accounts took ~15x the time).

    A ratio of two timings on the same machine and the same run, with a deliberately wide margin; no absolute limit.
    """
    def build(n):
        opps = [opportunity(f"O{i}", members=["e"], account=f"A{i}") for i in range(n)]
        for o in opps:
            o.account_name = f"Name {o.account_id}"
        return opps

    small, large = build(3_000), build(12_000)
    t_small = _best_of(lambda: vm.filter_options(small))
    t_large = _best_of(lambda: vm.filter_options(large))
    assert len(vm.filter_options(large).accounts) == 12_000
    assert t_large / max(t_small, 1e-6) < 12, (t_small, t_large)


# --------------------------------------------------------------------------- Streamlit AppTest: no stale metrics
def _app() -> AppTest:
    return AppTest.from_file(APP, default_timeout=180)


def _kpi_html(at) -> str:
    return "\n".join(m.value for m in at.markdown if "kpi" in m.value)


def _select(at, vid):
    at.radio(key="view_id").set_value(vid).run()
    assert not at.exception, [e.value for e in at.exception]
    return at


def _expected_tokens(ds, vid, basis):
    m = _metrics_for(ds, vid, basis)
    return [f"{m.opportunity_count:,}", vm.fmt_cad(m.open_pipeline), vm.fmt_cad(m.qualified_pipeline), vm.fmt_cad(m.closed_won_value)]


def test_employee_toggles_show_each_views_own_figures_and_never_stale_ones():
    ds, _ = load_synthetic_production(1_000)
    at = _app().run()
    assert not at.exception, [e.value for e in at.exception]
    previous = None
    order = EMP_IDS[1:4] + [TEAM_ENTITY_ID] + EMP_IDS[:1] + EMP_IDS[1:4]            # forward, to the team, and back again
    for vid in order:
        _select(at, vid)
        html = _kpi_html(at)
        for token in _expected_tokens(ds, vid, AmountBasis.TOTAL):
            assert token in html, (vid, token)
        assert html != previous
        previous = html
    assert datasets.cache_stats["misses"] == 1                                         # one load; later toggles reuse it


def test_amount_basis_switch_updates_cards_for_every_view_and_switching_back_restores_them():
    ds, _ = load_synthetic_production(500)
    at = _app().run()
    for vid in (EMP_IDS[2], TEAM_ENTITY_ID):
        _select(at, vid)
        total_html = _kpi_html(at)
        at.sidebar.radio(key="basis").set_value("Security only").run()
        assert not at.exception
        html = _kpi_html(at)
        sec = _metrics_for(ds, vid, AmountBasis.SECURITY)
        assert vm.fmt_cad(sec.open_pipeline) in html and "Security-only" in html and html != total_html
        at.sidebar.radio(key="basis").set_value("Total opportunity").run()
        assert _kpi_html(at) == total_html


def test_a_replaced_snapshot_is_shown_on_the_next_run_without_a_restart():
    load_synthetic_production(500)
    at = _app().run()
    _select(at, "emp_p02")
    before = _kpi_html(at)
    write_production_files(generate_payload(300, seed=99))
    at.run()
    assert not at.exception
    fresh = load_production_dataset(PLAN_YEAR)
    html = _kpi_html(at)
    assert html != before
    for token in _expected_tokens(fresh, "emp_p02", AmountBasis.TOTAL):
        assert token in html


def test_saved_targets_are_reflected_immediately_in_the_cards_and_the_comparison():
    write_production_files(generate_payload(300), with_targets=False)
    at = _app().run()
    _select(at, "emp_p02")
    assert "Not configured" in _kpi_html(at)
    at.selectbox(key="tgt_entity").set_value("emp_p02").run()
    at.number_input(key=f"tgt_production_emp_p02_{PLAN_YEAR}_pipe").set_value(99_000_000.0)
    next(b for b in at.button if b.label == "Save targets").click().run()
    assert not at.exception, [e.value for e in at.exception]
    assert "$99,000,000" in _kpi_html(at)
    assert load_target_config(paths.production_targets_file(), year=PLAN_YEAR)["emp_p02"].annual_pipeline_target == 99_000_000
    assert not paths.sample_targets_file().exists()


@pytest.mark.parametrize("mutation", ["snapshot", "classification", "targets"])
def test_a_prepared_report_is_withdrawn_when_its_data_scope_or_configuration_changes(mutation):
    write_production_files(generate_payload(300))
    at = _app().run()
    _select(at, "emp_p02")
    next(b for b in at.button if b.key == "prepare_report").click().run()
    assert "SAMPLE" not in at.session_state["report"]["name"]
    sig = at.session_state["report"]["sig"]
    at.run()
    assert "The selection changed since the last report was prepared" not in "\n".join(c.value for c in at.caption)   # unchanged = offered
    if mutation == "snapshot":
        write_production_files(generate_payload(300, seed=5))
    elif mutation == "classification":
        paths.production_classification_file().write_text(json.dumps({"security": [], "not_security": [], "oem": [], "not_oem": []}))
    else:
        cfgs = load_target_config(paths.production_targets_file(), year=PLAN_YEAR)
        cfgs["emp_p02"] = TargetConfig(entity_id="emp_p02", target_year=PLAN_YEAR, annual_quota=1.0, annual_pipeline_target=7_000_000.0)
        save_target_config(paths.production_targets_file(), cfgs, PLAN_YEAR)
    at.run()
    assert not at.exception
    assert "The selection changed since the last report was prepared" in "\n".join(c.value for c in at.caption)
    assert at.session_state["report"]["sig"] == sig                                   # the old report is kept but not offered
    assert not any(d.label.startswith("Download report") for d in getattr(at, "download_button", []))


def test_report_basis_and_scope_changes_withdraw_the_prepared_report():
    write_production_files(generate_payload(300))
    at = _app().run()
    _select(at, "emp_p02")
    next(b for b in at.button if b.key == "prepare_report").click().run()
    at.sidebar.radio(key="basis").set_value("Security only").run()
    assert "The selection changed since the last report was prepared" in "\n".join(c.value for c in at.caption)
    next(b for b in at.button if b.key == "prepare_report").click().run()
    rep = at.session_state["report"]
    assert '"b":"sec"' in rep["html"]
