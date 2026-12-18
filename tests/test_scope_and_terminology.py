"""M5.1R: Cadence scope metadata, dashboard terminology, report scope, sample/production isolation, JS parity."""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from conftest import _employee_json
from dashboard import paths
from dashboard import viewmodel as vm
from dashboard.config import parse_payload
from dashboard.datasets import TEAM_ENTITY_ID, load_production_dataset, load_sample_dataset
from dashboard.metrics import AmountBasis, calculate_data_quality
from dashboard.models import (
    CadenceCollectionScope,
    MembershipVerificationStatus,
    ScopeVerificationStatus,
    relative_quarter_offset,
)
from dashboard.report import SCOPE_EMPLOYEE, SCOPE_TEAM, build_report_html, build_report_payload
from dashboard.sample_data import generate_membership_regression_fixture

ROOT = Path(__file__).resolve().parent.parent
TOTAL = AmountBasis.TOTAL


def _payload_scope(observed=None, periods=None):
    return {
        "source": "ibm_consulting_cadence",
        "requested": {"ibm_cons_market": "CAN BU", "offering_market": "Cybersecurity",
                      "relative_quarters": ["NQ", "NQ+1", "NQ+2", "NQ+3"]},
        "observed_filters": observed or {},
        "periods": periods or [],
        "collected_at": "2027-01-15T12:00:00Z",
        "completeness_status": "complete",
    }


# --------------------------------------------------------------------------- Cadence scope metadata
def test_requested_scope_without_observation_is_never_reported_as_verified():
    sc = CadenceCollectionScope.from_dict(_payload_scope())
    assert sc.requested_cons_market == "CAN BU" and sc.requested_offering_market == "Cybersecurity"
    assert sc.requested_relative_quarters == ["NQ", "NQ+1", "NQ+2", "NQ+3"]
    assert sc.verification_status != ScopeVerificationStatus.VERIFIED
    assert sc.period_mapping_verified is False


def test_a_forged_verified_claim_in_the_payload_is_ignored():
    raw = _payload_scope()
    raw["scope_verification_status"] = "verified"
    assert CadenceCollectionScope.from_dict(raw).verification_status != ScopeVerificationStatus.VERIFIED


def test_matching_observation_verifies_and_mismatch_does_not():
    ok = CadenceCollectionScope.from_dict(_payload_scope(
        {"ibm_cons_market": "CAN BU", "offering_market": "Cybersecurity", "quarters": ["NQ", "NQ+1", "NQ+2", "NQ+3"]}))
    assert ok.verification_status == ScopeVerificationStatus.VERIFIED
    bad = CadenceCollectionScope.from_dict(_payload_scope(
        {"ibm_cons_market": "USA BU", "offering_market": "Cybersecurity", "quarters": ["NQ", "NQ+1", "NQ+2", "NQ+3"]}))
    assert bad.verification_status != ScopeVerificationStatus.VERIFIED


def test_relative_quarters_are_normalized_without_a_fiscal_calendar():
    assert [relative_quarter_offset(x) for x in ("NQ", "nq + 1", "NQ+2", "NQ + 3")] == [0, 1, 2, 3]
    assert relative_quarter_offset("Q1") is None            # a calendar quarter is not a relative quarter


def test_unmapped_periods_keep_relative_labels_and_are_flagged_unverified():
    sc = CadenceCollectionScope.from_dict(_payload_scope())
    ds = load_sample_dataset()
    ds.metadata.cadence_scope = sc
    ds.is_sample = False
    rows = dict(vm.scope_rows(ds))
    for rel in ("NQ", "NQ+1", "NQ+2", "NQ+3"):
        assert "unverified" in rows[f"Period {rel}"].lower() or "unavailable" in rows[f"Period {rel}"].lower()
    assert rows["Requested IBM Cons Market"] == "CAN BU" and rows["Observed IBM Cons Market"] == "Not observed"
    assert "Cadence rolling-quarter" in rows["Dataset type"] and "not a complete annual" in rows["Dataset type"]


def test_unverified_scope_prevents_a_complete_collection():
    payload, a, reports, matcher = generate_membership_regression_fixture()
    opps, *_ = parse_payload(payload, matcher)
    clean = [o for o in opps if o.verification_status.is_verified]           # A, B, C, D: fully verified CAD records
    assert len(clean) == 4
    observed = {"ibm_cons_market": "CAN BU", "offering_market": "Cybersecurity", "quarters": ["NQ", "NQ+1", "NQ+2", "NQ+3"]}
    verified = CadenceCollectionScope.from_dict(_payload_scope(observed))
    unverified = CadenceCollectionScope.from_dict(_payload_scope())
    assert calculate_data_quality(clean, collection_scope=verified).collection_completeness == "complete"
    assert calculate_data_quality(clean, collection_scope=unverified).collection_completeness != "complete"
    assert calculate_data_quality(clean).collection_completeness == "complete"       # scope metadata is optional


def test_cybersecurity_offering_filter_is_not_the_security_amount_basis():
    ds = load_sample_dataset()
    rows = dict(vm.scope_rows(ds))
    note = rows["Offering scope vs Security amounts"]
    assert "Cybersecurity" in note and "product classification" in note and "not automatically" in note
    # An opportunity without any Security product contributes nothing to Security amounts even though the whole
    # dataset is in the Cybersecurity offering scope.
    non_security = [o for o in ds.opportunities if not any(p.product_name in ds.classification.security for p in o.products)]
    assert non_security
    for o in non_security:
        from dashboard.metrics import get_opportunity_cad_amount
        assert not get_opportunity_cad_amount(o, AmountBasis.SECURITY, ds.classification.security)


# --------------------------------------------------------------------------- terminology
def test_dashboard_sources_use_opportunity_team_terminology():
    """'Account Team' may appear only to say that it is NOT accepted (rejection / explanation text)."""
    for rel in ("app.py", "dashboard/viewmodel.py", "dashboard/report.py", "report_template.html", "dashboard/datasets.py"):
        for n, line in enumerate((ROOT / rel).read_text().splitlines(), 1):
            if re.search(r"account[ -]team", line, re.I):
                assert re.search(r"\bnot\b|never|only|legacy|instead|superseded|inherit", line, re.I), (rel, n, line)


def test_production_empty_state_instructions_describe_the_cadence_opportunity_team_plan():
    src = (ROOT / "app.py").read_text()
    for token in ("Opportunity Team", "Consulting Cadence", "CAN BU", "Cybersecurity", "NQ"):
        assert token in src, token
    assert "pending" in src.lower() or "validation" in src.lower()


def test_legacy_status_message_names_opportunity_team():
    ds = load_production_dataset()
    assert "Account Team" not in ds.status_message


# --------------------------------------------------------------------------- report scope
def test_report_metadata_describes_the_collection_scope(sample_ds):
    p = build_report_payload(sample_ds, SCOPE_TEAM, TEAM_ENTITY_ID, TOTAL, vm.AnalyticalFilters(), vm.collection_status(sample_ds))
    text = p["meta"]["collectionScope"]
    assert "Consulting Cadence" in text and "CAN BU" in text and "Cybersecurity" in text
    assert "NQ, NQ+1, NQ+2, NQ+3" in text and "unverified" in text
    assert "Synthetic" in text
    html = build_report_html(sample_ds, SCOPE_TEAM, TEAM_ENTITY_ID, TOTAL, vm.AnalyticalFilters(), vm.collection_status(sample_ds))
    assert "Collection scope: ' + META.collectionScope" in html


def test_employee_report_embeds_only_that_employees_verified_opportunities(sample_ds):
    p = build_report_payload(sample_ds, SCOPE_EMPLOYEE, "emp_03", TOTAL, vm.AnalyticalFilters(), vm.collection_status(sample_ds))
    expected = {o.opportunity_id for o in sample_ds.opportunities
                if "emp_03" in o.matched_employee_ids and o.verification_status.is_verified}
    assert {r["id"] for r in p["rows"]} == expected
    unverified = {o.opportunity_id for o in sample_ds.opportunities if not o.verification_status.is_verified}
    assert not unverified & {r["id"] for r in p["rows"]}


# --------------------------------------------------------------------------- sample / production isolation
def test_sample_cadence_scope_never_leaks_into_production():
    payload, a, reports, _m = generate_membership_regression_fixture()
    paths.production_employees_file().write_text(json.dumps(_employee_json([a] + reports)))
    paths.production_payload_file().write_text(json.dumps(payload))
    prod = load_production_dataset(2027)
    assert prod.metadata.cadence_scope is None
    rows = dict(vm.scope_rows(prod))
    assert rows["Source"] == "Not reported" and "Synthetic" not in rows["Dataset type"]
    sample = load_sample_dataset()
    assert sample.metadata.cadence_scope is not None and sample.is_sample
    assert {o.opportunity_id for o in prod.opportunities}.isdisjoint({o.opportunity_id for o in sample.opportunities})


def test_legacy_production_payload_does_not_change_the_sample_dataset(write_production_payload):
    before = [(o.opportunity_id, tuple(o.matched_employee_ids)) for o in load_sample_dataset().opportunities]
    base = write_production_payload()
    legacy = base.to_payload_dict()
    legacy["schema_version"] = "2.0"
    legacy["account_memberships"] = []
    paths.production_payload_file().write_text(json.dumps(legacy))
    prod = load_production_dataset()
    assert prod.status == "membership_unavailable"
    assert [(o.opportunity_id, tuple(o.matched_employee_ids)) for o in load_sample_dataset().opportunities] == before


# --------------------------------------------------------------------------- Python / JavaScript parity
def test_python_and_javascript_agree_on_the_opportunity_level_regression_fixture():
    from test_js_parity import NODE, verify_dataset
    if NODE is None:
        pytest.skip("node is not installed")
    payload, a, reports, _m = generate_membership_regression_fixture()
    paths.production_employees_file().write_text(json.dumps(_employee_json([a] + reports)))
    paths.production_payload_file().write_text(json.dumps(payload))
    ds = load_production_dataset(2027)
    verify_dataset(ds)
    team = build_report_payload(ds, SCOPE_TEAM, TEAM_ENTITY_ID, TOTAL, vm.AnalyticalFilters(), vm.collection_status(ds))
    from test_js_parity import run_node
    cases = [{"key": v, "view": v, "basis": "tot", "target": team["targets"][v],
              "filters": {"q": [], "c": [], "s": [], "o": []}} for v in ("emp_a", "emp_b", TEAM_ENTITY_ID)]
    res = {r["key"]: r["annual"] for r in run_node(team, cases)["results"]}
    assert (res["emp_a"]["count"], res["emp_a"]["open"]) == (2, 1_500_000)
    assert (res["emp_b"]["count"], res["emp_b"]["open"]) == (2, 1_250_000)
    assert (res[TEAM_ENTITY_ID]["count"], res[TEAM_ENTITY_ID]["open"], res[TEAM_ENTITY_ID]["accounts"]) == (3, 1_750_000, 1)
