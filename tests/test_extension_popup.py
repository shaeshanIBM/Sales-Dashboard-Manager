"""M5.4R popup state and schema 3.0 adapter checks; no IBM page or production receiver access."""
from __future__ import annotations

import json
import http.server
import shutil
import subprocess
import threading
import uuid
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest
from streamlit.testing.v1 import AppTest

from dashboard import paths, receiver
from dashboard.config import employee_configuration_fingerprint, load_employee_config, parse_payload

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
            "verification_evidence": {"complete": True, "members_read": 1, "extraction_status": "complete_verified"},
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
    assert str(uuid.UUID(payload["metadata"]["collection_id"])) == payload["metadata"]["collection_id"]
    assert payload["metadata"]["source_mode"] == "production"
    assert payload["metadata"]["completion_status"] == "completed"
    assert payload["metadata"]["cadence_scope"]["source"] == "ibm_consulting_cadence"
    assert payload["metadata"]["diagnostics"]["required_periods"] == 4
    assert payload["opportunity_memberships"][0]["source"] == "opportunity_team"
    assert payload["opportunity_memberships"][0]["verification_evidence"]["complete"] is True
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


def test_m63_fixture_controller_posts_complete_synthetic_payload_and_never_partial():
    script = r"""
const e=require('./extension/collector_execution.js');
(async()=>{
  const posted=[];
  const controller=e.createController({fetchImpl:async (url,opts)=>{posted.push({url,opts});return {status:201,json:async()=>({status:'stored'})};}});
  const id='22222222-2222-4222-8222-222222222222';
  const out=await controller.runFixture({
    mode:'fixture',sourceMode:'synthetic',employeeFingerprint:'a'.repeat(64),pairingCredential:'fictional-credential',collectionId:id,
    observedFilters:{ibm_cons_market:'CAN BU',offering_market:'Cybersecurity',quarters:['NQ','NQ+1','NQ+2','NQ+3']},
    scope:{confirmedByUser:true,approvedOrigin:e.FICTIONAL_ORIGIN},
    fixtureData:{
      rows:[{opportunity_id:'006FICT00000001AAA',account_id:'001FICT00000001AAA',account_name:'Fictional Account',name:'Fictional Opportunity',original_amount:250000,original_currency:'CAD',cad_amount:250000,stage:'Proposal',close_date:'2027-01-15',probability:60,collection_periods:['NQ']}],
      teamByOpportunityId:{'006FICT00000001AAA':{status:'complete_verified',complete:true,verification_status:'verified_matched',matches:[{employee_id:'emp_fictional_manager',name:'Fictional Manager',role:'Manager'}],diagnostics:{members_read:1},reasons:[]}},
      productsByOpportunityId:{'006FICT00000001AAA':[{product_name:'Fictional Security Product',original_amount:250000,original_currency:'CAD',cad_amount:250000}]}
    }
  });
  let partial=await controller.runFixture({mode:'fixture',sourceMode:'synthetic',employeeFingerprint:'a'.repeat(64),pairingCredential:'fictional-credential',scope:{confirmedByUser:true,approvedOrigin:e.FICTIONAL_ORIGIN},observedFilters:{ibm_cons_market:'USA BU',offering_market:'Cybersecurity',quarters:['NQ','NQ+1','NQ+2','NQ+3']}});
  const postedBody=posted.length?JSON.parse(posted[0].opts.body):null;
  process.stdout.write(JSON.stringify({out,partial,postedCount:posted.length,postedUrl:posted[0]&&posted[0].url,postedCollectionId:postedBody&&postedBody.metadata.collection_id,postedSource:postedBody&&postedBody.metadata.source_mode}));
})();
"""
    result = subprocess.run([NODE, "-e", script], cwd=ROOT, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
    output = json.loads(result.stdout)
    assert output["out"]["ok"] is True
    assert output["out"]["receiver"] == {"accepted": True, "status": "stored", "http_status": 201}
    assert output["partial"]["status"] == "blocked"
    assert output["postedCount"] == 1
    assert output["postedUrl"] == "http://127.0.0.1:8502/data"
    assert output["postedCollectionId"] == "22222222-2222-4222-8222-222222222222"
    assert output["postedSource"] == "synthetic"


def test_m63_untrusted_messages_and_arbitrary_navigation_are_blocked():
    background = (ROOT / "extension" / "background.js").read_text(encoding="utf-8")
    assert 'sender.url.startsWith(`chrome-extension://${chrome.runtime.id}/`)' in background
    assert 'fixtureStart' in background
    assert 'tabs.update' not in background
    assert 'window.location' not in background
    assert 'RECEIVER_URL + "/data"' not in background or 'receiverFetch' in background


def test_synthetic_fixture_runs_through_paired_receiver_and_dashboard(write_production_employees, monkeypatch):
    employees = write_production_employees().employees
    monkeypatch.delenv("SALES_DASHBOARD_ALLOWED_ORIGINS", raising=False)
    fingerprint = employee_configuration_fingerprint(paths.production_employees_file())
    pairing = receiver.create_pairing()
    receiver.approve_pairing(pairing["pairing_id"])
    credential = receiver.pairing_status(pairing["pairing_id"], pairing["pairing_nonce"])["credential"]

    server = receiver.create_receiver_server(port=0)
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    opportunities = [
        {"opportunity_id": "006000000000001", "name": "Fictional Opportunity A", "account_id": "001000000000001", "account_name": "Fictional Account", "owner": "Unrelated Owner", "stage": "Proposal", "original_amount": 1000000, "original_currency": "CAD", "cad_amount": 1000000, "close_date": "2027-03-31", "probability": 60, "collection_periods": ["NQ"]},
        {"opportunity_id": "006000000000002", "name": "Fictional Opportunity B", "account_id": "001000000000001", "account_name": "Fictional Account", "owner": "Unrelated Owner", "stage": "Proposal", "original_amount": 500000, "original_currency": "CAD", "cad_amount": 500000, "close_date": "2027-06-30", "probability": 60, "collection_periods": ["NQ"]},
        {"opportunity_id": "006000000000003", "name": "Fictional Opportunity C", "account_id": "001000000000001", "account_name": "Fictional Account", "owner": "Unrelated Owner", "stage": "Proposal", "original_amount": 250000, "original_currency": "CAD", "cad_amount": 250000, "close_date": "2027-09-30", "probability": 60, "collection_periods": ["NQ"]},
    ]
    manager = {"employee_id": employees[0].employee_id, "name": employees[0].display_name, "role": "Manager"}
    report = {"employee_id": employees[1].employee_id, "name": employees[1].display_name, "role": "Direct Report"}
    matches = {
        opportunities[0]["opportunity_id"]: [manager, report],
        opportunities[1]["opportunity_id"]: [manager],
        opportunities[2]["opportunity_id"]: [report],
    }
    teams = {
        opportunity["opportunity_id"]: {
            "status": "complete_verified", "complete": True, "verification_status": "verified_matched",
            "matches": matches[opportunity["opportunity_id"]],
            "diagnostics": {"members_read": len(matches[opportunity["opportunity_id"]])}, "reasons": [],
        }
        for opportunity in opportunities
    }
    run = {
        "mode": "fixture", "sourceMode": "synthetic", "employeeFingerprint": fingerprint,
        "pairingCredential": credential, "collectionId": str(uuid.uuid4()),
        "observedFilters": {"ibm_cons_market": "CAN BU", "offering_market": "Cybersecurity", "quarters": ["NQ", "NQ+1", "NQ+2", "NQ+3"]},
        "scope": {"confirmedByUser": True, "approvedOrigin": "https://fictional-org.lightning.force.com"},
        "fixtureData": {"rows": opportunities, "teamByOpportunityId": teams, "productsByOpportunityId": {}},
    }
    node_script = """
const fs=require('node:fs');
const execution=require('./extension/collector_execution.js');
(async()=>{
  const input=JSON.parse(fs.readFileSync(0,'utf8'));
  const controller=execution.createController({fetchImpl:(_url,options)=>fetch(input.receiverUrl,options)});
  const result=await controller.runFixture(input.run);
  process.stdout.write(JSON.stringify(result));
})().catch(error=>{console.error(error.stack||error);process.exit(1)});
"""
    try:
        receiver_url = f"http://127.0.0.1:{server.server_port}/data"
        process = subprocess.run(
            [NODE, "-e", node_script], cwd=ROOT,
            input=json.dumps({"receiverUrl": receiver_url, "run": run}),
            capture_output=True, text=True, timeout=60,
        )
        assert process.returncode == 0, process.stderr
        outcome = json.loads(process.stdout)
        assert outcome["ok"] is True, outcome

        snapshot = paths.synthetic_receiver_payload_file()
        assert snapshot.exists()
        assert not paths.production_payload_file().exists()
        stored = json.loads(snapshot.read_text(encoding="utf-8"))
        assert stored["metadata"]["source_mode"] == "synthetic"
        assert stored["metadata"]["diagnostics"]["is_sample_data"] is True

        monkeypatch.setattr(paths, "production_payload_file", lambda: snapshot)

        class NoListener:
            def __init__(self, *_args, **_kwargs):
                pass

            def serve_forever(self):
                pass

        monkeypatch.setattr(http.server, "HTTPServer", NoListener)
        at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120).run()
        assert not at.exception, [error.value for error in at.exception]
        html = "\n".join(item.value for item in at.markdown if "kpi" in item.value)
        assert "$1,500,000" in html
        at.radio(key="view_id").set_value("emp_02").run()
        html = "\n".join(item.value for item in at.markdown if "kpi" in item.value)
        assert "$1,250,000" in html
        at.radio(key="view_id").set_value("team_entire").run()
        html = "\n".join(item.value for item in at.markdown if "kpi" in item.value)
        assert "$1,750,000" in html
    finally:
        server.shutdown()
        server.server_close()
        worker.join(timeout=5)


def test_production_extension_has_no_broad_salesforce_access_or_collection_post():
    manifest = json.loads((ROOT / "extension" / "manifest.json").read_text(encoding="utf-8"))
    background = (ROOT / "extension" / "background.js").read_text(encoding="utf-8")
    assert manifest["host_permissions"] == ["http://127.0.0.1:8502/*"]
    assert "https://*.salesforce.com/*" not in manifest["host_permissions"]
    assert "https://*.force.com/*" not in manifest["host_permissions"]
    assert 'fetch(RECEIVER_URL + path' in background
    assert "tabs.update" not in background