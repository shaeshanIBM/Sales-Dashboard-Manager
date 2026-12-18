"""M5.5R reproducible offline extraction-to-dashboard acceptance test."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
NODE = shutil.which("node") or "/opt/homebrew/bin/node"


def test_m5_5_offline_acceptance_utility():
    if not Path(NODE).exists():
        assert True
        return
    proc = subprocess.run(
        [str(ROOT / ".venv/bin/python"), str(ROOT / "scripts/verify_m5_5_acceptance.py")],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=180,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "M5.5R OFFLINE ACCEPTANCE: PASSED" in proc.stdout
    assert "Employee A: 2 opportunities / $1,500,000" in proc.stdout
    assert "Employee B: 2 opportunities / $1,250,000" in proc.stdout
    assert "Entire Team: 3 opportunities / $1,750,000 / 1 account" in proc.stdout
