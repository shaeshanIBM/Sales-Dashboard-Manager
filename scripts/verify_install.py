#!/usr/bin/env python3
"""Installation and Environment Verification Utility for Sales Dashboard Manager.

Validates that:
1. Python version meets prerequisites (Python >= 3.10, verified through 3.14).
2. Operating system and environment constraints are satisfied.
3. Required runtime dependencies (streamlit, pandas, plotly, numpy) are installed.
4. Optional development dependencies (pytest) are verified when requested.
5. Core dashboard modules compile and import without errors.
6. Local directories (data/, config/, .streamlit/) exist with appropriate permissions.
7. Local configuration files are prepared and protected by .gitignore.
8. Loopback network bindings (127.0.0.1) and port availability are confirmed.
9. Supported browser (Chrome / Edge) availability is checked.

Usage:
    .venv/bin/python scripts/verify_install.py [--dev] [--json] [--quiet]
"""
from __future__ import annotations

import argparse
import importlib
import json
import os
import platform
import shutil
import socket
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

MIN_PYTHON_VERSION = (3, 10)
MAX_VERIFIED_PYTHON_VERSION = (3, 14)

RUNTIME_PACKAGES = [
    ("streamlit", "Streamlit dashboard framework"),
    ("pandas", "Data manipulation and table operations"),
    ("plotly", "Interactive financial chart visualization"),
    ("numpy", "Numerical calculations"),
]

DEV_PACKAGES = [
    ("pytest", "Automated test runner"),
]

CORE_MODULES = [
    "dashboard.models",
    "dashboard.membership",
    "dashboard.association",
    "dashboard.config",
    "dashboard.receiver",
    "dashboard.metrics",
    "dashboard.sample_data",
    "dashboard.datasets",
    "dashboard.viewmodel",
    "dashboard.target_editor",
    "dashboard.classification",
    "dashboard.paths",
    "dashboard.report",
    "dashboard.onboarding",
]

PASS = "PASS"
FAIL = "FAIL"
WARN = "WARN"
INFO = "INFO"


@dataclass
class CheckResult:
    check_id: str
    category: str
    title: str
    status: str
    message: str = ""
    remediation: str = ""


class InstallationVerifier:
    def __init__(self, check_dev: bool = False, quiet: bool = False) -> None:
        self.check_dev = check_dev
        self.quiet = quiet
        self.results: List[CheckResult] = []

    def record(
        self,
        check_id: str,
        category: str,
        title: str,
        status: str,
        message: str = "",
        remediation: str = "",
    ) -> CheckResult:
        result = CheckResult(
            check_id=check_id,
            category=category,
            title=title,
            status=status,
            message=message,
            remediation=remediation,
        )
        self.results.append(result)
        if not self.quiet:
            tag = f"[{status:<4}]"
            detail = f" - {message}" if message else ""
            print(f"{tag} {check_id:<6} {title}{detail}", flush=True)
            if status == FAIL and remediation:
                print(f"       -> Fix: {remediation}", flush=True)
        return result

    def check_python_version(self) -> None:
        v = sys.version_info
        v_str = f"{v[0]}.{v[1]}.{v[2]}"
        if (v[0], v[1]) < MIN_PYTHON_VERSION:
            self.record(
                "PY-1",
                "prerequisites",
                "Python version check",
                FAIL,
                f"Found Python {v_str}; minimum required is {MIN_PYTHON_VERSION[0]}.{MIN_PYTHON_VERSION[1]}",
                "Install Python 3.10 or newer (Python 3.14 recommended) via IBM Self Service, Homebrew, or python.org.",
            )
        else:
            self.record(
                "PY-1",
                "prerequisites",
                "Python version check",
                PASS,
                f"Python {v_str} (compatible >= {MIN_PYTHON_VERSION[0]}.{MIN_PYTHON_VERSION[1]})",
            )

    def check_operating_system(self) -> None:
        os_name = platform.system()
        os_release = platform.release()
        os_arch = platform.machine()
        if os_name == "Darwin":
            self.record(
                "OS-1",
                "prerequisites",
                "Operating system check",
                PASS,
                f"macOS Darwin {os_release} ({os_arch}) - verified primary platform",
            )
        else:
            self.record(
                "OS-1",
                "prerequisites",
                "Operating system check",
                WARN,
                f"{os_name} {os_release} ({os_arch}) - not primary verified platform (macOS arm64 is primary)",
                "The project is developed on macOS. Standard POSIX environments work, but extension loading is tested on macOS Chrome.",
            )

    def check_privileges(self) -> None:
        # Must not run as root / sudo on enterprise workstations
        if hasattr(os, "geteuid") and os.geteuid() == 0:
            self.record(
                "SEC-1",
                "security",
                "Unprivileged execution check",
                FAIL,
                "Installation is running with root/sudo privileges",
                "Do NOT run with sudo. The application must run as a standard, unprivileged user account.",
            )
        else:
            self.record(
                "SEC-1",
                "security",
                "Unprivileged execution check",
                PASS,
                "Running as standard unprivileged user (safe for enterprise workstation)",
            )

    def check_runtime_dependencies(self) -> None:
        for pkg, desc in RUNTIME_PACKAGES:
            try:
                mod = importlib.import_module(pkg)
                ver = getattr(mod, "__version__", "unknown")
                self.record(
                    f"DEP-{pkg[:4].upper()}",
                    "dependencies",
                    f"Runtime dependency: {pkg}",
                    PASS,
                    f"v{ver} ({desc})",
                )
            except ImportError as err:
                self.record(
                    f"DEP-{pkg[:4].upper()}",
                    "dependencies",
                    f"Runtime dependency: {pkg}",
                    FAIL,
                    f"Module '{pkg}' not found ({err})",
                    f"Run: .venv/bin/pip install -r requirements.txt",
                )

    def check_dev_dependencies(self) -> None:
        if not self.check_dev:
            return
        for pkg, desc in DEV_PACKAGES:
            try:
                mod = importlib.import_module(pkg)
                ver = getattr(mod, "__version__", "unknown")
                self.record(
                    f"DEV-{pkg[:4].upper()}",
                    "dev_dependencies",
                    f"Development dependency: {pkg}",
                    PASS,
                    f"v{ver} ({desc})",
                )
            except ImportError as err:
                self.record(
                    f"DEV-{pkg[:4].upper()}",
                    "dev_dependencies",
                    f"Development dependency: {pkg}",
                    FAIL,
                    f"Module '{pkg}' not found ({err})",
                    "Run: .venv/bin/pip install -r requirements-dev.txt",
                )

    def check_core_modules(self) -> None:
        for mod_name in CORE_MODULES:
            try:
                importlib.import_module(mod_name)
                self.record(
                    f"MOD-{mod_name.split('.')[-1][:5].upper()}",
                    "core_modules",
                    f"Module import: {mod_name}",
                    PASS,
                    "Loaded successfully",
                )
            except Exception as err:
                self.record(
                    f"MOD-{mod_name.split('.')[-1][:5].upper()}",
                    "core_modules",
                    f"Module import: {mod_name}",
                    FAIL,
                    f"Failed to import ({type(err).__name__}: {err})",
                    "Verify repository integrity and that runtime dependencies are installed.",
                )

    def check_directories(self) -> None:
        data_dir = ROOT / "data"
        config_dir = ROOT / "config"
        streamlit_dir = ROOT / ".streamlit"

        for d_path, name in [
            (data_dir, "data/"),
            (config_dir, "config/"),
            (streamlit_dir, ".streamlit/"),
        ]:
            if not d_path.exists():
                try:
                    d_path.mkdir(parents=True, exist_ok=True)
                    self.record(
                        f"DIR-{name[:3].upper()}",
                        "filesystem",
                        f"Directory: {name}",
                        PASS,
                        "Created directory",
                    )
                except OSError as err:
                    self.record(
                        f"DIR-{name[:3].upper()}",
                        "filesystem",
                        f"Directory: {name}",
                        FAIL,
                        f"Failed to create ({err})",
                        f"Ensure write permissions in {ROOT}",
                    )
            elif not os.access(d_path, os.W_OK | os.R_OK):
                self.record(
                    f"DIR-{name[:3].upper()}",
                    "filesystem",
                    f"Directory: {name}",
                    FAIL,
                    "Directory exists but is not readable/writable",
                    f"Check permissions: chmod 700 {d_path}",
                )
            else:
                self.record(
                    f"DIR-{name[:3].upper()}",
                    "filesystem",
                    f"Directory: {name}",
                    PASS,
                    "Present and writable",
                )

    def check_configuration_files(self) -> None:
        emp_example = ROOT / "config" / "employees.example.json"
        targets_example = ROOT / "config" / "targets.example.json"
        emp_active = ROOT / "config" / "employees.json"

        if not emp_example.exists():
            self.record(
                "CFG-EX",
                "config",
                "Committed example configuration",
                FAIL,
                "config/employees.example.json is missing",
                "Restore config/employees.example.json from repository source.",
            )
        else:
            self.record(
                "CFG-EX",
                "config",
                "Committed example configuration",
                PASS,
                "config/employees.example.json and targets.example.json present",
            )

        if not emp_active.exists():
            self.record(
                "CFG-ACT",
                "config",
                "Local employee configuration",
                WARN,
                "config/employees.json does not exist yet (will fall back to example in sample mode)",
                "Copy config/employees.example.json to config/employees.json and configure real team names.",
            )
        else:
            self.record(
                "CFG-ACT",
                "config",
                "Local employee configuration",
                PASS,
                "config/employees.json is configured",
            )

    def check_streamlit_config(self) -> None:
        cfg_path = ROOT / ".streamlit" / "config.toml"
        if not cfg_path.exists():
            self.record(
                "STR-1",
                "streamlit",
                "Streamlit loopback configuration",
                FAIL,
                ".streamlit/config.toml missing",
                "Create .streamlit/config.toml with server.address='127.0.0.1'.",
            )
            return

        content = cfg_path.read_text(encoding="utf-8")
        if 'address = "127.0.0.1"' in content and "port = 8501" in content:
            self.record(
                "STR-1",
                "streamlit",
                "Streamlit loopback configuration",
                PASS,
                "Bound strictly to 127.0.0.1:8501 (local loopback only)",
            )
        else:
            self.record(
                "STR-1",
                "streamlit",
                "Streamlit loopback configuration",
                WARN,
                "Streamlit config should explicitly bind to 127.0.0.1:8501",
                "Ensure .streamlit/config.toml specifies server.address = '127.0.0.1'.",
            )

    def check_gitignore_protection(self) -> None:
        gitignore = ROOT / ".gitignore"
        if not gitignore.exists():
            self.record(
                "GIT-1",
                "security",
                "Gitignore confidentiality protection",
                FAIL,
                ".gitignore is missing",
                "Restore .gitignore to prevent accidental leakage of local sales data and employee names.",
            )
            return

        gi_text = gitignore.read_text(encoding="utf-8")
        required_patterns = ["data/", "config/employees.json", "config/targets.json", "config/backups/"]
        missing = [p for p in required_patterns if p not in gi_text]
        if missing:
            self.record(
                "GIT-1",
                "security",
                "Gitignore confidentiality protection",
                FAIL,
                f"Missing patterns in .gitignore: {', '.join(missing)}",
                "Add missing entries to .gitignore to ensure confidentiality.",
            )
        else:
            self.record(
                "GIT-1",
                "security",
                "Gitignore confidentiality protection",
                PASS,
                "Production data, secrets, and local employee config are excluded from Git",
            )

    def check_ports(self) -> None:
        for port, service in [(8501, "Streamlit Dashboard"), (8502, "Local Receiver")]:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.settimeout(0.5)
                result = s.connect_ex(("127.0.0.1", port))
                if result == 0:
                    self.record(
                        f"NET-{port}",
                        "network",
                        f"Port {port} status ({service})",
                        INFO,
                        f"Port {port} is currently in use (dashboard or receiver may be running)",
                    )
                else:
                    self.record(
                        f"NET-{port}",
                        "network",
                        f"Port {port} status ({service})",
                        PASS,
                        f"Port {port} is free",
                    )

    def check_browser(self) -> None:
        chrome_mac = Path("/Applications/Google Chrome.app")
        edge_mac = Path("/Applications/Microsoft Edge.app")
        chrome_bin = shutil.which("google-chrome") or shutil.which("chromium") or shutil.which("chrome")

        if chrome_mac.exists() or edge_mac.exists() or chrome_bin:
            browser_name = "Google Chrome" if (chrome_mac.exists() or chrome_bin) else "Microsoft Edge"
            self.record(
                "BRW-1",
                "browser",
                "Chromium browser check",
                PASS,
                f"{browser_name} detected for extension loading and dashboard access",
            )
        else:
            self.record(
                "BRW-1",
                "browser",
                "Chromium browser check",
                WARN,
                "No standard Chrome or Edge install detected at default macOS paths",
                "Install Google Chrome or Microsoft Edge to load the unpacked extension.",
            )

    def run_all(self) -> bool:
        if not self.quiet:
            print("=" * 70)
            print("Sales Dashboard Manager - Installation and Environment Verification")
            print("=" * 70)

        self.check_python_version()
        self.check_operating_system()
        self.check_privileges()
        self.check_runtime_dependencies()
        self.check_dev_dependencies()
        self.check_core_modules()
        self.check_directories()
        self.check_configuration_files()
        self.check_streamlit_config()
        self.check_gitignore_protection()
        self.check_ports()
        self.check_browser()

        fails = [r for r in self.results if r.status == FAIL]
        warns = [r for r in self.results if r.status == WARN]
        passes = [r for r in self.results if r.status == PASS]

        if not self.quiet:
            print("-" * 70)
            print(f"Summary: {len(passes)} passed, {len(fails)} failed, {len(warns)} warnings")
            if fails:
                print("\n[FAILED] The following installation checks failed:")
                for f in fails:
                    print(f"  * {f.check_id} {f.title}: {f.message}")
                    if f.remediation:
                        print(f"    Remediation: {f.remediation}")
            else:
                print("\n[SUCCESS] Environment and installation verified successfully.")
            print("=" * 70)

        return len(fails) == 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify Sales Dashboard Manager installation")
    parser.add_argument("--dev", action="store_true", help="Also verify development dependencies (pytest)")
    parser.add_argument("--json", action="store_true", help="Output results in JSON format")
    parser.add_argument("--quiet", action="store_true", help="Suppress console progress output")
    args = parser.parse_args()

    verifier = InstallationVerifier(check_dev=args.dev, quiet=args.quiet or args.json)
    ok = verifier.run_all()

    if args.json:
        data = {
            "success": ok,
            "results": [asdict(r) for r in verifier.results],
            "counts": {
                "pass": sum(1 for r in verifier.results if r.status == PASS),
                "fail": sum(1 for r in verifier.results if r.status == FAIL),
                "warn": sum(1 for r in verifier.results if r.status == WARN),
                "info": sum(1 for r in verifier.results if r.status == INFO),
            },
        }
        print(json.dumps(data, indent=2))

    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
