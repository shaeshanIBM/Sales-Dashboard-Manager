#!/usr/bin/env python3
"""Manager Configuration and Onboarding Utility for Sales Dashboard Manager.

Provides step-by-step onboarding, validation, backup, restoration, and status reporting
for all 10 manager configuration areas:

1. Manager identity configuration.
2. Direct-report configuration (5 configured individuals: 1 manager + 4 direct reports).
3. Pipeline target and quota configuration (distinguishing pipeline target attainment from official quota attainment).
4. Fiscal-year reporting configuration.
5. Product classification configuration.
6. Approved browser extension installation.
7. Existing local receiver pairing.
8. Configuration validation.
9. Configuration backup and restoration.
10. Safe handling of missing or invalid configuration.

Usage:
    .venv/bin/python scripts/onboarding.py [--status] [--validate] [--backup [NAME]]
                                          [--restore PATH] [--list-backups]
                                          [--init-template] [--guide] [--json] [--quiet]
"""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dashboard.onboarding import (
    TEMPLATE_DIRECT_REPORTS,
    TEMPLATE_MANAGER_NAME,
    backup_configuration,
    get_onboarding_status,
    init_production_employee_config,
    list_backups,
    restore_configuration,
    validate_all_configurations,
)


def print_banner() -> None:
    print("=" * 76)
    print("  Sales Dashboard Manager — Manager Configuration & Onboarding (M8.3)")
    print("=" * 76)


def print_guide() -> None:
    guide_text = f"""
============================================================================
MANAGER ONBOARDING & CONFIGURATION GUIDE
============================================================================

1. Manager Identity & Direct-Report Configuration
-------------------------------------------------
   Location: config/employees.json (excluded from Git via .gitignore)
   Template: config/employees.example.json

   The manager dashboard supports 5 configured individuals and 1 Entire Team view
   (1 manager + 4 direct reports). Real names are never stored in source code;
   they live only in the git-ignored config/employees.json.

   To create config/employees.json with your own names (never overwrites an
   existing file):
     .venv/bin/python scripts/onboarding.py --init-template \\
         --manager-name "<Manager Name>" \\
         --direct-report "<Report 1>" --direct-report "<Report 2>" \\
         --direct-report "<Report 3>" --direct-report "<Report 4>"

   Without those options the file is created from fictional placeholders
   ({TEMPLATE_MANAGER_NAME}, {TEMPLATE_DIRECT_REPORTS[0]}, ...). Replace them by
   editing config/employees.json, then run --validate.

2. Pipeline Target & Quota Configuration
----------------------------------------
   Location: config/targets.json (excluded from Git via .gitignore)
   Template: config/targets.example.json

   - Targets are optional and can be configured per employee and for Entire Team.
   - You can enter targets via the in-dashboard 'Target configuration' form or
     by editing config/targets.json.
   - Important distinctions:
     * Pipeline Target Attainment = Open Pipeline ÷ Pipeline Target.
     * Official Quota Attainment requires verified credited sales.
     * Associated Closed-Won is labeled as a proxy indicator, not sales credit.

3. Fiscal-Year Reporting Configuration
--------------------------------------
   - Default reporting year: FY2027 (Close dates: Jan 1 – Dec 31).
   - Multi-year plan allocation is supported in config/targets.json.

4. Product Security & OEM Classification
----------------------------------------
   Location: data/security_products.json (excluded from Git)
   - Products are classified independently as Security (Yes/No) and OEM (Yes/No).
   - Use the 'Which products are Security / OEM?' expander on the main dashboard
     page (Security / OEM checkboxes, then the 'Save classification' button).

5. Approved Browser Extension Installation
------------------------------------------
   Location: extension/ (Manifest V3 unpacked extension)
   Steps:
     1. Open Google Chrome or Microsoft Edge.
     2. Navigate to chrome://extensions or edge://extensions.
     3. Enable 'Developer mode'.
     4. Click 'Load unpacked' and select the 'extension/' folder.
     5. Note the generated extension ID (e.g. 'abcdef...').

6. Local Receiver Pairing Workflow
----------------------------------
   1. Start the dashboard with extension permissions:
      ./launch.sh --allowed-origins chrome-extension://<extension-id>
   2. In the dashboard sidebar, set 'Load from' to 'Browser extension'.
   3. Open the extension popup and click 'Pair local receiver'.
   4. In the dashboard sidebar open the 'Extension pairing' expander.
   5. Select the 'Pending pairing', tick 'Confirm this pairing request', and click
      'Approve pairing'.
   6. Return to the extension popup; it completes credential pickup. Then click
      'Verify configuration' (or 'Import local employee config' to load the
      employee JSON manually if verification reports it missing).
   * Note: Production collection remains safely gated pending approved selectors.

7. Configuration Validation
---------------------------
   Run full validation anytime:
     .venv/bin/python scripts/onboarding.py --validate

8. Configuration Backup & Restoration
-------------------------------------
   Create a backup:
     .venv/bin/python scripts/onboarding.py --backup [optional_name]

   List available backups:
     .venv/bin/python scripts/onboarding.py --list-backups

   Restore from backup:
     .venv/bin/python scripts/onboarding.py --restore config/backups/<backup_file>.json

9. Safe Handling of Missing / Invalid Configuration
---------------------------------------------------
   - If configuration is missing or invalid, the dashboard enters 'Setup required'
     state with clear remediation guidance and zero synthetic data substitution.
============================================================================
"""
    print(guide_text.strip())


def run_status(json_output: bool = False, quiet: bool = False) -> int:
    report = get_onboarding_status()

    if json_output:
        out = {
            "overall_ready": report.overall_ready,
            "ready_count": report.ready_count,
            "total_count": report.total_count,
            "areas": [asdict(a) for a in report.areas],
            "validation": asdict(report.validation) if report.validation else None,
        }
        print(json.dumps(out, indent=2))
        return 0 if report.overall_ready else 1

    if not quiet:
        print_banner()
        print("\nOnboarding & Configuration Status (10 Implementation Areas):\n")

    for area in report.areas:
        status_tag = f"[{area.status}]"
        print(f"  {area.area_id:>2}. {status_tag:<18} {area.title}")
        print(f"      Details: {area.details}")
        if area.action_needed:
            print(f"      Action:  {area.action_needed}")
        print()

    print("-" * 76)
    summary_line = f"Overall Onboarding Readiness: {report.ready_count}/{report.total_count} areas configured."
    if report.overall_ready:
        print(f"  [PASS] {summary_line} System is ready for manager operation.")
    else:
        print(f"  [WARN] {summary_line} Some configuration actions are recommended.")
    print("-" * 76)

    return 0 if report.overall_ready else 1


def run_validate(json_output: bool = False, quiet: bool = False) -> int:
    res = validate_all_configurations()

    if json_output:
        print(json.dumps(asdict(res), indent=2))
        return 0 if res.is_valid else 1

    if not quiet:
        print_banner()
        print("\nConfiguration Validation Results:\n")

    for issue in res.issues:
        tag = f"[{issue.severity:<4}]"
        print(f"  {tag} {issue.code:<12} {issue.title}")
        if issue.message:
            print(f"         {issue.message}")
        if issue.remediation and issue.severity in ("FAIL", "WARN"):
            print(f"         -> Fix: {issue.remediation}")
        print()

    print("-" * 76)
    print(f"  Summary: {res.pass_count} passed, {res.info_count} info, {res.warning_count} warning(s), {res.error_count} error(s).")
    print(f"  Overall Validation Status: {'VALID (PASS)' if res.is_valid else 'INVALID (FAIL)'}")
    print("-" * 76)

    return 0 if res.is_valid else 1


def run_backup(name: str | None, json_output: bool = False) -> int:
    res = backup_configuration(backup_name=name)
    if json_output:
        print(json.dumps(asdict(res), indent=2, default=str))
        return 0 if res.success else 1

    if res.success:
        print(f"[PASS] Configuration backup created successfully.")
        print(f"       Path:     {res.backup_path}")
        print(f"       Included: {', '.join(res.files_included)}")
        print(f"       Fingerprint: {res.metadata.get('fingerprint', 'N/A')[:16]}...")
        return 0
    else:
        print(f"[FAIL] Configuration backup failed: {res.message}")
        return 1


def run_restore(path: str, json_output: bool = False) -> int:
    res = restore_configuration(path)
    if json_output:
        print(json.dumps(asdict(res), indent=2, default=str))
        return 0 if res.success else 1

    if res.success:
        print(f"[PASS] Configuration restored successfully.")
        print(f"       Restored files: {', '.join(res.restored_files)}")
        if res.safety_backup_path:
            print(f"       Safety backup:  {res.safety_backup_path}")
        return 0
    else:
        print(f"[FAIL] Configuration restoration failed: {res.message}")
        return 1


def run_list_backups(json_output: bool = False) -> int:
    backups = list_backups()
    if json_output:
        print(json.dumps([asdict(b) for b in backups], indent=2, default=str))
        return 0

    print("=" * 76)
    print("  Available Configuration Backups in config/backups/")
    print("=" * 76)
    if not backups:
        print("  No backups found in 'config/backups/'.")
        print("  Create one with: .venv/bin/python scripts/onboarding.py --backup")
        return 0

    for i, b in enumerate(backups, start=1):
        print(f"  {i}. {b.filename}")
        print(f"     Date: {b.created_at} | Size: {b.size_bytes} bytes | Employees: {b.employee_count} | Years: {b.target_years}")
        if b.fingerprint:
            print(f"     Fingerprint: {b.fingerprint[:16]}...")
        print()
    return 0


def run_init_template(
    force: bool = False,
    json_output: bool = False,
    manager_name: str | None = None,
    direct_reports: list[str] | None = None,
) -> int:
    target, created = init_production_employee_config(
        manager_name=manager_name or TEMPLATE_MANAGER_NAME,
        direct_report_names=direct_reports or None,
        force=force,
    )
    if json_output:
        print(json.dumps({"path": str(target), "created": created}))
        return 0

    if created:
        print(f"[PASS] Initialized '{target}' (1 manager + {len(direct_reports or TEMPLATE_DIRECT_REPORTS)} direct reports).")
        if not manager_name or not direct_reports:
            print("[WARN] Fictional placeholder names were used for any identity not supplied. Edit")
            print("       config/employees.json (git-ignored) with real names, then run --validate.")
    else:
        print(f"[INFO] '{target}' already exists and was preserved (use --force to overwrite).")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Manager Configuration and Onboarding Utility for Sales Dashboard Manager",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--status", action="store_true", help="Report comprehensive onboarding status (default)")
    parser.add_argument("--validate", action="store_true", help="Run in-depth configuration validation")
    parser.add_argument("--backup", nargs="?", const="", default=None, metavar="NAME", help="Create configuration backup archive")
    parser.add_argument("--restore", metavar="PATH", help="Restore configuration from a backup archive")
    parser.add_argument("--list-backups", action="store_true", help="List available configuration backup archives")
    parser.add_argument("--init-template", action="store_true", help="Initialize config/employees.json (fictional placeholders unless --manager-name/--direct-report are given); never overwrites without --force")
    parser.add_argument("--force", action="store_true", help="Allow overwriting existing files when initializing")
    parser.add_argument("--manager-name", metavar="NAME", help="Manager display name for --init-template (stored only in git-ignored config/employees.json)")
    parser.add_argument("--direct-report", action="append", metavar="NAME", help="Direct-report display name for --init-template (repeat for each report)")
    parser.add_argument("--guide", action="store_true", help="Display full manager onboarding guide")
    parser.add_argument("--json", action="store_true", help="Output results in JSON format")
    parser.add_argument("--quiet", action="store_true", help="Minimal output mode")

    args = parser.parse_args()

    if args.guide:
        print_guide()
        return 0
    elif args.validate:
        return run_validate(json_output=args.json, quiet=args.quiet)
    elif args.backup is not None:
        name = args.backup if args.backup else None
        return run_backup(name, json_output=args.json)
    elif args.restore:
        return run_restore(args.restore, json_output=args.json)
    elif args.list_backups:
        return run_list_backups(json_output=args.json)
    elif args.init_template:
        return run_init_template(force=args.force, json_output=args.json, manager_name=args.manager_name, direct_reports=args.direct_report)
    else:
        return run_status(json_output=args.json, quiet=args.quiet)


if __name__ == "__main__":
    sys.exit(main())
