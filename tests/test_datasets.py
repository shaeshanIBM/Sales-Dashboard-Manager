"""Data-source loading: exactly two sources, production empty/setup/legacy states, isolation."""
from __future__ import annotations

import json

import pytest

from dashboard import paths
from dashboard import viewmodel as vm
from dashboard.classification import Classification, save_classification
from dashboard.datasets import (
    SOURCE_PRODUCTION,
    SOURCE_SAMPLE,
    STATUS_ERROR,
    STATUS_MEMBERSHIP_UNAVAILABLE,
    STATUS_NO_DATA,
    STATUS_OK,
    STATUS_SETUP_REQUIRED,
    TEAM_ENTITY_ID,
    load_dataset,
    load_production_dataset,
    load_sample_dataset,
)
from dashboard.metrics import AmountBasis


def test_exactly_two_data_sources():
    assert load_dataset(SOURCE_SAMPLE).is_sample
    assert not load_dataset(SOURCE_PRODUCTION).is_sample
    for bad in ("salesforce", "excel", "csv", ""):
        with pytest.raises(ValueError):
            load_dataset(bad)


def test_sample_dataset_is_labelled_and_has_five_employees_and_six_views(sample_ds):
    assert sample_ds.is_sample and sample_ds.status == STATUS_OK
    assert len(sample_ds.employees) == 5 and len(vm.view_options(sample_ds)) == 6
    assert all(o.is_sample_data for o in sample_ds.opportunities)
    assert sample_ds.metadata.diagnostics["is_sample_data"] is True


def test_sample_is_deterministic():
    a, b = load_sample_dataset(), load_sample_dataset()
    assert [(o.opportunity_id, o.original_amount) for o in a.opportunities] == [(o.opportunity_id, o.original_amount) for o in b.opportunities]


def test_production_setup_required_without_employee_config():
    ds = load_production_dataset()
    assert ds.status == STATUS_SETUP_REQUIRED and not ds.has_employees and ds.opportunities == []
    assert "employees.example.json" in ds.status_message           # actionable, no crash
    assert vm.collection_status(ds).code == "setup_required"
    assert vm.view_options(ds) == []


def test_production_invalid_employee_config_is_a_setup_message_not_a_crash():
    paths.production_employees_file().write_text("{not json")
    ds = load_production_dataset()
    assert ds.status == STATUS_SETUP_REQUIRED and "invalid" in ds.status_message.lower()


def test_production_never_falls_back_to_example_or_sample_employees():
    ds = load_production_dataset()
    assert ds.employees == []
    assert not any(e.display_name in ("Jordan Miller", "Alex Chen") for e in ds.employees)


def test_production_empty_state_shows_no_fictional_values(write_production_employees):
    write_production_employees()
    ds = load_production_dataset()
    assert ds.status == STATUS_NO_DATA and ds.has_employees and ds.opportunities == []
    assert len(vm.view_options(ds)) == 6                                # selector available while waiting
    assert vm.collection_status(ds).code == "no_data"
    assert not ds.is_sample and ds.targets_path == paths.production_targets_file()


def test_production_payload_from_extension_shape_loads_and_matches_sample_baseline(write_production_payload):
    write_production_payload()
    ds = load_production_dataset()
    assert ds.status == STATUS_OK and not ds.is_sample
    team = vm.annual_metrics(ds, TEAM_ENTITY_ID, AmountBasis.TOTAL)
    assert (team.opportunity_count, team.account_count, team.open_pipeline) == (69, 21, 58_031_600)
    # Production has no targets configured: unavailable, never borrowed from the sample.
    assert team.annual_pipeline_target is None and team.pipeline_target_attainment is None


def test_legacy_payload_has_no_membership_and_is_not_assigned_by_owner(write_production_employees):
    base = write_production_employees()
    owner = base.employees[1].display_name                              # owner matches a configured employee name
    legacy = {
        "opportunities": [{"Opportunity Legacy Id": "006_L1", "Opportunity Name": "Legacy Deal", "Account Name": "Acme",
                           "Amount": "100000", "Opportunity Owner": owner, "Stage": "Proposal", "Close Date": "2027-03-01"}],
        "products": [{"_oppId": "006_L1", "Product": "Security Software", "Estimated Total": "100000"}],
    }
    paths.production_payload_file().write_text(json.dumps(legacy))
    ds = load_production_dataset()
    assert ds.status == STATUS_MEMBERSHIP_UNAVAILABLE and ds.legacy_opportunity_count == 1
    msg = ds.status_message.lower()
    assert "legacy" in msg and "opportunity team" in msg and "account team" not in msg.replace("account-level", "")
    assert vm.collection_status(ds).code == "membership_unavailable"
    for view in vm.view_options(ds):
        assert vm.scope_for_view(ds, view.view_id) == [], view.label
    assert vm.annual_metrics(ds, ds.employees[1].employee_id, AmountBasis.TOTAL).opportunity_count == 0


def test_unreadable_payload_is_reported_as_error(write_production_employees):
    write_production_employees()
    paths.production_payload_file().write_text("{broken")
    ds = load_production_dataset()
    assert ds.status == STATUS_ERROR
    assert vm.collection_status(ds).code == "failed"


def test_sample_and_production_classification_are_separate_files(write_production_payload):
    write_production_payload()
    assert paths.sample_classification_file() != paths.production_classification_file()
    save_classification(paths.production_classification_file(), Classification(security={"OnlyProd"}))
    assert "OnlyProd" not in load_sample_dataset().classification.security
    assert "OnlyProd" in load_production_dataset().classification.security
    save_classification(paths.sample_classification_file(), Classification(security={"OnlySample"}))
    assert "OnlySample" not in load_production_dataset().classification.security


def test_production_dataset_ignores_sample_target_file(write_production_payload):
    write_production_payload()
    paths.sample_targets_file().write_text(json.dumps({"schema_version": "1.1", "years": {"2027": {
        "team_target": {"entity_id": "team_entire", "target_year": 2027, "annual_pipeline_target": 5.0}}}}))
    assert load_production_dataset().target_configs == {}
    assert load_sample_dataset().target_configs[TEAM_ENTITY_ID].annual_pipeline_target == 5.0


def test_production_files_are_gitignored():
    from pathlib import Path
    ignore = (Path(__file__).resolve().parent.parent / ".gitignore").read_text()
    for pattern in ("data/", "config/employees.json", "config/targets.json"):
        assert pattern in ignore
