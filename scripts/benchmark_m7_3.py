#!/usr/bin/env python3
"""M7.3 reproducible local performance benchmark (developer utility).

Generates deterministic, fictional, locally synthesised datasets (no ISC, no network, no real data), writes them to a
TEMPORARY storage directory, and measures each local analytics stage:

  dataset loading · deduplication · employee-view calculation · Entire Team calculation · financial aggregation ·
  representative whole-dashboard view-model preparation · report generation

Run:   .venv/bin/python scripts/benchmark_m7_3.py [--sizes 100 500 1000 5000] [--repeats 5] [--json out.json]
       [--profile 5000]        print the cProfile top functions for the heavy stages of one size
       [--render]              also time a real Streamlit AppTest render per size (slower)

Timings are wall-clock (`time.perf_counter`) medians of `--repeats` runs after one warm-up run. They are machine- and
load-dependent measurements, not guarantees; compare runs on the same machine only. The script asserts correctness of
the generated data (unique-opportunity count) but enforces no timing threshold.
"""
from __future__ import annotations

import argparse
import cProfile
import io
import json
import os
import platform
import pstats
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

_tmp = tempfile.mkdtemp(prefix="benchmark_m7_3_")
os.environ["SALES_DASHBOARD_DATA_DIR"] = str(Path(_tmp) / "data")
os.environ["SALES_DASHBOARD_CONFIG_DIR"] = str(Path(_tmp) / "config")

import m7_perf_support as perf  # noqa: E402
from dashboard import viewmodel as vm  # noqa: E402
from dashboard.datasets import TEAM_ENTITY_ID, load_production_dataset  # noqa: E402
from dashboard.metrics import AmountBasis  # noqa: E402

ROWS = [
    ("Load: total (read+parse+dedup+classify)", "load_total"),
    ("  JSON decode only", "load_json"),
    ("  parse_payload (incl. dedup)", "load_parse_payload"),
    ("Load: cached, snapshot changed (miss)", "load_cached_miss"),
    ("Load: cached, snapshot unchanged (hit)", "load_cached_hit"),
    ("Dedup: opportunity records", "dedup_opportunities"),
    ("Dedup: membership records", "dedup_memberships"),
    ("Employee view (one employee)", "employee_view_each"),
    ("Employee views (all 6 employees)", "employee_views_all"),
    ("Entire Team: scope (dedup union)", "entire_team_scope"),
    ("Entire Team: full view", "entire_team_view"),
    ("Team comparison (6 employees + team)", "team_comparison"),
    ("Financial aggregation (team, both bases)", "financial_aggregation"),
    ("Dashboard run (view + comparison)", "dashboard_run"),
    ("Dashboard run, cached dataset (repeat)", "dashboard_run_cached"),
    ("Report: team payload", "report_team_payload"),
    ("Report: team HTML render", "report_team_html"),
    ("Report: employee payload", "report_employee_payload"),
    ("Report: employee HTML render", "report_employee_html"),
]


def render_seconds(n: int) -> dict:
    """Real Streamlit script run (AppTest) for the production source: initial load, employee toggles, sort change."""
    import time

    from streamlit.testing.v1 import AppTest

    import http.server

    class _Dummy:
        def __init__(self, *a, **k):
            pass

        def serve_forever(self):
            pass

    real = http.server.HTTPServer
    http.server.HTTPServer = _Dummy
    try:
        perf.write_production_files(perf.generate_payload(n))
        at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=600)
        t0 = time.perf_counter()
        at.run()
        first = (time.perf_counter() - t0) * 1000
        assert not at.exception, [e.value for e in at.exception]
        def toggle(order):
            out = []
            for vid in order:
                t0 = time.perf_counter()
                at.radio(key="view_id").set_value(vid).run()
                out.append((time.perf_counter() - t0) * 1000)
                assert not at.exception, [e.value for e in at.exception]
            return out

        order = ("emp_p02", TEAM_ENTITY_ID, "emp_p03")
        new_views = toggle(order)                    # first visit of each view
        revisits = toggle(order)                     # the same three views again
        t0 = time.perf_counter()
        at.selectbox(key="cmp_sort").set_value("Open pipeline").run()      # a rerun that changes no data and no view
        sort_ms = (time.perf_counter() - t0) * 1000
        assert not at.exception, [e.value for e in at.exception]
        med = lambda xs: round(sorted(xs)[len(xs) // 2], 1)
        return {"first_run_ms": round(first, 1), "toggle_median_ms": med(new_views), "revisit_median_ms": med(revisits),
                "sort_change_ms": round(sort_ms, 1)}
    finally:
        http.server.HTTPServer = real


def profile(n: int, top: int = 18) -> None:
    perf.write_production_files(perf.generate_payload(n))
    ds = load_production_dataset(perf.PLAN_YEAR)
    stages = {
        "load_production_dataset": lambda: load_production_dataset(perf.PLAN_YEAR),
        "prepare_view(employee)": lambda: perf.prepare_view(ds, "emp_p02", AmountBasis.TOTAL),
        "prepare_view(team)": lambda: perf.prepare_view(ds, TEAM_ENTITY_ID, AmountBasis.TOTAL),
        "comparison": lambda: perf.prepare_comparison(ds, AmountBasis.TOTAL, "emp_p02"),
    }
    for name, fn in stages.items():
        pr = cProfile.Profile()
        pr.enable()
        fn()
        pr.disable()
        buf = io.StringIO()
        pstats.Stats(pr, stream=buf).sort_stats("cumulative").print_stats(top)
        print(f"\n--- cProfile (cumulative) {name}, {n} opportunities ---")
        print("\n".join(line for line in buf.getvalue().splitlines() if line.strip())[:6000])


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sizes", type=int, nargs="+", default=list(perf.DEFAULT_SIZES))
    ap.add_argument("--repeats", type=int, default=5)
    ap.add_argument("--json", type=Path, default=None, help="write the raw results to this JSON file")
    ap.add_argument("--profile", type=int, default=None, metavar="N", help="cProfile the heavy stages for N opportunities")
    ap.add_argument("--render", action="store_true", help="also time a real Streamlit AppTest render per size")
    args = ap.parse_args()

    try:
        if args.profile:
            profile(args.profile)
            return 0
        print("=" * 100)
        print("M7.3 LOCAL PERFORMANCE BENCHMARK  (synthetic data only; wall-clock medians in milliseconds)")
        print(f"python {platform.python_version()} · {platform.system()} {platform.machine()} · repeats={args.repeats} (+1 warm-up)")
        print("=" * 100)
        all_results = {}
        for n in args.sizes:
            r = perf.measure_dataset(n, args.repeats)
            assert r["loaded_opportunities"] == r["unique_opportunities"], (r["loaded_opportunities"], r["unique_opportunities"])
            if args.render:
                r["render"] = render_seconds(n)
            all_results[n] = r
        head = f"{'Stage (median ms)':<46}" + "".join(f"{n:>12,}" for n in args.sizes)
        print(head)
        print("-" * len(head))
        facts = [("Payload rows (before dedup)", "payload_rows"), ("Unique opportunities", "unique_opportunities"),
                 ("Accounts", "accounts"), ("Product lines", "product_lines"), ("Team-scope opportunities", "team_scope_opportunities"),
                 ("Payload bytes", "payload_bytes"), ("Team report bytes", "report_team_bytes")]
        for label, key in facts:
            print(f"{label:<46}" + "".join(f"{all_results[n].get(key, 0):>12,}" for n in args.sizes))
        print("-" * len(head))
        for label, key in ROWS:
            if all(key in all_results[n] for n in args.sizes):
                print(f"{label:<46}" + "".join(f"{all_results[n][key]['median_ms']:>12,.1f}" for n in args.sizes))
        if args.render:
            print("-" * len(head))
            for label, key in (("AppTest first run (ms)", "first_run_ms"), ("AppTest toggle to a new view, median (ms)", "toggle_median_ms"),
                               ("AppTest toggle back to a seen view, median (ms)", "revisit_median_ms"),
                               ("AppTest sort-order change, same view (ms)", "sort_change_ms")):
                print(f"{label:<46}" + "".join(f"{all_results[n]['render'][key]:>12,.0f}" for n in args.sizes))
        print("=" * 100)
        if args.json:
            args.json.write_text(json.dumps({str(k): v for k, v in all_results.items()}, indent=2))
            print(f"raw results written to {args.json}")
        return 0
    finally:
        shutil.rmtree(_tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
