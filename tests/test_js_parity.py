"""Python <-> JavaScript calculation parity.

The standalone report aggregates with dashboard/report_core.js. These tests run that exact file in node and
compare every figure with the validated Python engine (via the dashboard view-model) for identical inputs:
all six views, both amount bases, several filter combinations, and the plan-year / quarterly / target figures.
Skipped (not silently passed) when node is not installed.
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from dashboard import viewmodel as vm
from dashboard.datasets import TEAM_ENTITY_ID, load_sample_dataset
from dashboard.metrics import AmountBasis
from dashboard.report import SCOPE_TEAM, build_report_payload
from minifix import make_ds

NODE = shutil.which("node") or ("/opt/homebrew/bin/node" if Path("/opt/homebrew/bin/node").exists() else None)
RUNNER = Path(__file__).parent / "js" / "parity_runner.js"
pytestmark = pytest.mark.skipif(NODE is None, reason="node is not installed; JavaScript parity cannot be verified")

BASES = {"tot": AmountBasis.TOTAL, "sec": AmountBasis.SECURITY}
TOL = 0.005


def close(a, b):
    if a is None or b is None:
        return a is None and b is None
    return abs(a - b) <= TOL


def filter_sets(ds, view_id):
    scope = vm.scope_for_view(ds, view_id)
    opts = vm.filter_options(scope)
    sets = {"none": vm.AnalyticalFilters()}
    if "2027 Q2" in opts.quarters:
        sets["q2"] = vm.AnalyticalFilters(quarters=("2027 Q2",))
    if "Proposal" in opts.stages:
        sets["proposal"] = vm.AnalyticalFilters(stages=("Proposal",))
        if "2027 Q1" in opts.quarters:
            sets["q1_proposal"] = vm.AnalyticalFilters(quarters=("2027 Q1",), stages=("Proposal",))
    if opts.owners:
        sets["owner"] = vm.AnalyticalFilters(owners=(opts.owners[0],))
    if opts.accounts:
        sets["account"] = vm.AnalyticalFilters(accounts=(opts.accounts[0][0],))
        sets["two_accounts"] = vm.AnalyticalFilters(accounts=tuple(k for k, _ in opts.accounts[:2]))
    return sets


def run_node(payload, cases, esc_probe=""):
    data = {"rows": payload["rows"], "teamId": payload["teamId"], "planYear": payload["meta"]["planYear"],
            "cases": cases, "escProbe": esc_probe}
    r = subprocess.run([NODE, str(RUNNER)], input=json.dumps(data), capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def build_cases(ds, payload):
    cases, expect = [], {}
    for opt in vm.view_options(ds):
        for bkey, basis in BASES.items():
            for fkey, f in filter_sets(ds, opt.view_id).items():
                key = f"{opt.view_id}|{bkey}|{fkey}"
                cases.append({"key": key, "view": opt.view_id, "basis": bkey, "target": payload["targets"][opt.view_id],
                              "filters": {"q": list(f.quarters), "c": list(f.accounts), "s": list(f.stages), "o": list(f.owners)}})
                expect[key] = (opt.view_id, basis, f)
    return cases, expect


def check_metrics(js, m, label):
    assert js["count"] == m.opportunity_count, label
    assert js["accounts"] == m.account_count, label
    assert close(js["open"], m.open_pipeline), (label, js["open"], m.open_pipeline)
    assert close(js["qualified"], m.qualified_pipeline), (label, "qualified")
    assert close(js["won"], m.closed_won_value), (label, "won")
    assert close(js["lost"], m.closed_lost_value), (label, "lost")
    assert close(js["winRate"], m.win_rate), (label, "winRate", js["winRate"], m.win_rate)


def verify_dataset(ds):
    payload = build_report_payload(ds, SCOPE_TEAM, TEAM_ENTITY_ID, AmountBasis.TOTAL, vm.AnalyticalFilters(), vm.collection_status(ds))
    cases, expect = build_cases(ds, payload)
    res = run_node(payload, cases)["results"]
    assert len(res) == len(cases) > 30
    for r in res:
        view_id, basis, f = expect[r["key"]]
        label = r["key"]
        scope = vm.scope_for_view(ds, view_id)
        assert r["scopeCount"] == len(scope), label

        # --- annual plan-year performance (unfiltered, with targets)
        a = vm.annual_metrics(ds, view_id, basis, scope)
        check_metrics(r["annual"], a, label + " annual")
        assert close(r["annual"]["target"], a.annual_pipeline_target), label
        assert close(r["annual"]["attainment"], a.pipeline_target_attainment), (label, r["annual"]["attainment"], a.pipeline_target_attainment)
        assert close(r["annual"]["gap"], a.remaining_pipeline_target_gap), label
        assert close(r["annual"]["coverage"], a.pipeline_coverage), (label, "coverage")
        assert close(r["annual"]["closedWonProxy"], a.associated_closed_won_proxy), (label, "proxy")

        # --- quarterly
        for jq, q in zip(r["quarterly"], vm.QUARTERS):
            qm = a.quarterly[q]
            assert jq["count"] == qm.opportunity_count, (label, q)
            assert close(jq["open"], qm.open_pipeline), (label, q, "open")
            assert close(jq["qualified"], qm.qualified_pipeline), (label, q, "qualified")
            assert close(jq["won"], qm.closed_won_value), (label, q, "won")
            assert close(jq["target"], qm.quarterly_pipeline_target), (label, q, "target")
            assert close(jq["attainment"], qm.pipeline_target_attainment), (label, q, "attainment")
            assert close(jq["gap"], qm.pipeline_target_gap), (label, q, "gap")

        # --- filtered selection and chart groups (a filtered subset is never compared with targets)
        fm, filtered = vm.filtered_metrics(ds, view_id, basis, f, scope)
        assert r["filteredIds"] == [o.opportunity_id for o in filtered], label
        s, missing = vm.sum_amounts(filtered, basis)
        assert close(r["sum"]["total"], s) and r["sum"]["missing"] == missing, (label, "sum")
        assert r["filtered"]["count"] == len(filtered), label
        cd = vm.chart_data(filtered, basis)
        for key, jgroup in r["groups"].items():
            js_map = {k: v for k, v in jgroup}
            py_map = dict(cd[key])
            if key == "account":
                for k, v in py_map.items():          # python keeps the top 10 only
                    assert close(js_map.get(k), v), (label, key, k)
            else:
                assert set(js_map) == set(py_map), (label, key)
                assert all(close(js_map[k], py_map[k]) for k in py_map), (label, key)

        # --- Plan to Make Plan target deals
        plan = vm.plan_to_make_plan(scope, a, ds.plan_year, basis)
        for jdeals, pq in zip(r["plan"], plan):
            assert len(jdeals) == len(pq.deals), (label, pq.quarter)
            assert close(sum(d["amount"] for d in jdeals), pq.qualified_total), (label, pq.quarter)
            assert close(sum((d["oem"] or 0) for d in jdeals), pq.oem_total), (label, pq.quarter, "oem")
            assert sorted(d["amount"] for d in jdeals) == sorted(d.amount for d in pq.deals)
    return len(res)


def test_parity_synthetic_dataset_all_views_bases_and_filters():
    n = verify_dataset(load_sample_dataset())
    assert n >= 6 * 2 * 5            # at least six views x two bases x five filter sets


def test_parity_hand_calculated_fixture():
    assert verify_dataset(make_ds()) > 20


def test_parity_with_changed_targets_and_year():
    from dashboard.target_editor import TargetFormValues, build_target_config
    ds = load_sample_dataset()
    ds.target_configs["emp_02"] = build_target_config("emp_02", 2027, TargetFormValues(
        annual_quota=3_000_000, coverage_multiplier=2.5, quarterly_pipeline_targets={"Q1": 1.0e6, "Q2": None, "Q3": 3.0e6, "Q4": None}))[0]
    ds.target_configs.pop("emp_03")
    verify_dataset(ds)
    ds.plan_year = 2026
    verify_dataset(ds)


def test_parity_unconfigured_target_stays_null_in_javascript():
    ds = load_sample_dataset()
    payload = build_report_payload(ds, SCOPE_TEAM, TEAM_ENTITY_ID, AmountBasis.TOTAL, vm.AnalyticalFilters(), vm.collection_status(ds))
    case = {"key": "k", "view": "emp_05", "basis": "tot", "target": payload["targets"]["emp_05"],
            "filters": {"q": [], "c": [], "s": [], "o": []}}
    res = run_node(payload, [case])["results"][0]
    assert res["annual"]["target"] is None and res["annual"]["attainment"] is None and res["annual"]["gap"] is None
    assert all(q["target"] is None and q["attainment"] is None for q in res["quarterly"])


def test_js_escape_matches_expected_html_escaping():
    payload = {"rows": [], "teamId": "t", "meta": {"planYear": 2027}, "targets": {}}
    out = run_node(payload, [], esc_probe="<script>alert('x')</script> & \"q\"")
    assert out["esc"] == "&lt;script&gt;alert(&#39;x&#39;)&lt;/script&gt; &amp; &quot;q&quot;"


def test_js_rounds_half_up_like_python_decimal():
    """Regression: an exact half-way percentage must round half-up in both languages.

    M5.1R re-baselined the synthetic data; the previous tie case (246.465%) no longer occurs, so the
    tie is now constructed deterministically: 15,365,280 / 54,400,000 = 28.245% exactly. A naive
    Math.round(x * 100) / 100 gives 28.24 while Decimal ROUND_HALF_UP gives 28.25.
    """
    from dashboard.target_editor import TargetFormValues, build_target_config
    ds = load_sample_dataset()
    ds.target_configs["emp_02"] = build_target_config(
        "emp_02", 2027, TargetFormValues(annual_pipeline_target=54_400_000))[0]
    payload = build_report_payload(ds, SCOPE_TEAM, TEAM_ENTITY_ID, AmountBasis.TOTAL, vm.AnalyticalFilters(), vm.collection_status(ds))
    case = {"key": "k", "view": "emp_02", "basis": "tot", "target": payload["targets"]["emp_02"],
            "filters": {"q": [], "c": [], "s": [], "o": []}}
    js = run_node(payload, [case])["results"][0]["annual"]["attainment"]
    assert js == 28.25 == vm.annual_metrics(ds, "emp_02", AmountBasis.TOTAL).pipeline_target_attainment
