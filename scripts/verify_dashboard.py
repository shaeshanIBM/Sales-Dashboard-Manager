#!/usr/bin/env python3
"""Milestone 4 financial-consistency verification (developer utility).

Independently re-derives the dashboard figures and compares them across every layer:

1. Dashboard view-model  vs  the Milestone 3 calculation engine (scripts/verify_metrics.py reference)
2. Annual figures        vs  the sum of Q1-Q4
3. Entire Team           vs  the deduplicated union (never the sum of employees)
4. Opportunity table subtotals vs engine pipeline / closed-won figures
5. Exported report rows  vs  the dashboard (recomputed from the serialized rows, plus node/JS when available)

Uses only the deterministic SYNTHETIC dataset, in a temporary storage directory. No network. Exit code 0 = all pass.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

_tmp = tempfile.mkdtemp(prefix="verify_dashboard_")
os.environ["SALES_DASHBOARD_DATA_DIR"] = str(Path(_tmp) / "data")
os.environ["SALES_DASHBOARD_CONFIG_DIR"] = str(Path(_tmp) / "config")

from dashboard import viewmodel as vm  # noqa: E402
from dashboard.datasets import TEAM_ENTITY_ID, load_sample_dataset  # noqa: E402
from dashboard.metrics import AmountBasis, calculate_employee_metrics, calculate_team_metrics  # noqa: E402
from dashboard.report import SCOPE_EMPLOYEE, SCOPE_TEAM, build_report_payload  # noqa: E402

# REVISED reference values (M5.1R opportunity-level membership; FY2027, Total basis, seed 42).
# Opportunities, amounts, stages, dates and products are unchanged from Milestone 4; only the verified
# Opportunity Team membership of each opportunity changed, so per-employee and team figures are re-baselined.
EXPECTED = {
    "emp_01": (15, 7, 24_760_720, 18_807_720, 0, 10_000_000),
    "emp_02": (19, 8, 15_365_280, 13_091_280, 3_604_150, 8_000_000),
    "emp_03": (27, 11, 20_524_000, 10_717_000, 10_054_450, 8_000_000),
    "emp_04": (18, 9, 13_284_000, 9_029_000, 3_981_150, 8_000_000),
    "emp_05": (16, 7, 11_062_000, 7_903_000, 4_994_150, None),
    TEAM_ENTITY_ID: (69, 21, 58_031_600, 43_693_600, 18_613_600, 40_000_000),
}
TEAM_Q = {"Q1": 15_173_000, "Q2": 20_723_600, "Q3": 14_332_000, "Q4": 7_803_000}

failures = []
checks = 0


def check(cond: bool, label: str, detail: str = "") -> None:
    global checks
    checks += 1
    if not cond:
        failures.append(f"{label} {detail}".strip())


def money(v):
    return "N/A" if v is None else f"${v:,.2f}"


def main() -> int:
    ds = load_sample_dataset()
    print("=" * 96)
    print("MILESTONE 4 FINANCIAL CONSISTENCY VERIFICATION  (synthetic data, FY2027)")
    print("=" * 96)
    print(f"Opportunities: {len(ds.opportunities)}  Accounts: {len({o.account_id for o in ds.opportunities})}  "
          f"Product lines: {sum(len(o.products) for o in ds.opportunities)}  Employees: {len(ds.employees)}")
    check(len(ds.opportunities) == 125, "dataset size")
    check(vm.collection_status(ds).code == "partial", "collection status is PARTIAL by design")

    print("\n[1] View-model vs Milestone 3 engine vs verify_metrics reference (Total basis)")
    hdr = f"{'View':<28}{'Opps':>5}{'Accts':>6}{'Open pipeline':>18}{'Qualified':>18}{'Closed-won':>16}{'Target':>16}{'Attain':>9}"
    print(hdr)
    for opt in vm.view_options(ds):
        m = vm.annual_metrics(ds, opt.view_id, AmountBasis.TOTAL)
        if opt.is_team:
            ref = calculate_team_metrics(ds.opportunities, ds.target_configs.get(opt.view_id), ds.employee_ids, plan_year=ds.plan_year)
        else:
            ref = calculate_employee_metrics(opt.view_id, opt.label, ds.opportunities, ds.target_configs.get(opt.view_id), ds.plan_year)
        exp = EXPECTED[opt.view_id]
        got = (m.opportunity_count, m.account_count, m.open_pipeline, m.qualified_pipeline, m.closed_won_value, m.annual_pipeline_target)
        check(got == exp, f"{opt.label} vs verify_metrics reference", f"{got} != {exp}")
        for f in ("open_pipeline", "qualified_pipeline", "closed_won_value", "pipeline_target_attainment", "remaining_pipeline_target_gap",
                  "pipeline_coverage", "weighted_pipeline", "win_rate"):
            check(getattr(m, f) == getattr(ref, f), f"{opt.label} {f} vs engine")
        print(f"{opt.label:<28}{m.opportunity_count:>5}{m.account_count:>6}{money(m.open_pipeline):>18}{money(m.qualified_pipeline):>18}"
              f"{money(m.closed_won_value):>16}{money(m.annual_pipeline_target):>16}{vm.fmt_pct(m.pipeline_target_attainment):>9}")

    print("\n[2] Annual vs sum of quarters (Total and Security basis, every view)")
    for basis in (AmountBasis.TOTAL, AmountBasis.SECURITY):
        for opt in vm.view_options(ds):
            rec = vm.reconcile_annual_quarterly(vm.annual_metrics(ds, opt.view_id, basis))
            check(all(v == 0 for v in rec.values()), f"annual/quarterly {opt.label} {basis.value}", str(rec))
    print("    all 12 view/basis combinations reconcile to the cent" if not failures else "    see failures")

    print("\n[3] Entire Team is the deduplicated union")
    res = vm.comparison(ds, AmountBasis.TOTAL)
    indiv = round(sum(m.open_pipeline for m in res.employee_metrics), 2)
    team = res.team_metrics
    print(f"    Sum of individual open pipelines : {money(indiv)}")
    print(f"    Deduplicated Entire Team         : {money(team.open_pipeline)}")
    print(f"    Overlap                          : {money(round(indiv - team.open_pipeline, 2))}")
    check(indiv == 84_996_000 and team.open_pipeline == 58_031_600 and round(indiv - team.open_pipeline, 2) == 26_964_400, "team overlap")
    q = {k: v.open_pipeline for k, v in team.quarterly.items()}
    print("    Team quarterly open pipeline     : " + "  ".join(f"{k} {money(v)}" for k, v in q.items()))
    check(q == TEAM_Q, "team quarterly baseline")
    check(team.annual_pipeline_target == 40_000_000 and team.pipeline_target_attainment == 145.08,
          "team attainment 145.1%", str(team.pipeline_target_attainment))
    check(round(team.pipeline_coverage, 2) == 5.8, "team coverage 5.80x", str(team.pipeline_coverage))

    print("\n[4] Opportunity-table subtotals vs engine (plan-year scope)")
    for basis in (AmountBasis.TOTAL, AmountBasis.SECURITY):
        for opt in vm.view_options(ds):
            scope = [o for o in vm.scope_for_view(ds, opt.view_id) if vm.parse_close_date_quarter(o.close_date)[0] == ds.plan_year]
            sub = vm.table_subtotals(scope, basis)
            m = vm.annual_metrics(ds, opt.view_id, basis)
            check(sub.reconciles and sub.open_amount == m.open_pipeline and sub.won_amount == m.closed_won_value,
                  f"subtotals {opt.label} {basis.value}")
    print("    subtotals reconcile with engine open / closed-won / lost / unmapped for all views and both bases")

    print("\n[5] Exported report rows vs dashboard")
    payload = build_report_payload(ds, SCOPE_TEAM, TEAM_ENTITY_ID, AmountBasis.TOTAL, vm.AnalyticalFilters(), vm.collection_status(ds))
    for opt in vm.view_options(ds):
        rows = [r for r in payload["rows"] if opt.is_team or opt.view_id in r["e"]]
        yr = [r for r in rows if r["y"] == ds.plan_year]
        open_c = sum(round(r["t"] * 100) for r in yr if r["sc"] == "open" and r["t"] is not None) / 100
        m = vm.annual_metrics(ds, opt.view_id, AmountBasis.TOTAL)
        check(len(yr) == m.opportunity_count and abs(open_c - m.open_pipeline) < 0.005, f"export rows {opt.label}")
    emp_payload = build_report_payload(ds, SCOPE_EMPLOYEE, "emp_02", AmountBasis.TOTAL, vm.AnalyticalFilters(), vm.collection_status(ds))
    check({r["id"] for r in emp_payload["rows"]} == {o.opportunity_id for o in vm.scope_for_view(ds, "emp_02")}, "employee export scope")
    check(TEAM_ENTITY_ID not in json.dumps(emp_payload) and "emp_01" not in json.dumps(emp_payload), "employee export has no other ids")
    print("    exported rows reproduce every dashboard view; employee export contains only its own scope")

    node = shutil.which("node") or ("/opt/homebrew/bin/node" if Path("/opt/homebrew/bin/node").exists() else None)
    if node:
        sys.path.insert(0, str(ROOT / "tests"))
        import test_js_parity as parity  # noqa: WPS433
        n = parity.verify_dataset(ds)
        print(f"    JavaScript (report_core.js in node) agrees with Python for {n} view x basis x filter cases")
        check(n > 30, "javascript parity case count")
    else:
        print("    node not installed: JavaScript parity NOT verified")

    print("\n" + "=" * 96)
    shutil.rmtree(_tmp, ignore_errors=True)
    if failures:
        print(f"FAILED: {len(failures)} of {checks} checks")
        for f in failures:
            print("  -", f)
        return 1
    print(f"ALL {checks} CONSISTENCY CHECKS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
