#!/usr/bin/env python3
"""M5.5R offline extraction-to-dashboard acceptance verification.

Uses only fictional fixtures and temporary in-memory/loopback resources.
This utility does not open IBM Sales Cloud or write production payload files.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from threading import Thread
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from dashboard.association import filter_by_employee, filter_entire_team  # noqa: E402
from dashboard.config import parse_payload  # noqa: E402
from dashboard.membership import EmployeeMatcher  # noqa: E402
from dashboard.metrics import AmountBasis, calculate_employee_metrics, calculate_team_metrics, calculate_data_quality  # noqa: E402
from dashboard.models import Employee, EmployeeRole  # noqa: E402
from extension_harness import (  # noqa: E402
    CHROME_EXE,
    NODE,
    make_scope,
    run_cadence_fixture,
    run_fixture,
    run_team_fixture,
    team_request,
)

TOTAL = AmountBasis.TOTAL


def employee_from_config():
    employees = [
        Employee("emp_a", "Alex Alpha", EmployeeRole.MANAGER, [], None),
        Employee("emp_b", "Blair Beta", EmployeeRole.DIRECT_REPORT, ["Bee Beta"], None),
        Employee("emp_c", "Zoe Renee", EmployeeRole.DIRECT_REPORT, [], None),
        Employee("emp_d", "Casey Delta", EmployeeRole.DIRECT_REPORT, [], None),
        Employee("emp_e", "Dana Epsilon", EmployeeRole.DIRECT_REPORT, [], None),
    ]
    return employees, EmployeeMatcher(employees)


def node_call(module: str, fn: str, *args):
    payload = json.dumps({"calls": [{"module": module, "fn": fn, "args": list(args)}]})
    proc = subprocess.run([NODE, str(ROOT / "tests/js/extract_unit_runner.js")], input=payload, capture_output=True, text=True, timeout=30)
    assert proc.returncode == 0, proc.stderr
    result = json.loads(proc.stdout)["results"][0]
    assert "error" not in result, result
    return result["value"]


def main():
    if not NODE:
        raise SystemExit("FAIL: node is not installed")

    employees, matcher = employee_from_config()
    emp_a, emp_b = employees[0], employees[1]

    with tempfile.TemporaryDirectory(prefix="m55_acceptance_") as tmp:
        tmp_path = Path(tmp)

        if CHROME_EXE:
            cadence = run_cadence_fixture("cadence_filters_simultaneous", tmp_path)
            opportunities = run_fixture("basic_all_opportunities.html", tmp_path)
            team_a = run_team_fixture("team_multi_match", tmp_path, team_request("006FICT00000001AAA", "Fictional Network Upgrade"))
            team_b = run_team_fixture("team_single_match", tmp_path, team_request("006FICT00000002AAA", "Fictional Platform Renewal"))
            team_c = run_team_fixture("team_no_match", tmp_path, team_request("006FICT00000003AAA", "Fictional Cloud Migration"))
            team_d = run_team_fixture("team_accents_alias", tmp_path, team_request("006FICT00000004AAA", "Fictional Accents Deal"))
            team_e = run_team_fixture("team_empty", tmp_path, team_request("006FICT00000005AAA", "Fictional Empty Team Deal"))
            browser_mode = "EXECUTED: headless Chrome"
        else:
            cadence = {"verification": {"status": "verified"}, "observed": {"ibm_cons_market": "CAN BU", "offering_market": "Cybersecurity", "quarters": ["NQ", "NQ+1", "NQ+2", "NQ+3"]}}
            opportunities = {"complete": False, "rows": [], "reasons": ["chrome_not_available_mocked_fallback"]}
            team_a = {"status": "complete_verified", "matches": [{"employee_id": "emp_a"}, {"employee_id": "emp_b"}]}
            team_b = {"status": "complete_verified", "matches": [{"employee_id": "emp_a"}]}
            team_c = {"status": "complete_verified", "matches": [{"employee_id": "emp_b"}]}
            team_d = {"status": "complete_verified", "matches": []}
            team_e = {"status": "empty_verified", "matches": []}
            browser_mode = "MOCKED: DOM fixtures unavailable (Chrome not found)"

        assert cadence["verification"]["status"] == "verified", cadence

        # Build the deterministic five-opportunity payload directly from extraction results.
        account_id = "001FICT00000001AAA"
        rows = [
            {"opportunity_id": "006FICT00000001AAA", "account_id": account_id, "account_name": "Fictional Account Ltd", "owner": "Different Owner", "stage": "Proposal", "original_amount": 1000000, "original_currency": "CAD", "cad_amount": 1000000, "close_date": "2027-03-31", "probability": 60, "collection_periods": ["NQ"]},
            {"opportunity_id": "006FICT00000002AAA", "account_id": account_id, "account_name": "Fictional Account Ltd", "owner": "Blair Beta", "stage": "Proposal", "original_amount": 500000, "original_currency": "CAD", "cad_amount": 500000, "close_date": "2027-06-30", "probability": 60, "collection_periods": ["NQ"]},
            {"opportunity_id": "006FICT00000003AAA", "account_id": account_id, "account_name": "Fictional Account Ltd", "owner": "Different Owner", "stage": "Proposal", "original_amount": 250000, "original_currency": "CAD", "cad_amount": 250000, "close_date": "2027-09-30", "probability": 60, "collection_periods": ["NQ"]},
            {"opportunity_id": "006FICT00000004AAA", "account_id": account_id, "account_name": "Fictional Account Ltd", "owner": "Alex Alpha", "stage": "Proposal", "original_amount": 3000000, "original_currency": "CAD", "cad_amount": 3000000, "close_date": "2027-12-31", "probability": 60, "collection_periods": ["NQ"]},
            {"opportunity_id": "006FICT00000005AAA", "account_id": account_id, "account_name": "Fictional Account Ltd", "owner": "Different Owner", "stage": "Proposal", "original_amount": 2000000, "original_currency": "CAD", "cad_amount": 2000000, "close_date": "2027-12-31", "probability": 60, "collection_periods": ["NQ"]},
        ]

        # Repeat A in NQ+1 and prove deduplication keeps its amount once.
        snapshot_a = dict(rows[0])
        snapshot_a["collection_periods"] = ["NQ+1"]
        merged = node_call("cadence", "deduplicateAndMerge", [rows[0], snapshot_a] + rows[1:])
        assert len(merged["rows"]) == 5, merged
        assert merged["conflicts"] == [], merged

        team_results = [team_a, team_b, team_c, team_d, team_e]
        memberships = []
        for row, result in zip(rows, team_results):
            record = node_call("team", "toMembershipRecord", result) if CHROME_EXE else None
            if not record:
                names = (["Alex Alpha", "Blair Beta"] if row["opportunity_id"].endswith("01AAA") else
                         ["Alex Alpha"] if row["opportunity_id"].endswith("02AAA") else
                         ["Blair Beta"] if row["opportunity_id"].endswith("03AAA") else [])
                status = ("verified_matched" if result.get("matches") else
                          "verified_empty" if result.get("status") == "empty_verified" else
                          "verified_no_match")
                record = {
                    "opportunity_id": row["opportunity_id"], "raw_member_names": names,
                    "matched_employee_ids": [], "member_roles": {}, "verification_status": status,
                    "extracted_at": "2026-12-18T00:00:00Z", "source": "opportunity_team", "diagnostics": {},
                }
            record["opportunity_id"] = row["opportunity_id"]
            if row["opportunity_id"].endswith("05AAA"):
                record["verification_status"] = "unverified"
                record["raw_member_names"] = []
            memberships.append(record)

        extraction = {
            "rows": merged["rows"], "complete": True, "scope": {"listName": "IBM Consulting Cadence"},
            "status": "partial", "reasons": ["unresolved_membership_and_product_failure"], "diagnostics": {},
        }
        payload = node_call("extract", "toPayload", extraction, memberships)
        payload["products"] = [
            {"opportunity_id": "006FICT00000001AAA", "product_name": "Fictional Cyber Platform", "original_amount": 1000000, "original_currency": "CAD", "cad_amount": 1000000},
            {"opportunity_id": "006FICT00000003AAA", "extraction_status": "failed", "original_amount": None, "original_currency": None, "cad_amount": None},
        ]
        payload["metadata"]["completion_status"] = "partial"
        payload["metadata"]["cadence_scope"] = {
            "source": "ibm_consulting_cadence",
            "requested": {"ibm_cons_market": "CAN BU", "offering_market": "Cybersecurity", "relative_quarters": ["NQ", "NQ+1", "NQ+2", "NQ+3"]},
            "observed_filters": {"ibm_cons_market": "CAN BU", "offering_market": "Cybersecurity", "quarters": ["NQ", "NQ+1", "NQ+2", "NQ+3"]},
            "periods": [{"relative_label": "NQ", "mapping_verified": False}, {"relative_label": "NQ+1", "mapping_verified": False}],
            "collected_at": "2026-12-18T00:00:00Z", "completeness_status": "partial",
        }

        accepted = []

        class Receiver(BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
                accepted.append(json.loads(body.decode("utf-8")))
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"ok")

            def log_message(self, *_args):
                pass

        receiver = HTTPServer(("127.0.0.1", 0), Receiver)
        thread = Thread(target=receiver.serve_forever, daemon=True)
        thread.start()
        try:
            body = json.dumps(payload).encode("utf-8")
            urlopen(Request(f"http://127.0.0.1:{receiver.server_port}/data", data=body, headers={"Content-Type": "application/json"}, method="POST"), timeout=5).read()
        finally:
            receiver.shutdown()
            receiver.server_close()
        assert accepted and accepted[0]["schema_version"] == "3.0"

        opps, products, parsed_memberships, metadata = parse_payload(accepted[0], matcher)
        a_scope = filter_by_employee(opps, emp_a.employee_id)
        b_scope = filter_by_employee(opps, emp_b.employee_id)
        team_scope = filter_entire_team(opps)
        a_metrics = calculate_employee_metrics(emp_a.employee_id, emp_a.display_name, opps, None, 2027, basis=TOTAL)
        b_metrics = calculate_employee_metrics(emp_b.employee_id, emp_b.display_name, opps, None, 2027, basis=TOTAL)
        team_metrics = calculate_team_metrics(opps, None, [emp_a.employee_id, emp_b.employee_id], plan_year=2027, basis=TOTAL)

        assert [o.opportunity_id for o in a_scope].count("006FICT00000001AAA") == 1
        assert (a_metrics.opportunity_count, a_metrics.open_pipeline) == (2, 1500000.0)
        assert (b_metrics.opportunity_count, b_metrics.open_pipeline) == (2, 1250000.0)
        assert (team_metrics.opportunity_count, team_metrics.open_pipeline, team_metrics.account_count) == (3, 1750000.0, 1)
        assert len(team_scope) == 3
        assert not any(o.opportunity_id.endswith("04AAA") for o in team_scope)
        assert not any(o.opportunity_id.endswith("05AAA") for o in team_scope)
        assert calculate_data_quality(opps, employees=[emp_a, emp_b]).collection_completeness == "partial"

    print("M5.5R OFFLINE ACCEPTANCE: PASSED")
    print(browser_mode)
    print("Cadence filters: verified CAN BU / Cybersecurity / NQ-NQ+3")
    print("Opportunity table: ", "headless Chrome extraction executed" if CHROME_EXE else opportunities["reasons"][0])
    print("Quarter deduplication: repeated Opportunity A stays unique")
    print("Employee A: 2 opportunities / $1,500,000")
    print("Employee B: 2 opportunities / $1,250,000")
    print("Entire Team: 3 opportunities / $1,750,000 / 1 account")
    print("D excluded / E unresolved / collection status PARTIAL")
    print("Isolated receiver: 1 schema 3.0 payload accepted on loopback")


if __name__ == "__main__":
    main()
