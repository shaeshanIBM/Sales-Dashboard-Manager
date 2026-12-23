#!/usr/bin/env python3
"""M7.5 consolidated OFFLINE acceptance runner.

Runs every supported offline check one after another and reports each as PASS, FAIL, SKIPPED or WARN:

  * static checks (compileall, node --check, manifest least-privilege, git diff --check)
  * the complete pytest suite (results read from a JUnit XML file, never guessed)
  * the existing verification utilities (financial, dashboard consistency, M5.5, M6.4)
  * direct business-acceptance assertions on fictional data
  * traceability of every business requirement to executed pytest evidence
  * a repository security / confidentiality scan
  * an optional local performance benchmark (informational; no timing threshold is asserted)

It uses synthetic, fictional data and temporary storage only. It never contacts IBM Sales Cloud, never starts a
production collection, never commits and never pushes. Passing proves OFFLINE behaviour on synthetic fixtures
only: it is NOT evidence of ISC compatibility or of production financial accuracy.

Do not run it at the same time as pytest or another verifier: several checks bind loopback port 8502.

Usage:
    .venv/bin/python scripts/verify_m7_5_acceptance.py [--skip-pytest] [--skip-benchmark] [--render]
                                                       [--json PATH] [--junit PATH]
Exit status: 0 when no check FAILED (SKIPPED/WARN items are listed and do not hide a failure), otherwise 1.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional, Tuple

ROOT = Path(__file__).resolve().parent.parent
PY = sys.executable
NODE = shutil.which("node")
CHROME = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")

PASS, FAIL, SKIPPED, WARN = "PASS", "FAIL", "SKIPPED", "WARN"

# Every in-process check runs against temporary storage, never against the real local data/config folders.
_SCRATCH = tempfile.mkdtemp(prefix="m75_acceptance_")
os.environ["SALES_DASHBOARD_DATA_DIR"] = str(Path(_SCRATCH) / "data")
os.environ["SALES_DASHBOARD_CONFIG_DIR"] = str(Path(_SCRATCH) / "config")
Path(os.environ["SALES_DASHBOARD_DATA_DIR"]).mkdir()
Path(os.environ["SALES_DASHBOARD_CONFIG_DIR"]).mkdir()
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))


@dataclass
class Result:
    check_id: str
    category: str
    title: str
    status: str
    detail: str = ""
    evidence: List[str] = field(default_factory=list)


RESULTS: List[Result] = []
EXTRA: Dict[str, object] = {}


def record(check_id: str, category: str, title: str, status: str, detail: str = "", evidence: Optional[List[str]] = None) -> Result:
    r = Result(check_id, category, title, status, detail, evidence or [])
    RESULTS.append(r)
    mark = {PASS: "PASS   ", FAIL: "FAIL   ", SKIPPED: "SKIPPED", WARN: "WARN   "}[status]
    print(f"[{mark}] {check_id} {title}" + (f" -- {detail}" if detail else ""), flush=True)
    for line in (evidence or [])[:25]:
        print(f"           {line}", flush=True)
    return r


def run(cmd: List[str], timeout: int, cwd: Path = ROOT) -> Tuple[Optional[subprocess.CompletedProcess], str]:
    try:
        return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout), ""
    except subprocess.TimeoutExpired:
        return None, f"timed out after {timeout}s"
    except OSError as exc:
        return None, f"could not start: {type(exc).__name__}"


def tail(text: str, n: int = 6) -> List[str]:
    return [ln for ln in text.strip().splitlines()[-n:] if ln.strip()]


def git(*args: str) -> str:
    proc, err = run(["git", *args], 60)
    return proc.stdout if proc and proc.returncode == 0 else ""


HAS_GIT = (ROOT / ".git").exists()
# Without Git (a release package or other copy) these local/private locations are never part of what is distributed.
_LOCAL_ONLY_DIRS = {".venv", "venv", "data", "__pycache__", ".pytest_cache", "node_modules", "wheelhouse"}
_LOCAL_ONLY_FILES = {"config/employees.json", "config/targets.json"}


def candidate_files() -> List[Path]:
    """Tracked files plus untracked files that are not ignored (everything that could be committed).

    Outside a Git checkout (e.g. an installed release package) every file is a candidate except local-only
    folders (virtual environment, data/, caches, wheelhouse) and the user's own config/employees.json / targets.json.
    """
    if not HAS_GIT:
        files = []
        for p in sorted(ROOT.rglob("*")):
            rel = p.relative_to(ROOT)
            if not p.is_file() or any(part in _LOCAL_ONLY_DIRS for part in rel.parts):
                continue
            if rel.as_posix() in _LOCAL_ONLY_FILES or rel.as_posix().startswith("config/backups/") or p.suffix == ".pyc":
                continue
            files.append(p)
        return files
    out = git("ls-files", "-z", "--cached", "--others", "--exclude-standard")
    files = []
    for rel in out.split("\0"):
        p = ROOT / rel
        if rel and p.is_file():
            files.append(p)
    return files


def is_text(path: Path) -> bool:
    try:
        return b"\0" not in path.read_bytes()[:4096]
    except OSError:
        return False


def storage_fingerprint() -> Dict[str, str]:
    """Hash of the real local data/ and config/ files (names and digests only; content is never printed)."""
    state: Dict[str, str] = {}
    for folder in ("data", "config"):
        base = ROOT / folder
        if base.is_dir():
            for p in sorted(base.rglob("*")):
                if p.is_file():
                    state[str(p.relative_to(ROOT))] = hashlib.sha256(p.read_bytes()).hexdigest()
    return state


# --------------------------------------------------------------------------------------------- preflight


def check_preflight() -> None:
    record("PRE-1", "preflight", "Python / Node / Chrome availability", PASS,
           f"python {sys.version.split()[0]}; node {'present' if NODE else 'ABSENT'}; "
           f"Chrome {'present' if CHROME.exists() else 'ABSENT'}")
    if not NODE:
        record("PRE-2", "preflight", "Node.js is required for JavaScript checks", SKIPPED, "node not found; JS checks will be SKIPPED")
    busy = []
    for port in (8501, 8502):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(0.3)
            if s.connect_ex(("127.0.0.1", port)) == 0:
                busy.append(port)
    if busy:
        record("PRE-3", "preflight", "Loopback ports free (8501/8502)", FAIL,
               f"port(s) {busy} already in use; stop the other process (verifiers and pytest bind port 8502 and must not run concurrently)")
    else:
        record("PRE-3", "preflight", "Loopback ports free (8501/8502)", PASS)
    head = git("rev-parse", "HEAD").strip()
    EXTRA["git_head_before"] = head
    EXTRA["storage_before"] = storage_fingerprint()
    record("PRE-4", "preflight", "Git HEAD recorded (no commit may be made by this run)", PASS, head[:12] or "no git history")


# ---------------------------------------------------------------------------------------- static checks


def check_static() -> None:
    proc, err = run([PY, "-m", "compileall", "-q", "app.py", "dashboard", "scripts", "tests"], 180)
    record("STA-1", "static", "Python compileall", PASS if proc and proc.returncode == 0 else FAIL,
           err or ("" if proc.returncode == 0 else " | ".join(tail(proc.stdout + proc.stderr))))

    if NODE:
        files = sorted(str(p.relative_to(ROOT)) for pat in ("extension/*.js", "tests/js/*.js", "dashboard/report_core.js") for p in ROOT.glob(pat))
        bad = []
        for f in files:
            proc, err = run([NODE, "--check", f], 60)
            if not proc or proc.returncode != 0:
                bad.append(f)
        record("STA-2", "static", f"node --check on {len(files)} JavaScript files", FAIL if bad else PASS,
               ("syntax errors: " + ", ".join(bad)) if bad else "")
    else:
        record("STA-2", "static", "node --check on JavaScript files", SKIPPED, "node unavailable")

    try:
        manifest = json.loads((ROOT / "extension" / "manifest.json").read_text(encoding="utf-8"))
        problems = []
        if manifest.get("manifest_version") != 3:
            problems.append("manifest_version != 3")
        if sorted(manifest.get("permissions", [])) != ["activeTab", "scripting", "storage"]:
            problems.append(f"permissions changed: {manifest.get('permissions')}")
        if manifest.get("host_permissions") != ["http://127.0.0.1:8502/*"]:
            problems.append(f"host_permissions changed: {manifest.get('host_permissions')}")
        for key in ("content_scripts", "optional_permissions", "optional_host_permissions", "externally_connectable"):
            if manifest.get(key):
                problems.append(f"unexpected manifest key: {key}")
        record("STA-3", "static", "Extension manifest parses and keeps least privilege "
               "(activeTab, scripting, storage; host 127.0.0.1:8502 only)", FAIL if problems else PASS, "; ".join(problems))
    except (OSError, ValueError) as exc:
        record("STA-3", "static", "Extension manifest parses", FAIL, type(exc).__name__)

    if not HAS_GIT:
        record("STA-4", "static", "git diff --check (whitespace errors in the working tree)", SKIPPED,
               "no .git directory (release package or copy); run it in the development checkout")
        return
    proc, err = run(["git", "diff", "--check"], 60)
    record("STA-4", "static", "git diff --check (whitespace errors in the working tree)",
           PASS if proc and proc.returncode == 0 else FAIL, err or ("" if proc.returncode == 0 else " | ".join(tail(proc.stdout))))


# --------------------------------------------------------------------------------------------- pytest


GROUPS: Dict[str, Callable[[str], bool]] = {}
JUNIT_CASES: List[Dict[str, str]] = []


def parse_junit(path: Path) -> Tuple[Dict[str, int], List[Dict[str, str]]]:
    root = ET.parse(path).getroot()
    cases = []
    for tc in root.iter("testcase"):
        outcome = "passed"
        reason = ""
        for child in tc:
            if child.tag in ("failure", "error"):
                outcome = "failed"
                reason = (child.get("message") or "")[:160]
            elif child.tag == "skipped" and outcome == "passed":
                outcome = "skipped"
                reason = (child.get("message") or "")[:160]
        cases.append({"module": (tc.get("classname") or "").split(".")[-1] if "." in (tc.get("classname") or "") else (tc.get("classname") or ""),
                      "classname": tc.get("classname") or "", "name": tc.get("name") or "", "outcome": outcome, "reason": reason})
    totals = {k: sum(1 for c in cases if c["outcome"] == k) for k in ("passed", "failed", "skipped")}
    totals["total"] = len(cases)
    return totals, cases


def module_of(case: Dict[str, str]) -> str:
    parts = case["classname"].split(".")
    for p in parts:
        if p.startswith("test_") or p.startswith("m7_"):
            return p
    return parts[0] if parts else ""


def check_pytest(junit_path: Path, skip: bool) -> None:
    if skip:
        record("PYT-1", "pytest", "Complete Python pytest suite", SKIPPED, "--skip-pytest requested; the business traceability checks are also SKIPPED")
        return
    started = time.monotonic()
    proc, err = run([PY, "-m", "pytest", "tests", "-q", "-p", "no:cacheprovider", "-rs", f"--junitxml={junit_path}"], 1800)
    elapsed = time.monotonic() - started
    if proc is None or not junit_path.exists():
        record("PYT-1", "pytest", "Complete Python pytest suite", FAIL, err or "pytest did not produce results", tail(proc.stdout + proc.stderr) if proc else [])
        return
    totals, cases = parse_junit(junit_path)
    for c in cases:
        c["module"] = module_of(c)
    JUNIT_CASES.extend(cases)
    EXTRA["pytest_totals"] = {**totals, "seconds": round(elapsed, 1), "exit_code": proc.returncode}
    detail = f"{totals['passed']} passed, {totals['failed']} failed, {totals['skipped']} skipped ({totals['total']} collected, {elapsed:.0f}s)"
    failed = [f"{c['classname']}::{c['name']} -- {c['reason']}" for c in cases if c["outcome"] == "failed"]
    ok = proc.returncode == 0 and totals["failed"] == 0 and totals["total"] > 0
    record("PYT-1", "pytest", "Complete Python pytest suite", PASS if ok else FAIL, detail, failed[:20])
    skipped = [c for c in cases if c["outcome"] == "skipped"]
    if skipped:
        record("PYT-2", "pytest", "Tests skipped by pytest", SKIPPED, f"{len(skipped)} skipped",
               [f"{c['classname']}::{c['name']} -- {c['reason']}" for c in skipped[:20]])
    else:
        record("PYT-2", "pytest", "Tests skipped by pytest", PASS, "none skipped")

    js_modules = {"test_js_parity", "test_extension_extraction", "test_extension_popup", "test_team_matching_parity",
                  "test_cadence_collection", "test_cadence_fixtures", "test_team_fixtures", "test_m5_5_acceptance",
                  "test_m6_4_acceptance", "test_opportunity_team_extraction", "test_report", "test_m7_failure_recovery"}
    js = [c for c in cases if c["module"] in js_modules]
    jf = [c for c in js if c["outcome"] == "failed"]
    js_skipped = sum(1 for c in js if c["outcome"] == "skipped")
    if not NODE:
        record("PYT-3", "javascript", "JavaScript-executing test modules (Node)", SKIPPED, "node unavailable")
    elif not js:
        record("PYT-3", "javascript", "JavaScript-executing test modules (Node)", FAIL, "no matching tests were collected")
    else:
        record("PYT-3", "javascript", "JavaScript-executing test modules (Node)", FAIL if jf else PASS,
               f"{len(js) - len(jf) - js_skipped} passed, {len(jf)} failed, {js_skipped} skipped across {len({c['module'] for c in js})} modules")
    m7 = [c for c in cases if c["module"].startswith("test_m7_")]
    mf = [c for c in m7 if c["outcome"] == "failed"]
    ms = sum(1 for c in m7 if c["outcome"] == "skipped")
    record("PYT-4", "pytest", "Milestone 7 regression, resilience, performance and usability tests", FAIL if (mf or not m7) else PASS,
           f"{len(m7) - len(mf) - ms} passed, {len(mf)} failed, {ms} skipped across {len({c['module'] for c in m7})} modules")


# -------------------------------------------------------------------------------- verification utilities


def check_script(check_id: str, title: str, script: str, success_regex: str, timeout: int = 300, requires_node: bool = False) -> Optional[str]:
    if requires_node and not NODE:
        record(check_id, "verifier", title, SKIPPED, "node unavailable")
        return None
    proc, err = run([PY, f"scripts/{script}"], timeout)
    if proc is None:
        record(check_id, "verifier", title, FAIL, err)
        return None
    out = proc.stdout
    m = re.search(success_regex, out)
    if proc.returncode == 0 and m:
        record(check_id, "verifier", title, PASS, m.group(0).strip())
        return out
    record(check_id, "verifier", title, FAIL, f"exit {proc.returncode}", tail(out + "\n" + proc.stderr, 8))
    return None


def check_verifiers() -> None:
    check_script("VER-1", "Financial verification (scripts/verify_metrics.py: 7 hand-calculated fixtures)",
                 "verify_metrics.py", r"VERIFICATION STATUS: ALL CHECKS PASSED")
    check_script("VER-2", "Dashboard consistency verification (scripts/verify_dashboard.py, includes Python/JS parity)",
                 "verify_dashboard.py", r"ALL \d+ CONSISTENCY CHECKS PASSED", requires_node=False)

    out = check_script("VER-3", "Milestone 5 offline integration (scripts/verify_m5_5_acceptance.py)",
                       "verify_m5_5_acceptance.py", r"M5\.5R OFFLINE ACCEPTANCE: PASSED", requires_node=True)
    if out is not None:
        if "EXECUTED: headless Chrome" in out:
            record("VER-3b", "verifier", "M5.5 fixtures executed in headless Chrome", PASS)
        else:
            record("VER-3b", "verifier", "M5.5 fixtures executed in headless Chrome", SKIPPED,
                   "Chrome unavailable: only the mocked fallback ran (not browser evidence)")

    if not NODE or not CHROME.exists():
        record("VER-4", "verifier", "Milestone 6 installed-extension and receiver acceptance (scripts/verify_m6_4_acceptance.py)",
               SKIPPED, "node or Chrome unavailable")
        return
    proc, err = run([PY, "scripts/verify_m6_4_acceptance.py"], 300)
    if proc is None:
        record("VER-4", "verifier", "Milestone 6 installed-extension and receiver acceptance", FAIL, err)
        return
    out = proc.stdout
    fallback_ok = "M5.5R OFFLINE ACCEPTANCE: PASSED" in out
    if proc.returncode != 0:
        record("VER-4", "verifier", "Milestone 6 installed-extension and receiver acceptance", FAIL,
               f"exit {proc.returncode}", tail(out + "\n" + proc.stderr, 8))
    elif "M6.4 INSTALLED EXTENSION: EXECUTED" in out:
        record("VER-4", "verifier", "M6.4 installed unpacked extension: pair, fixture collection, isolated receiver", PASS,
               "executed in Chrome against fictional fixtures and a loopback receiver")
    elif "M6.4 INSTALLED EXTENSION: UNAVAILABLE" in out:
        record("VER-4", "verifier", "M6.4 installed unpacked extension: pair, fixture collection, isolated receiver", SKIPPED,
               "UNAVAILABLE in this environment (this Chrome build does not load the unpacked extension from --load-extension, so popup.html cannot be opened). "
               "Not a pass; popup/background behaviour is covered only by Node/fixture tests")
        record("VER-4b", "verifier", "M6.4 fixture fallback (M5.5 headless-Chrome acceptance)", PASS if fallback_ok else FAIL,
               "labelled fallback evidence, not installed-extension evidence")
    else:
        record("VER-4", "verifier", "Milestone 6 installed-extension and receiver acceptance", FAIL, "unrecognised output", tail(out, 6))


# ------------------------------------------------------------------------- direct business acceptance


def direct(check_id: str, title: str, fn: Callable[[], str]) -> None:
    try:
        detail = fn()
        record(check_id, "business", title, PASS, detail or "")
    except AssertionError as exc:
        record(check_id, "business", title, FAIL, f"assertion failed: {exc}")
    except Exception as exc:  # a crash is a failure, never a silent pass
        record(check_id, "business", title, FAIL, f"{type(exc).__name__}: {str(exc)[:160]}")


def money(v: Optional[float]) -> str:
    return "n/a" if v is None else f"${v:,.0f}"


def check_business_direct() -> None:
    from dashboard import viewmodel as vm
    from dashboard.association import filter_by_employee, filter_entire_team
    from dashboard.config import parse_payload
    from dashboard.datasets import TEAM_ENTITY_ID, load_sample_dataset
    from dashboard.metrics import AmountBasis, calculate_data_quality, calculate_employee_metrics, calculate_team_metrics
    from dashboard.models import CadenceCollectionScope, ScopeVerificationStatus, TargetConfig
    from dashboard.sample_data import generate_membership_regression_fixture
    import m7_support as ms

    TOTAL, SEC = AmountBasis.TOTAL, AmountBasis.SECURITY
    ds = load_sample_dataset()

    def six_views():
        opts = vm.view_options(ds)
        assert len(opts) == 6, f"{len(opts)} views"
        assert len({o.view_id for o in opts}) == 6
        assert sum(1 for o in opts if o.is_team) == 1 and opts[-1].is_team and opts[-1].view_id == TEAM_ENTITY_ID
        default = vm.default_view_id(ds)
        assert default == opts[0].view_id and not opts[0].is_team, "manager view must be the default"
        return "manager (default) + 4 direct reports + Entire Team: " + ", ".join(o.label for o in opts)

    def association():
        payload, mgr, reports, matcher = generate_membership_regression_fixture()
        opps, _p, _m, _meta = parse_payload(payload, matcher)
        a, b = mgr.employee_id, reports[0].employee_id
        ma = calculate_employee_metrics(a, mgr.display_name, opps, None, 2027, basis=TOTAL)
        mb = calculate_employee_metrics(b, reports[0].display_name, opps, None, 2027, basis=TOTAL)
        mt = calculate_team_metrics(opps, None, [a] + [r.employee_id for r in reports], plan_year=2027, basis=TOTAL)
        assert (ma.opportunity_count, ma.open_pipeline) == (2, 1_500_000.0), (ma.opportunity_count, ma.open_pipeline)
        assert (mb.opportunity_count, mb.open_pipeline) == (2, 1_250_000.0), (mb.opportunity_count, mb.open_pipeline)
        assert (mt.opportunity_count, mt.open_pipeline, mt.account_count) == (3, 1_750_000.0, 1), (mt.opportunity_count, mt.open_pipeline)
        ids = {o.opportunity_id for o in filter_entire_team(opps)}
        assert len(ids) == 3 and not any(i.endswith("_D") or i.endswith("_E") for i in ids), "D (no employee) and E (unverified) must be excluded"
        assert len(filter_by_employee(opps, a)) + len(filter_by_employee(opps, b)) == 4 > len(ids), "A and B share one opportunity"
        assert calculate_data_quality(opps, employees=[mgr] + reports).collection_completeness == "partial"
        return "same-account fixture: A 2 / $1,500,000; B 2 / $1,250,000; Entire Team 3 unique / $1,750,000 / 1 account; D excluded, E unresolved, PARTIAL"

    def dedup_sample():
        res = vm.comparison(ds, TOTAL)
        indiv = round(sum(m.open_pipeline for m in res.employee_metrics), 2)
        team = res.team_metrics.open_pipeline
        assert team < indiv, "Entire Team must be lower than the sum of employees"
        team_ids = {o.opportunity_id for o in vm.scope_for_view(ds, TEAM_ENTITY_ID)}
        union = set()
        for o in vm.view_options(ds):
            if not o.is_team:
                union |= {x.opportunity_id for x in vm.scope_for_view(ds, o.view_id)}
        assert team_ids == union and len(team_ids) == len(vm.scope_for_view(ds, TEAM_ENTITY_ID)), "team is the unique union"
        return f"individual sum {money(indiv)} vs deduplicated team {money(team)} (overlap {money(indiv - team)})"

    def cadence_scope():
        s = CadenceCollectionScope()
        assert (s.requested_cons_market, s.requested_offering_market) == ("CAN BU", "Cybersecurity")
        assert s.requested_relative_quarters == ["NQ", "NQ+1", "NQ+2", "NQ+3"], s.requested_relative_quarters

        def status(**obs):
            return CadenceCollectionScope(observed_filters=obs).verification_status

        full = {"ibm_cons_market": "CAN BU", "offering_market": "Cybersecurity", "quarters": ["NQ", "NQ+1", "NQ+2", "NQ+3"]}
        assert status(**full) == ScopeVerificationStatus.VERIFIED
        assert status(**{**full, "ibm_cons_market": "US BU"}) == ScopeVerificationStatus.MISMATCH
        assert status(**{**full, "offering_market": "Cloud"}) == ScopeVerificationStatus.MISMATCH
        assert status(**{**full, "quarters": ["NQ", "NQ+1", "NQ+2"]}) != ScopeVerificationStatus.VERIFIED, "three quarters is incomplete"
        assert status() == ScopeVerificationStatus.UNVERIFIED
        return "defaults CAN BU / Cybersecurity / NQ..NQ+3; wrong market, wrong offering, three quarters, nothing observed are never VERIFIED"

    def quarterly_reconciliation():
        n = 0
        for basis in (TOTAL, SEC):
            for opt in vm.view_options(ds):
                rec = vm.reconcile_annual_quarterly(vm.annual_metrics(ds, opt.view_id, basis))
                assert all(v == 0 for v in rec.values()), (opt.label, basis.value, rec)
                n += 1
        return f"annual == Q1+Q2+Q3+Q4 to the cent for {n} view/basis combinations"

    def targets():
        opps = [ms.opportunity("O1", 1_000_000.0, members=["emp_a"]), ms.opportunity("O2", 500_000.0, members=["emp_a"])]

        def attain(target):
            return calculate_employee_metrics("emp_a", "Alex Alpha", opps, target, 2027, basis=TOTAL)

        m1 = attain(TargetConfig("emp_a", 2027, annual_quota=3_000_000.0, annual_pipeline_target=3_000_000.0))
        m2 = attain(TargetConfig("emp_a", 2027, annual_quota=6_000_000.0, annual_pipeline_target=6_000_000.0))
        assert m1.pipeline_target_attainment == 50.0 and m2.pipeline_target_attainment == 25.0, "targets are configurable"
        assert m1.remaining_pipeline_target_gap == 1_500_000.0
        none = attain(None)
        assert none.pipeline_target_attainment is None and none.annual_pipeline_target is None, "missing target is not zero"
        zero = attain(TargetConfig("emp_a", 2027, annual_quota=0.0, annual_pipeline_target=0.0))
        assert zero.pipeline_target_attainment is None, "zero target must not divide"
        return "attainment 50.0% at $3M, 25.0% at $6M; missing target -> None (N/A); zero target -> None (no division)"

    def official_quota():
        for opt in vm.view_options(ds):
            m = vm.annual_metrics(ds, opt.view_id, TOTAL)
            assert m.official_quota_attainment is None and m.verified_credited_sales is None, opt.label
            assert vm.official_quota_text(m) == vm.OFFICIAL_QUOTA_UNAVAILABLE, opt.label
            assert "proxy" in vm.proxy_text(m).lower() or m.associated_closed_won_proxy is None, opt.label
        opps = [ms.opportunity("O1", 1_000_000.0, members=["emp_a"], stage="Closed Won")]
        t = TargetConfig("emp_a", 2027, annual_quota=2_000_000.0, verified_credited_sales=500_000.0)
        verified = calculate_employee_metrics("emp_a", "Alex Alpha", opps, t, 2027, basis=TOTAL)
        assert verified.official_quota_attainment == 25.0, "official attainment uses verified credited sales (500k / 2M), not closed-won"
        assert verified.associated_closed_won_proxy == 50.0, "the proxy is a separate figure"
        return "official quota attainment is unavailable for all 6 views without verified credited sales; with credited sales it uses them, never the closed-won proxy"

    def product_level():
        shared = ms.opportunity("P1", 1_000_000.0, members=["emp_a", "emp_b"], products=[
            ms.line("P1", "Fictional Security Suite", 300_000.0, security=True),
            ms.line("P1", "Fictional Other Service", 700_000.0, security=False)])
        solo = ms.opportunity("P2", 400_000.0, members=["emp_b"], products=[
            ms.line("P2", "Fictional Security Suite", 100_000.0, security=True),
            ms.line("P2", "Fictional Other Service", 300_000.0, security=False)])
        opps = [shared, solo]

        def team(basis):
            return calculate_team_metrics(opps, None, ["emp_a", "emp_b"], plan_year=2027, basis=basis)

        def emp(eid, basis):
            return calculate_employee_metrics(eid, eid, opps, None, 2027, basis=basis)

        assert team(TOTAL).open_pipeline == 1_400_000.0 and team(SEC).open_pipeline == 400_000.0, (team(TOTAL).open_pipeline, team(SEC).open_pipeline)
        assert emp("emp_a", SEC).open_pipeline == 300_000.0 and emp("emp_b", SEC).open_pipeline == 400_000.0
        assert emp("emp_a", SEC).open_pipeline + emp("emp_b", SEC).open_pipeline > team(SEC).open_pipeline, "shared Security amount counted once in the team"
        return "Security basis uses product lines ($300k / $400k), Total uses the opportunity amount; the shared opportunity is counted once in Entire Team"

    def scoped_reports():
        from dashboard.report import SCOPE_EMPLOYEE, SCOPE_TEAM, build_report_payload
        opts = vm.view_options(ds)
        first_emp, manager_id = opts[1].view_id, opts[0].view_id
        status = vm.collection_status(ds)
        emp_payload = build_report_payload(ds, SCOPE_EMPLOYEE, first_emp, TOTAL, vm.AnalyticalFilters(), status)
        own = {o.opportunity_id for o in vm.scope_for_view(ds, first_emp)}
        assert {r["id"] for r in emp_payload["rows"]} == own, "employee report must hold exactly that employee's scope"
        text = json.dumps(emp_payload)
        assert manager_id not in text and TEAM_ENTITY_ID not in text, "no other employee or team id may appear in an employee report"
        team_payload = build_report_payload(ds, SCOPE_TEAM, TEAM_ENTITY_ID, TOTAL, vm.AnalyticalFilters(), status)
        team_ids = {o.opportunity_id for o in vm.scope_for_view(ds, TEAM_ENTITY_ID)}
        assert {r["id"] for r in team_payload["rows"]} == team_ids and len(team_payload["rows"]) == len(team_ids)
        return f"employee report = {len(own)} own opportunities only; team report = {len(team_ids)} deduplicated opportunities"

    def completeness():
        from dashboard import paths
        from dashboard.datasets import load_production_dataset
        employees = {"schema_version": "1.0",
                     "manager": {"employee_id": "emp_a", "display_name": "Alex Alpha", "role": "manager", "aliases": [], "salesforce_user_id": None},
                     "direct_reports": [{"employee_id": "emp_b", "display_name": "Blair Beta", "role": "direct_report", "aliases": [], "salesforce_user_id": None},
                                        {"employee_id": "emp_c", "display_name": "Chloé Dubois", "role": "direct_report", "aliases": [], "salesforce_user_id": None}]}
        paths.production_employees_file().write_text(json.dumps(employees), encoding="utf-8")
        snapshot = paths.production_payload_file()

        def code(payload):
            if payload is None:
                snapshot.unlink(missing_ok=True)
            else:
                snapshot.write_text(json.dumps(payload), encoding="utf-8")
            return vm.collection_status(load_production_dataset()).code

        row, team = ms.opp_row("X1"), ms.team_row("X1", ids=["emp_a"], names=["Alex Alpha"])
        try:
            got = {
                "no snapshot": code(None),
                "verified empty": code(ms.payload([], [], scope=ms.scope_block())),
                "no scope metadata": code(ms.payload([row], [team])),
                "partial collection": code(ms.payload([row], [team], scope=ms.scope_block(completeness="partial"), completion="partial")),
                "complete with data": code(ms.payload([row], [team], scope=ms.scope_block())),
            }
        finally:
            snapshot.unlink(missing_ok=True)
        assert got["no snapshot"] == "no_data", got
        assert got["verified empty"] == "complete", got
        assert got["no scope metadata"] == "partial", got
        assert got["partial collection"] == "partial", got
        assert got["complete with data"] == "complete", got
        rep = calculate_data_quality(vm.scope_for_view(ds, TEAM_ENTITY_ID), employees=ds.employees)
        assert rep.collection_completeness in ("complete", "partial"), rep.collection_completeness
        return "no snapshot -> no_data; verified empty -> complete; missing scope / partial collection -> partial; complete data -> complete"

    def local_receiver():
        import http.client
        import threading
        from dashboard import paths, receiver
        try:
            receiver.create_receiver_server(host="0.0.0.0", port=0)
        except ValueError:
            pass
        else:
            raise AssertionError("receiver must refuse a non-loopback bind")
        server = receiver.create_receiver_server(port=0)
        assert server.server_address[0] == "127.0.0.1", server.server_address
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            def post(headers, body=b"{}", path="/data"):
                c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                c.request("POST", path, body=body, headers={"Content-Type": "application/json", **headers})
                r = c.getresponse()
                r.read()
                c.close()
                return r.status

            assert post({}) == 401, "unauthenticated POST /data must be 401"
            assert post({"X-Receiver-Token": "wrong-token"}) == 401, "wrong token must be 401"
            origin_status = post({"Origin": "https://evil.example.com", "X-Receiver-Token": "wrong-token"})
            assert origin_status in (401, 403), origin_status
            c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            c.request("GET", "/data")
            r = c.getresponse()
            r.read()
            assert r.status in (403, 404, 405), r.status
            c.close()
            assert not paths.production_payload_file().exists() and not paths.synthetic_receiver_payload_file().exists()
        finally:
            server.shutdown()
            server.server_close()
        return "binds 127.0.0.1 only; unauthenticated, wrong-token and foreign-origin requests are refused; no snapshot written"

    def separation():
        from dashboard import paths
        from dashboard.datasets import SOURCE_PRODUCTION, load_dataset
        assert paths.production_payload_file() != paths.synthetic_receiver_payload_file()
        assert paths.sample_targets_file() != paths.production_targets_file()
        assert paths.sample_classification_file() != paths.production_classification_file()
        prod = load_dataset(SOURCE_PRODUCTION)  # temporary empty storage: must NOT fall back to synthetic data
        assert prod.is_sample is False and not prod.opportunities, "production must never substitute sample data"
        assert ds.is_sample is True and ds.opportunities, "sample data stays labelled as sample"
        return f"separate payload/targets/classification files; production with no snapshot -> status '{prod.status}', 0 opportunities, no sample fallback"

    for cid, title, fn in (
        ("BIZ-1", "Six manager and employee views (manager default, Entire Team last)", six_views),
        ("BIZ-2", "Opportunity Team-based association (same-account fixture)", association),
        ("BIZ-3", "Shared-opportunity deduplication (Entire Team is the unique union)", dedup_sample),
        ("BIZ-4", "Cadence scope: CAN BU, Cybersecurity and four-quarter representation", cadence_scope),
        ("BIZ-5", "Quarterly performance reconciles to annual (both bases, all views)", quarterly_reconciliation),
        ("BIZ-6", "Configurable targets; missing/zero targets are honest", targets),
        ("BIZ-7", "Honest official quota reporting (credited sales required)", official_quota),
        ("BIZ-8", "Product-level (Security) amount calculations", product_level),
        ("BIZ-9", "Reports are correctly scoped", scoped_reports),
        ("BIZ-10", "Data completeness diagnostics", completeness),
        ("BIZ-11", "Secure local receiver (loopback, authentication)", local_receiver),
        ("BIZ-12", "Synthetic and production data are kept separate", separation),
    ):
        direct(cid, title, fn)


TRACE: List[Tuple[str, str, List[str]]] = [
    ("TRC-1", "Six views / manager default / selection persistence", ["test_app_ui", "test_viewmodel", "test_m7_usability"]),
    ("TRC-2", "Opportunity Team association and shared-opportunity deduplication",
     ["test_association", "test_opportunity_membership", "test_m7_employee_association", "test_membership", "test_team_matching_parity"]),
    ("TRC-3", "Four-quarter Cadence scope, CAN BU and Cybersecurity requirements",
     ["test_m7_cadence_scope", "test_cadence_collection", "test_cadence_fixtures", "test_scope_and_terminology"]),
    ("TRC-4", "Financial and quarterly calculations, targets, official quota, product amounts",
     ["test_metrics", "test_targets", "test_m7_financial_edge_cases", "test_js_parity", "test_baseline"]),
    ("TRC-5", "Correctly scoped reports and amount basis", ["test_report", "test_m7_performance"]),
    ("TRC-6", "Data completeness diagnostics and failure/recovery states", ["test_m7_failure_recovery", "test_datasets", "test_sample_data"]),
    ("TRC-7", "Secure local receiver and extension pairing", ["test_receiver", "test_extension_popup"]),
    ("TRC-8", "Milestone 5 offline integration", ["test_m5_5_acceptance", "test_extension_extraction", "test_opportunity_team_extraction", "test_team_fixtures"]),
    ("TRC-9", "Milestone 6 acceptance (installed-extension attempt and fixture-to-receiver-to-dashboard integration)", ["test_m6_4_acceptance", "test_extension_popup"]),
    ("TRC-10", "Synthetic / production separation", ["test_datasets", "test_config", "test_models"]),
]


def check_traceability(skip_pytest: bool) -> None:
    for cid, title, modules in TRACE:
        if skip_pytest:
            record(cid, "traceability", title, SKIPPED, "pytest was not run")
            continue
        cases = [c for c in JUNIT_CASES if c["module"] in modules]
        missing = [m for m in modules if not any(c["module"] == m for c in JUNIT_CASES)]
        failed = [c for c in cases if c["outcome"] == "failed"]
        skipped = [c for c in cases if c["outcome"] == "skipped"]
        passed = len(cases) - len(failed) - len(skipped)
        if not cases or missing:
            record(cid, "traceability", title, FAIL, f"no executed evidence for: {', '.join(missing) or 'all modules'}")
        elif failed:
            record(cid, "traceability", title, FAIL, f"{len(failed)} failed of {len(cases)}",
                   [f"{c['classname']}::{c['name']}" for c in failed[:10]])
        else:
            record(cid, "traceability", title, PASS, f"{passed} passed, {len(skipped)} skipped across {len(modules)} modules"
                   + (" (some skipped)" if skipped else ""))


# --------------------------------------------------------------------------------------------- security

SECRET_PATTERNS: List[Tuple[str, "re.Pattern[str]"]] = [
    ("private key block", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("AWS access key id", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("GitHub token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b")),
    ("Slack token", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}")),
    ("API secret key (sk-...)", re.compile(r"\bsk-[A-Za-z0-9]{32,}\b")),
    ("Salesforce session id (00D...!...)", re.compile(r"\b00D[A-Za-z0-9]{12,15}![A-Za-z0-9_.]{30,}")),
    ("bearer token literal", re.compile(r"(?i)\bauthorization\s*[:=]\s*[\"']?bearer\s+[A-Za-z0-9._~+/=-]{20,}")),
    ("JWT", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b")),
    ("credential assignment",
     re.compile(r"(?i)\b(password|passwd|api[_-]?key|client[_-]?secret|access[_-]?token|refresh[_-]?token|session[_-]?id|security[_-]?token)\b\s*[:=]\s*[\"'][A-Za-z0-9+/_.=!@#$%^&*-]{12,}[\"']")),
]
# Reviewed false positives, each with the reason it is safe. Keep this list short and explicit.
SECRET_ALLOW: Dict[Tuple[str, str], str] = {}

ALLOWED_HOSTS = {
    "127.0.0.1", "localhost", "fictional-org.lightning.force.com", "other-org.lightning.force.com",
    "other.lightning.force.com", "acme-demo.lightning.force.com", "acme-demo.my.salesforce.com",
    "evil.example.com", "evil.example", "fictional.invalid", "notforce.com", "force.com", "force.com.evil.example",
    "www.apple.com",  # plist DOCTYPE in the unused template
}
# Also accepted as obviously synthetic: a prefix, a long run of zeros, then a counter (e.g. 001000000000001).
KNOWN_TEST_IDS = {"0065000000AbCdE", "006abcdefghijkl", "001000000000001AAA", "001000000000001"}  # canonical_id unit-test dummies
FORBIDDEN_NAMES = {"opportunities.json", "synthetic_received.json", "employees.json", "targets.json", ".receiver_secret",
                   ".receiver_pairings.json", "receiver_status.json", ".env", "security_products.json", "sample_targets.json"}
FORBIDDEN_SUFFIX = {".pem", ".key", ".p12", ".pfx", ".har", ".mhtml", ".csv", ".xlsx", ".xls", ".log", ".sqlite", ".db", ".pcap", ".cer"}
HTML_ALLOWED = {"extension/popup.html", "report_template.html", "docs/handover/ASSOCIATE_PARTNER_QUICK_START.html"}


def check_security() -> None:
    files = candidate_files()
    rels = {str(p.relative_to(ROOT)): p for p in files}
    EXTRA["scanned_files"] = len(files)

    # SEC-1 forbidden file names / types / locations
    bad = []
    for rel in rels:
        name = Path(rel).name
        if name in FORBIDDEN_NAMES and not name.endswith(".example.json"):
            bad.append(rel)
        elif Path(rel).suffix.lower() in FORBIDDEN_SUFFIX:
            bad.append(rel)
        elif rel.startswith("data/") or (rel.startswith("config/") and ".example." not in rel):
            bad.append(rel)
        elif rel.endswith((".html", ".htm")) and rel not in HTML_ALLOWED and not rel.startswith("tests/fixtures/"):
            bad.append(rel)
    record("SEC-1", "security", f"No local data, config, secret, capture or log files are tracked or unignored ({len(files)} files scanned)",
           FAIL if bad else PASS, f"{len(bad)} unexpected file(s)" if bad else "", bad[:20])

    # SEC-2 content patterns
    findings: List[str] = []
    for rel, p in rels.items():
        if not is_text(p):
            continue
        for n, line in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            for label, rx in SECRET_PATTERNS:
                if rx.search(line) and (rel, label) not in SECRET_ALLOW:
                    findings.append(f"{rel}:{n}  {label}")
    record("SEC-2", "security", "No credentials, tokens, session ids or private keys in files that could be committed",
           FAIL if findings else PASS, f"{len(findings)} possible finding(s) (values are never printed)" if findings else "", findings[:25])

    # SEC-3 the real local receiver secret / pairing credentials must not appear anywhere
    secrets = []
    for name in (".receiver_secret",):
        f = ROOT / "data" / name
        if f.is_file():
            value = f.read_text(encoding="utf-8", errors="replace").strip()
            if len(value) >= 16:
                secrets.append(value)
    leaked = []
    if secrets:
        for rel, p in rels.items():
            if is_text(p):
                text = p.read_text(encoding="utf-8", errors="replace")
                if any(s in text for s in secrets):
                    leaked.append(rel)
    record("SEC-3", "security", "The local receiver secret value does not occur in any committable file",
           FAIL if leaked else PASS, "no local secret present to compare" if not secrets else "", leaked)

    # SEC-4 network hosts and Salesforce-shaped ids
    hosts: Dict[str, List[str]] = {}
    ids: List[str] = []
    url_rx = re.compile(r"https?://(?:[^/\s\"'@]*@)?([A-Za-z0-9.-]+)")
    id_rx = re.compile(r"\b(?:006|001|003|005|00Q)[A-Za-z0-9]{12}(?:[A-Za-z0-9]{3})?\b")
    for rel, p in rels.items():
        if not is_text(p):
            continue
        text = p.read_text(encoding="utf-8", errors="replace")
        for m in url_rx.finditer(text):
            host = m.group(1).lower().rstrip(".")
            if host not in ALLOWED_HOSTS:
                hosts.setdefault(host, []).append(rel)
        for m in id_rx.finditer(text):
            v = m.group(0)
            if "FICT" in v or "_" in v or v in KNOWN_TEST_IDS or re.fullmatch(r"00[0-9A-Z]0{8,}\d+(AAA)?", v):
                continue
            ids.append(f"{rel}: {v[:3]}…({len(v)} chars)")
    host_lines = [f"{h}: {sorted(set(v))[:3]}" for h, v in sorted(hosts.items())]
    record("SEC-4", "security", "Only loopback and fictional/test hostnames appear in committable files",
           FAIL if host_lines else PASS, f"{len(host_lines)} unreviewed host(s)" if host_lines else "", host_lines[:20])
    record("SEC-5", "security", "Salesforce-shaped record ids are fictional (FICT/underscore markers) or reviewed unit-test dummies",
           FAIL if ids else PASS, f"{len(ids)} unmarked id(s)" if ids else "", ids[:20])

    # SEC-6 HTML captures: only fixtures that are marked fictional
    unmarked, oversized = [], []
    for rel, p in rels.items():
        if rel.startswith("tests/fixtures/") and rel.endswith((".html", ".htm")):
            text = p.read_text(encoding="utf-8", errors="replace").lower()
            if not any(w in text for w in ("fictional", "synthetic", "fixture", "sample")):
                unmarked.append(rel)
            if p.stat().st_size > 200_000:
                oversized.append(f"{rel} ({p.stat().st_size // 1024} KiB)")
    n_fix = sum(1 for r in rels if r.startswith("tests/fixtures/") and r.endswith((".html", ".htm")))
    record("SEC-6", "security", f"HTML fixtures ({n_fix}) are small and marked fictional; no captured ISC pages",
           FAIL if (unmarked or oversized) else PASS, "", [f"unmarked: {u}" for u in unmarked[:10]] + oversized[:10])

    # SEC-7 gitignore protects local private files
    ignore = (ROOT / ".gitignore").read_text(encoding="utf-8") if (ROOT / ".gitignore").exists() else ""
    need = ["data/", "config/employees.json", "config/targets.json"]
    missing = [n for n in need if n not in ignore]
    protected = []
    if HAS_GIT:
        for rel in ("data/opportunities.json", "data/synthetic_received.json", "data/.receiver_secret", "config/employees.json", "config/targets.json"):
            proc, _ = run(["git", "check-ignore", "-q", rel], 30)
            if not proc or proc.returncode != 0:
                protected.append(rel)
    record("SEC-7", "security", ".gitignore protects local production data, secrets and employee/target configuration",
           FAIL if (missing or protected) else PASS,
           "" if HAS_GIT else ".gitignore entries checked; `git check-ignore` not run (no .git directory in this copy)",
           [f"missing entry: {m}" for m in missing] + [f"not ignored: {p}" for p in protected])

    # SEC-8 no production snapshot present in the working tree (informational: would be local only)
    prod = ROOT / "data" / "opportunities.json"
    record("SEC-8", "security", "No local production snapshot (data/opportunities.json) exists in this workspace",
           PASS if not prod.exists() else WARN,
           "absent" if not prod.exists() else "a local, gitignored production snapshot exists; confirm it is not to be shared")

    # SEC-9 extension least-privilege in code (no cookies / unrelated hosts / web request interception)
    bad = []
    if (ROOT / "extension").is_dir():
        for p in sorted((ROOT / "extension").glob("*.js")):
            for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
                if re.search(r"document\.cookie|chrome\.cookies|chrome\.webRequest|chrome\.debugger|chrome\.history|chrome\.downloads", line):
                    bad.append(f"extension/{p.name}:{n}")
                for h in url_rx.findall(line):
                    if h.lower() not in ("127.0.0.1", "fictional-org.lightning.force.com", "fictional.invalid"):
                        bad.append(f"extension/{p.name}:{n} host {h}")
    record("SEC-9", "security", "Extension code uses no cookies, debugger, web-request or non-loopback endpoints", FAIL if bad else PASS, "", bad[:15])

    # SEC-10 production collection gate retained
    ce = (ROOT / "extension" / "collector_execution.js").read_text(encoding="utf-8")
    bg = (ROOT / "extension" / "background.js").read_text(encoding="utf-8")
    gate_ok = ("production_collection_disabled_pending_approved_live_selectors" in ce
               and re.search(r"function gateProduction\(\)\s*\{\s*return\s*\{\s*ok:\s*false", ce) is not None
               and "SFCollectorExecution.gateProduction" in bg)
    record("SEC-10", "security", "Production collection remains unconditionally gated (no live navigation, no production POST)",
           PASS if gate_ok else FAIL, "" if gate_ok else "gateProduction no longer returns ok:false unconditionally")

    # SEC-11 real employee names (local config) must not be hard-coded in committed files
    def configured_names(path: Path) -> List[str]:
        found: List[str] = []
        try:
            d = json.loads(path.read_text(encoding="utf-8"))
            for e in [d.get("manager") or {}] + list(d.get("direct_reports") or []):
                for n in [e.get("display_name"), e.get("employee_id")] + list(e.get("aliases") or []):
                    if n and len(n) > 6:
                        found.append(n)
        except (OSError, ValueError):
            pass
        return found

    fictional = set(configured_names(ROOT / "config" / "employees.example.json"))
    names = [n for n in configured_names(ROOT / "config" / "employees.json") if n not in fictional]
    if not names:
        record("SEC-11", "security", "Local employee names are not present in committable files", SKIPPED,
               "no local config/employees.json with non-fictional names to compare")
    else:
        hit: Dict[str, int] = {}
        for rel, p in rels.items():
            if rel.startswith("config/employees.json") or not is_text(p):
                continue
            text = p.read_text(encoding="utf-8", errors="replace")
            c = sum(text.count(n) for n in names)
            if c:
                hit[rel] = c
        head_files = []
        for rel in hit:
            proc, _ = run(["git", "cat-file", "-e", f"HEAD:{rel}"], 30)
            if proc and proc.returncode == 0:
                head_files.append(rel)
        record("SEC-11", "security", "Local employee names are not present in committable files",
               WARN if hit else PASS,
               (f"{len(hit)} file(s) mention configured employee/alias names ({len(head_files)} already in the committed history); "
                "organisational names only, no configuration or financial values. Owner decision required (see handoff)") if hit else "",
               [f"{rel} ({n} mention(s))" for rel, n in sorted(hit.items())][:15])


# --------------------------------------------------------------------------------------------- benchmark


def check_benchmark(skip: bool, render: bool, tmpdir: Path) -> None:
    if skip:
        record("PERF-1", "performance", "Local synthetic performance benchmark", SKIPPED, "--skip-benchmark requested")
        return
    out_json = tmpdir / "benchmark.json"
    cmd = [PY, "scripts/benchmark_m7_3.py", "--sizes", "100", "500", "1000", "5000", "--repeats", "5", "--json", str(out_json)]
    if render:
        cmd.append("--render")
    proc, err = run(cmd, 1500)
    if proc is None or proc.returncode != 0 or not out_json.exists():
        record("PERF-1", "performance", "Local synthetic performance benchmark", FAIL, err or f"exit {proc.returncode}",
               tail((proc.stdout + proc.stderr) if proc else "", 8))
        return
    data = json.loads(out_json.read_text(encoding="utf-8"))
    EXTRA["benchmark"] = data
    record("PERF-1", "performance", "Local synthetic performance benchmark (informational; correctness asserted, no timing threshold)", PASS,
           "completed; the median table is printed below and stored in the --json report")
    print("\n".join("           " + ln for ln in proc.stdout.strip().splitlines()[-40:]), flush=True)


# ------------------------------------------------------------------------------------------- post-run


def check_post() -> None:
    after = storage_fingerprint()
    before = EXTRA.get("storage_before", {})
    changed = sorted(k for k in set(before) | set(after) if before.get(k) != after.get(k))
    record("POST-1", "isolation", "Real local data/ and config/ files are unchanged by the whole run",
           FAIL if changed else PASS, f"{len(before)} file(s) compared (names and digests only)", changed[:10])
    head = git("rev-parse", "HEAD").strip()
    record("POST-2", "isolation", "No commit was made (HEAD unchanged)", PASS if head == EXTRA.get("git_head_before") else FAIL, head[:12])


def summarise() -> int:
    counts = {s: sum(1 for r in RESULTS if r.status == s) for s in (PASS, FAIL, SKIPPED, WARN)}
    print("\n" + "=" * 100)
    print("M7.5 OFFLINE ACCEPTANCE SUMMARY (synthetic fixtures only; not ISC compatibility or production financial accuracy)")
    print("=" * 100)
    for cat in dict.fromkeys(r.category for r in RESULTS):
        rows = [r for r in RESULTS if r.category == cat]
        c = {s: sum(1 for r in rows if r.status == s) for s in (PASS, FAIL, SKIPPED, WARN)}
        print(f"{cat:<14} PASS {c[PASS]:>2}  FAIL {c[FAIL]:>2}  SKIPPED {c[SKIPPED]:>2}  WARN {c[WARN]:>2}")
    pt = EXTRA.get("pytest_totals")
    if pt:
        print(f"pytest: {pt['passed']} passed, {pt['failed']} failed, {pt['skipped']} skipped of {pt['total']} ({pt['seconds']}s)")
    for r in RESULTS:
        if r.status in (FAIL, SKIPPED, WARN):
            print(f"  [{r.status}] {r.check_id} {r.title}: {r.detail}")
    print("-" * 100)
    print(f"TOTAL: {counts[PASS]} passed, {counts[FAIL]} failed, {counts[SKIPPED]} skipped, {counts[WARN]} warnings")
    verdict = "OFFLINE ACCEPTANCE: FAILED" if counts[FAIL] else "OFFLINE ACCEPTANCE: PASSED (with the SKIPPED/WARN items listed above)" if (counts[SKIPPED] or counts[WARN]) else "OFFLINE ACCEPTANCE: PASSED"
    print(verdict)
    return 1 if counts[FAIL] else 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--skip-pytest", action="store_true", help="do not run the full pytest suite (traceability checks become SKIPPED)")
    ap.add_argument("--skip-benchmark", action="store_true", help="do not run the local performance benchmark")
    ap.add_argument("--render", action="store_true", help="also time real Streamlit runs in the benchmark")
    ap.add_argument("--json", type=Path, default=None, help="write the machine-readable results to this file")
    ap.add_argument("--junit", type=Path, default=None, help="keep the pytest JUnit XML at this path")
    args = ap.parse_args()

    tmpdir = Path(tempfile.mkdtemp(prefix="m75_run_"))
    junit = args.junit or (tmpdir / "junit.xml")
    started = time.time()
    try:
        check_preflight()
        if any(r.status == FAIL for r in RESULTS):
            print("Preflight failed; no further check is run, to avoid interfering with another process.")
            return summarise() or 1
        check_static()
        check_pytest(junit, args.skip_pytest)
        check_verifiers()
        check_business_direct()
        check_traceability(args.skip_pytest)
        check_security()
        check_benchmark(args.skip_benchmark, args.render, tmpdir)
        check_post()
        code = summarise()
        if args.json:
            args.json.write_text(json.dumps({"results": [asdict(r) for r in RESULTS],
                                             "extra": {k: v for k, v in EXTRA.items() if k not in ("storage_before",)},
                                             "elapsed_seconds": round(time.time() - started, 1)}, indent=2), encoding="utf-8")
        print(f"elapsed: {time.time() - started:.0f}s")
        return code
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)
        shutil.rmtree(_SCRATCH, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
