"""M7.2 failure handling, data integrity and recovery.

Deterministic, fictional data and loopback-only simulated failures. Nothing here contacts ISC, Cadence, or any
remote host; every receiver is a real `create_receiver_server(port=0)` bound to 127.0.0.1 over temporary storage.

Guarantees under test: the last valid snapshot survives every failed submission; a malformed or incomplete
submission never replaces valid data; a failed refresh is reported separately from the last successful
snapshot; messages and diagnostics never expose submitted content, secrets, or file paths; production mode
never substitutes sample data.
"""
from __future__ import annotations

import copy
import hashlib
import http.client
import json
import os
import shutil
import subprocess
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from test_receiver import ORIGIN, STAMP, make_payload, send
from dashboard import datasets, paths, receiver
from dashboard import viewmodel as vm
from dashboard.datasets import (
    STATUS_ERROR,
    STATUS_NO_DATA,
    STATUS_OK,
    TEAM_ENTITY_ID,
    load_production_dataset,
    load_sample_dataset,
)
from dashboard.metrics import AmountBasis, get_opportunity_cad_amount

ROOT = Path(__file__).resolve().parent.parent
NODE = shutil.which("node") or ("/opt/homebrew/bin/node" if Path("/opt/homebrew/bin/node").exists() else None)
needs_node = pytest.mark.skipif(NODE is None, reason="node is not installed")
APP = str(ROOT / "app.py")
MARKER = "Confidential-Marker-Zulu-91"
NEWER = "2026-12-19T12:00:00Z"
OLDER = "2026-12-17T12:00:00Z"


@pytest.fixture
def served(write_production_employees, monkeypatch):
    base = write_production_employees()
    monkeypatch.setenv("SALES_DASHBOARD_ALLOWED_ORIGINS", ORIGIN)
    server = receiver.create_receiver_server(port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield SimpleNamespace(server=server, employee=base.employees[0], token=receiver.ensure_receiver_secret())
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def submit(served, payload=None, *, token=None, **kwargs):
    return send(served.server, payload=payload, token=served.token if token is None else token, **kwargs)


def good(served, *, collected_at=STAMP, **kwargs):
    payload = make_payload(served.employee, **kwargs)
    payload["metadata"]["collected_at"] = collected_at
    return payload


def snapshot_bytes() -> bytes:
    return paths.production_payload_file().read_bytes()


def status_text() -> str:
    file = paths.receiver_status_file()
    return file.read_text(encoding="utf-8") if file.exists() else ""


def temp_files() -> list:
    return list(paths.data_dir().glob(".*.tmp"))


def paired_credential() -> str:
    pairing = receiver.create_pairing()
    receiver.approve_pairing(pairing["pairing_id"])
    return receiver.pairing_status(pairing["pairing_id"], pairing["pairing_nonce"])["credential"]


def edit_pairing_store(mutate) -> None:
    file = paths.receiver_pairings_file()
    store = json.loads(file.read_text(encoding="utf-8"))
    mutate(store)
    file.write_text(json.dumps(store), encoding="utf-8")


def text_of(at: AppTest) -> str:
    parts = []
    for collection in (at.markdown, at.caption, at.info, at.warning, at.success, at.error, at.header, at.subheader, at.title):
        parts += [element.value for element in collection]
    return "\n".join(parts)


def run_node(script: str, timeout: int = 60) -> dict:
    process = subprocess.run([NODE, "-e", script], cwd=ROOT, capture_output=True, text=True, timeout=timeout)
    assert process.returncode == 0, process.stderr
    return json.loads(process.stdout)


# --------------------------------------------------------------------------- local receiver unavailable
JS_PRELUDE = r"""
const e=require('./extension/collector_execution.js');
const row=(id)=>({opportunity_id:id,account_id:'001FICT00000001AAA',account_name:'Fictional Account',name:'Fictional Opportunity',original_amount:250000,original_currency:'CAD',cad_amount:250000,stage:'Proposal',close_date:'2027-01-15',probability:60,collection_periods:['NQ']});
const team=(complete)=>complete?{status:'complete_verified',complete:true,verification_status:'verified_matched',matches:[{employee_id:'emp_fictional_manager',name:'Fictional Manager',role:'Manager'}],diagnostics:{members_read:1},reasons:[]}:{status:'incomplete',complete:false,verification_status:'unverified',matches:[],diagnostics:{},reasons:['page_changed']};
const input=(id,teamComplete)=>({mode:'fixture',sourceMode:'synthetic',employeeFingerprint:'a'.repeat(64),pairingCredential:'fictional-credential',collectionId:id,
  observedFilters:{ibm_cons_market:'CAN BU',offering_market:'Cybersecurity',quarters:['NQ','NQ+1','NQ+2','NQ+3']},
  scope:{confirmedByUser:true,approvedOrigin:e.FICTIONAL_ORIGIN},
  fixtureData:{rows:[row('006FICT00000001AAA')],teamByOpportunityId:{'006FICT00000001AAA':team(teamComplete)},productsByOpportunityId:{}}});
const small={schema_version:'3.0',metadata:{collection_id:'11111111-1111-4111-8111-111111111111'},opportunities:[],opportunity_memberships:[],products:[]};
"""


@needs_node
def test_unreachable_receiver_gives_a_sanitized_reason_and_bounded_retries():
    out = run_node(JS_PRELUDE + r"""
(async()=>{
  let calls=0;
  const fetchImpl=async()=>{calls++;throw new TypeError('Failed to fetch http://127.0.0.1:8502/data token=SECRET-TOKEN-123 /Users/someone/path');};
  const controller=e.createController({fetchImpl});
  const out=await controller.runFixture(input('33333333-3333-4333-8333-333333333333',true));
  process.stdout.write(JSON.stringify({out,calls,interrupted:controller.wasInterrupted()}));
})();
""")
    assert out["out"]["status"] == "failed" and out["out"]["ok"] is False
    assert out["out"]["reason"] == "receiver_unreachable"
    assert out["calls"] == 3                       # the original attempt plus at most two retries
    assert out["interrupted"] is True
    assert "SECRET-TOKEN-123" not in json.dumps(out) and "/Users/" not in json.dumps(out)


@needs_node
@pytest.mark.parametrize("http_status,body,expected_reason,expected_calls", [
    (401, {"status": "unauthorized"}, "receiver_unauthorized", 1),
    (422, {"status": "payload_rejected"}, "receiver_payload_rejected", 1),
    (415, {"status": "unsupported_media_type"}, "receiver_unsupported_media_type", 1),
    (503, {"status": "storage_unavailable"}, "receiver_storage_unavailable", 3),
    (503, {"status": "receiver_unavailable"}, "receiver_receiver_unavailable", 3),
    (500, None, "receiver_http_500", 3),
])
def test_only_transient_receiver_failures_are_retried(http_status, body, expected_reason, expected_calls):
    out = run_node(JS_PRELUDE + f"""
(async()=>{{
  let calls=0;
  const fetchImpl=async()=>{{calls++;return {{status:{http_status},json:async()=>{{ {"throw new Error('no body')" if body is None else "return " + json.dumps(body)} }}}};}};
  let reason=null;
  try {{ await e.submitPayload(small,'fictional-credential',fetchImpl,{{retries:2}}); }} catch (error) {{ reason=error.message; }}
  process.stdout.write(JSON.stringify({{reason,calls}}));
}})();
""")
    assert out == {"reason": expected_reason, "calls": expected_calls}


@needs_node
def test_unsafe_error_text_never_leaves_the_extension_execution_module():
    out = run_node(JS_PRELUDE + r"""
process.stdout.write(JSON.stringify({
  hostile:e.safeReason(new Error('Failed at /Users/someone/data?token=abc def')),
  controlled:e.safeReason(new Error('receiver_unreachable')),
  fallback:e.safeReason(new Error('has spaces'),'pairing_failed'),
  missing:e.safeReason(null),
}));
""")
    assert out == {"hostile": "fixture_execution_failed", "controlled": "receiver_unreachable",
                   "fallback": "pairing_failed", "missing": "fixture_execution_failed"}
    background = (ROOT / "extension" / "background.js").read_text(encoding="utf-8")
    assert "reason: error.message" not in background
    assert "SFCollectorExecution.safeReason(error)" in background


def test_receiver_that_goes_away_leaves_the_last_snapshot_intact(served):
    assert submit(served, good(served))[0] == 201
    original = snapshot_bytes()
    served.server.shutdown()
    served.server.server_close()
    address, port = served.server.server_address
    with pytest.raises(OSError):
        http.client.HTTPConnection(address, port, timeout=2).request("GET", "/identity")
    assert snapshot_bytes() == original
    assert load_production_dataset().status == STATUS_OK


def test_receiver_start_failure_is_sanitized_and_the_snapshot_still_displays(no_listener, write_production_payload, monkeypatch):
    write_production_payload()

    def refuse(*_args, **_kwargs):
        raise OSError("Address already in use: /private/secret/location")

    monkeypatch.setattr(receiver, "create_receiver_server", refuse)
    st.cache_resource.clear()
    try:
        at = AppTest.from_file(APP, default_timeout=120).run()
    finally:
        st.cache_resource.clear()
    assert not at.exception, [error.value for error in at.exception]
    sidebar_errors = " ".join(error.value for error in at.sidebar.error)
    assert "Local receiver unavailable" in sidebar_errors
    assert "/private/secret/location" not in text_of(at) and "Address already in use" not in text_of(at)
    assert any("Last successful collection" in item.value for item in at.markdown)
    assert not any("SAMPLE DATA" in warning.value for warning in at.warning)


# --------------------------------------------------------------------------- pairing: invalid, expired, revoked
def test_unknown_and_malformed_credentials_are_rejected_without_recording_or_writing(served):
    assert submit(served, good(served))[0] == 201
    original, recorded = snapshot_bytes(), status_text()
    for token in ("not-a-credential", "x" * 200, "é-non-ascii", ""):
        status = submit(served, good(served), token=token if token else "")[0]
        assert status == 401
    assert send(served.server, payload=good(served))[0] == 401          # no credential header at all
    assert snapshot_bytes() == original
    assert status_text() == recorded                                       # unauthenticated attempts are never recorded


def test_expired_and_revoked_credentials_are_refused_and_do_not_change_the_snapshot(served):
    credential = paired_credential()
    assert submit(served, good(served), token=credential)[0] == 201
    original = snapshot_bytes()

    def expire(store):
        for item in store["credentials"]:
            item["expires_at"] = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()

    edit_pairing_store(expire)
    assert submit(served, good(served), token=credential)[0] == 401
    assert snapshot_bytes() == original

    fresh = paired_credential()
    assert submit(served, good(served), token=fresh)[0] == 201
    assert receiver.rotate_pairing_credentials() >= 1
    assert submit(served, good(served), token=fresh)[0] == 401
    assert load_production_dataset().status == STATUS_OK


def test_an_expired_pending_pairing_cannot_be_approved_or_reported_as_pending(served):
    pairing = receiver.create_pairing()
    assert receiver.pairing_status(pairing["pairing_id"], pairing["pairing_nonce"]) == {"status": "pending"}

    def expire(store):
        for item in store["pairings"]:
            item["expires_at"] = (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat()

    edit_pairing_store(expire)
    with pytest.raises(ValueError, match="expired"):
        receiver.pairing_status(pairing["pairing_id"], pairing["pairing_nonce"])
    with pytest.raises(ValueError):
        receiver.approve_pairing(pairing["pairing_id"])
    assert receiver.list_pending_pairings() == []
    status, _, _ = send(served.server, payload={"pairing_id": pairing["pairing_id"], "pairing_nonce": pairing["pairing_nonce"]},
                        path="/pair/status", headers={"Origin": ORIGIN})
    assert status == 400


def test_unreadable_pairing_store_fails_closed_without_a_traceback_or_data_change(served):
    credential = paired_credential()
    assert submit(served, good(served), token=credential)[0] == 201
    original = snapshot_bytes()
    paths.receiver_pairings_file().write_text("{ this is not json", encoding="utf-8")

    status, body, _ = submit(served, good(served), token=credential)
    assert status == 503 and json.loads(body) == {"status": "receiver_unavailable"}
    assert snapshot_bytes() == original
    status, body, _ = send(served.server, path="/pair/start", payload={}, headers={"Origin": ORIGIN})
    assert status == 503 and json.loads(body) == {"status": "receiver_unavailable"}
    status, _, _ = send(served.server, method="GET", path="/config", token=credential, headers={"Origin": ORIGIN})
    assert status == 503
    # The locally generated receiver secret does not depend on the pairing store.
    assert submit(served, good(served))[0] == 201


def test_resetting_an_unreadable_pairing_store_revokes_everything_and_is_a_no_op_otherwise(served):
    credential = paired_credential()
    assert receiver.reset_unreadable_pairing_store() is False
    assert receiver.valid_pairing_credential(credential)               # a healthy store is never touched

    paths.receiver_pairings_file().write_text("\x00\x01garbage", encoding="utf-8")
    with pytest.raises(OSError):
        receiver.pairing_summary()
    assert receiver.reset_unreadable_pairing_store() is True
    assert receiver.pairing_summary() == {"active": 0, "expired": 0, "revoked": 0, "pending": 0}
    assert not receiver.valid_pairing_credential(credential)
    assert submit(served, good(served), token=credential)[0] == 401


def test_pairing_summary_counts_states_without_exposing_identifiers_or_secrets():
    active = paired_credential()
    expired = paired_credential()
    revoked = paired_credential()
    pending = receiver.create_pairing()
    store = json.loads(paths.receiver_pairings_file().read_text(encoding="utf-8"))
    def digest(value):
        return hashlib.sha256(value.encode("ascii")).hexdigest()

    for item in store["credentials"]:
        if item["credential_sha256"] == digest(expired):
            item["expires_at"] = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()
        if item["credential_sha256"] == digest(revoked):
            item["revoked"] = True
    paths.receiver_pairings_file().write_text(json.dumps(store), encoding="utf-8")
    summary = receiver.pairing_summary()
    assert summary == {"active": 1, "expired": 1, "revoked": 1, "pending": 1}
    rendered = json.dumps(summary)
    for secret in (active, expired, revoked, pending["pairing_id"], pending["pairing_nonce"], pending["approval_code"]):
        assert secret not in rendered


def test_unreadable_pairing_store_ui_offers_a_confirmed_reset_and_shows_no_error_details(no_listener, write_production_employees):
    write_production_employees()
    paths.receiver_pairings_file().write_text("{ corrupt", encoding="utf-8")
    at = AppTest.from_file(APP, default_timeout=120).run()
    assert not at.exception, [error.value for error in at.exception]
    assert "pairing store is unreadable" in " ".join(error.value for error in at.sidebar.error)
    assert "Pairing credential store is invalid" not in text_of(at)
    button = next(item for item in at.sidebar.button if item.key == "reset_pairing_store")
    assert button.disabled
    at.sidebar.checkbox(key="confirm_reset_pairing_store").check().run()
    next(item for item in at.sidebar.button if item.key == "reset_pairing_store").click().run()
    assert receiver.pairing_summary()["active"] == 0
    assert json.loads(paths.receiver_pairings_file().read_text(encoding="utf-8")) == {"pairings": [], "credentials": []}


# --------------------------------------------------------------------------- malformed / unsupported payloads
def _scope(payload):
    return payload["metadata"]["cadence_scope"]


def _drop_quarter(payload):
    _scope(payload)["periods"] = _scope(payload)["periods"][:3]


MALFORMED = {
    "schema_2_0": lambda p: p.update(schema_version="2.0"),
    "legacy_account_memberships": lambda p: p.update(account_memberships=[]),
    "partial_collection": lambda p: p["metadata"].update(completion_status="partial"),
    "stopped_collection": lambda p: p["metadata"].update(completion_status="stopped"),
    "failed_collection": lambda p: p["metadata"].update(completion_status="failed"),
    "unverified_membership": lambda p: p["opportunity_memberships"][0].update(verification_status="unverified"),
    "membership_without_evidence": lambda p: p["opportunity_memberships"][0].pop("verification_evidence"),
    "membership_missing_entirely": lambda p: p.update(opportunity_memberships=[]),
    "three_of_four_quarters": _drop_quarter,
    "incomplete_scope": lambda p: _scope(p).update(completeness_status="partial"),
    "wrong_market": lambda p: _scope(p)["requested"].update(ibm_cons_market="USA BU"),
    "wrong_offering": lambda p: _scope(p)["requested"].update(offering_market="Cloud"),
    "unobserved_filters": lambda p: _scope(p).update(observed_filters={}),
    "missing_scope": lambda p: p["metadata"].pop("cadence_scope"),
    "bad_collection_id": lambda p: p["metadata"].update(collection_id="not-a-uuid"),
    "bad_timestamp": lambda p: p["metadata"].update(collected_at="yesterday"),
    "naive_timestamp": lambda p: p["metadata"].update(collected_at="2026-12-18T12:00:00"),
    "fingerprint_mismatch": lambda p: p["metadata"].update(employee_configuration_fingerprint="0" * 64),
    "negative_amount": lambda p: p["opportunities"][0].update(original_amount=-1.0),
    "invalid_currency": lambda p: p["opportunities"][0].update(original_currency=MARKER),
    "opportunities_not_a_list": lambda p: p.update(opportunities={"id": MARKER}),
    "invalid_opportunity_id": lambda p: p["opportunities"][0].update(opportunity_id=MARKER),
    "production_flagged_sample": lambda p: p["opportunities"][0].update(is_sample_data=True),
}


@pytest.mark.parametrize("name", sorted(MALFORMED))
def test_malformed_or_incomplete_submission_never_replaces_the_last_valid_snapshot(served, name):
    assert submit(served, good(served))[0] == 201
    original = snapshot_bytes()

    bad = good(served, collected_at=NEWER)
    bad["opportunities"][0]["name"] = MARKER                       # confidential content that must never be echoed
    MALFORMED[name](bad)
    status, body, _ = submit(served, bad)

    assert status == 422 and json.loads(body) == {"status": "payload_rejected"}
    assert snapshot_bytes() == original
    assert not temp_files()
    assert MARKER.encode() not in body and MARKER not in status_text()
    attempt = receiver.read_receiver_status()["production"]["last_attempt"]
    assert attempt["outcome"] == "rejected" and attempt["reason"]
    assert load_production_dataset().status == STATUS_OK


@pytest.mark.parametrize("label,kwargs,expected", [
    ("invalid_json", {"body": b"{not json"}, 400),
    ("truncated_json", {"body": json.dumps({"schema_version": "3.0", "opportunities": []}).encode()[:-9]}, 400),
    ("empty_body", {"body": b""}, 400),
    ("duplicate_keys", {"body": b'{"schema_version":"3.0","schema_version":"2.0"}'}, 400),
    ("non_standard_constant", {"body": b'{"schema_version":NaN}'}, 400),
    ("invalid_utf8", {"body": b"\xff\xfe\xfa"}, 400),
    ("wrong_content_type", {"payload": {}, "headers": {"Content-Type": "text/plain"}}, 415),
    ("wrong_charset", {"payload": {}, "headers": {"Content-Type": "application/json; charset=latin-1"}}, 415),
    ("json_array", {"body": b"[]"}, 422),
    ("json_scalar", {"body": b"42"}, 422),
    ("empty_object", {"body": b"{}"}, 422),
])
def test_unparseable_or_unsupported_bodies_are_refused_and_recorded_without_content(served, label, kwargs, expected):
    assert submit(served, good(served))[0] == 201
    original = snapshot_bytes()
    status, body, _ = submit(served, **kwargs)
    assert status == expected, (label, status, body)
    assert snapshot_bytes() == original
    assert not temp_files()
    attempt = receiver.read_receiver_status()["production"]["last_attempt"]
    assert attempt["outcome"] == "rejected"
    assert "Traceback" not in status_text() and "\\" not in attempt["reason"] and "/" not in attempt["reason"]


def test_oversized_submission_is_refused_without_reading_it(served, monkeypatch):
    assert submit(served, good(served))[0] == 201
    original = snapshot_bytes()
    monkeypatch.setattr(receiver, "MAX_BODY_BYTES", 64)
    status, body, _ = submit(served, good(served))
    assert status == 413 and json.loads(body) == {"status": "request_too_large"}
    assert snapshot_bytes() == original


def test_a_rejected_first_submission_leaves_no_snapshot_and_no_sample_substitute(served):
    bad = good(served)
    bad["metadata"]["completion_status"] = "partial"
    assert submit(served, bad)[0] == 422
    assert not paths.production_payload_file().exists() and not paths.synthetic_receiver_payload_file().exists()
    ds = load_production_dataset()
    assert ds.status == STATUS_NO_DATA and ds.opportunities == [] and not ds.is_sample
    assert ds.last_refresh_failure["outcome"] == "rejected"
    notice = vm.refresh_notices(ds)[0][1]
    assert "Latest refresh failed" in notice and "No valid snapshot has been stored yet" in notice


def test_a_synthetic_failure_is_attributed_to_the_synthetic_source_not_production(served):
    assert submit(served, good(served))[0] == 201
    bad = good(served, source_mode="synthetic")
    bad["metadata"]["completion_status"] = "partial"
    assert submit(served, bad)[0] == 422
    status = receiver.read_receiver_status()
    assert status["synthetic"]["last_attempt"]["outcome"] == "rejected"
    assert status["production"]["last_attempt"]["outcome"] == "stored"
    assert load_production_dataset().last_refresh_failure is None


# --------------------------------------------------------------------------- interrupted / cancelled collection
@needs_node
def test_user_cancellation_never_posts_a_partial_collection():
    out = run_node(JS_PRELUDE + r"""
(async()=>{
  const posted=[];
  let controller=null;
  controller=e.createController({fetchImpl:async(u,o)=>{posted.push(o.body);return {status:201,json:async()=>({status:'stored'})};},onProgress:()=>controller.cancel()});
  const out=await controller.runFixture(input('44444444-4444-4444-8444-444444444444',true));
  process.stdout.write(JSON.stringify({status:out.status,ok:out.ok,reason:out.reason,posted:posted.length,interrupted:controller.wasInterrupted(),active:controller.isActive()}));
})();
""")
    assert out["status"] == "stopped" and out["ok"] is False and out["reason"] == "cancelled"
    assert out["posted"] == 0 and out["interrupted"] is True and out["active"] is False


@needs_node
def test_interrupted_collection_with_an_unverified_team_is_not_submitted():
    out = run_node(JS_PRELUDE + r"""
(async()=>{
  const posted=[];
  const controller=e.createController({fetchImpl:async(u,o)=>{posted.push(o.body);return {status:201,json:async()=>({status:'stored'})};}});
  const out=await controller.runFixture(input('55555555-5555-4555-8555-555555555555',false));
  process.stdout.write(JSON.stringify({status:out.status,ok:out.ok,posted:posted.length,interrupted:controller.wasInterrupted()}));
})();
""")
    assert out["ok"] is False and out["status"] != "completed"
    assert out["posted"] == 0 and out["interrupted"] is True


@needs_node
def test_a_second_run_cannot_start_while_one_is_active_and_the_controller_recovers():
    out = run_node(JS_PRELUDE + r"""
(async()=>{
  let release=null; const gate=new Promise((r)=>{release=r;});
  const controller=e.createController({fetchImpl:async()=>{await gate;return {status:201,json:async()=>({status:'stored'})};}});
  const first=controller.runFixture(input('66666666-6666-4666-8666-666666666666',true));
  await new Promise((r)=>setTimeout(r,50));
  const second=await controller.runFixture(input('77777777-7777-4777-8777-777777777777',true));
  release();
  const done=await first;
  const third=await controller.runFixture(input('88888888-8888-4888-8888-888888888888',true));
  process.stdout.write(JSON.stringify({second:second.reason,first:done.status,third:third.status}));
})();
""")
    assert out == {"second": "active_collection_exists", "first": "completed", "third": "completed"}


# --------------------------------------------------------------------------- duplicate and out-of-order submissions
def test_identical_resubmission_is_idempotent_and_does_not_rewrite_the_snapshot(served):
    payload = good(served)
    assert submit(served, payload)[0] == 201
    original = snapshot_bytes()
    assert submit(served, payload)[0] == 200
    assert snapshot_bytes() == original
    assert receiver.read_receiver_status()["production"]["last_attempt"]["outcome"] == "duplicate"
    assert load_production_dataset().last_refresh_failure is None


def test_concurrent_identical_submissions_store_exactly_once(served):
    payload = good(served)
    with ThreadPoolExecutor(max_workers=4) as pool:
        statuses = sorted(result[0] for result in pool.map(lambda _i: submit(served, payload), range(4)))
    assert statuses == [200, 200, 200, 201]
    stored = json.loads(snapshot_bytes())
    assert len(stored["_receiver"]["recent_collections"]) == 1


def test_reusing_a_collection_id_with_different_content_is_refused(served):
    payload = good(served)
    assert submit(served, payload)[0] == 201
    original = snapshot_bytes()
    altered = copy.deepcopy(payload)
    altered["opportunities"][0]["original_amount"] = 1.0
    altered["opportunities"][0]["cad_amount"] = 1.0
    status, body, _ = submit(served, altered)
    assert status == 422 and json.loads(body) == {"status": "payload_rejected"}
    assert snapshot_bytes() == original
    assert "different content" in receiver.read_receiver_status()["production"]["last_attempt"]["reason"]


def test_replay_metadata_is_bounded(served, monkeypatch):
    monkeypatch.setattr(receiver, "MAX_RECENT_COLLECTIONS", 3)
    ids = []
    for _ in range(6):
        payload = good(served)
        ids.append(payload["metadata"]["collection_id"])
        assert submit(served, payload)[0] == 201
    recent = json.loads(snapshot_bytes())["_receiver"]["recent_collections"]
    assert [item["collection_id"] for item in recent] == ids[-3:]


def test_an_older_submission_cannot_replace_a_newer_snapshot(served):
    assert submit(served, good(served, collected_at=NEWER))[0] == 201
    original = snapshot_bytes()
    status, body, _ = submit(served, good(served, collected_at=OLDER))
    assert status == 422 and json.loads(body) == {"status": "payload_rejected"}
    assert snapshot_bytes() == original
    attempt = receiver.read_receiver_status()["production"]["last_attempt"]
    assert attempt["outcome"] == "stale" and "older" in attempt["reason"]
    assert load_production_dataset().collected_at == NEWER
    assert submit(served, good(served, collected_at=NEWER))[0] == 201     # an equal timestamp is not older
    assert submit(served, good(served, collected_at="2026-12-19T12:00:01Z"))[0] == 201


# --------------------------------------------------------------------------- interrupted local file writes
def test_interrupted_write_keeps_the_previous_snapshot_and_reports_a_storage_failure(served, monkeypatch):
    assert submit(served, good(served))[0] == 201
    original = snapshot_bytes()
    real_replace = os.replace

    def interrupted(source, destination):
        if Path(destination) == paths.production_payload_file():
            raise OSError("No space left on device: /private/disk/location")
        return real_replace(source, destination)

    monkeypatch.setattr(receiver.os, "replace", interrupted)
    status, body, _ = submit(served, good(served, collected_at=NEWER))
    assert status == 503 and json.loads(body) == {"status": "storage_unavailable"}
    assert b"/private" not in body
    assert snapshot_bytes() == original
    assert not temp_files()

    attempt = receiver.read_receiver_status()["production"]["last_attempt"]
    assert attempt["outcome"] == "storage_unavailable"
    assert "/private" not in status_text() and "No space left" not in status_text()
    ds = load_production_dataset()
    assert ds.status == STATUS_OK and ds.collected_at == STAMP           # still the last successful snapshot
    notice = vm.refresh_notices(ds)[0][1]
    assert "Latest refresh failed" in notice and STAMP in notice

    monkeypatch.setattr(receiver.os, "replace", real_replace)             # the disk recovers
    assert submit(served, good(served, collected_at=NEWER))[0] == 201
    recovered = load_production_dataset()
    assert recovered.collected_at == NEWER and recovered.last_refresh_failure is None
    assert not [text for level, text in vm.refresh_notices(recovered) if "refresh failed" in text]


def test_interrupted_first_write_creates_no_snapshot_and_no_temporary_file(served, monkeypatch):
    def fail_sync(_fd):
        raise OSError("Input/output error")

    monkeypatch.setattr(receiver.os, "fsync", fail_sync)
    status, body, _ = submit(served, good(served))
    assert status == 503 and json.loads(body) == {"status": "storage_unavailable"}
    assert not paths.production_payload_file().exists()
    assert not temp_files()
    ds = load_production_dataset()
    assert ds.status == STATUS_NO_DATA and not ds.is_sample and ds.opportunities == []


def test_status_file_failure_never_blocks_or_alters_snapshot_persistence(served, monkeypatch):
    real_replace = os.replace

    def deny_status(source, destination):
        if Path(destination) == paths.receiver_status_file():
            raise OSError("read-only")
        return real_replace(source, destination)

    monkeypatch.setattr(receiver.os, "replace", deny_status)
    assert submit(served, good(served))[0] == 201
    assert load_production_dataset().status == STATUS_OK
    assert not temp_files()


# --------------------------------------------------------------------------- corrupted local snapshot
CORRUPT = {
    "truncated_json": b'{"schema_version":"3.0","metadata":{"collected_at":"2026-12-18T12:0',
    "binary_noise": b"\xff\xfe\x00\x01\x02garbage",
    "empty_file": b"",
    "wrong_shape": b'{"schema_version":"3.0","metadata":"nope","opportunities":"nope","opportunity_memberships":7}',
}


@pytest.mark.parametrize("name", sorted(CORRUPT))
def test_corrupt_snapshot_is_reported_generically_left_untouched_and_never_replaced_by_sample_data(
        write_production_employees, name):
    write_production_employees()
    paths.production_payload_file().write_bytes(CORRUPT[name])
    ds = load_production_dataset()
    if name == "empty_file":
        assert ds.status == STATUS_ERROR
    assert ds.status == STATUS_ERROR or ds.opportunities == []
    assert not ds.is_sample and ds.source == "production"
    assert ds.opportunities == []
    if ds.status == STATUS_ERROR:
        message = ds.status_message
        assert "could not be read" in message and "not been modified" in message
        for leak in ("Expecting", "Traceback", "codec", "line 1", str(paths.data_dir()), "nope"):
            assert leak not in message
    assert paths.production_payload_file().read_bytes() == CORRUPT[name]


def test_valid_submission_recovers_a_corrupt_snapshot(served):
    paths.production_payload_file().write_bytes(CORRUPT["binary_noise"])
    assert load_production_dataset().status == STATUS_ERROR
    assert submit(served, good(served))[0] == 201
    ds = load_production_dataset()
    assert ds.status == STATUS_OK and len(ds.opportunities) == 1
    assert not temp_files()


def test_corrupt_snapshot_ui_shows_a_sanitized_error_and_no_sample_figures(no_listener, write_production_employees):
    write_production_employees()
    paths.production_payload_file().write_bytes(CORRUPT["truncated_json"])
    at = AppTest.from_file(APP, default_timeout=120).run()
    assert not at.exception, [error.value for error in at.exception]
    text = text_of(at)
    assert "stored snapshot could not be read" in text and "Expecting" not in text
    assert str(paths.data_dir()) not in text
    html = "\n".join(item.value for item in at.markdown if "kpi" in item.value)
    assert "$" not in html and "58,031,600" not in text + html
    assert not any("SAMPLE DATA" in warning.value for warning in at.warning)
    assert paths.production_payload_file().read_bytes() == CORRUPT["truncated_json"]


# --------------------------------------------------------------------------- incomplete coverage / missing product / membership
def _write_snapshot(served, mutate):
    payload = good(served)
    mutate(payload)
    paths.production_payload_file().write_text(json.dumps(payload), encoding="utf-8")
    return load_production_dataset()


def test_stored_snapshot_with_incomplete_quarter_coverage_is_never_labelled_complete(served):
    ds = _write_snapshot(served, lambda p: _scope(p).update(completeness_status="partial"))
    assert ds.status == STATUS_OK
    status = vm.collection_status(ds)
    assert status.code == "partial" and status.level == "warning" and not status.is_complete


def test_stored_snapshot_with_missing_scope_metadata_is_flagged_as_unverified(served):
    ds = _write_snapshot(served, lambda p: p["metadata"].pop("cadence_scope"))
    assert vm.collection_status(ds).code == "partial"
    assert "unverified" in vm.collection_status(ds).detail


def test_stored_snapshot_with_unverified_team_membership_assigns_no_employee_and_is_partial(served):
    def unverify(payload):
        payload["opportunity_memberships"][0]["verification_status"] = "unverified"

    ds = _write_snapshot(served, unverify)
    assert vm.collection_status(ds).code == "partial"
    for employee in ds.employees:
        assert vm.scope_for_view(ds, employee.employee_id) == []
    assert vm.scope_for_view(ds, TEAM_ENTITY_ID) == []
    assert "unverified Opportunity Team membership" in vm.collection_status(ds).detail


@pytest.mark.parametrize("extraction", ["failed", "pending"])
def test_missing_product_information_makes_security_unavailable_not_zero(served, extraction):
    def drop_products(payload):
        payload["products"] = []
        payload["opportunities"][0]["product_extraction_status"] = extraction

    assert submit(served, _mutated(served, drop_products))[0] == 201
    ds = load_production_dataset()
    opportunity = ds.opportunities[0]
    assert get_opportunity_cad_amount(opportunity, AmountBasis.SECURITY) is None        # unavailable, never 0
    assert get_opportunity_cad_amount(opportunity, AmountBasis.TOTAL) == 120000.0
    quality = vm.collection_quality(ds)
    assert quality.product_extraction_failures_count == 1


def _mutated(served, mutate):
    payload = good(served)
    mutate(payload)
    return payload


def test_a_failed_product_extraction_makes_the_collection_partial_but_pending_alone_does_not(served):
    def failed(payload):
        payload["products"] = []
        payload["opportunities"][0]["product_extraction_status"] = "failed"

    ds = _write_snapshot(served, failed)
    status = vm.collection_status(ds)
    assert status.code == "partial" and "failed product extraction" in status.detail
    assert vm.collection_status(_write_snapshot(served, lambda p: None)).code == "complete"


# --------------------------------------------------------------------------- stale stored snapshots
def test_snapshot_age_beyond_the_window_is_reported_as_not_current():
    now = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc)
    fresh = datasets._stale_reasons({}, "2026-12-20T00:00:00Z", now)
    old = datasets._stale_reasons({}, "2026-12-18T00:00:00Z", now)
    assert fresh == []
    assert len(old) == 1 and f"{datasets.STALE_AFTER_HOURS} hours" in old[0]
    assert "cannot be verified" in " ".join(datasets._stale_reasons({}, None, now))
    assert "cannot be verified" in " ".join(datasets._stale_reasons({}, "garbage", now))


def test_a_changed_employee_configuration_marks_the_snapshot_not_current(served):
    fresh = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    assert submit(served, good(served, collected_at=fresh))[0] == 201
    assert load_production_dataset().stale_reasons == []
    config = json.loads(paths.production_employees_file().read_text(encoding="utf-8"))
    config["direct_reports"][0]["display_name"] = "Changed Fictional Name"
    paths.production_employees_file().write_text(json.dumps(config), encoding="utf-8")
    ds = load_production_dataset()
    assert any("employee configuration has changed" in reason for reason in ds.stale_reasons)
    assert any("may not be current" in text for _level, text in vm.refresh_notices(ds))


def test_stale_and_failed_refresh_notices_never_apply_to_sample_data():
    ds = load_sample_dataset()
    assert ds.stale_reasons == [] and ds.last_refresh_failure is None
    assert vm.refresh_notices(ds) == []


# --------------------------------------------------------------------------- display of last success vs failed refresh
def test_ui_separates_the_last_successful_snapshot_from_a_failed_refresh(no_listener, write_production_payload):
    write_production_payload()
    receiver.record_submission_outcome("production", "rejected", "Submission was not valid JSON")
    at = AppTest.from_file(APP, default_timeout=120).run()
    assert not at.exception, [error.value for error in at.exception]
    text = text_of(at)
    ds = load_production_dataset()
    assert ds.collected_at and f"Last successful collection:</b> {ds.collected_at}" in text
    assert "Latest refresh failed" in text and "Submission was not valid JSON" in text
    assert "still showing the last successful snapshot" in text
    at.radio(key="view_id").set_value(TEAM_ENTITY_ID).run()
    html = "\n".join(item.value for item in at.markdown if "kpi" in item.value)
    assert "$58,031,600" in html                                  # the previous valid snapshot is what is displayed


def test_ui_shows_no_failure_notice_after_a_later_success(no_listener, write_production_payload):
    write_production_payload()
    receiver.record_submission_outcome("production", "rejected", "Submission was not valid JSON")
    receiver.record_submission_outcome("production", "stored", "", str(uuid.uuid4()), STAMP)
    at = AppTest.from_file(APP, default_timeout=120).run()
    assert "Latest refresh failed" not in text_of(at)


def test_completeness_and_timestamp_indicators_are_always_displayed(no_listener, write_production_payload):
    write_production_payload()
    at = AppTest.from_file(APP, default_timeout=120).run()
    header = next(item.value for item in at.markdown if "Last successful collection" in item.value)
    assert "hdr-meta" in header and 'class="badge' in header


# --------------------------------------------------------------------------- diagnostics hygiene
def test_diagnostics_contain_no_secrets_paths_or_submitted_content(served):
    credential = paired_credential()
    assert submit(served, good(served), token=credential)[0] == 201
    for index, mutate in enumerate(MALFORMED.values()):
        bad = good(served, collected_at=NEWER)
        bad["opportunities"][0]["name"] = MARKER
        mutate(bad)
        assert submit(served, bad, token=credential if index % 2 else None)[0] == 422
    text = status_text()
    for forbidden in (credential, served.token, MARKER, str(paths.data_dir()), "Traceback", "Fictional opportunity"):
        assert forbidden not in text
    assert set(json.loads(text)) <= {"production", "synthetic"}


def test_status_file_is_private_atomic_and_tolerates_corruption_and_hostile_content(served):
    assert submit(served, good(served))[0] == 201
    if os.name == "posix":
        assert paths.receiver_status_file().stat().st_mode & 0o777 == 0o600
    paths.receiver_status_file().write_text("{ not json", encoding="utf-8")
    assert receiver.read_receiver_status() == {}
    assert submit(served, good(served))[0] == 201                          # still processes submissions
    assert receiver.read_receiver_status()["production"]["last_attempt"]["outcome"] == "stored"

    hostile = {"production": {"last_attempt": {"at": "now", "outcome": "<script>", "reason": "x"},
                              "last_success": {"at": "t", "collection_id": "c" * 500}},
               "synthetic": {"last_attempt": {"at": "now", "outcome": "rejected", "reason": "y" * 5000}},
               "other": {}}
    paths.receiver_status_file().write_text(json.dumps(hostile), encoding="utf-8")
    cleaned = receiver.read_receiver_status()
    assert "last_attempt" not in cleaned["production"]
    assert len(cleaned["production"]["last_success"]["collection_id"]) <= 64
    assert len(cleaned["synthetic"]["last_attempt"]["reason"]) <= 200
    assert "other" not in cleaned


def test_unauthenticated_requests_cannot_write_the_status_file(served):
    for _ in range(3):
        assert send(served.server, payload=good(served), token="wrong")[0] == 401
    assert not paths.receiver_status_file().exists()


def test_clearing_production_data_also_clears_its_refresh_status_and_keeps_the_count(served):
    assert submit(served, good(served))[0] == 201
    assert submit(served, good(served, source_mode="synthetic"))[0] == 201
    receiver.record_submission_outcome("production", "rejected", "Submission was not valid JSON")
    paths.production_payload_file().with_suffix(".csv").write_text("legacy export")
    removed = receiver.clear_local_sales_data()
    assert removed == 2                                    # snapshot + legacy csv; diagnostics are not counted as sales data
    assert "production" not in receiver.read_receiver_status()
    assert receiver.read_receiver_status()["synthetic"]["last_attempt"]["outcome"] == "stored"
    assert load_production_dataset().last_refresh_failure is None
    assert paths.synthetic_receiver_payload_file().exists()          # synthetic data is preserved


def test_production_dataset_never_contains_sample_records_in_any_failure_state(served):
    sample_ids = {o.opportunity_id for o in load_sample_dataset().opportunities}
    states = []
    states.append(load_production_dataset())                                         # nothing received
    assert submit(served, good(served))[0] == 201
    paths.production_payload_file().write_bytes(CORRUPT["binary_noise"])
    states.append(load_production_dataset())                                         # corrupt
    paths.production_payload_file().unlink()
    bad = good(served)
    bad["metadata"]["completion_status"] = "partial"
    assert submit(served, bad)[0] == 422
    states.append(load_production_dataset())                                         # failed first refresh
    for ds in states:
        assert not ds.is_sample and ds.source == "production"
        assert not sample_ids & {o.opportunity_id for o in ds.opportunities}


# --------------------------------------------------------------------------- extension pairing failures (service worker)
BACKGROUND_HARNESS = r"""
const vm=require('vm'),fs=require('fs');
const code=fs.readFileSync('./extension/background.js','utf8');
const ce=require('./extension/collector_execution.js');
let listener=null;
const store={};
const chrome={runtime:{id:'fictionalextensionid',onMessage:{addListener:(fn)=>{listener=fn;}},onSuspend:{addListener:()=>{}}},
  storage:{local:{get:async()=>store,set:async(v)=>Object.assign(store,v)}},tabs:{},scripting:{}};
function respond(fetchImpl){
  const context={chrome,fetch:fetchImpl,importScripts:()=>{},SFCollectorExecution:ce,SFPopupState:{},setTimeout:(fn)=>{fn();return 0;},console};
  vm.createContext(context);vm.runInContext(code,context);
  return new Promise((resolve)=>listener({type:'pair'},{id:'fictionalextensionid',url:'chrome-extension://fictionalextensionid/popup.html'},resolve));
}
const reply=(status,body)=>({ok:status<400,status,json:async()=>body});
const identity=reply(200,{receiver_id:'sales-dashboard-loopback-v1'});
const started=reply(201,{status:'pending',pairing_id:'p1',pairing_nonce:'n1'});
"""


@needs_node
@pytest.mark.parametrize("name,fetch_body,expected_reason", [
    ("unreachable", "async()=>{throw new TypeError('Failed to fetch http://127.0.0.1:8502 token=SECRET /Users/someone/x');}",
     "receiver_unreachable"),
    ("wrong receiver", "async()=>reply(200,{receiver_id:'something-else'})", "receiver_identity_unconfirmed"),
    ("receiver error", "async()=>reply(503,{status:'receiver_unavailable'})", "receiver_unavailable"),
    ("revoked or expired", "(()=>{let n=0;return async()=>{n++;if(n===1)return identity;if(n===2)return started;"
                           "return reply(400,{status:'invalid_pairing_request'});};})()", "pairing_rejected"),
    ("never approved", "(()=>{let n=0;return async()=>{n++;if(n===1)return identity;if(n===2)return started;"
                       "return reply(200,{status:'pending'});};})()", "pairing_not_approved"),
])
def test_pairing_failures_return_controlled_codes_and_fixed_messages(name, fetch_body, expected_reason):
    out = run_node(BACKGROUND_HARNESS + f"""
(async()=>{{
  const result=await respond({fetch_body});
  process.stdout.write(JSON.stringify({{result,credential:!!(store.receiverPairing&&store.receiverPairing.credential)}}));
}})();
""")
    result = out["result"]
    assert result["ok"] is False and result["status"] == "pairing_failed"
    assert result["reason"] == expected_reason
    assert result["message"] and "SECRET" not in result["message"] and "/Users/" not in result["message"]
    assert "Failed to fetch" not in json.dumps(result)
    assert out["credential"] is False


@needs_node
def test_successful_pairing_still_stores_only_the_credential():
    out = run_node(BACKGROUND_HARNESS + r"""
(async()=>{
  let n=0;
  const result=await respond(async()=>{n++;if(n===1)return identity;if(n===2)return started;return reply(200,{status:'approved',credential:'fictional-credential'});});
  process.stdout.write(JSON.stringify({result,stored:store.receiverPairing}));
})();
""")
    assert out["result"] == {"ok": True, "pairing_id": "p1"}
    assert out["stored"]["credential"] == "fictional-credential" and out["stored"]["pairing_nonce"] is None


# --------------------------------------------------------------------------- unreadable employee configuration
def test_unreadable_employee_configuration_message_has_no_operating_system_text(write_production_employees, monkeypatch):
    write_production_employees()

    def unreadable(path):
        raise PermissionError(13, "Permission denied", "/Users/someone/private/employees.json")
    monkeypatch.setattr(datasets, "load_employee_config", unreadable)
    ds = load_production_dataset()
    assert ds.status == datasets.STATUS_SETUP_REQUIRED
    assert "/Users/" not in ds.status_message and "Permission denied" not in ds.status_message
    assert ds.opportunities == []                                    # nothing substituted


def test_invalid_employee_configuration_still_explains_the_problem(write_production_employees):
    write_production_employees()
    paths.production_employees_file().write_text("{ not json", encoding="utf-8")
    ds = load_production_dataset()
    assert ds.status == datasets.STATUS_SETUP_REQUIRED and "invalid" in ds.status_message
    assert ds.opportunities == []
