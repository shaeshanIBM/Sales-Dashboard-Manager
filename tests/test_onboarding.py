"""Automated Test Suite for Manager Configuration and Onboarding (M8.3).

Tests:
1. Manager identity configuration and validation.
2. Direct-report configuration (5 configured individuals: 1 manager + 4 direct reports).
3. Pipeline target and quota configuration (distinguishing pipeline target attainment from official quota attainment).
4. Fiscal-year reporting configuration.
5. Product classification configuration (Security / OEM).
6. Approved browser extension installation checks.
7. Local receiver pairing validation.
8. Configuration validation and conflict detection.
9. Configuration backup, listing, and restoration lifecycle with safety backups and permission checks.
10. Safe handling of missing or invalid configuration.
11. CLI utility (scripts/onboarding.py) execution and JSON outputs.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from dashboard import paths
from dashboard.config import load_employee_config, load_target_config
from dashboard.models import EmployeeRole
from dashboard.onboarding import (
    EXPECTED_TEAM_SIZE,
    TEMPLATE_DIRECT_REPORTS,
    TEMPLATE_MANAGER_NAME,
    backup_configuration,
    get_onboarding_status,
    init_production_employee_config,
    list_backups,
    restore_configuration,
    validate_all_configurations,
    validate_classification_configuration,
    validate_employee_configuration,
    validate_pairing_configuration,
    validate_target_configuration,
)


@pytest.fixture
def temp_config_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Isolated temporary config and data environment."""
    cfg_dir = tmp_path / "config"
    dat_dir = tmp_path / "data"
    cfg_dir.mkdir(parents=True, exist_ok=True)
    dat_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setenv("SALES_DASHBOARD_CONFIG_DIR", str(cfg_dir))
    monkeypatch.setenv("SALES_DASHBOARD_DATA_DIR", str(dat_dir))

    return cfg_dir, dat_dir


def test_validate_missing_employee_config(temp_config_env):
    cfg_dir, _ = temp_config_env
    res = validate_employee_configuration(cfg_dir / "employees.json")
    assert not res.is_valid
    assert res.error_count >= 1
    assert any(i.code == "EMP-MISSING" for i in res.issues)


def test_validate_invalid_json_employee_config(temp_config_env):
    cfg_dir, _ = temp_config_env
    p = cfg_dir / "employees.json"
    p.write_text("{ invalid json ...", encoding="utf-8")

    res = validate_employee_configuration(p)
    assert not res.is_valid
    assert any(i.code == "EMP-JSON-INVALID" for i in res.issues)


def test_validate_missing_manager_or_reports(temp_config_env):
    cfg_dir, _ = temp_config_env
    p = cfg_dir / "employees.json"

    # Missing manager
    p.write_text(json.dumps({"schema_version": "1.0", "direct_reports": []}), encoding="utf-8")
    res = validate_employee_configuration(p)
    assert not res.is_valid
    assert any(i.code == "EMP-MANAGER-MISSING" for i in res.issues)

    # Empty manager display_name
    p.write_text(
        json.dumps({
            "schema_version": "1.0",
            "manager": {"employee_id": "emp_mgr", "display_name": "", "role": "manager"},
            "direct_reports": [],
        }),
        encoding="utf-8",
    )
    res = validate_employee_configuration(p)
    assert not res.is_valid
    assert any(i.code == "EMP-MANAGER-NAME-EMPTY" for i in res.issues)


def test_validate_valid_fictional_employee_config(temp_config_env):
    cfg_dir, _ = temp_config_env
    p = cfg_dir / "employees.json"

    valid_fictional = {
        "schema_version": "1.0",
        "manager": {
            "employee_id": "emp_fictional_manager",
            "display_name": "Alex Chen",
            "role": "manager",
            "aliases": ["A. Chen"],
            "salesforce_user_id": None,
        },
        "direct_reports": [
            {"employee_id": "emp_fictional_rep_1", "display_name": "Jordan Taylor", "role": "direct_report", "aliases": ["J. Taylor"], "salesforce_user_id": None},
            {"employee_id": "emp_fictional_rep_2", "display_name": "Morgan Lee", "role": "direct_report", "aliases": ["M. Lee"], "salesforce_user_id": None},
            {"employee_id": "emp_fictional_rep_3", "display_name": "Casey Smith", "role": "direct_report", "aliases": ["C. Smith"], "salesforce_user_id": None},
            {"employee_id": "emp_fictional_rep_4", "display_name": "Sam Patel", "role": "direct_report", "aliases": ["S. Patel"], "salesforce_user_id": None},
        ],
    }
    p.write_text(json.dumps(valid_fictional, indent=2), encoding="utf-8")

    res = validate_employee_configuration(p)
    assert res.is_valid
    assert res.error_count == 0
    assert res.summary["total_individuals"] == 5
    assert "fingerprint" in res.summary
    assert any(i.code == "EMP-VALID" for i in res.issues)


def test_validate_duplicate_id_and_name_conflict(temp_config_env):
    cfg_dir, _ = temp_config_env
    p = cfg_dir / "employees.json"

    # Duplicate employee_id
    duplicate_id_config = {
        "schema_version": "1.0",
        "manager": {"employee_id": "emp_dup", "display_name": "Alex Chen", "role": "manager", "aliases": []},
        "direct_reports": [
            {"employee_id": "emp_dup", "display_name": "Jordan Taylor", "role": "direct_report", "aliases": []},
            {"employee_id": "emp_rep_2", "display_name": "Morgan Lee", "role": "direct_report", "aliases": []},
            {"employee_id": "emp_rep_3", "display_name": "Casey Smith", "role": "direct_report", "aliases": []},
            {"employee_id": "emp_rep_4", "display_name": "Sam Patel", "role": "direct_report", "aliases": []},
        ],
    }
    p.write_text(json.dumps(duplicate_id_config, indent=2), encoding="utf-8")
    res = validate_employee_configuration(p)
    assert not res.is_valid
    assert any(i.code == "EMP-CONFLICT-OR-DUPLICATE" for i in res.issues)

    # Conflicting alias / normalized name
    conflict_name_config = {
        "schema_version": "1.0",
        "manager": {"employee_id": "emp_1", "display_name": "Alex Chen", "role": "manager", "aliases": ["Jordan Taylor"]},
        "direct_reports": [
            {"employee_id": "emp_2", "display_name": "Jordan Taylor", "role": "direct_report", "aliases": []},
            {"employee_id": "emp_3", "display_name": "Morgan Lee", "role": "direct_report", "aliases": []},
            {"employee_id": "emp_4", "display_name": "Casey Smith", "role": "direct_report", "aliases": []},
            {"employee_id": "emp_5", "display_name": "Sam Patel", "role": "direct_report", "aliases": []},
        ],
    }
    p.write_text(json.dumps(conflict_name_config, indent=2), encoding="utf-8")
    res = validate_employee_configuration(p)
    assert not res.is_valid
    assert any(i.code == "EMP-CONFLICT-OR-DUPLICATE" for i in res.issues)


def test_validate_target_configuration_optional_missing(temp_config_env):
    cfg_dir, _ = temp_config_env
    res = validate_target_configuration(cfg_dir / "targets.json")
    assert res.is_valid
    assert res.error_count == 0
    assert any(i.code == "TGT-NOT-CONFIGURED" for i in res.issues)


def test_validate_target_configuration_valid_and_invalid(temp_config_env):
    cfg_dir, _ = temp_config_env
    p = cfg_dir / "targets.json"

    # Valid targets
    valid_targets = {
        "schema_version": "1.1",
        "years": {
            "2027": {
                "team_target": {
                    "entity_id": "team_entire",
                    "target_year": 2027,
                    "annual_quota": 40000000.0,
                    "annual_pipeline_target": 40000000.0,
                    "quarterly_quotas": {"Q1": 10000000.0, "Q2": 10000000.0, "Q3": 10000000.0, "Q4": 10000000.0},
                    "quarterly_pipeline_targets": {"Q1": 10000000.0, "Q2": 10000000.0, "Q3": 10000000.0, "Q4": 10000000.0},
                    "pipeline_coverage_multiplier": 4.0,
                },
                "employee_targets": {
                    "emp_1": {
                        "entity_id": "emp_1",
                        "target_year": 2027,
                        "annual_quota": 8000000.0,
                        "annual_pipeline_target": 8000000.0,
                        "quarterly_quotas": {"Q1": 2000000.0, "Q2": 2000000.0, "Q3": 2000000.0, "Q4": 2000000.0},
                        "quarterly_pipeline_targets": {"Q1": 2000000.0, "Q2": 2000000.0, "Q3": 2000000.0, "Q4": 2000000.0},
                        "pipeline_coverage_multiplier": 4.0,
                    }
                },
            }
        },
    }
    p.write_text(json.dumps(valid_targets, indent=2), encoding="utf-8")
    res = validate_target_configuration(p, configured_employee_ids=["emp_1", "emp_2"])
    assert res.is_valid
    assert res.error_count == 0
    assert 2027 in res.summary["configured_years"]

    # Negative target
    invalid_neg = json.loads(json.dumps(valid_targets))
    invalid_neg["years"]["2027"]["employee_targets"]["emp_1"]["annual_quota"] = -5000.0
    p.write_text(json.dumps(invalid_neg, indent=2), encoding="utf-8")
    res_neg = validate_target_configuration(p)
    assert not res_neg.is_valid
    assert any(i.code == "TGT-NEGATIVE-VALUE" for i in res_neg.issues)


def test_validate_classification_configuration(temp_config_env):
    _, dat_dir = temp_config_env
    p = dat_dir / "security_products.json"

    # Missing is optional / valid default
    res = validate_classification_configuration(p)
    assert res.is_valid
    assert any(i.code == "CLS-NOT-CONFIGURED" for i in res.issues)

    # Valid classification
    valid_cls = {
        "security": ["IBM QRadar SIEM", "IBM Guardium Data Protection"],
        "not_security": ["IBM Maximo Application Suite", "Red Hat OpenShift"],
        "oem": ["Vendor Security Appliance"],
        "not_oem": ["IBM Cloud Satellite"],
    }
    p.write_text(json.dumps(valid_cls, indent=2), encoding="utf-8")
    res_val = validate_classification_configuration(p)
    assert res_val.is_valid
    assert res_val.summary["security_count"] == 2
    assert res_val.summary["not_security_count"] == 2

    # Overlap conflict
    conflict_cls = {
        "security": ["IBM QRadar SIEM"],
        "not_security": ["IBM QRadar SIEM"],
        "oem": [],
        "not_oem": [],
    }
    p.write_text(json.dumps(conflict_cls, indent=2), encoding="utf-8")
    res_conflict = validate_classification_configuration(p)
    assert any(i.code == "CLS-SECURITY-CONFLICT" for i in res_conflict.issues)


def test_backup_and_restore_lifecycle(temp_config_env):
    cfg_dir, dat_dir = temp_config_env

    # 1. Initialize sample configs
    emp_path = cfg_dir / "employees.json"
    tgt_path = cfg_dir / "targets.json"
    cls_path = dat_dir / "security_products.json"

    emp_data = {
        "schema_version": "1.0",
        "manager": {"employee_id": "emp_mgr", "display_name": "Test Manager", "role": "manager", "aliases": []},
        "direct_reports": [
            {"employee_id": "emp_r1", "display_name": "Rep One", "role": "direct_report", "aliases": []},
            {"employee_id": "emp_r2", "display_name": "Rep Two", "role": "direct_report", "aliases": []},
            {"employee_id": "emp_r3", "display_name": "Rep Three", "role": "direct_report", "aliases": []},
            {"employee_id": "emp_r4", "display_name": "Rep Four", "role": "direct_report", "aliases": []},
        ],
    }
    emp_path.write_text(json.dumps(emp_data, indent=2), encoding="utf-8")

    tgt_data = {"schema_version": "1.1", "years": {"2027": {"team_target": {"annual_quota": 1000000.0}}}}
    tgt_path.write_text(json.dumps(tgt_data, indent=2), encoding="utf-8")

    cls_data = {"security": ["Prod A"], "not_security": ["Prod B"], "oem": [], "not_oem": []}
    cls_path.write_text(json.dumps(cls_data, indent=2), encoding="utf-8")

    # 2. Run backup
    bk_res = backup_configuration(backup_name="test_backup")
    assert bk_res.success
    assert bk_res.backup_path is not None
    assert bk_res.backup_path.exists()
    assert len(bk_res.files_included) == 3

    # Check restricted permissions on backup file
    try:
        mode = bk_res.backup_path.stat().st_mode & 0o777
        assert (mode & 0o077) == 0  # no permissions for group/others on POSIX
    except OSError:
        pass

    # 3. List backups
    b_list = list_backups()
    assert len(b_list) >= 1
    assert b_list[0].filename == "test_backup.json"
    assert b_list[0].employee_count == 5
    assert b_list[0].has_classification

    # 4. Modify configs (simulate accidental corruption or changes)
    emp_path.write_text(json.dumps({"schema_version": "1.0", "manager": {"employee_id": "corrupt"}}), encoding="utf-8")
    tgt_path.unlink()

    # 5. Restore from backup
    rst_res = restore_configuration(bk_res.backup_path, create_safety_backup=True)
    assert rst_res.success
    assert "config/employees.json" in rst_res.restored_files
    assert "config/targets.json" in rst_res.restored_files
    assert rst_res.safety_backup_path is not None

    # Verify restored content
    restored_emp = json.loads(emp_path.read_text(encoding="utf-8"))
    assert restored_emp["manager"]["display_name"] == "Test Manager"
    assert tgt_path.exists()


def test_init_production_employee_config_idempotency(temp_config_env):
    cfg_dir, _ = temp_config_env
    p = cfg_dir / "employees.json"

    # 1. Create with defaults
    target, created = init_production_employee_config(force=False)
    assert created
    assert target.exists()

    content = json.loads(target.read_text(encoding="utf-8"))
    assert content["manager"]["display_name"] == TEMPLATE_MANAGER_NAME
    assert len(content["direct_reports"]) == 4
    for rep in content["direct_reports"]:
        assert rep["display_name"] in TEMPLATE_DIRECT_REPORTS

    # 2. Re-run without force (idempotent, does not overwrite)
    target2, created2 = init_production_employee_config(force=False)
    assert not created2

    # 3. Re-run with force
    target3, created3 = init_production_employee_config(manager_name="Custom Manager", force=True)
    assert created3
    content3 = json.loads(target3.read_text(encoding="utf-8"))
    assert content3["manager"]["display_name"] == "Custom Manager"


def test_init_template_uses_locally_supplied_names_via_cli(temp_config_env):
    """Real identities are supplied at run time (CLI), never from source code."""
    cfg_dir, dat_dir = temp_config_env
    env = {**os.environ, "SALES_DASHBOARD_CONFIG_DIR": str(cfg_dir), "SALES_DASHBOARD_DATA_DIR": str(dat_dir)}
    cmd = [sys.executable, str(paths.ROOT / "scripts" / "onboarding.py"), "--init-template",
           "--manager-name", "Local Manager"]
    for n in ("Local Report A", "Local Report B", "Local Report C", "Local Report D"):
        cmd += ["--direct-report", n]
    proc = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=60)
    assert proc.returncode == 0, proc.stderr
    content = json.loads((cfg_dir / "employees.json").read_text(encoding="utf-8"))
    assert content["manager"]["display_name"] == "Local Manager"
    assert [r["display_name"] for r in content["direct_reports"]] == [
        "Local Report A", "Local Report B", "Local Report C", "Local Report D"]

    # Existing private configuration is preserved on a repeat run
    proc2 = subprocess.run(cmd[:-6] + ["--manager-name", "Other"], capture_output=True, text=True, env=env, timeout=60)
    assert proc2.returncode == 0
    assert json.loads((cfg_dir / "employees.json").read_text(encoding="utf-8"))["manager"]["display_name"] == "Local Manager"


def test_guide_text_matches_actual_interface(temp_config_env):
    proc = subprocess.run([sys.executable, str(paths.ROOT / "scripts" / "onboarding.py"), "--guide"],
                          capture_output=True, text=True, timeout=60)
    assert proc.returncode == 0
    out = proc.stdout
    assert "Pair local receiver" in out and "Request Pairing" not in out
    assert "Which products are Security / OEM?" in out and "classification editor in the dashboard sidebar" not in out
    assert "Approve pairing" in out and "Extension pairing" in out


def test_get_onboarding_status_ten_areas(temp_config_env):
    report = get_onboarding_status()
    assert len(report.areas) == 10
    area_titles = [a.title for a in report.areas]

    assert any("Manager Identity" in t for t in area_titles)
    assert any("Direct-Report" in t for t in area_titles)
    assert any("Pipeline Target" in t for t in area_titles)
    assert any("Fiscal-Year" in t for t in area_titles)
    assert any("Product Classification" in t for t in area_titles)
    assert any("Browser Extension" in t for t in area_titles)
    assert any("Local Receiver Pairing" in t for t in area_titles)
    assert any("Configuration Validation" in t for t in area_titles)
    assert any("Backup and Restoration" in t for t in area_titles)
    assert any("Safe Handling" in t for t in area_titles)


def test_cli_onboarding_utility(temp_config_env):
    venv_python = sys.executable
    script = str(paths.ROOT / "scripts" / "onboarding.py")

    # 1. --status
    p_status = subprocess.run([venv_python, script, "--status"], capture_output=True, text=True)
    assert p_status.returncode in (0, 1)
    assert "Manager Configuration & Onboarding" in p_status.stdout

    # 2. --status --json
    p_json = subprocess.run([venv_python, script, "--status", "--json"], capture_output=True, text=True)
    assert p_json.returncode in (0, 1)
    data = json.loads(p_json.stdout)
    assert "areas" in data
    assert len(data["areas"]) == 10

    # 3. --guide
    p_guide = subprocess.run([venv_python, script, "--guide"], capture_output=True, text=True)
    assert p_guide.returncode == 0
    assert "MANAGER ONBOARDING & CONFIGURATION GUIDE" in p_guide.stdout

    # 4. --validate
    p_val = subprocess.run([venv_python, script, "--validate"], capture_output=True, text=True)
    assert p_val.returncode in (0, 1)
    assert "Configuration Validation Results" in p_val.stdout

    # 5. --backup and --list-backups
    p_bk = subprocess.run([venv_python, script, "--backup", "cli_test_backup"], capture_output=True, text=True)
    assert p_bk.returncode in (0, 1)

    p_list = subprocess.run([venv_python, script, "--list-backups"], capture_output=True, text=True)
    assert p_list.returncode == 0
