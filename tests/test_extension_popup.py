"""M5.4R popup state and schema 3.0 adapter checks; no IBM page or production receiver access."""
from __future__ import annotations

import json
import shutil
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from dashboard.config import load_employee_config, parse_payload

ROOT = Path(__file__).resolve().parent.parent
RUNNER = Path(__file__).parent / "js" / "extract_unit_runner.js"
NODE = shutil.which("node") or ("/opt/homebrew/bin/node" if Path("/opt/homebrew/bin/node").exists() else None)
pytestmark = pytest.mark.skipif(NODE is None, reason="node is not installed")


def call(module: str, fn: str, *args):
    request = json.dumps({"calls": [{"module": module, "fn": fn, "args": list(args)}]})
    result = subprocess.run([NODE, str(RUNNER)], input=request, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
    entry = json.loads(result.stdout)["results"][0]
    assert "error" not in entry, entry
    return entry["value"]


def fixture_result(status="complete", complete=True):
    return {
        "status": status,
        "complete": complete,
        "rows": [{
            "opportunity_id": "006FICT00000001AAA",
            "name": "Fictional opportunity",
            "account_id": "001FICT00000001AAA",
            "account_name": "Fictional account",
            "original_amount": 250000,
            "original_currency": "CAD",
            "collection_periods": ["NQ"],
        }],
        "memberships": [{
            "opportunity_id": "006FICT00000001AAA",
            "raw_member_names": ["Fictional Manager"],
            "matched_employee_ids": ["emp_fictional_manager"],
            "verification_status": "verified_matched",
            "source": "opportunity_team",
            "extracted_at": "2026-12-18T12:00:00Z",
        }],
        "products": [],
        "diagnostics": {
            "period_results": [{"period": quarter, "status": "complete"} for quarter in ("NQ", "NQ+1", "NQ+2", "NQ+3")],
            "conflicts": [],
        },
    }


def verified_observation():
    return {
        "ibm_cons_market": "CAN BU",
        "offering_market": "Cybersecurity",
        "quarters": ["NQ", "NQ+1", "NQ+2", "NQ+3"],
    }


def test_employee_configuration_uses_shared_schema_and_stable_ids(tmp_path):
    example = json.loads((ROOT / "config" / "employees.example.json").read_text(encoding="utf-8"))
    validation = call("popup", "validateEmployeeConfig", example)
    assert validation["ok"] is True
    assert validation["count"] == 5
    javascript_ids = {employee["employee_id"] for employee in validation["employees"]}
    assert len(javascript_ids) == 5
    config_path = tmp_path / "employees.json"
    config_path.write_text(json.dumps(example), encoding="utf-8")
    manager, direct_reports, matcher = load_employee_config(config_path)
    python_ids = {manager.employee_id, *(employee.employee_id for employee in direct_reports)}
    assert javascript_ids == python_ids
    assert len(matcher.employees) == validation["count"]
    bad = {"manager": {"employee_id": "same", "display_name": "Fictional Person"},
           "direct_reports": [{"employee_id": "same", "display_name": "Other Fictional Person"}]}
    assert call("popup", "validateEmployeeConfig", bad)["ok"] is False


def test_progress_round_trip_and_completion_requires_all_periods():
    progress = call("popup", "emptyProgress")
    progress = call("popup", "updateProgress", progress, {
        "status": "running", "stage": "Opportunity Teams", "completed_quarters": ["NQ", "NQ+2"],
        "discovered_opportunities": 7, "unique_opportunities": 5,
    })
    reopened = json.loads(json.dumps(progress))
    assert reopened["unique_opportunities"] == 5
    assert reopened["completed_quarters"] == ["NQ", "NQ+2"]
    stopped = call("popup", "updateProgress", reopened, {"status": "stopped", "completeness": "complete"})
    assert stopped["completeness"] == "incomplete"
    partial = call("popup", "updateProgress", progress, {"status": "completed", "completed_quarters": ["NQ"]})
    assert partial["status"] == "partial"
    assert partial["completeness"] == "incomplete"


def test_readiness_requires_employee_config_cadence_page_and_verified_filters():
    assert call("popup", "evaluateConfiguration", 5, True, "verified") == {"status": "verified", "verified": True}
    assert call("popup", "evaluateConfiguration", 5, False, "verified")["verified"] is False
    assert call("popup", "evaluateConfiguration", 5, True, "mismatch")["status"] == "incomplete"
    assert call("popup", "evaluateConfiguration", 0, True, "verified")["status"] == "missing"


def test_payload_adapter_builds_schema_3_and_python_parser_accepts_it():
    payload = call("popup", "buildPayload", {
        "result": fixture_result(),
        "observed_filters": verified_observation(),
        "periods": [{"relative_label": quarter, "actual_label": None, "mapping_verified": False}
                    for quarter in ("NQ", "NQ+1", "NQ+2", "NQ+3")],
        "product_pages_checked": 1,
        "discovered_opportunities": 6,
    })
    assert call("popup", "validatePayload", payload) == {"ok": True}
    assert payload["schema_version"] == "3.0"
    assert payload["metadata"]["completion_status"] == "completed"
    assert payload["metadata"]["cadence_scope"]["source"] == "ibm_consulting_cadence"
    assert payload["metadata"]["diagnostics"]["required_periods"] == 4
    assert payload["opportunity_memberships"][0]["source"] == "opportunity_team"
    opportunities, products, memberships, metadata = parse_payload(payload)
    assert len(opportunities) == 1 and not products and len(memberships) == 1
    assert opportunities[0].collection_periods == ["NQ"]
    assert metadata.cadence_scope.requested_relative_quarters == ["NQ", "NQ+1", "NQ+2", "NQ+3"]


def test_partial_interrupted_and_unverified_runs_never_claim_completion():
    cancelled = fixture_result(status="failed", complete=False)
    cancelled["reason"] = "cancelled"
    payload = call("popup", "buildPayload", {"result": cancelled, "observed_filters": verified_observation()})
    assert payload["metadata"]["completion_status"] == "stopped"
    assert payload["metadata"]["cadence_scope"]["completeness_status"] == "partial"

    wrong_filters = call("popup", "buildPayload", {
        "result": fixture_result(),
        "observed_filters": {**verified_observation(), "ibm_cons_market": "USA BU"},
    })
    assert wrong_filters["metadata"]["completion_status"] == "partial"
    assert wrong_filters["metadata"]["cadence_scope"]["completeness_status"] == "partial"


def test_orchestrator_progress_is_count_only_and_records_all_stages():
        script = r"""
const c=require('./extension/cadence_collect.js');
(async()=>{
    const events=[];
    const row={opportunity_id:'006FICT00000008AAA',name:'Fictional row',collection_periods:[]};
    const out=await c.orchestrate({
        scope:{confirmedByUser:true},
        periodPlan:c.planQuarterCollection('exclusive',['NQ','NQ+1','NQ+2','NQ+3']),
        extractOpportunityTable:async (quarters)=>({complete:true,rows:[{...row,collection_periods:quarters}]}),
        collectOpportunityTeam:async ()=>({status:'complete_verified'}),
        membershipRecord:(_team,r)=>({opportunity_id:r.opportunity_id,verification_status:'verified_matched',source:'opportunity_team'}),
        extractProducts:async ()=>({complete:true,products:[{product_name:'Fictional product'}]}),
        onProgress:(event)=>events.push(event)
    });
    process.stdout.write(JSON.stringify({status:out.status,events}));
})();
"""
        result = subprocess.run([NODE, "-e", script], cwd=ROOT, capture_output=True, text=True, timeout=30)
        assert result.returncode == 0, result.stderr
        output = json.loads(result.stdout)
        final = output["events"][-1]
        assert output["status"] == "complete"
        assert final["status"] == "completed" and final["completeness"] == "complete"
        assert final["completed_quarters"] == ["NQ", "NQ+1", "NQ+2", "NQ+3"]
        assert final["discovered_opportunities"] == 4
        assert final["unique_opportunities"] == 1
        assert final["opportunity_teams_checked"] == 1
        assert final["matching_opportunities"] == 1
        assert final["product_pages_checked"] == 1 and final["product_lines_extracted"] == 1
        assert "Fictional" not in result.stdout


def test_cancellation_and_interruption_remain_incomplete():
        script = r"""
const c=require('./extension/cadence_collect.js');
(async()=>{
    const events=[]; let checks=0;
    const out=await c.orchestrate({
        scope:{confirmedByUser:true},
        periodPlan:c.planQuarterCollection('exclusive',['NQ','NQ+1','NQ+2','NQ+3']),
        extractOpportunityTable:async (quarters)=>({complete:true,rows:[{opportunity_id:'006FICT00000009AAA',collection_periods:quarters}]}),
        collectOpportunityTeam:async ()=>({status:'complete_verified'}),
        cancelRequested:()=>checks++ > 0,
        onProgress:(event)=>events.push(event)
    });
    process.stdout.write(JSON.stringify({status:out.status,complete:out.complete,reason:out.reason,events}));
})();
"""
        result = subprocess.run([NODE, "-e", script], cwd=ROOT, capture_output=True, text=True, timeout=30)
        assert result.returncode == 0, result.stderr
        output = json.loads(result.stdout)
        assert output["status"] == "failed" and output["complete"] is False
        stopped = [event for event in output["events"] if event["status"] == "stopped"][-1]
        assert stopped["completed_quarters"] == ["NQ"]
        assert stopped["completeness"] == "incomplete"

        interrupted = call("popup", "updateProgress", call("popup", "emptyProgress"), {
                "status": "interrupted", "stage": "Interrupted", "completeness": "complete",
        })
        assert interrupted["completeness"] == "incomplete"
        interrupted_payload = call("popup", "buildPayload", {
                "result": {**fixture_result(status="failed", complete=False), "reason": "interrupted"},
                "observed_filters": verified_observation(),
        })
        assert interrupted_payload["metadata"]["completion_status"] == "partial"


def test_account_team_and_incomplete_payload_claims_are_rejected_or_unverified():
    account_team = call("popup", "buildPayload", {
        "result": {**fixture_result(), "memberships": [{
            "opportunity_id": "006FICT00000001AAA", "verification_status": "verified_matched", "source": "account_team",
        }]},
        "observed_filters": verified_observation(),
    })
    assert account_team["opportunity_memberships"] == []
    assert account_team["metadata"]["completion_status"] == "partial"

    legacy = {"schema_version": "3.0", "opportunities": [], "products": [], "opportunity_memberships": [], "account_memberships": []}
    assert call("popup", "validatePayload", legacy)["ok"] is False

    forged_complete = call("popup", "buildPayload", {
        "result": fixture_result(), "observed_filters": verified_observation(),
    })
    forged_complete["opportunity_memberships"] = []
    assert call("popup", "validatePayload", forged_complete)["ok"] is False


def test_isolated_receiver_adapter_accepts_payload_and_surfaces_receiver_failure():
    payload = call("popup", "buildPayload", {
        "result": fixture_result(), "observed_filters": verified_observation(),
    })
    body = json.dumps(payload).encode("utf-8")

    class TestReceiver(BaseHTTPRequestHandler):
        fail_next = False
        accepted = []

        def do_POST(self):
            data = self.rfile.read(int(self.headers.get("Content-Length", 0)))
            if type(self).fail_next:
                type(self).fail_next = False
                self.send_response(503)
                self.end_headers()
                return
            parsed = json.loads(data)
            parse_payload(parsed)
            type(self).accepted.append(parsed["schema_version"])
            self.send_response(200)
            self.end_headers()

        def log_message(self, *_args):
            pass

    receiver = HTTPServer(("127.0.0.1", 0), TestReceiver)
    worker = threading.Thread(target=receiver.serve_forever, daemon=True)
    worker.start()
    endpoint = f"http://127.0.0.1:{receiver.server_port}/data"
    try:
        request = Request(endpoint, data=body, headers={"Content-Type": "application/json"}, method="POST")
        with urlopen(request, timeout=5) as response:
            assert response.status == 200
        assert TestReceiver.accepted == ["3.0"]

        TestReceiver.fail_next = True
        request = Request(endpoint, data=body, headers={"Content-Type": "application/json"}, method="POST")
        with pytest.raises(HTTPError) as error:
            urlopen(request, timeout=5)
        assert error.value.code == 503
        assert TestReceiver.accepted == ["3.0"]
    finally:
        receiver.shutdown()
        receiver.server_close()
        worker.join(timeout=5)


def test_production_extension_has_no_broad_salesforce_access_or_collection_post():
    manifest = json.loads((ROOT / "extension" / "manifest.json").read_text(encoding="utf-8"))
    background = (ROOT / "extension" / "background.js").read_text(encoding="utf-8")
    assert manifest["host_permissions"] == ["http://127.0.0.1:8502/*"]
    assert "https://*.salesforce.com/*" not in manifest["host_permissions"]
    assert "https://*.force.com/*" not in manifest["host_permissions"]
    assert "fetch(" not in background
    assert "tabs.update" not in background