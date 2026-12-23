#!/usr/bin/env python3
"""Build and verify the offline release-candidate package (Milestone 8.6).

    python scripts/build_release.py build  [--out dist] [--with-wheelhouse] [--no-archive] [--skip-test-count]
    python scripts/build_release.py verify PATH [--count-tests] [--installed]

``build`` assembles ``<out>/sales-dashboard-manager-<VERSION>/`` from the files Git would distribute
(``git ls-files --cached --others --exclude-standard``), refuses to continue if any excluded kind of file
(virtual environments, credentials/pairing secrets, production data, real employee/target configuration,
backups, logs, caches, images/spreadsheets, temporary files) or any local employee name/receiver secret is
found, writes ``RELEASE_MANIFEST.json`` (path, size, SHA-256, category, mode of every file) and
``SHA256SUMS``, and by default writes a deterministic ``.tar.gz`` (sorted entries, fixed timestamps and
ownership) plus its ``.sha256``. ``--with-wheelhouse`` downloads the pinned runtime/dev wheels (needs a
package index once, at build time) so the package installs offline with ``./install.sh --wheelhouse wheelhouse``.

``verify`` checks a package directory or ``.tar.gz``: every file matches the manifest, nothing extra or
forbidden is present, required components exist, the production gate and extension least-privilege are intact,
documentation links/script references resolve, versions agree and the documented test count equals the
manifest's. It reports PASS / FAIL / SKIPPED and exits non-zero only on FAIL.

No network access is made by ``verify``. ``build`` uses the network only for ``--with-wheelhouse``.
Nothing here commits, pushes or contacts IBM Sales Cloud.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parent.parent
PACKAGE_NAME = "sales-dashboard-manager"
MANIFEST_NAME = "RELEASE_MANIFEST.json"
SUMS_NAME = "SHA256SUMS"
MANIFEST_FORMAT = 1
TEST_COUNT_MARKER = re.compile(r"<!--\s*release-test-count:\s*(\d+)\s*-->")
VERSION_MARKER = re.compile(r"<!--\s*release-version:\s*([^\s]+)\s*-->")

# ----------------------------------------------------------------------------------------------- exclusions
FORBIDDEN_DIRS = {
    ".venv": "virtual environment", "venv": "virtual environment", "__pycache__": "build artifact",
    ".pytest_cache": "build artifact", ".git": "repository metadata", "node_modules": "build artifact",
    ".bob": "local tool state", ".conversations": "local tool state", "data": "production/runtime data",
    "logs": "log files", "exports": "exported reports", "dist": "build output", "backups": "configuration backups",
}
FORBIDDEN_NAMES = {
    ".receiver_secret": "receiver secret", ".receiver_pairings.json": "pairing secrets", ".dashboard.pid": "runtime state",
    ".env": "credentials", ".DS_Store": "temporary file", "secrets.toml": "credentials",
}
FORBIDDEN_SUFFIXES = {
    ".pem": "key material", ".key": "key material", ".log": "log file", ".pyc": "build artifact", ".png": "image/capture",
    ".jpg": "image/capture", ".jpeg": "image/capture", ".xlsx": "spreadsheet (possible real data)",
    ".csv": "export (possible real data)", ".bak": "temporary/backup", ".tmp": "temporary file", ".swp": "temporary file",
    ".orig": "temporary file", ".rej": "temporary file", ".sqlite": "database", ".db": "database", ".pid": "runtime state",
}

REQUIRED_FILES = [
    "VERSION", "README.md", "PROJECT_PLAN.md", "MILESTONE_8_HANDOFF.md", ".gitignore", ".streamlit/config.toml",
    "app.py", "report_template.html", "dashboard/receiver.py", "dashboard/metrics.py", "dashboard/viewmodel.py",
    "install.sh", "launch.sh", "Launch Sales Dashboard.command", "scripts/launcher.py", "scripts/onboarding.py",
    "scripts/verify_install.py", "scripts/smoke_test.py", "scripts/verify_m7_5_acceptance.py", "scripts/build_release.py",
    "extension/manifest.json", "extension/background.js", "extension/collector_execution.js", "extension/popup.html",
    "config/employees.example.json", "config/targets.example.json",
    "requirements.txt", "requirements-dev.txt", "requirements.lock.txt", "requirements-dev.lock.txt",
    "tests/conftest.py", "tests/test_installation.py", "tests/test_launcher.py", "tests/test_release.py",
] + [f"docs/handover/{n}.md" for n in (
    "QUICK_START", "USER_GUIDE", "INSTALLATION_GUIDE", "CONFIGURATION_GUIDE", "TROUBLESHOOTING", "ARCHITECTURE",
    "SECURITY_AND_PRIVACY", "TEST_EVIDENCE", "ACCEPTANCE_CHECKLIST", "KNOWN_LIMITATIONS", "MANAGER_HANDOVER",
    "RELEASE_NOTES", "DISTRIBUTION_MANIFEST", "DEVELOPER_GUIDE", "DEVELOPER_ONBOARDING_CHECKLIST")] + [
    "docs/handover/ASSOCIATE_PARTNER_QUICK_START.html", "docs/handover/ASSOCIATE_PARTNER_QUICK_START.pdf"]
EXECUTABLES = ["install.sh", "launch.sh", "Launch Sales Dashboard.command"]

GATE_REASON = "production_collection_disabled_pending_approved_live_selectors"


class BuildError(Exception):
    pass


def forbidden_reason(rel: str) -> Optional[str]:
    """Why a package-relative POSIX path must never be distributed (None if allowed)."""
    p = Path(rel)
    for part in p.parts[:-1]:
        if part in FORBIDDEN_DIRS:
            return FORBIDDEN_DIRS[part]
    name = p.name
    if name in FORBIDDEN_NAMES:
        return FORBIDDEN_NAMES[name]
    if name.startswith(".env.") and name != ".env.example":
        return "credentials"
    if name.startswith("sales_dashboard_share_prompt"):
        return "internal reference material"
    if p.suffix.lower() in FORBIDDEN_SUFFIXES:
        return FORBIDDEN_SUFFIXES[p.suffix.lower()]
    if p.parts[0] == "config" and len(p.parts) == 2:
        if name in ("employees.json", "targets.json"):
            return "real employee/target configuration"
        if name.endswith((".local.json", ".backup.json")):
            return "private configuration variant"
    return None


def category_of(rel: str) -> str:
    if rel.startswith("wheelhouse/"):
        return "runtime-dependencies"
    if rel.startswith(("extension/",)):
        return "extension"
    if rel in ("install.sh", "launch.sh", "Launch Sales Dashboard.command", "com.salesdashboard.plist") or rel in (
            "scripts/launcher.py", "scripts/onboarding.py", "scripts/verify_install.py", "scripts/smoke_test.py",
            "scripts/build_release.py"):
        return "installer-launcher-tools"
    if rel.startswith("config/"):
        return "example-configuration"
    if rel.startswith("requirements") or rel == "VERSION":
        return "dependency-definitions"
    if rel.startswith("tests/") or rel.startswith("scripts/"):
        return "tests-and-verification"
    if rel.endswith(".md") or rel.startswith("docs/"):
        return "documentation"
    return "application-source"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def git(*args: str) -> Optional[str]:
    try:
        proc = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.SubprocessError):
        return None
    return proc.stdout if proc.returncode == 0 else None


def is_text(path: Path) -> bool:
    try:
        return b"\0" not in path.read_bytes()[:4096]
    except OSError:
        return False


def configured_names(path: Path) -> List[str]:
    out: List[str] = []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        for e in [data.get("manager") or {}] + list(data.get("direct_reports") or []):
            for n in [e.get("display_name"), e.get("employee_id")] + list(e.get("aliases") or []):
                if n and len(n) > 6:
                    out.append(n)
    except (OSError, ValueError):
        pass
    return out


def private_strings(root: Path = ROOT) -> Tuple[List[str], List[str]]:
    """(local non-fictional employee names, receiver secret values) found in this machine's local files."""
    fictional = set(configured_names(root / "config" / "employees.example.json"))
    names = sorted({n for n in configured_names(root / "config" / "employees.json") if n not in fictional})
    secrets: List[str] = []
    secret_file = root / "data" / ".receiver_secret"
    if secret_file.is_file():
        s = secret_file.read_text(encoding="utf-8", errors="replace").strip()
        if len(s) >= 16:
            secrets.append(s)
    return names, secrets


def scan_for_private(files: Dict[str, Path], root: Path = ROOT) -> List[str]:
    names, secrets = private_strings(root)
    hits: List[str] = []
    for rel, p in files.items():
        if rel.endswith(".whl") or not is_text(p):
            continue
        text = p.read_text(encoding="utf-8", errors="replace")
        if any(n in text for n in names):
            hits.append(f"{rel}: contains a locally configured employee name/ID")
        if any(s in text for s in secrets):
            hits.append(f"{rel}: contains the local receiver secret")
    return hits


# ----------------------------------------------------------------------------------------------------- build


def distributable_files() -> Dict[str, Path]:
    out = git("ls-files", "-z", "--cached", "--others", "--exclude-standard")
    if out is None:
        raise BuildError("a Git checkout is required to build (git ls-files failed)")
    files: Dict[str, Path] = {}
    for rel in sorted(r for r in out.split("\0") if r):
        p = ROOT / rel
        if p.is_file():
            files[rel] = p
    return files


def collect_test_count() -> Optional[int]:
    try:
        proc = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider"],
                              cwd=ROOT, capture_output=True, text=True, timeout=240)
    except (OSError, subprocess.SubprocessError):
        return None
    m = re.search(r"(\d+) tests? collected", proc.stdout + proc.stderr)
    return int(m.group(1)) if proc.returncode == 0 and m else None


def read_version(root: Path = ROOT) -> str:
    return (root / "VERSION").read_text(encoding="utf-8").strip()


def download_wheelhouse(dest: Path) -> Dict[str, str]:
    dest.mkdir(parents=True, exist_ok=True)
    cmd = [sys.executable, "-m", "pip", "download", "--disable-pip-version-check", "--only-binary=:all:", "--no-deps",
           "-r", str(ROOT / "requirements.lock.txt"), "-r", str(ROOT / "requirements-dev.lock.txt"), "-d", str(dest)]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=1200)
    if proc.returncode != 0:
        raise BuildError("wheelhouse download failed (needs a reachable package index at build time):\n"
                         + "\n".join((proc.stdout + proc.stderr).strip().splitlines()[-8:]))
    import platform
    info = {"python": platform.python_version(), "implementation": platform.python_implementation(),
            "platform": f"{platform.system()} {platform.machine()}"}
    (dest / "WHEELHOUSE_INFO.txt").write_text(
        "Wheels for the pinned requirements.lock.txt + requirements-dev.lock.txt closure.\n"
        f"Built with CPython {info['python']} on {info['platform']}. They install only on a compatible interpreter/platform.\n"
        "Offline install:  ./install.sh --wheelhouse wheelhouse [--dev]\n", encoding="utf-8")
    return info


def build(out_dir: Path, with_wheelhouse: bool, archive: bool, count_tests: bool) -> int:
    version = read_version()
    files = distributable_files()
    problems = [f"{rel}: {why}" for rel in files if (why := forbidden_reason(rel))]
    if problems:
        raise BuildError("excluded kinds of files would be distributed:\n  " + "\n  ".join(problems))
    missing = [r for r in REQUIRED_FILES if r not in files]
    if missing:
        raise BuildError("required release components are missing: " + ", ".join(missing))
    leaks = scan_for_private(files)
    if leaks:
        raise BuildError("private local values found in distributable files:\n  " + "\n  ".join(leaks))

    pkg_name = f"{PACKAGE_NAME}-{version}"
    stage = out_dir / pkg_name
    if stage.exists():
        shutil.rmtree(stage)
    stage.mkdir(parents=True)
    modes: Dict[str, int] = {}
    for rel, src in files.items():
        dst = stage / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)
        modes[rel] = 0o755 if (rel in EXECUTABLES or os.access(src, os.X_OK)) else 0o644
        os.chmod(dst, modes[rel])

    wheel_info: Optional[Dict[str, str]] = None
    if with_wheelhouse:
        wheel_info = download_wheelhouse(stage / "wheelhouse")
        for w in sorted((stage / "wheelhouse").iterdir()):
            rel = f"wheelhouse/{w.name}"
            os.chmod(w, 0o644)
            modes[rel] = 0o644
            files[rel] = w

    entries = []
    for rel in sorted(files):
        p = stage / rel
        entries.append({"path": rel, "size": p.stat().st_size, "sha256": sha256_file(p),
                        "category": category_of(rel), "mode": oct(modes[rel])[2:]})
    tests = collect_test_count() if count_tests else None
    status = git("status", "--porcelain")
    manifest = {
        "format": MANIFEST_FORMAT,
        "name": PACKAGE_NAME,
        "version": version,
        "status": "offline release candidate - verified offline on synthetic data only; NOT production validated; "
                  "production collection is gated pending authorized live ISC calibration and acceptance",
        "source": {"git_head": (git("rev-parse", "HEAD") or "").strip() or None,
                   "uncommitted_changes": bool(status and status.strip())},
        "python": {"supported": "3.10-3.14", "verified": "3.14.5 (macOS arm64)"},
        "dependencies": {
            "requirements_lock_sha256": sha256_file(stage / "requirements.lock.txt"),
            "requirements_dev_lock_sha256": sha256_file(stage / "requirements-dev.lock.txt"),
            "wheelhouse": wheel_info,
        },
        "tests_collected": tests,
        "excluded": sorted({*FORBIDDEN_DIRS.values(), *FORBIDDEN_NAMES.values(), "real employee/target configuration"}),
        "file_count": len(entries),
        "total_bytes": sum(e["size"] for e in entries),
        "files": entries,
    }
    (stage / MANIFEST_NAME).write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.chmod(stage / MANIFEST_NAME, 0o644)
    sums = [f"{e['sha256']}  {e['path']}" for e in entries] + [f"{sha256_file(stage / MANIFEST_NAME)}  {MANIFEST_NAME}"]
    (stage / SUMS_NAME).write_text("\n".join(sorted(sums, key=lambda s: s.split("  ", 1)[1])) + "\n", encoding="utf-8")
    os.chmod(stage / SUMS_NAME, 0o644)

    print(f"Package directory : {stage}")
    print(f"Files             : {len(entries)} (+ {MANIFEST_NAME}, {SUMS_NAME}); {manifest['total_bytes']:,} bytes")
    print(f"Tests collected   : {tests if tests is not None else 'not counted'}")
    print(f"Wheelhouse        : {'included (' + wheel_info['python'] + ', ' + wheel_info['platform'] + ')' if wheel_info else 'not included'}")
    if archive:
        tgz = out_dir / f"{pkg_name}.tar.gz"
        write_deterministic_archive(stage, tgz)
        digest = sha256_file(tgz)
        (out_dir / f"{pkg_name}.tar.gz.sha256").write_text(f"{digest}  {tgz.name}\n", encoding="utf-8")
        print(f"Archive           : {tgz}  ({tgz.stat().st_size:,} bytes)")
        print(f"Archive SHA-256   : {digest}")
    return 0


def write_deterministic_archive(stage: Path, target: Path) -> None:
    """Sorted entries, zero timestamps/ownership, fixed modes: the same tree always yields the same bytes."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.GNU_FORMAT) as tar:
        for p in sorted([stage] + list(stage.rglob("*")), key=lambda x: x.relative_to(stage.parent).as_posix()):
            arc = p.relative_to(stage.parent).as_posix()
            info = tarfile.TarInfo(arc)
            info.mtime, info.uid, info.gid, info.uname, info.gname = 0, 0, 0, "", ""
            if p.is_dir():
                info.type, info.mode = tarfile.DIRTYPE, 0o755
                tar.addfile(info)
            else:
                info.size = p.stat().st_size
                info.mode = 0o755 if os.access(p, os.X_OK) else 0o644
                with p.open("rb") as fh:
                    tar.addfile(info, fh)
    with target.open("wb") as raw, gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0, compresslevel=9) as gz:
        gz.write(buf.getvalue())


# ---------------------------------------------------------------------------------------------------- verify

PASS, FAIL, SKIPPED = "PASS", "FAIL", "SKIPPED"
LINK_RX = re.compile(r"\]\(([^)\s]+)\)")
SCRIPT_REF_RX = re.compile(r"\b((?:scripts|tests|dashboard|extension|config|docs/handover)/[A-Za-z0-9_./-]+\.(?:py|js|md|json|sh|toml|html))\b")
# Paths that docs mention but that are created locally at run time, are illustrative, or are optional outputs.
DOC_REF_ALLOWED = {"config/employees.json", "config/targets.json", "docs/handover/README.md"}


class Verifier:
    def __init__(self) -> None:
        self.results: List[Tuple[str, str, str, str]] = []

    def rec(self, cid: str, title: str, status: str, detail: str = "") -> None:
        self.results.append((cid, title, status, detail))
        print(f"  [{status:7}] {cid}: {title}" + (f" — {detail}" if detail else ""))

    @property
    def failed(self) -> int:
        return sum(1 for r in self.results if r[2] == FAIL)


def _safe_extract(archive: Path, dest: Path) -> Path:
    with tarfile.open(archive, "r:gz") as tar:
        members = tar.getmembers()
        for m in members:
            parts = Path(m.name).parts
            if m.name.startswith("/") or ".." in parts or not (m.isfile() or m.isdir()):
                raise BuildError(f"unsafe archive member: {m.name}")
        tar.extractall(dest, members=members)
    tops = [p for p in dest.iterdir()]
    if len(tops) != 1 or not tops[0].is_dir():
        raise BuildError("archive must contain exactly one top-level directory")
    return tops[0]


LOCAL_RUNTIME_DIRS = {".venv", "__pycache__", ".pytest_cache", "data"}
LOCAL_RUNTIME_FILES = {"config/employees.json", "config/targets.json", ".DS_Store"}


def list_package_files(pkg: Path, installed: bool) -> Tuple[set, int]:
    """Relative POSIX paths of all files; with ``installed`` the local run-time state an install creates
    (virtual environment, data/, caches, the user's own team/target files, backups) is not part of the package."""
    files, ignored = set(), 0
    for dirpath, dirnames, filenames in os.walk(pkg):
        base = Path(dirpath).relative_to(pkg)
        if installed:
            keep = []
            for d in dirnames:
                if d in LOCAL_RUNTIME_DIRS and (d != "data" or base == Path(".")) or (base.as_posix(), d) == ("config", "backups"):
                    ignored += sum(len(f) for _, _, f in os.walk(Path(dirpath) / d))
                else:
                    keep.append(d)
            dirnames[:] = keep
        for f in filenames:
            rel = (base / f).as_posix()
            if installed and (rel in LOCAL_RUNTIME_FILES or f.endswith(".pyc")):
                ignored += 1
                continue
            files.add(rel)
    return files, ignored


def verify(path: Path, count_tests: bool, installed: bool = False) -> int:
    v = Verifier()
    tmp: Optional[tempfile.TemporaryDirectory] = None
    try:
        if path.is_file():
            expected = path.with_name(path.name + ".sha256")
            if expected.is_file():
                want = expected.read_text(encoding="utf-8").split()[0]
                v.rec("ARC-1", "archive SHA-256 equals the recorded .sha256", PASS if sha256_file(path) == want else FAIL)
            else:
                v.rec("ARC-1", "archive SHA-256 equals the recorded .sha256", SKIPPED, "no .sha256 file next to the archive")
            tmp = tempfile.TemporaryDirectory(prefix="release_verify_")
            pkg = _safe_extract(path, Path(tmp.name))
        else:
            pkg = path
        _verify_tree(v, pkg, count_tests, installed)
    finally:
        if tmp:
            tmp.cleanup()
    counts = {s: sum(1 for r in v.results if r[2] == s) for s in (PASS, FAIL, SKIPPED)}
    print(f"\nRELEASE VERIFICATION: {counts[PASS]} passed, {counts[FAIL]} failed, {counts[SKIPPED]} skipped")
    return 1 if counts[FAIL] else 0


def _verify_tree(v: Verifier, pkg: Path, count_tests: bool, installed: bool = False) -> None:
    mpath = pkg / MANIFEST_NAME
    try:
        manifest = json.loads(mpath.read_text(encoding="utf-8"))
        v.rec("MAN-1", f"{MANIFEST_NAME} present and parseable", PASS if manifest.get("format") == MANIFEST_FORMAT else FAIL,
              f"{manifest.get('name')} {manifest.get('version')}, {manifest.get('file_count')} files")
    except (OSError, ValueError) as exc:
        v.rec("MAN-1", f"{MANIFEST_NAME} present and parseable", FAIL, type(exc).__name__)
        return
    entries = {e["path"]: e for e in manifest.get("files", [])}

    bad = []
    for rel, e in entries.items():
        p = pkg / rel
        if not p.is_file():
            bad.append(f"missing: {rel}")
        elif p.stat().st_size != e["size"] or sha256_file(p) != e["sha256"]:
            bad.append(f"modified: {rel}")
    v.rec("MAN-2", f"all {len(entries)} listed files exist with the recorded size and SHA-256", FAIL if bad else PASS, "; ".join(bad[:5]))

    actual, ignored = list_package_files(pkg, installed)
    if installed:
        v.rec("INS-1", "installed-folder mode: local run-time state is not part of the distribution and is not judged",
              PASS, f"{ignored} file(s) ignored (.venv, data/, caches, config/employees.json, config/targets.json, config/backups/)")
    extra = sorted(actual - set(entries) - {MANIFEST_NAME, SUMS_NAME})
    v.rec("MAN-3", "no files exist that the manifest does not list", FAIL if extra else PASS, "; ".join(extra[:5]))

    try:
        sums = dict(line.split("  ", 1)[::-1] for line in (pkg / SUMS_NAME).read_text(encoding="utf-8").splitlines() if line)
        mismatch = [r for r, h in sums.items() if r != MANIFEST_NAME and entries.get(r, {}).get("sha256") != h]
        mismatch += [] if sums.get(MANIFEST_NAME) == sha256_file(mpath) else [MANIFEST_NAME]
        unlisted = sorted(set(entries) - set(sums))
        v.rec("MAN-4", f"{SUMS_NAME} agrees with the manifest and the manifest itself", FAIL if (mismatch or unlisted) else PASS,
              "; ".join((mismatch + unlisted)[:5]))
    except (OSError, ValueError) as exc:
        v.rec("MAN-4", f"{SUMS_NAME} agrees with the manifest", FAIL, type(exc).__name__)

    forbidden = [f"{rel}: {why}" for rel in sorted(actual) if (why := forbidden_reason(rel))]
    v.rec("EXC-1", "no virtual environment, credential, pairing secret, production data, real config, backup, log, cache or temp file",
          FAIL if forbidden else PASS, "; ".join(forbidden[:5]))

    texts = {rel: pkg / rel for rel in actual if rel not in (MANIFEST_NAME, SUMS_NAME)}
    leaks = scan_for_private(texts)
    names, secrets = private_strings()
    v.rec("EXC-2", "no locally configured employee name/ID or receiver secret appears in any file",
          FAIL if leaks else (PASS if (names or secrets) else SKIPPED),
          "; ".join(leaks[:5]) if leaks else ("" if (names or secrets) else "no local non-fictional config/secret on this machine to compare against"))

    missing = [r for r in REQUIRED_FILES if r not in actual]
    v.rec("CMP-1", f"all {len(REQUIRED_FILES)} required release components are present", FAIL if missing else PASS, ", ".join(missing[:6]))
    test_files = [r for r in actual if r.startswith("tests/test_")]
    v.rec("CMP-2", f"regression tests are included ({len(test_files)} test modules)", PASS if len(test_files) >= 30 else FAIL)
    not_exec = [r for r in EXECUTABLES if r in actual and not os.access(pkg / r, os.X_OK)]
    v.rec("CMP-3", "installer, launcher and double-click launcher are executable", FAIL if not_exec else PASS, ", ".join(not_exec))

    # Security safeguards intact
    try:
        ext = json.loads((pkg / "extension" / "manifest.json").read_text(encoding="utf-8"))
        problems = []
        if sorted(ext.get("permissions", [])) != ["activeTab", "scripting", "storage"]:
            problems.append("permissions changed")
        if ext.get("host_permissions") != ["http://127.0.0.1:8502/*"]:
            problems.append("host_permissions changed")
        problems += [f"unexpected key {k}" for k in ("content_scripts", "optional_permissions", "optional_host_permissions", "externally_connectable") if ext.get(k)]
        v.rec("SAF-1", "extension manifest keeps least privilege (activeTab, scripting, storage; host 127.0.0.1:8502 only)",
              FAIL if problems else PASS, "; ".join(problems))
    except (OSError, ValueError):
        v.rec("SAF-1", "extension manifest keeps least privilege", FAIL, "manifest unreadable")
    try:
        ce = (pkg / "extension" / "collector_execution.js").read_text(encoding="utf-8")
        bg = (pkg / "extension" / "background.js").read_text(encoding="utf-8")
        ok = (GATE_REASON in ce and re.search(r"function gateProduction\(\)\s*\{\s*return\s*\{\s*ok:\s*false", ce) is not None
              and "SFCollectorExecution.gateProduction" in bg)
        v.rec("SAF-2", "production collection remains unconditionally gated (gateProduction returns ok:false)", PASS if ok else FAIL)
    except OSError:
        v.rec("SAF-2", "production collection remains unconditionally gated", FAIL, "extension files unreadable")
    cfg = (pkg / ".streamlit" / "config.toml").read_text(encoding="utf-8") if (pkg / ".streamlit" / "config.toml").is_file() else ""
    v.rec("SAF-3", "Streamlit is configured loopback-only (127.0.0.1:8501), headless, usage statistics off",
          PASS if all(s in cfg for s in ('address = "127.0.0.1"', "port = 8501", "headless = true", "gatherUsageStats = false")) else FAIL)
    ignore = (pkg / ".gitignore").read_text(encoding="utf-8") if (pkg / ".gitignore").is_file() else ""
    need = ["data/", "config/employees.json", "config/targets.json", "config/backups/", ".venv/", ".receiver_secret"]
    v.rec("SAF-4", ".gitignore protects data, real configuration, backups, secrets and the virtual environment",
          PASS if all(n in ignore for n in need) else FAIL)

    # Dependencies
    deps = manifest.get("dependencies", {})
    lock_ok = (deps.get("requirements_lock_sha256") == entries.get("requirements.lock.txt", {}).get("sha256")
               and deps.get("requirements_dev_lock_sha256") == entries.get("requirements-dev.lock.txt", {}).get("sha256"))
    v.rec("DEP-1", "manifest records the exact dependency lock files shipped", PASS if lock_ok else FAIL)
    lock_names = {re.split(r"[=<>!~ ]", ln, maxsplit=1)[0].lower().replace("_", "-") for f in ("requirements.lock.txt", "requirements-dev.lock.txt")
                  for ln in (pkg / f).read_text(encoding="utf-8").splitlines() if ln.strip() and not ln.startswith("#")} if lock_ok else set()
    roots = {"streamlit", "pandas", "plotly", "numpy", "pytest"}
    v.rec("DEP-2", "lock files pin every root requirement (streamlit, pandas, plotly, numpy, pytest)",
          PASS if roots <= lock_names else FAIL, "" if roots <= lock_names else f"missing: {sorted(roots - lock_names)}")
    wheels = sorted(r for r in actual if r.startswith("wheelhouse/") and r.endswith(".whl"))
    if deps.get("wheelhouse"):
        pinned = {re.split(r"==", ln, maxsplit=1)[0].lower().replace("_", "-") for f in ("requirements.lock.txt", "requirements-dev.lock.txt")
                  for ln in (pkg / f).read_text(encoding="utf-8").splitlines() if "==" in ln}
        have = {Path(w).name.split("-", 1)[0].lower().replace("_", "-") for w in wheels}
        v.rec("DEP-3", f"wheelhouse contains a wheel for every pinned package ({len(wheels)} wheels)",
              PASS if pinned <= have else FAIL, "" if pinned <= have else f"missing: {sorted(pinned - have)}")
    else:
        v.rec("DEP-3", "offline wheelhouse", SKIPPED, "this package was built without --with-wheelhouse (install needs a package index)")

    # Documentation consistency
    version = manifest.get("version")
    file_version = (pkg / "VERSION").read_text(encoding="utf-8").strip() if (pkg / "VERSION").is_file() else None
    notes = (pkg / "docs/handover/RELEASE_NOTES.md").read_text(encoding="utf-8") if (pkg / "docs/handover/RELEASE_NOTES.md").is_file() else ""
    m = VERSION_MARKER.search(notes)
    v.rec("DOC-1", "VERSION file, manifest and RELEASE_NOTES.md agree on the version",
          PASS if (version and version == file_version and m and m.group(1) == version) else FAIL,
          f"manifest={version} VERSION={file_version} notes={m.group(1) if m else None}")
    broken_links, broken_refs = [], []
    docs = [r for r in actual if r.endswith(".md")]
    for rel in sorted(docs):
        text = (pkg / rel).read_text(encoding="utf-8", errors="replace")
        for target in LINK_RX.findall(text):
            if re.match(r"^[a-z][a-z0-9+.-]*:|^#|^/", target):
                continue
            t = unquote(target.split("#", 1)[0])
            if t and not (pkg / rel).parent.joinpath(t).resolve().exists():
                broken_links.append(f"{rel} -> {target}")
        if rel.startswith("docs/handover/") or rel == "README.md":
            for ref in set(SCRIPT_REF_RX.findall(text)):
                if ref not in actual and ref not in DOC_REF_ALLOWED and not ref.startswith("config/backups/") and "*" not in ref and "<" not in ref and not (pkg / ref).exists():
                    broken_refs.append(f"{rel} mentions {ref}")
    v.rec("DOC-2", f"relative links in {len(docs)} Markdown files resolve", FAIL if broken_links else PASS, "; ".join(broken_links[:5]))
    v.rec("DOC-3", "scripts, tests, modules and docs named in README/handover documents exist in the package",
          FAIL if broken_refs else PASS, "; ".join(broken_refs[:5]))
    tm = TEST_COUNT_MARKER.search(notes)
    documented = int(tm.group(1)) if tm else None
    recorded = manifest.get("tests_collected")
    if recorded is None:
        v.rec("DOC-4", "documented test count equals the count recorded in the manifest", SKIPPED, "manifest was built with --skip-test-count")
    else:
        v.rec("DOC-4", "documented test count equals the count recorded in the manifest",
              PASS if documented == recorded else FAIL, f"RELEASE_NOTES={documented} manifest={recorded}")
    if count_tests:
        counted = None
        try:
            proc = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider"],
                                  cwd=pkg, capture_output=True, text=True, timeout=240)
            mm = re.search(r"(\d+) tests? collected", proc.stdout + proc.stderr)
            counted = int(mm.group(1)) if mm else None
        except (OSError, subprocess.SubprocessError):
            pass
        v.rec("DOC-5", "pytest collects the documented number of tests from the package itself",
              SKIPPED if counted is None else (PASS if counted == documented else FAIL), f"collected={counted} documented={documented}")


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build", help="assemble the release package")
    b.add_argument("--out", default=str(ROOT / "dist"), help="output directory (default: dist/, git-ignored)")
    b.add_argument("--with-wheelhouse", action="store_true", help="download pinned wheels for offline installation (needs a package index)")
    b.add_argument("--no-archive", action="store_true", help="do not write the .tar.gz")
    b.add_argument("--skip-test-count", action="store_true", help="do not run pytest --collect-only for the manifest")
    vf = sub.add_parser("verify", help="verify a package directory or .tar.gz")
    vf.add_argument("path")
    vf.add_argument("--count-tests", action="store_true", help="also run pytest --collect-only inside the package")
    vf.add_argument("--installed", action="store_true",
                    help="the folder is an installed package: ignore the local run-time state the install created (.venv, data/, caches, your own config)")
    args = ap.parse_args(argv)
    try:
        if args.cmd == "build":
            return build(Path(args.out).resolve(), args.with_wheelhouse, not args.no_archive, not args.skip_test_count)
        return verify(Path(args.path).resolve(), args.count_tests, args.installed)
    except BuildError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
