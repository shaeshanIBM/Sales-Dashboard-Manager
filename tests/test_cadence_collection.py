"""M5.3R: fictional Cadence filtering and collection orchestration tests."""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
RUNNER = Path(__file__).parent / "js" / "extract_unit_runner.js"
NODE = shutil.which("node") or ("/opt/homebrew/bin/node" if Path("/opt/homebrew/bin/node").exists() else None)
pytestmark = pytest.mark.skipif(NODE is None, reason="node is not installed")


def call(module: str, fn: str, *args):
    payload = json.dumps({"calls": [{"module": module, "fn": fn, "args": list(args)}]})
    proc = subprocess.run([NODE, str(RUNNER)], input=payload, capture_output=True, text=True, timeout=30)
    assert proc.returncode == 0, proc.stderr
    result = json.loads(proc.stdout)["results"][0]
    assert "error" not in result, result
    return result["value"]


def test_m63_production_gate_never_allows_force_start():
    assert call("collector", "gateProduction", {}) == {
        "ok": False,
        "status": "blocked",
        "reason": "production_collection_disabled_pending_approved_live_selectors",
    }


def test_m63_fixture_gate_requires_isolated_scope_and_complete_filters():
    valid = {
        "mode": "fixture", "sourceMode": "synthetic", "employeeFingerprint": "a" * 64,
        "pairingCredential": "fictional-credential", "observedFilters": {
            "ibm_cons_market": "CAN BU", "offering_market": "Cybersecurity",
            "quarters": ["NQ", "NQ+1", "NQ+2", "NQ+3"],
        },
        "scope": {"confirmedByUser": True, "approvedOrigin": "https://fictional-org.lightning.force.com"},
    }
    assert call("collector", "gateFixture", valid)["ok"] is True
    assert call("collector", "gateFixture", {**valid, "scope": {**valid["scope"], "approvedOrigin": "https://evil.example"}})["ok"] is False


def test_m63_submission_retries_same_payload_and_reports_receiver_acceptance():
    script = r"""
const e=require('./extension/collector_execution.js');
(async()=>{
  const payload={schema_version:'3.0',metadata:{collection_id:'11111111-1111-4111-8111-111111111111'},opportunities:[],opportunity_memberships:[],products:[]};
  let calls=0; const bodies=[];
  const fetchImpl=async (url,opts)=>{calls++;bodies.push(opts.body);if(calls===1)return {status:503,json:async()=>({status:'receiver_unavailable'})};return {status:201,json:async()=>({status:'stored'})};};
  const out=await e.submitPayload(payload,'fictional-credential',fetchImpl,{retries:2});
  process.stdout.write(JSON.stringify({out,calls,sameBody:bodies[0]===bodies[1],fixedUrl:calls>0}));
})();
"""
    proc = subprocess.run([NODE, "-e", script], capture_output=True, text=True, cwd=ROOT, timeout=30)
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout)
    assert data["out"] == {"accepted": True, "status": "stored", "http_status": 201}
    assert data["calls"] == 2 and data["sameBody"] is True


def test_filter_verification_distinguishes_unobserved_mismatch_and_verified():
    requested = {"ibm_cons_market": "CAN BU", "offering_market": "Cybersecurity", "relative_quarters": ["NQ", "NQ+1", "NQ+2", "NQ+3"]}
    assert call("cadence", "verifyRequestedFilters", requested, {}).get("status") == "unverified"
    wrong = {"ibm_cons_market": "USA BU", "offering_market": "Cybersecurity", "quarters": ["NQ", "NQ+1", "NQ+2", "NQ+3"]}
    assert call("cadence", "verifyRequestedFilters", requested, wrong).get("status") == "mismatch"
    correct = {"ibm_cons_market": "CAN BU", "offering_market": "Cybersecurity", "quarters": ["NQ", "NQ+1", "NQ+2", "NQ+3"]}
    assert call("cadence", "verifyRequestedFilters", requested, correct).get("status") == "verified"


def test_both_quarter_control_modes_are_preserved():
    quarters = ["NQ", "NQ+1", "NQ+2", "NQ+3"]
    simultaneous = call("cadence", "planQuarterCollection", "simultaneous", quarters)
    assert simultaneous["periods"] == [{"relative_quarters": quarters, "independent": False}]
    exclusive = call("cadence", "planQuarterCollection", "exclusive", quarters)
    assert len(exclusive["periods"]) == 4
    assert [p["relative_quarters"] for p in exclusive["periods"]] == [[q] for q in quarters]


def test_duplicate_ids_across_quarters_merge_periods_not_amounts():
    rows = [
        {"opportunity_id": "006FICT00000001AAA", "original_amount": 1000000, "account_id": "001FICT00000001AAA", "collection_periods": ["NQ"]},
        {"opportunity_id": "006FICT00000001AAA", "original_amount": 1000000, "account_id": "001FICT00000001AAA", "collection_periods": ["NQ+1"]},
    ]
    merged = call("cadence", "deduplicateAndMerge", rows)
    assert len(merged["rows"]) == 1
    assert merged["rows"][0]["collection_periods"] == ["NQ", "NQ+1"]
    assert merged["conflicts"] == []


def test_conflicting_duplicate_financial_values_are_flagged():
    rows = [
        {"opportunity_id": "006FICT00000002AAA", "original_amount": 1000000, "account_id": "001FICT00000002AAA", "collection_periods": ["NQ"]},
        {"opportunity_id": "006FICT00000002AAA", "original_amount": 1200000, "account_id": "001FICT00000002AAA", "collection_periods": ["NQ+1"]},
    ]
    merged = call("cadence", "deduplicateAndMerge", rows)
    assert merged["conflicts"][0]["field"] == "original_amount"


def test_membership_cache_reuses_only_verified_results():
    async_def = r"""
const c = require('./extension/cadence_collect.js');
const cache = c.createOpportunityCache();
cache.setObserved('006FICT00000005AAA',{status:'incomplete'});
cache.setVerified('006FICT00000006AAA',{status:'complete_verified'});
process.stdout.write(JSON.stringify({observed:cache.get('006FICT00000005AAA'), verified:cache.get('006FICT00000006AAA')}));
"""
    proc = subprocess.run([NODE, "-e", async_def], capture_output=True, text=True, cwd=ROOT, timeout=30)
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout)
    assert data == {"observed": None, "verified": {"status": "complete_verified"}}


def test_orchestration_extracts_products_only_for_verified_membership():
    async_def = r"""
const c = require('./extension/cadence_collect.js');
(async () => {
  let productCalls = 0;
  const scope = {confirmedByUser: true};
  const row = {opportunity_id:'006FICT00000003AAA', account_id:'001FICT00000003AAA', name:'Fictional Alpha', original_amount:500000};
  const out = await c.orchestrate({
    scope,
    periodPlan: c.planQuarterCollection('simultaneous',['NQ','NQ+1','NQ+2','NQ+3']),
    extractOpportunityTable: async () => ({complete:true, rows:[row], reasons:[]}),
    collectOpportunityTeam: async (r) => ({status:'complete_verified', matches:[{employee_id:'emp_a'}]}),
    membershipRecord: (team, r) => ({opportunity_id:r.opportunity_id, verification_status:'verified_matched', source:'opportunity_team'}),
    extractProducts: async (r) => { productCalls++; return {complete:true, products:[{product_name:'Fictional Cyber Product'}]}; }
  });
  process.stdout.write(JSON.stringify({out, productCalls}));
})();
"""
    proc = subprocess.run([NODE, "-e", async_def], capture_output=True, text=True, cwd=ROOT, timeout=30)
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout)
    assert data["productCalls"] == 1
    assert data["out"]["status"] == "complete"


def test_orchestration_does_not_extract_products_for_unverified_membership():
    async_def = r"""
const c = require('./extension/cadence_collect.js');
(async () => {
  let productCalls = 0;
  const row = {opportunity_id:'006FICT00000004AAA', account_id:'001FICT00000004AAA'};
  const out = await c.orchestrate({
    scope:{confirmedByUser:true},
    periodPlan:c.planQuarterCollection('exclusive',['NQ','NQ+1','NQ+2','NQ+3']),
    extractOpportunityTable:async () => ({complete:true,rows:[row],reasons:[]}),
    collectOpportunityTeam:async () => ({status:'incomplete'}),
    membershipRecord:(team,r) => ({opportunity_id:r.opportunity_id,verification_status:'unverified',source:'opportunity_team'}),
    extractProducts:async () => {productCalls++; return {complete:true,products:[]};}
  });
  process.stdout.write(JSON.stringify({out,productCalls}));
})();
"""
    proc = subprocess.run([NODE, "-e", async_def], capture_output=True, text=True, cwd=ROOT, timeout=30)
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout)
    assert data["productCalls"] == 0
    assert data["out"]["status"] == "partial"
