"""Tests for configuration loading, target validation, and payload parsing (Milestone 2).

All test data uses fictional names and synthetic identifiers.
"""
import json
import pytest
from pathlib import Path

from dashboard.config import load_employee_config, load_target_config, parse_payload
from dashboard.membership import EmployeeMatcher
from dashboard.models import (
    Employee,
    EmployeeRole,
    MembershipVerificationStatus,
    TargetConfig,
)


def test_load_employee_example_config():
    example_path = Path(__file__).resolve().parent.parent / "config" / "employees.example.json"
    manager, direct_reports, matcher = load_employee_config(example_path)

    assert manager.role == EmployeeRole.MANAGER
    assert manager.employee_id == "emp_fictional_manager"
    assert len(direct_reports) == 4
    assert len(matcher.employees) == 5

    # Match fictional manager
    assert matcher.match_name("Alex Chen") == manager
    assert matcher.match_name("Alexander Chen") == manager


def test_load_employee_config_invalid_json(tmp_path):
    bad_file = tmp_path / "bad.json"
    bad_file.write_text("{not-valid-json", encoding="utf-8")

    with pytest.raises(ValueError, match="Invalid JSON"):
        load_employee_config(bad_file)


def test_load_employee_config_missing_manager(tmp_path):
    bad_file = tmp_path / "no_mgr.json"
    bad_file.write_text(json.dumps({"direct_reports": []}), encoding="utf-8")

    with pytest.raises(ValueError, match="missing required 'manager'"):
        load_employee_config(bad_file)


def test_load_employee_config_nonexistent(tmp_path):
    nonexistent = tmp_path / "does_not_exist.json"
    with pytest.raises(FileNotFoundError):
        load_employee_config(nonexistent)


def test_load_target_example_config():
    example_path = Path(__file__).resolve().parent.parent / "config" / "targets.example.json"
    targets = load_target_config(example_path)

    assert "team_entire" in targets
    team_target = targets["team_entire"]
    assert team_target.target_year == 2027
    assert team_target.annual_quota is None  # Defaults to None
    assert team_target.annual_pipeline_target is None
    assert team_target.quarterly_quotas["Q1"] is None
    assert team_target.pipeline_coverage_multiplier == 4.0


def test_load_target_config_invalid_json(tmp_path):
    bad_file = tmp_path / "bad_targets.json"
    bad_file.write_text("{invalid", encoding="utf-8")

    with pytest.raises(ValueError, match="Invalid JSON"):
        load_target_config(bad_file)


def test_target_config_negative_rejected():
    with pytest.raises(ValueError, match="cannot be negative"):
        TargetConfig(entity_id="emp_01", annual_quota=-1000.0)

    with pytest.raises(ValueError, match="cannot be negative"):
        TargetConfig(entity_id="emp_01", quarterly_quotas={"Q1": -50.0, "Q2": 100.0, "Q3": 100.0, "Q4": 100.0})

    with pytest.raises(ValueError, match="cannot be negative"):
        TargetConfig(entity_id="emp_01", pipeline_coverage_multiplier=-2.0)


def test_target_config_safe_division():
    # Target with None or 0 quota
    cfg_none = TargetConfig(entity_id="emp_01", annual_quota=None)
    assert cfg_none.safe_coverage_ratio(1000000.0) is None
    assert cfg_none.safe_attainment_ratio(500000.0) is None

    cfg_zero = TargetConfig(entity_id="emp_01", annual_quota=0.0)
    assert cfg_zero.safe_coverage_ratio(1000000.0) is None
    assert cfg_zero.safe_attainment_ratio(500000.0) is None

    cfg_valid = TargetConfig(entity_id="emp_01", annual_quota=1000000.0)
    assert cfg_valid.safe_coverage_ratio(4000000.0) == 4.0
    assert cfg_valid.safe_attainment_ratio(750000.0) == 0.75


def test_parse_legacy_payload_unassigned():
    """Legacy payloads must NOT automatically assign opportunities to employees."""
    legacy_payload = {
        "opportunities": [
            {
                "Opportunity Legacy Id": "006_LEGACY_1",
                "Opportunity Name": "Legacy Deal",
                "Account Name": "Acme",
                "Amount": "100000",
                "Opportunity Owner": "Alex Chen",  # Even if owner matches an employee name!
            }
        ],
        "products": [
            {
                "_oppId": "006_LEGACY_1",
                "Product": "Security Software",
                "Estimated Total": "100000",
            }
        ],
    }

    opps, prods, accts, meta = parse_payload(legacy_payload)

    assert meta.schema_version == "1.0"
    assert meta.completion_status == "legacy"
    assert len(opps) == 1
    assert opps[0].opportunity_id == "006_LEGACY_1"
    # Verification status must be LEGACY_UNAVAILABLE
    assert opps[0].verification_status == MembershipVerificationStatus.LEGACY_UNAVAILABLE
    # Matched employee IDs must be empty (ownership does not assign credit)
    assert opps[0].matched_employee_ids == []
    assert len(prods) == 1


def test_parse_versioned_v2_payload_with_matching():
    emp1 = Employee(employee_id="emp_01", display_name="Alex Chen", aliases=["Alexander Chen", "A. Chen"])
    emp2 = Employee(employee_id="emp_02", display_name="Jordan Taylor")
    matcher = EmployeeMatcher([emp1, emp2])

    v2_payload = {
        "schema_version": "2.0",
        "metadata": {
            "collected_at": "2026-12-10T12:00:00Z",
            "collection_scope": "all_opportunities",
            "completion_status": "completed",
        },
        "account_memberships": [
            {
                "account_id": "001_ACCT_1",
                "account_name": "Alpha Corp",
                "raw_member_names": ["Alexander Chen", "Non Configured Person"],
            },
            {
                "account_id": "001_ACCT_2",
                "account_name": "Beta Corp",
                "raw_member_names": ["Other Person"],
            },
            {
                "account_id": "001_ACCT_3",
                "account_name": "Gamma Corp",
                "raw_member_names": [],
            },
        ],
        "opportunities": [
            {
                "opportunity_id": "006_OPP_1",
                "name": "Alpha Cloud Deal",
                "account_id": "001_ACCT_1",
                "account_name": "Alpha Corp",
                "original_amount": 300000.0,
            },
            {
                "opportunity_id": "006_OPP_2",
                "name": "Beta Security Deal",
                "account_id": "001_ACCT_2",
                "account_name": "Beta Corp",
                "original_amount": 150000.0,
            },
            {
                "opportunity_id": "006_OPP_3",
                "name": "Gamma Empty Deal",
                "account_id": "001_ACCT_3",
                "account_name": "Gamma Corp",
                "original_amount": 75000.0,
            },
        ],
        "products": [],
    }

    opps, prods, accts, meta = parse_payload(v2_payload, matcher=matcher)

    assert meta.schema_version == "2.0"
    assert len(accts) == 3

    # Alpha Corp account team matched emp_01
    acct1 = next(a for a in accts if a.account_id == "001_ACCT_1")
    assert acct1.matched_employee_ids == ["emp_01"]
    assert acct1.verification_status == MembershipVerificationStatus.VERIFIED_MATCHED

    # Beta Corp account team had no matching employees
    acct2 = next(a for a in accts if a.account_id == "001_ACCT_2")
    assert acct2.matched_employee_ids == []
    assert acct2.verification_status == MembershipVerificationStatus.VERIFIED_NO_MATCH

    # Gamma Corp account team was empty
    acct3 = next(a for a in accts if a.account_id == "001_ACCT_3")
    assert acct3.matched_employee_ids == []
    assert acct3.verification_status == MembershipVerificationStatus.VERIFIED_EMPTY

    # Opp 1 inherited emp_01
    opp1 = next(o for o in opps if o.opportunity_id == "006_OPP_1")
    assert opp1.matched_employee_ids == ["emp_01"]
    assert opp1.verification_status == MembershipVerificationStatus.VERIFIED_MATCHED

    # Opp 2 inherited no matching employees
    opp2 = next(o for o in opps if o.opportunity_id == "006_OPP_2")
    assert opp2.matched_employee_ids == []
    assert opp2.verification_status == MembershipVerificationStatus.VERIFIED_NO_MATCH

    # Opp 3 inherited empty status
    opp3 = next(o for o in opps if o.opportunity_id == "006_OPP_3")
    assert opp3.matched_employee_ids == []
    assert opp3.verification_status == MembershipVerificationStatus.VERIFIED_EMPTY
