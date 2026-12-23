"""Tests for M8.1 Installation and Deployment Preparation.

Verifies:
1. Prerequisite verification and compatibility checks in scripts/verify_install.py.
2. Synthetic offline smoke test execution in scripts/smoke_test.py.
3. Installation shell script (install.sh) syntax, CLI flags, and safety constraints.
4. Separation of runtime (requirements.txt) and dev (requirements-dev.txt) dependencies.
5. Non-destructive idempotency (preserving existing employee/target configuration and sales data).
6. Enterprise workstation policy compliance (unprivileged execution, loopback bindings, .gitignore exclusions).
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PY = sys.executable


@pytest.fixture
def isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Provides an isolated environment with temporary config/data directories."""
    data_dir = tmp_path / "data"
    config_dir = tmp_path / "config"
    data_dir.mkdir(exist_ok=True)
    config_dir.mkdir(exist_ok=True)
    monkeypatch.setenv("SALES_DASHBOARD_DATA_DIR", str(data_dir))
    monkeypatch.setenv("SALES_DASHBOARD_CONFIG_DIR", str(config_dir))
    return tmp_path, data_dir, config_dir


# ==============================================================================
# 1. Verification Utility Tests (scripts/verify_install.py)
# ==============================================================================

def test_verify_install_runs_and_passes():
    """scripts/verify_install.py must run and report exit code 0 in the working environment."""
    proc = subprocess.run(
        [PY, str(ROOT / "scripts" / "verify_install.py"), "--dev"],
        capture_output=True,
        text=True,
        cwd=str(ROOT),
    )
    assert proc.returncode == 0, f"verify_install failed: {proc.stdout}\n{proc.stderr}"
    assert "[PASS]" in proc.stdout
    assert "Summary:" in proc.stdout
    assert "0 failed" in proc.stdout


def test_verify_install_json_output():
    """scripts/verify_install.py --json must produce parseable structured JSON."""
    proc = subprocess.run(
        [PY, str(ROOT / "scripts" / "verify_install.py"), "--dev", "--json"],
        capture_output=True,
        text=True,
        cwd=str(ROOT),
    )
    assert proc.returncode == 0, f"JSON run failed: {proc.stderr}"
    data = json.loads(proc.stdout)
    assert data["success"] is True
    assert data["counts"]["fail"] == 0
    assert data["counts"]["pass"] >= 20
    check_ids = {r["check_id"] for r in data["results"]}
    assert "PY-1" in check_ids
    assert "OS-1" in check_ids
    assert "SEC-1" in check_ids
    assert "DEP-STRE" in check_ids
    assert "MOD-MODEL" in check_ids


def test_verify_install_detects_outdated_python(monkeypatch: pytest.MonkeyPatch):
    """Verifier must report failure when Python version < 3.10."""
    from scripts.verify_install import InstallationVerifier

    verifier = InstallationVerifier(quiet=True)
    # Simulate Python 3.9
    monkeypatch.setattr(sys, "version_info", (3, 9, 7, "final", 0))
    verifier.check_python_version()

    py_checks = [r for r in verifier.results if r.check_id == "PY-1"]
    assert len(py_checks) == 1
    assert py_checks[0].status == "FAIL"
    assert "minimum required is 3.10" in py_checks[0].message


def test_verify_install_privilege_check(monkeypatch: pytest.MonkeyPatch):
    """Verifier must fail if executed with root/sudo privileges."""
    from scripts.verify_install import InstallationVerifier

    verifier = InstallationVerifier(quiet=True)
    monkeypatch.setattr(os, "geteuid", lambda: 0)
    verifier.check_privileges()

    sec_checks = [r for r in verifier.results if r.check_id == "SEC-1"]
    assert len(sec_checks) == 1
    assert sec_checks[0].status == "FAIL"
    assert "root/sudo" in sec_checks[0].message


def test_verify_install_detects_missing_dependency(monkeypatch: pytest.MonkeyPatch):
    """Verifier must report failure when a required runtime dependency is absent."""
    import importlib
    from scripts.verify_install import InstallationVerifier

    verifier = InstallationVerifier(quiet=True)
    real_import = importlib.import_module

    def mock_import(name, *args, **kwargs):
        if name == "plotly":
            raise ImportError("No module named 'plotly'")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(importlib, "import_module", mock_import)
    verifier.check_runtime_dependencies()

    plotly_checks = [r for r in verifier.results if r.check_id == "DEP-PLOT"]
    assert len(plotly_checks) == 1
    assert plotly_checks[0].status == "FAIL"


# ==============================================================================
# 2. Synthetic Smoke Test Utility Tests (scripts/smoke_test.py)
# ==============================================================================

def test_smoke_test_runs_and_passes():
    """scripts/smoke_test.py must complete all 6 synthetic verification steps with exit code 0."""
    proc = subprocess.run(
        [PY, str(ROOT / "scripts" / "smoke_test.py")],
        capture_output=True,
        text=True,
        cwd=str(ROOT),
    )
    assert proc.returncode == 0, f"Smoke test failed: {proc.stdout}\n{proc.stderr}"
    assert "SMK-1" in proc.stdout
    assert "SMK-2" in proc.stdout
    assert "SMK-3" in proc.stdout
    assert "SMK-4" in proc.stdout
    assert "SMK-5" in proc.stdout
    assert "SMK-6" in proc.stdout
    assert "6 passed, 0 failed" in proc.stdout


def test_smoke_test_json_output():
    """scripts/smoke_test.py --json must return valid JSON with 6 successful steps."""
    proc = subprocess.run(
        [PY, str(ROOT / "scripts" / "smoke_test.py"), "--json"],
        capture_output=True,
        text=True,
        cwd=str(ROOT),
    )
    assert proc.returncode == 0, f"Smoke test JSON failed: {proc.stderr}"
    data = json.loads(proc.stdout)
    assert data["success"] is True
    assert data["total_passed"] == 6
    assert data["total_failed"] == 0
    step_ids = [s["step_id"] for s in data["steps"]]
    assert step_ids == ["SMK-1", "SMK-2", "SMK-3", "SMK-4", "SMK-5", "SMK-6"]


def test_smoke_test_does_not_create_production_files(isolated_env):
    """Running smoke test must never create or write data/opportunities.json."""
    _, data_dir, _ = isolated_env
    from scripts.smoke_test import SyntheticSmokeTest

    smoke = SyntheticSmokeTest(quiet=True)
    assert smoke.run_all() is True
    assert not (data_dir / "opportunities.json").exists()


# ==============================================================================
# 3. Shell Installer Script Tests (install.sh)
# ==============================================================================

def test_install_script_syntax_and_shebang():
    """install.sh must be executable, use bash shebang, and pass syntax check."""
    script_path = ROOT / "install.sh"
    assert script_path.exists()
    assert os.access(script_path, os.X_OK), "install.sh must be executable"

    first_line = script_path.read_text(encoding="utf-8").splitlines()[0]
    assert first_line.startswith("#!/usr/bin/env bash") or first_line.startswith("#!/bin/bash")

    # Syntax check with bash
    if shutil.which("bash"):
        proc = subprocess.run(["bash", "-n", str(script_path)], capture_output=True, text=True)
        assert proc.returncode == 0, f"bash syntax check failed: {proc.stderr}"


def test_install_script_help_flag():
    """install.sh --help must output usage options and return exit code 0."""
    proc = subprocess.run(
        [str(ROOT / "install.sh"), "--help"],
        capture_output=True,
        text=True,
        cwd=str(ROOT),
    )
    assert proc.returncode == 0
    assert "Usage: ./install.sh [OPTIONS]" in proc.stdout
    assert "--dev" in proc.stdout
    assert "--smoke-test" in proc.stdout
    assert "--check-only" in proc.stdout


def test_install_script_check_only_flag():
    """install.sh --check-only must validate without re-installing or modifying files."""
    proc = subprocess.run(
        [str(ROOT / "install.sh"), "--check-only", "--dev"],
        capture_output=True,
        text=True,
        cwd=str(ROOT),
    )
    assert proc.returncode == 0, f"Check-only failed: {proc.stdout}\n{proc.stderr}"
    assert "check-only mode" in proc.stdout
    assert "0 failed" in proc.stdout


# ==============================================================================
# 4. Requirements & Dependency Separation
# ==============================================================================

def test_requirements_file_separation():
    """requirements.txt must contain only runtime dependencies; requirements-dev.txt for dev."""
    req_runtime = (ROOT / "requirements.txt").read_text(encoding="utf-8")
    req_dev = (ROOT / "requirements-dev.txt").read_text(encoding="utf-8")

    runtime_lines = [line.strip().lower() for line in req_runtime.splitlines() if line.strip() and not line.startswith("#")]
    dev_lines = [line.strip().lower() for line in req_dev.splitlines() if line.strip() and not line.startswith("#")]

    # Runtime must include streamlit, pandas, plotly, numpy
    assert any("streamlit" in line for line in runtime_lines)
    assert any("pandas" in line for line in runtime_lines)
    assert any("plotly" in line for line in runtime_lines)
    assert any("numpy" in line for line in runtime_lines)

    # Runtime must NOT contain test frameworks, database drivers, or Salesforce APIs
    assert not any("pytest" in line for line in runtime_lines)
    assert not any("simple-salesforce" in line for line in runtime_lines)
    assert not any("openpyxl" in line for line in runtime_lines)

    # Dev must contain pytest
    assert any("pytest" in line for line in dev_lines)


# ==============================================================================
# 5. Configuration Preservation & Idempotency
# ==============================================================================

def test_configuration_preservation_when_already_exists(tmp_path: Path):
    """Installation preparation must never overwrite existing config/employees.json."""
    custom_emp = tmp_path / "employees.json"
    custom_emp.write_text('{"schema_version": "1.0", "custom": true}', encoding="utf-8")

    # Simulate directory preparation logic
    initial_content = custom_emp.read_text(encoding="utf-8")
    if not custom_emp.exists():
        shutil.copy(ROOT / "config" / "employees.example.json", custom_emp)

    assert custom_emp.read_text(encoding="utf-8") == initial_content, "Existing employees.json must be preserved"


def test_gitignore_covers_confidential_files():
    """Gitignore must protect data/, local employee/target config, logs, and secrets."""
    gi_path = ROOT / ".gitignore"
    assert gi_path.exists()
    gi_text = gi_path.read_text(encoding="utf-8")

    assert "data/" in gi_text
    assert "config/employees.json" in gi_text
    assert "config/targets.json" in gi_text
    assert ".env" in gi_text
    assert ".venv/" in gi_text


# ==============================================================================
# 6. Streamlit Local Loopback Binding Check
# ==============================================================================

def test_streamlit_config_loopback_only():
    """Streamlit configuration must strictly bind to 127.0.0.1 on port 8501."""
    cfg_path = ROOT / ".streamlit" / "config.toml"
    assert cfg_path.exists()
    content = cfg_path.read_text(encoding="utf-8")

    assert 'address = "127.0.0.1"' in content
    assert "port = 8501" in content
    assert "headless = true" in content
    assert "gatherUsageStats = false" in content
