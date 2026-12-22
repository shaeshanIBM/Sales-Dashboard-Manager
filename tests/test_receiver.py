"""Offline security and persistence tests for the local receiver."""
from __future__ import annotations

import http.client
import json
import os
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest

from dashboard import paths, receiver
from dashboard.config import employee_configuration_fingerprint


ORIGIN = "chrome-extension://aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
STAMP = "2026-12-18T12:00:00Z"


def make_payload(employee, *, source_mode="production", collection_id=None):
    oid = "006000000000001"
    return {
        "schema_version": "3.0",
        "metadata": {
            "collection_id": collection_id or str(uuid.uuid4()),
            "collected_at": STAMP,
            "collection_scope": "IBM Consulting Cadence",
            "completion_status": "completed",
            "source_mode": source_mode,
            "employee_configuration_fingerprint": employee_configuration_fingerprint(paths.production_employees_file()),
            "cadence_scope": {
                "source": "ibm_consulting_cadence",
                "requested": {
                    "ibm_cons_market": "CAN BU",
                    "offering_market": "Cybersecurity",
                    "relative_quarters": ["NQ", "NQ+1", "NQ+2", "NQ+3"],
                },
                "observed_filters": {
                    "ibm_cons_market": "CAN BU",
                    "offering_market": "Cybersecurity",
                    "quarters": ["NQ", "NQ+1", "NQ+2", "NQ+3"],
                },
                "periods": [
                    {"relative_label": quarter, "actual_label": f"Fictional {quarter}", "mapping_verified": False}
                    for quarter in ("NQ", "NQ+1", "NQ+2", "NQ+3")
                ],
                "completeness_status": "complete",
            },
        },
        "opportunities": [{
            "opportunity_id": oid,
            "name": "Fictional opportunity",
            "account_id": "001000000000001",
            "account_name": "Fictional account",
            "owner": "Fictional owner",
            "stage": "Proposal",
            "original_amount": 120000.0,
            "original_currency": "CAD",
            "cad_amount": 120000.0,
            "close_date": "2027-01-15",
            "probability": 60,
            "product_extraction_status": "extracted",
            "collection_periods": ["NQ"],
            "is_sample_data": source_mode == "synthetic",
        }],
        "opportunity_memberships": [{
            "opportunity_id": oid,
            "raw_member_names": [employee.display_name],
            "matched_employee_ids": [employee.employee_id],
            "verification_status": "verified_matched",
            "extracted_at": STAMP,
            "source": "opportunity_team",
            "member_roles": {employee.employee_id: "Fictional role"},
            "verification_evidence": {
                "complete": True,
                "members_read": 2,
                "extraction_status": "complete_verified",
            },
            "diagnostics": "unrelated member name must not persist",
        }],
        "products": [{
            "opportunity_id": oid,
            "product_name": "Fictional security product",
            "original_amount": 120000.0,
            "original_currency": "CAD",
            "cad_amount": 120000.0,
            "product_id": "FictionalProduct1",
            "raw_attributes": {"unrelated": "must not persist"},
        }],
    }


@pytest.fixture
def receiver_server(write_production_employees, monkeypatch):
    base = write_production_employees()
    monkeypatch.delenv("SALES_DASHBOARD_ALLOWED_ORIGINS", raising=False)
    server = receiver.create_receiver_server(port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server, base.employees[0], receiver.ensure_receiver_secret(), thread
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def send(server, *, payload=None, body=None, token=None, method="POST", path="/data", headers=None):
    address, port = server.server_address
    request_headers = {"Content-Type": "application/json"}
    if token is not None:
        request_headers["X-Receiver-Token"] = token
    if headers:
        request_headers.update(headers)
    if payload is not None:
        body = json.dumps(payload).encode("utf-8")
    connection = http.client.HTTPConnection(address, port, timeout=15)
    connection.request(method, path, body=body, headers=request_headers)
    response = connection.getresponse()
    result = response.status, response.read(), dict(response.getheaders())
    connection.close()
    return result


def test_authenticated_synthetic_ingestion_is_stored_separately(receiver_server):
    server, employee, token, _ = receiver_server
    payload = make_payload(employee, source_mode="synthetic")
    status, _, _ = send(server, payload=payload, token=token)
    assert status == 201
    assert paths.synthetic_receiver_payload_file().exists()
    assert not paths.production_payload_file().exists()
    stored = json.loads(paths.synthetic_receiver_payload_file().read_text())
    assert stored["metadata"]["source_mode"] == "synthetic"
    if os.name == "posix":
        assert paths.synthetic_receiver_payload_file().stat().st_mode & 0o777 == 0o600


def test_persisted_payload_is_minimized_and_sample_markers_cannot_enter_production(receiver_server):
    server, employee, token, _ = receiver_server
    payload = make_payload(employee)
    assert send(server, payload=payload, token=token)[0] == 201
    text = paths.production_payload_file().read_text()
    assert "unrelated member name must not persist" not in text
    assert "must not persist" not in text
    assert "raw_attributes" not in text
    assert "diagnostics\":\"" not in text

    synthetic = make_payload(employee)
    synthetic["opportunities"][0]["is_sample_data"] = True
    assert send(server, payload=synthetic, token=token)[0] == 422


@pytest.mark.parametrize("token", [None, "incorrect", "\u00e9"])
def test_missing_or_incorrect_authentication_is_rejected(receiver_server, token):
    server, employee, _, _ = receiver_server
    status, _, _ = send(server, payload=make_payload(employee), token=token)
    assert status == 401
    assert not paths.production_payload_file().exists()


def test_rotating_secret_revokes_previous_authentication(receiver_server):
    server, employee, old_token, _ = receiver_server
    new_token = receiver.rotate_receiver_secret()
    assert new_token != old_token
    assert send(server, payload=make_payload(employee), token=old_token)[0] == 401
    assert send(server, payload=make_payload(employee), token=new_token)[0] == 201


def test_unexpected_host_and_origin_are_rejected(receiver_server):
    server, employee, token, _ = receiver_server
    payload = make_payload(employee)
    assert send(server, payload=payload, token=token, headers={"Host": "example.invalid"})[0] == 403
    assert send(server, payload=payload, token=token, headers={"Origin": ORIGIN})[0] == 403
    assert not paths.production_payload_file().exists()


def test_only_documented_method_and_route_are_accepted(receiver_server):
    server, employee, token, _ = receiver_server
    assert send(server, method="GET", token=token)[0] == 405
    assert send(server, path="/other", payload=make_payload(employee), token=token)[0] == 404


def test_invalid_json_and_unsupported_content_type_are_rejected(receiver_server):
    server, _, token, _ = receiver_server
    assert send(server, body=b"{invalid", token=token)[0] == 400
    assert send(server, body=b'{"schema_version":"3.0","schema_version":"3.0"}', token=token)[0] == 400
    assert send(server, body=b"{}", token=token, headers={"Content-Type": "text/plain"})[0] == 415


def test_oversized_request_is_rejected_before_body_read(receiver_server):
    server, _, token, _ = receiver_server
    status, _, _ = send(
        server,
        body=b"{}",
        token=token,
        headers={"Content-Length": str(receiver.MAX_BODY_BYTES + 1)},
    )
    assert status == 413


def test_invalid_schema_and_membership_ids_are_rejected(receiver_server):
    server, employee, token, _ = receiver_server
    payload = make_payload(employee)
    payload["schema_version"] = "2.0"
    assert send(server, payload=payload, token=token)[0] == 422
    payload = make_payload(employee)
    payload["opportunity_memberships"][0]["matched_employee_ids"] = ["not-configured"]
    assert send(server, payload=payload, token=token)[0] == 422


def test_invalid_identity_timestamp_financial_values_and_legacy_membership_are_rejected(receiver_server):
    server, employee, token, _ = receiver_server
    cases = []
    payload = make_payload(employee)
    del payload["metadata"]["collection_id"]
    cases.append(payload)
    payload = make_payload(employee)
    payload["metadata"]["collected_at"] = "not-a-timestamp"
    cases.append(payload)
    payload = make_payload(employee)
    payload["opportunities"][0]["original_amount"] = -1
    cases.append(payload)
    payload = make_payload(employee)
    payload["opportunities"][0]["original_currency"] = "US dollars"
    cases.append(payload)
    payload = make_payload(employee)
    payload["account_memberships"] = []
    cases.append(payload)
    for payload in cases:
        assert send(server, payload=payload, token=token)[0] == 422
    assert not paths.production_payload_file().exists()


def test_verified_no_match_and_empty_memberships_need_distinct_evidence(receiver_server):
    server, employee, token, _ = receiver_server
    payload = make_payload(employee)
    payload["opportunity_memberships"][0].update({
        "raw_member_names": [], "matched_employee_ids": [], "verification_status": "verified_no_match",
        "member_roles": {},
        "verification_evidence": {"complete": True, "members_read": 2, "extraction_status": "complete_verified"},
    })
    assert send(server, payload=payload, token=token)[0] == 201
    payload = make_payload(employee)
    payload["opportunity_memberships"][0].update({
        "raw_member_names": [], "matched_employee_ids": [], "verification_status": "verified_empty",
        "member_roles": {},
        "verification_evidence": {"complete": True, "members_read": 0, "extraction_status": "empty_verified"},
    })
    assert send(server, payload=payload, token=token)[0] == 201


def test_compatible_quarter_duplicates_merge_but_conflicting_duplicates_reject(receiver_server):
    server, employee, token, _ = receiver_server
    payload = make_payload(employee)
    repeated = dict(payload["opportunities"][0], collection_periods=["NQ+1"])
    payload["opportunities"].append(repeated)
    assert send(server, payload=payload, token=token)[0] == 201
    stored = json.loads(paths.production_payload_file().read_text())
    assert len(stored["opportunities"]) == 2
    assert len(stored["opportunity_memberships"]) == 1

    payload = make_payload(employee)
    conflicting = dict(payload["opportunities"][0], original_amount=999.0, collection_periods=["NQ+1"])
    payload["opportunities"].append(conflicting)
    assert send(server, payload=payload, token=token)[0] == 422


def test_duplicate_collection_delivery_is_idempotent(receiver_server):
    server, employee, token, _ = receiver_server
    payload = make_payload(employee)
    assert send(server, payload=payload, token=token)[0] == 201
    first_bytes = paths.production_payload_file().read_bytes()
    assert send(server, payload=payload, token=token)[0] == 200
    assert paths.production_payload_file().read_bytes() == first_bytes

    changed = json.loads(json.dumps(payload))
    changed["opportunities"][0]["name"] = "different content with same id"
    assert send(server, payload=changed, token=token)[0] == 422
    assert paths.production_payload_file().read_bytes() == first_bytes


def test_valid_pairing_nonce_pickup_expiry_shape_and_revocation():
    pairing = receiver.create_pairing()
    assert set(pairing) == {"pairing_id", "pairing_nonce", "approval_code", "expires_in"}
    assert int(pairing["expires_in"]) <= 10 * 60
    with pytest.raises(ValueError):
        receiver.pairing_status(pairing["pairing_id"], "wrong_nonce")
    receiver.approve_pairing(pairing["pairing_id"])
    picked = receiver.pairing_status(pairing["pairing_id"], pairing["pairing_nonce"])
    assert picked["status"] == "approved"
    credential = picked["credential"]
    assert receiver.valid_pairing_credential(credential) is True
    assert receiver.revoke_pairing_credentials(pairing["pairing_id"]) == 1
    assert receiver.valid_pairing_credential(credential) is False
    with pytest.raises(ValueError):
        receiver.pairing_status(pairing["pairing_id"], pairing["pairing_nonce"])


def test_configuration_fingerprint_mismatch_is_rejected(receiver_server):
    server, employee, token, _ = receiver_server
    payload = make_payload(employee)
    payload["metadata"]["employee_configuration_fingerprint"] = "0" * 64
    assert send(server, payload=payload, token=token)[0] == 422


def test_unapproved_origin_cannot_start_pairing_or_read_identity(receiver_server, monkeypatch):
    server, _, _, _ = receiver_server
    monkeypatch.setenv("SALES_DASHBOARD_ALLOWED_ORIGINS", ORIGIN)
    assert send(server, method="POST", path="/pair/start", body=b"{}", headers={"Origin": "https://evil.example", "Host": f"127.0.0.1:{server.server_port}"})[0] == 403
    assert send(server, method="GET", path="/identity", headers={"Origin": "https://evil.example", "Host": f"127.0.0.1:{server.server_port}"})[0] == 403


def test_concurrent_ingestion_keeps_both_replay_receipts(receiver_server):
    server, employee, token, _ = receiver_server
    payloads = [make_payload(employee), make_payload(employee)]
    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = list(pool.map(lambda payload: send(server, payload=payload, token=token)[0], payloads))
    assert statuses == [201, 201]
    stored = json.loads(paths.production_payload_file().read_text())
    assert {item["collection_id"] for item in stored["_receiver"]["recent_collections"]} == {
        payload["metadata"]["collection_id"] for payload in payloads
    }


def test_incomplete_cadence_scope_and_partial_collections_are_rejected(receiver_server):
    server, employee, token, _ = receiver_server
    payload = make_payload(employee)
    payload["metadata"]["cadence_scope"]["observed_filters"]["quarters"] = ["NQ", "NQ+1"]
    assert send(server, payload=payload, token=token)[0] == 422
    payload = make_payload(employee)
    payload["metadata"]["completion_status"] = "partial"
    assert send(server, payload=payload, token=token)[0] == 422
    assert not paths.production_payload_file().exists()


def test_synthetic_and_production_snapshots_never_overwrite_each_other(receiver_server):
    server, employee, token, _ = receiver_server
    production = make_payload(employee)
    synthetic = make_payload(employee, source_mode="synthetic")
    assert send(server, payload=production, token=token)[0] == 201
    original = paths.production_payload_file().read_bytes()
    assert send(server, payload=synthetic, token=token)[0] == 201
    assert paths.production_payload_file().read_bytes() == original
    assert paths.synthetic_receiver_payload_file().exists()


def test_failed_validation_leaves_last_valid_snapshot_unchanged(receiver_server):
    server, employee, token, _ = receiver_server
    assert send(server, payload=make_payload(employee), token=token)[0] == 201
    original = paths.production_payload_file().read_bytes()
    invalid = make_payload(employee)
    invalid["products"][0]["opportunity_id"] = "006000000000099"
    assert send(server, payload=invalid, token=token)[0] == 422
    assert paths.production_payload_file().read_bytes() == original


def test_atomic_replace_failure_preserves_existing_snapshot(receiver_server, monkeypatch):
    server, employee, token, _ = receiver_server
    assert send(server, payload=make_payload(employee), token=token)[0] == 201
    original = paths.production_payload_file().read_bytes()
    monkeypatch.setattr(receiver.os, "replace", lambda *_args: (_ for _ in ()).throw(OSError("disk failure")))
    # M7.2: a storage failure is reported as a retryable 503, distinct from a 422 payload rejection.
    assert send(server, payload=make_payload(employee), token=token)[0] == 503
    assert paths.production_payload_file().read_bytes() == original
    assert not list(paths.data_dir().glob(".*.tmp"))


def test_membership_verification_requires_evidence_and_unrelated_names_are_not_persisted(receiver_server):
    server, employee, token, _ = receiver_server
    payload = make_payload(employee)
    payload["opportunity_memberships"][0]["raw_member_names"].append("Unconfigured Fictional Person")
    assert send(server, payload=payload, token=token)[0] == 422
    payload = make_payload(employee)
    del payload["opportunity_memberships"][0]["verification_evidence"]
    assert send(server, payload=payload, token=token)[0] == 422


def test_untrusted_opportunity_text_is_safe_in_the_html_report(receiver_server):
    from dashboard import viewmodel as vm
    from dashboard.datasets import load_production_dataset
    from dashboard.metrics import AmountBasis
    from dashboard.report import SCOPE_EMPLOYEE, build_report_html

    server, employee, token, _ = receiver_server
    payload = make_payload(employee)
    payload["opportunities"][0]["name"] = '</script><img src=x onerror=alert(1)>'
    assert send(server, payload=payload, token=token)[0] == 201
    dataset = load_production_dataset()
    html = build_report_html(dataset, SCOPE_EMPLOYEE, employee.employee_id, AmountBasis.TOTAL,
                             vm.AnalyticalFilters(), vm.collection_status(dataset))
    assert "<img src=x" not in html
    assert "</script><img" not in html
    assert "\\u003c/script\\u003e" in html


def test_configured_extension_origin_is_exact_and_preflight_is_narrow(write_production_employees, monkeypatch):
    monkeypatch.setenv("SALES_DASHBOARD_ALLOWED_ORIGINS", ORIGIN)
    server = receiver.create_receiver_server(port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        status, _, headers = send(server, method="OPTIONS", path="/data", headers={
            "Origin": ORIGIN,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type, x-receiver-token",
        })
        assert status == 204 and headers["Access-Control-Allow-Origin"] == ORIGIN
        assert send(server, method="OPTIONS", path="/elsewhere", headers={"Origin": ORIGIN,
                    "Access-Control-Request-Method": "POST"})[0] == 403
        assert "*" not in headers.get("Access-Control-Allow-Origin", "")
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_storage_permissions_and_clear_action_scope(write_production_employees):
    base = write_production_employees()
    data = paths.data_dir()
    receiver.ensure_receiver_secret()
    for path in (
        paths.production_payload_file(),
        paths.production_payload_file().with_suffix(".csv"),
        data / "products.csv",
        paths.synthetic_receiver_payload_file(),
        paths.receiver_secret_file(),
        paths.production_targets_file(),
        paths.production_employees_file(),
        paths.production_classification_file(),
    ):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("preserve or clear", encoding="utf-8")
    assert receiver.clear_local_sales_data() == 3
    assert not paths.production_payload_file().exists()
    assert not paths.production_payload_file().with_suffix(".csv").exists()
    assert not (data / "products.csv").exists()
    assert paths.synthetic_receiver_payload_file().exists()
    assert paths.receiver_secret_file().exists()
    assert paths.production_targets_file().exists()
    assert paths.production_employees_file().exists()
    assert paths.production_classification_file().exists()
    if os.name == "posix":
        assert paths.receiver_secret_file().stat().st_mode & 0o777 == 0o600


def test_receiver_never_binds_non_loopback(write_production_employees):
    with pytest.raises(ValueError, match="127.0.0.1"):
        receiver.create_receiver_server(host="0.0.0.0", port=0)