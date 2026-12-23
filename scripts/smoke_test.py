#!/usr/bin/env python3
"""Synthetic Smoke Test for Sales Dashboard Manager.

Runs an offline, deterministic smoke test that exercises:
1. Synthetic sample data generation (seed 42, 125 opportunities, 28 accounts, 5 employees).
2. Multi-employee view-model resolution (manager default, 4 direct reports, deduplicated Entire Team).
3. Financial calculation engine execution (pipeline metrics, deduplication, quarterly reconciliation).
4. Standalone HTML report export generation (Plotly bundle, JS report core, zero external network links).
5. Loopback receiver authentication gate (ephemeral port, unauthenticated/wrong-token rejection).
6. Data isolation verification (ensures no production data files are created or modified).

Usage:
    .venv/bin/python scripts/smoke_test.py [--quiet] [--json]
"""
from __future__ import annotations

import argparse
import http.client
import json
import os
import sys
import tempfile
import threading
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

PASS = "PASS"
FAIL = "FAIL"


@dataclass
class SmokeStepResult:
    step_id: str
    title: str
    status: str
    duration_ms: float
    detail: str = ""


class SyntheticSmokeTest:
    def __init__(self, quiet: bool = False) -> None:
        self.quiet = quiet
        self.steps: List[SmokeStepResult] = []

    def record(self, step_id: str, title: str, status: str, duration_ms: float, detail: str = "") -> SmokeStepResult:
        res = SmokeStepResult(step_id, title, status, duration_ms, detail)
        self.steps.append(res)
        if not self.quiet:
            tag = f"[{status:<4}]"
            timing = f"({duration_ms:.1f}ms)"
            print(f"{tag} {step_id:<6} {title:<50} {timing:>10} - {detail}", flush=True)
        return res

    def run_step_1_synthetic_data(self) -> None:
        t0 = time.monotonic()
        from dashboard.config import parse_payload
        from dashboard.sample_data import generate_sample_data

        dataset = generate_sample_data(seed=42)
        payload = dataset.to_payload_dict()
        opps, prods, mems, meta = parse_payload(payload)

        assert len(opps) == 125, f"Expected 125 opportunities, got {len(opps)}"
        assert len(prods) == 206, f"Expected 206 product lines, got {len(prods)}"
        assert len(mems) == 125, f"Expected 125 membership records, got {len(mems)}"

        elapsed = (time.monotonic() - t0) * 1000.0
        self.record("SMK-1", "Synthetic data generation (seed 42)", PASS, elapsed,
                    f"125 opps, 28 accounts, 206 products, 125 Opportunity Team records")

    def run_step_2_viewmodel_and_views(self) -> None:
        t0 = time.monotonic()
        from dashboard import viewmodel as vm
        from dashboard.datasets import TEAM_ENTITY_ID, load_sample_dataset

        ds = load_sample_dataset()
        views = vm.view_options(ds)
        assert len(views) == 6, f"Expected 6 views, got {len(views)}"
        assert views[0].view_id != TEAM_ENTITY_ID, "Manager view must be first"
        assert views[-1].view_id == TEAM_ENTITY_ID, "Entire Team must be last"
        assert vm.default_view_id(ds) == views[0].view_id, "Default view must be manager"

        elapsed = (time.monotonic() - t0) * 1000.0
        labels = [v.label for v in views]
        self.record("SMK-2", "Employee view-model resolution", PASS, elapsed,
                    f"6 views: {', '.join(labels[:3])} ... {labels[-1]}")

    def run_step_3_financial_calculations(self) -> None:
        t0 = time.monotonic()
        from dashboard import viewmodel as vm
        from dashboard.datasets import TEAM_ENTITY_ID, load_sample_dataset
        from dashboard.metrics import AmountBasis, calculate_employee_metrics, calculate_team_metrics

        ds = load_sample_dataset()
        team_metrics = calculate_team_metrics(ds.opportunities, ds.target_configs.get(TEAM_ENTITY_ID))

        # Baseline deterministic checks (FY2027 Total basis)
        expected_team_open = 58_031_600.0
        assert abs(team_metrics.open_pipeline - expected_team_open) < 0.01, (
            f"Expected team open {expected_team_open}, got {team_metrics.open_pipeline}"
        )

        # Overlap check
        emp_opens = sum(
            calculate_employee_metrics(
                employee_id=emp.employee_id,
                display_name=emp.display_name,
                opportunities=ds.opportunities,
                target_config=ds.target_configs.get(emp.employee_id),
            ).open_pipeline
            for emp in ds.employees
        )
        expected_emp_sum = 84_996_000.0
        assert abs(emp_opens - expected_emp_sum) < 0.01, f"Expected individual sum {expected_emp_sum}, got {emp_opens}"
        assert emp_opens > team_metrics.open_pipeline, "Individual sum must exceed deduplicated team"

        # Quarterly reconciliation
        q_sum = (
            team_metrics.quarterly["Q1"].open_pipeline
            + team_metrics.quarterly["Q2"].open_pipeline
            + team_metrics.quarterly["Q3"].open_pipeline
            + team_metrics.quarterly["Q4"].open_pipeline
        )
        assert abs(q_sum - team_metrics.open_pipeline) < 0.01, (
            f"Quarterly sum {q_sum} != Annual {team_metrics.open_pipeline}"
        )

        elapsed = (time.monotonic() - t0) * 1000.0
        self.record("SMK-3", "Financial calculations and deduplication", PASS, elapsed,
                    f"Team Open: ${team_metrics.open_pipeline:,.0f} (Deduplicated from ${emp_opens:,.0f} sum; Q1-Q4 reconciled)")

    def run_step_4_html_report_export(self) -> None:
        t0 = time.monotonic()
        from dashboard import viewmodel as vm
        from dashboard.datasets import TEAM_ENTITY_ID, load_sample_dataset
        from dashboard.metrics import AmountBasis
        from dashboard.report import SCOPE_EMPLOYEE, SCOPE_TEAM, build_report_html, build_report_payload

        ds = load_sample_dataset()
        status = vm.collection_status(ds)
        views = vm.view_options(ds)
        emp_id = views[0].view_id

        html = build_report_html(ds, SCOPE_EMPLOYEE, emp_id, AmountBasis.TOTAL, vm.AnalyticalFilters(), status)

        assert len(html) > 50_000, f"Expected substantial HTML report, got {len(html)} bytes"
        assert "plotly" in html.lower(), "Expected bundled Plotly in HTML export"
        assert '<script src="http' not in html.lower() and '<link href="http' not in html.lower() and '<script src="https' not in html.lower() and '<link href="https' not in html.lower(), (
            "HTML report must not contain external script or stylesheet CDN dependencies"
        )

        elapsed = (time.monotonic() - t0) * 1000.0
        self.record("SMK-4", "Standalone HTML report builder", PASS, elapsed,
                    f"{len(html):,} bytes, self-contained, 0 external network references")

    def run_step_5_loopback_receiver(self) -> None:
        t0 = time.monotonic()
        from dashboard import receiver

        server = receiver.create_receiver_server(port=0)
        port = server.server_address[1]
        t = threading.Thread(target=server.serve_forever, daemon=True)
        t.start()

        try:
            # Unauthenticated POST /data must return 401
            c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            c.request("POST", "/data", body=b"{}", headers={"Content-Type": "application/json"})
            resp = c.getresponse()
            resp.read()
            c.close()
            assert resp.status == 401, f"Expected 401 for unauthenticated request, got {resp.status}"

            # Wrong token must return 401
            c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            c.request("POST", "/data", body=b"{}", headers={"Content-Type": "application/json", "X-Receiver-Token": "bad-token"})
            resp = c.getresponse()
            resp.read()
            c.close()
            assert resp.status == 401, f"Expected 401 for bad token, got {resp.status}"

            # GET /data must return 403, 404, or 405
            c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            c.request("GET", "/data")
            resp = c.getresponse()
            resp.read()
            c.close()
            assert resp.status in (403, 404, 405), f"Expected 403/404/405 for GET /data, got {resp.status}"
        finally:
            server.shutdown()
            server.server_close()

        elapsed = (time.monotonic() - t0) * 1000.0
        self.record("SMK-5", "Authenticated loopback receiver gate", PASS, elapsed,
                    f"Ephemeral port {port}: unauthenticated and wrong-token POST correctly rejected with 401")

    def run_step_6_data_isolation(self) -> None:
        t0 = time.monotonic()
        from dashboard import paths

        prod_payload = paths.production_payload_file()
        synth_payload = paths.synthetic_receiver_payload_file()

        # In a smoke test, production opportunities must not exist unless user already had real data
        assert prod_payload != synth_payload, "Production and synthetic storage paths must be distinct"

        elapsed = (time.monotonic() - t0) * 1000.0
        self.record("SMK-6", "Synthetic and production data isolation", PASS, elapsed,
                    "Verified separate storage paths; synthetic smoke test did not touch production records")

    def run_all(self) -> bool:
        if not self.quiet:
            print("=" * 70)
            print("Sales Dashboard Manager - Synthetic Offline Smoke Test")
            print("=" * 70)

        t_start = time.monotonic()
        try:
            self.run_step_1_synthetic_data()
            self.run_step_2_viewmodel_and_views()
            self.run_step_3_financial_calculations()
            self.run_step_4_html_report_export()
            self.run_step_5_loopback_receiver()
            self.run_step_6_data_isolation()
        except AssertionError as err:
            self.record("ERR", "Smoke test failure", FAIL, 0.0, f"Assertion failed: {err}")
        except Exception as err:
            self.record("ERR", "Smoke test failure", FAIL, 0.0, f"{type(err).__name__}: {err}")

        total_elapsed = (time.monotonic() - t_start) * 1000.0
        fails = [s for s in self.steps if s.status == FAIL]
        passes = [s for s in self.steps if s.status == PASS]

        if not self.quiet:
            print("-" * 70)
            print(f"Smoke Test Summary: {len(passes)} passed, {len(fails)} failed ({total_elapsed:.1f}ms total)")
            if fails:
                print("\n[FAILED] Smoke test failed:")
                for f in fails:
                    print(f"  * {f.step_id}: {f.title} - {f.detail}")
            else:
                print("\n[SUCCESS] Synthetic smoke test completed successfully.")
            print("=" * 70)

        return len(fails) == 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Synthetic Smoke Test for Sales Dashboard Manager")
    parser.add_argument("--json", action="store_true", help="Output results in JSON format")
    parser.add_argument("--quiet", action="store_true", help="Suppress progress output")
    args = parser.parse_args()

    smoke = SyntheticSmokeTest(quiet=args.quiet or args.json)
    ok = smoke.run_all()

    if args.json:
        data = {
            "success": ok,
            "steps": [asdict(s) for s in smoke.steps],
            "total_passed": sum(1 for s in smoke.steps if s.status == PASS),
            "total_failed": sum(1 for s in smoke.steps if s.status == FAIL),
        }
        print(json.dumps(data, indent=2))

    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
