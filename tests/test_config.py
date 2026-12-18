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


def _matcher():
    emp1 = Employee(employee_id="emp_01", display_name="Alex Chen", aliases=["Alexander Chen", "A. Chen"])
    emp2 = Employee(employee_id="emp_02", display_name="Jordan Taylor")
    return EmployeeMatcher([emp1, emp2])


def _opp(oid, account="001_ACCT_1", amount=100000.0):
    return {"opportunity_id": oid, "name": f"Deal {oid}", "account_id": account, "account_name": "Alpha Corp", "original_amount": amount}


def _team(oid, names, status, source="opportunity_team", ids=()):
    return {"opportunity_id": oid, "raw_member_names": names, "matched_employee_ids": list(ids),
            "verification_status": status, "source": source, "extracted_at": "2026-12-10T12:00:00Z"}


def test_parse_v3_payload_applies_opportunity_level_membership():
    payload = {
        "schema_version": "3.0",
        "metadata": {"collected_at": "2026-12-10T12:00:00Z", "collection_scope": "ibm_consulting_cadence", "completion_status": "completed"},
        "opportunities": [_opp("006_OPP_1"), _opp("006_OPP_2"), _opp("006_OPP_3"), _opp("006_OPP_4")],
        "opportunity_memberships": [
            _team("006_OPP_1", ["Alexander Chen", "Non Configured Person"], "verified_matched"),
            _team("006_OPP_2", ["Other Person"], "verified_no_match"),
            _team("006_OPP_3", [], "verified_empty"),
            # 006_OPP_4 has no Opportunity Team record at all
        ],
    }
    opps, prods, mems, meta = parse_payload(payload, matcher=_matcher())
    by_id = {o.opportunity_id: o for o in opps}
    assert meta.schema_version == "3.0" and len(mems) == 3 and prods == []
    # All four opportunities share ONE account but each has its own membership outcome.
    assert by_id["006_OPP_1"].matched_employee_ids == ["emp_01"]
    assert by_id["006_OPP_1"].verification_status == MembershipVerificationStatus.VERIFIED_MATCHED
    assert by_id["006_OPP_1"].membership_source == "opportunity_team"
    assert by_id["006_OPP_1"].membership_extracted_at == "2026-12-10T12:00:00Z"
    assert by_id["006_OPP_2"].verification_status == MembershipVerificationStatus.VERIFIED_NO_MATCH
    assert by_id["006_OPP_3"].verification_status == MembershipVerificationStatus.VERIFIED_EMPTY
    assert by_id["006_OPP_4"].verification_status == MembershipVerificationStatus.UNVERIFIED
    assert by_id["006_OPP_4"].matched_employee_ids == []


def test_v3_membership_is_derived_locally_and_cannot_be_forged_through_employee_ids():
    payload = {
        "schema_version": "3.0",
        "opportunities": [_opp("006_A"), _opp("006_B"), _opp("006_C"), _opp("006_D"), _opp("006_E")],
        "opportunity_memberships": [
            _team("006_A", ["Somebody Else"], "verified_matched", ids=["emp_01"]),        # names say nobody configured
            _team("006_B", ["Jordan Taylor"], "verified_no_match"),                      # names say emp_02 -> re-derived
            _team("006_C", [], "timeout", ids=["emp_01"]),                               # unverified cannot grant
            _team("006_D", ["Alex Chen"], "verified_matched", source="account_team"),    # wrong source never verifies
            _team("006_E", [], "verified_matched"),                                      # claim without any evidence
        ],
    }
    by_id = {o.opportunity_id: o for o in parse_payload(payload, matcher=_matcher())[0]}
    assert by_id["006_A"].verification_status == MembershipVerificationStatus.VERIFIED_NO_MATCH and by_id["006_A"].matched_employee_ids == []
    assert by_id["006_B"].verification_status == MembershipVerificationStatus.VERIFIED_MATCHED and by_id["006_B"].matched_employee_ids == ["emp_02"]
    assert by_id["006_C"].verification_status == MembershipVerificationStatus.TIMEOUT and by_id["006_C"].matched_employee_ids == []
    assert by_id["006_D"].verification_status == MembershipVerificationStatus.UNVERIFIED and by_id["006_D"].matched_employee_ids == []
    assert by_id["006_E"].verification_status == MembershipVerificationStatus.PARSING_ERROR and by_id["006_E"].matched_employee_ids == []


def test_v3_membership_without_status_or_source_is_unverified():
    payload = {"schema_version": "3.0", "opportunities": [_opp("006_A"), _opp("006_B")],
               "opportunity_memberships": [{"opportunity_id": "006_A", "raw_member_names": ["Alex Chen"], "source": "opportunity_team"},
                                           {"opportunity_id": "006_B", "raw_member_names": ["Alex Chen"], "verification_status": "verified_matched"}]}
    opps = parse_payload(payload, matcher=_matcher())[0]
    assert all(o.verification_status == MembershipVerificationStatus.UNVERIFIED and o.matched_employee_ids == [] for o in opps)


def test_legacy_v2_account_level_membership_is_rejected():
    """REVISED in M5.1R: a 2.0 payload used to assign employees through Account Team inheritance."""
    v2_payload = {
        "schema_version": "2.0",
        "metadata": {"collected_at": "2026-12-10T12:00:00Z", "collection_scope": "all_opportunities", "completion_status": "completed"},
        "account_memberships": [{"account_id": "001_ACCT_1", "account_name": "Alpha Corp",
                                "raw_member_names": ["Alexander Chen"], "matched_employee_ids": ["emp_01"],
                                "verification_status": "verified_matched"}],
        "opportunities": [dict(_opp("006_OPP_1"), matched_employee_ids=["emp_01"], verification_status="verified_matched")],
        "products": [],
    }
    opps, _prods, mems, meta = parse_payload(v2_payload, matcher=_matcher())
    assert meta.schema_version == "2.0" and mems == []
    assert opps[0].verification_status == MembershipVerificationStatus.LEGACY_UNAVAILABLE
    assert opps[0].matched_employee_ids == [] and opps[0].membership_source is None
    assert meta.diagnostics["legacy_membership_rejected"] is True
    assert meta.diagnostics["legacy_account_membership_records_ignored"] == 1
    from dashboard.association import filter_by_employee, filter_entire_team
    assert filter_by_employee(opps, "emp_01") == [] and filter_entire_team(opps, ["emp_01"]) == []


def test_unknown_future_schema_is_treated_as_legacy():
    opps, _p, _m, meta = parse_payload({"schema_version": "9.9", "opportunities": [_opp("006_X")],
                                        "opportunity_memberships": [_team("006_X", ["Alex Chen"], "verified_matched")]}, matcher=_matcher())
    assert opps[0].verification_status == MembershipVerificationStatus.LEGACY_UNAVAILABLE and meta.diagnostics["legacy_schema_version"] == "9.9"


def test_v3_cadence_scope_is_parsed_and_status_rederived():
    scope = {"requested": {"ibm_cons_market": "CAN BU", "offering_market": "Cybersecurity", "relative_quarters": ["NQ", "NQ+1", "NQ+2", "NQ+3"]},
             "observed_filters": {"ibm_cons_market": "CAN BU"}, "scope_verification_status": "verified",
             "periods": [{"relative_label": "NQ", "actual_label": "Observed Period", "start_date": "2027-10-01", "end_date": "2027-12-31", "mapping_verified": True}]}
    meta = parse_payload({"schema_version": "3.0", "metadata": {"cadence_scope": scope}, "opportunities": []})[3]
    assert meta.cadence_scope.verification_status.value == "partially_verified"       # the claimed "verified" is ignored
    assert meta.cadence_scope.periods[0].actual_label == "Observed Period" and not meta.cadence_scope.period_mapping_verified


def test_opportunity_collection_periods_are_normalised_and_merged_across_duplicate_records():
    payload = {"schema_version": "3.0",
               "opportunities": [dict(_opp("006_A"), collection_periods=["NQ + 1"]), dict(_opp("006_A"), collection_periods=["NQ"]),
                                 dict(_opp("006_A"), collection_periods=["Q3 FY27"])],
               "opportunity_memberships": []}
    opps = parse_payload(payload)[0]
    assert len(opps) == 1 and opps[0].collection_periods == ["NQ", "NQ+1"]          # unrecognised labels are not invented
