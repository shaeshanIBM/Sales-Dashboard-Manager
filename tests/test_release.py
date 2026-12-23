"""Tests for M8.6 release-candidate build and verification (scripts/build_release.py).

Covers: exclusion rules, deterministic archive, manifest/hash verification, tamper detection, retained security
safeguards, offline installer options and dependency lock files. Builds need a Git checkout (they are skipped in
an installed release package, which has no .git).
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from scripts import build_release as br

ROOT = Path(__file__).resolve().parent.parent
needs_git = pytest.mark.skipif(not (ROOT / ".git").exists(), reason="release build needs a Git checkout (not present in a package)")


@pytest.mark.parametrize("rel", [
    ".venv/bin/python", "venv/lib/x.py", "data/opportunities.json", "data/.receiver_secret", "config/employees.json",
    "config/targets.json", "config/backups/pre.json", "config/team.local.json", "config/team.backup.json",
    ".receiver_secret", ".receiver_pairings.json", ".dashboard.pid", ".env", ".env.production", "logs/app.log", "x.log",
    "__pycache__/a.pyc", "pkg/__pycache__/a.cpython-314.pyc", ".pytest_cache/v", ".git/config", ".DS_Store", "docs/shot.png",
    "report.xlsx", "export.csv", "private.pem", "id.key", ".streamlit/secrets.toml", ".bob/plugins/x", "dist/a.tar.gz",
    "sales_dashboard_share_prompt.md", "notes.bak", "tmp.swp", "exports/team.html",
])
def test_excluded_kinds_of_files_are_forbidden(rel):
    assert br.forbidden_reason(rel), rel


@pytest.mark.parametrize("rel", [
    "app.py", "config/employees.example.json", "config/targets.example.json", ".env.example", "docs/handover/QUICK_START.md",
    "extension/manifest.json", "wheelhouse/streamlit-1.67.0-py3-none-any.whl", "tests/fixtures/cadence/a.html", ".gitignore",
    "requirements.lock.txt", "Launch Sales Dashboard.command",
])
def test_distributable_files_are_allowed(rel):
    assert br.forbidden_reason(rel) is None, rel


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    if not (ROOT / ".git").exists():
        pytest.skip("needs Git checkout")
    out = tmp_path_factory.mktemp("rc")
    assert br.main(["build", "--out", str(out), "--skip-test-count"]) == 0
    pkg = out / f"{br.PACKAGE_NAME}-{br.read_version()}"
    return out, pkg


@needs_git
def test_package_contents_and_exclusions(built):
    _, pkg = built
    manifest = json.loads((pkg / br.MANIFEST_NAME).read_text(encoding="utf-8"))
    paths = {e["path"] for e in manifest["files"]}
    for required in br.REQUIRED_FILES:
        assert required in paths, required
    assert manifest["file_count"] == len(paths) == len(manifest["files"])
    assert "production" in manifest["status"] and "NOT production validated" in manifest["status"]
    assert not [p for p in paths if br.forbidden_reason(p)]
    assert "config/employees.json" not in paths and "config/targets.json" not in paths
    assert not any(p.startswith(("data/", ".venv/", "dist/")) for p in paths)
    for exe in br.EXECUTABLES:
        assert (pkg / exe).stat().st_mode & 0o111
    assert {e["category"] for e in manifest["files"]} >= {
        "application-source", "extension", "installer-launcher-tools", "example-configuration",
        "dependency-definitions", "documentation", "tests-and-verification"}


@needs_git
def test_verify_passes_for_directory_and_archive(built):
    out, pkg = built
    assert br.verify(pkg, count_tests=False) == 0
    assert br.verify(out / f"{pkg.name}.tar.gz", count_tests=False) == 0


@needs_git
def test_archive_is_byte_reproducible(built, tmp_path):
    out, pkg = built
    assert br.main(["build", "--out", str(tmp_path), "--skip-test-count"]) == 0
    a = (out / f"{pkg.name}.tar.gz").read_bytes()
    b = (tmp_path / f"{pkg.name}.tar.gz").read_bytes()
    assert a == b
    assert (out / f"{pkg.name}.tar.gz.sha256").read_text() == (tmp_path / f"{pkg.name}.tar.gz.sha256").read_text()


@needs_git
@pytest.mark.parametrize("mutate", ["modify", "extra_forbidden", "remove_gate", "widen_permissions", "remove_required", "break_link"])
def test_verify_detects_problems(built, tmp_path, mutate):
    _, pkg = built
    bad = tmp_path / "pkg"
    shutil.copytree(pkg, bad)
    if mutate == "modify":
        (bad / "app.py").write_text("# tampered\n", encoding="utf-8")
    elif mutate == "extra_forbidden":
        (bad / "data").mkdir()
        (bad / "data" / "opportunities.json").write_text("{}", encoding="utf-8")
    elif mutate == "remove_gate":
        path = bad / "extension" / "collector_execution.js"
        path.write_text(path.read_text(encoding="utf-8").replace(br.GATE_REASON, "ok"), encoding="utf-8")
    elif mutate == "widen_permissions":
        path = bad / "extension" / "manifest.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        data["host_permissions"].append("https://*.force.com/*")
        path.write_text(json.dumps(data), encoding="utf-8")
    elif mutate == "remove_required":
        (bad / "docs" / "handover" / "KNOWN_LIMITATIONS.md").unlink()
    elif mutate == "break_link":
        path = bad / "docs" / "handover" / "QUICK_START.md"
        path.write_text(path.read_text(encoding="utf-8") + "\n[x](NOPE_MISSING.md)\n", encoding="utf-8")
    assert br.verify(bad, count_tests=False) == 1


@needs_git
def test_installed_mode_ignores_only_local_runtime_state(built, tmp_path):
    _, pkg = built
    inst = tmp_path / "installed"
    shutil.copytree(pkg, inst)
    (inst / ".venv" / "bin").mkdir(parents=True)
    (inst / ".venv" / "bin" / "activate").write_text("x", encoding="utf-8")
    (inst / "data").mkdir()
    (inst / "data" / ".receiver_secret").write_text("local-secret-value-0123456789", encoding="utf-8")
    (inst / "config" / "employees.json").write_text((inst / "config" / "employees.example.json").read_text(encoding="utf-8"), encoding="utf-8")
    (inst / "dashboard" / "__pycache__").mkdir()
    (inst / "dashboard" / "__pycache__" / "a.cpython-314.pyc").write_bytes(b"\0")
    assert br.verify(inst, count_tests=False) == 1                   # a pristine package must not contain these
    assert br.verify(inst, count_tests=False, installed=True) == 0   # an installed folder legitimately does
    (inst / "app.py").write_text("# tampered\n", encoding="utf-8")
    assert br.verify(inst, count_tests=False, installed=True) == 1   # but distributed files are still checked


@needs_git
def test_build_refuses_forbidden_file_and_private_values(monkeypatch, tmp_path):
    real = br.distributable_files()
    fake = tmp_path / "opportunities.json"
    fake.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(br, "distributable_files", lambda: {**real, "data/opportunities.json": fake})
    with pytest.raises(br.BuildError, match="excluded kinds"):
        br.build(tmp_path / "o1", False, False, False)

    monkeypatch.setattr(br, "distributable_files", lambda: real)
    monkeypatch.setattr(br, "private_strings", lambda root=ROOT: (["Jordan Miller"], []))
    with pytest.raises(br.BuildError, match="private local values"):
        br.build(tmp_path / "o2", False, False, False)


def test_scan_for_private_finds_names_and_secrets(tmp_path, monkeypatch):
    f = tmp_path / "doc.md"
    f.write_text("hello Alexandria Testperson and s3cr3t-value-0123456789", encoding="utf-8")
    monkeypatch.setattr(br, "private_strings", lambda root=ROOT: (["Alexandria Testperson"], ["s3cr3t-value-0123456789"]))
    hits = br.scan_for_private({"doc.md": f})
    assert len(hits) == 2


def test_lock_files_pin_every_root_requirement():
    def pins(name):
        return {ln.split("==")[0].lower().replace("_", "-"): ln.split("==")[1]
                for ln in (ROOT / name).read_text(encoding="utf-8").splitlines() if "==" in ln and not ln.startswith("#")}

    def roots(name):
        return [re.split(r"[=<>!~ ]", ln.strip(), maxsplit=1)[0].lower() for ln in (ROOT / name).read_text(encoding="utf-8").splitlines()
                if ln.strip() and not ln.startswith("#")]

    runtime, dev = pins("requirements.lock.txt"), pins("requirements-dev.lock.txt")
    assert all(r in runtime for r in roots("requirements.txt"))
    assert all(r in dev for r in roots("requirements-dev.txt"))
    assert "pytest" not in runtime and "openpyxl" not in runtime
    assert br.read_version() == (ROOT / "VERSION").read_text(encoding="utf-8").strip()


def test_installer_offline_options_are_documented_and_validated(tmp_path):
    help_out = subprocess.run([str(ROOT / "install.sh"), "--help"], capture_output=True, text=True, cwd=str(ROOT)).stdout
    assert "--wheelhouse" in help_out and "--locked" in help_out
    # A missing wheelhouse is rejected with a clear message before any package is installed.
    proc = subprocess.run([str(ROOT / "install.sh"), "--wheelhouse", str(tmp_path / "missing"), "--venv", str(tmp_path / "v")],
                          capture_output=True, text=True, cwd=str(ROOT))
    assert proc.returncode == 1
    assert "does not exist" in proc.stderr
    proc = subprocess.run([str(ROOT / "install.sh"), "--wheelhouse"], capture_output=True, text=True, cwd=str(ROOT))
    assert proc.returncode == 1 and "requires a directory" in proc.stderr
