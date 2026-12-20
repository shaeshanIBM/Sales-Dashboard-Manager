"""M6.4 integration utility and installed-browser-result labeling checks."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def test_m64_utility_reports_browser_limitation_or_browser_execution():
    node = shutil.which("node")
    chrome = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
    if node is None:
        pytest.skip("Node.js unavailable")
    result = subprocess.run([sys.executable, str(ROOT / "scripts" / "verify_m6_4_acceptance.py")],
                            capture_output=True, text=True, timeout=300)
    assert result.returncode == 0, result.stderr
    output = result.stdout
    assert "M6.4 INSTALLED EXTENSION:" in output
    assert "M5.5R OFFLINE ACCEPTANCE: PASSED" in output
    assert "M6.4 DIRECT MOCKED/NODE EXTRACTION" in output
    if chrome.exists():
        assert "UNAVAILABLE" in output or "EXECUTED" in output


def test_m64_cdp_runner_keeps_production_and_sample_isolation_explicit():
    script = (ROOT / "tests" / "js" / "extension_cdp_runner.js").read_text(encoding="utf-8")
    assert 'sourceMode: "synthetic"' in script
    assert 'http://127.0.0.1:8502' not in script
    assert "Opportunity D" in script


def test_m64_documented_manual_workflow_is_not_live():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    handoff = (ROOT / "MILESTONE_6_HANDOFF.md").read_text(encoding="utf-8")
    assert "M6.4" in readme
    assert "M6.4" in handoff
    assert "Do not connect to IBM Sales Cloud" in handoff
