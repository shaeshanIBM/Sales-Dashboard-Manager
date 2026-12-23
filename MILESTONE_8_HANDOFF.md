# Milestone 8 Handoff – M8.1–M8.6 Installation, Launcher, Manager Onboarding, Handover Documentation, Clean-Install Acceptance & Offline Release Candidate

Status: **Milestones 8.1, 8.2, 8.3, 8.4 (including its cleanup), 8.5 (clean-installation and offline release acceptance) and 8.6 (final offline release candidate `1.0.0-rc1` and handover preparation) are complete offline, with one open blocking finding (real-extension pairing, L9, below).** The release candidate is **not production validated**. The M8 work is committed and pushed (`4a7507b`); the corrected candidate `1.0.0-rc.2` (M8.7 below) is not yet committed. Live acceptance (formerly called M8.5 in earlier plans) has **not** been started.

Milestones 1–7 provided verified financial calculations, Opportunity Team association, deduplicated multi-employee view models, authenticated loopback receiver security, and comprehensive regression/acceptance testing on synthetic data. Milestone 8.1 established a reproducible local installation process, Milestone 8.2 delivered a local application launcher tailored for macOS and supported POSIX workstations, Milestone 8.3 delivered manager onboarding, configuration validation, and backup/restoration workflows, and Milestone 8.4 delivers the user documentation and developer/manager handover package in `docs/handover/`.

**Intended production functionality is not the same as verified functionality.** Everything verified so far is **offline, on synthetic data and fixtures**. The live IBM Consulting Cadence path (NQ, NQ+1, NQ+2, NQ+3; IBM Cons Market = CAN BU; Offering Market = Cybersecurity; Opportunity Team membership) is designed but disabled and has never been run against the live system.

**Still outstanding (not claimed as verified anywhere):** authorized live selector calibration, limited pilot testing, production financial validation, and the manager's acceptance.

## M8.7 – Corrected Release Candidate `1.0.0-rc.2` and Assisted-Handover Materials (OFFLINE; NOT PRODUCTION VALIDATED)

The sections below record `1.0.0-rc1` as it was built in M8.6. The M8 files were committed and pushed afterwards (`4a7507b`); the tag `v1.0.0-rc.1` (commit `5b73ee3`) predates them and was **not moved**. `VERSION` is now **`1.0.0-rc.2`** and every current-release reference (package/archive names, release notes marker, manifest, installation guide, README) uses it. Added: `docs/handover/ASSOCIATE_PARTNER_QUICK_START.html` + `.pdf` (one page, fictional mock-ups) and `docs/handover/DEVELOPER_ONBOARDING_CHECKLIST.md`; `scripts/build_release.py` now requires them and files everything under `docs/` in the `documentation` category. No application, calculation, receiver or extension code changed. Evidence: `docs/handover/TEST_EVIDENCE.md` section 12. The rc.2 changes are **uncommitted** until reviewed; commit, then rebuild the package so the manifest records a clean tree.


## M8.6 – Final Offline Release Candidate and Handover Preparation (COMPLETED OFFLINE; ONE OPEN BLOCKER; NOT PRODUCTION VALIDATED)

**Deliverable:** reproducible offline release candidate `1.0.0-rc1` (`VERSION`), built by `scripts/build_release.py build --with-wheelhouse` into git-ignored `dist/` as `sales-dashboard-manager-1.0.0-rc1.tar.gz` + `.sha256`, with `RELEASE_MANIFEST.json` and `SHA256SUMS` inside. The archive reproduces byte-for-byte from the same inputs (deterministic tar). Contents: application source, `install.sh`/`launch.sh`/`.command` launcher, extension **source** (unchanged), fictional example configuration, 14 handover documents, regression tests, exact lock files and a macOS arm64 / cp314 wheelhouse (38 wheels) for offline installation. Excluded and enforced by the builder: `.venv`, `data/`, credentials and receiver/pairing secrets, real `config/*.json`, backups, logs, browser profiles, caches, temp files, `dist/` and other build artifacts, and any local real employee name.

**Exact commands** (full text with expected output: `docs/handover/RELEASE_NOTES.md` section 3):

```bash
shasum -a 256 -c sales-dashboard-manager-1.0.0-rc1.tar.gz.sha256     # archive integrity
tar -xzf sales-dashboard-manager-1.0.0-rc1.tar.gz && cd sales-dashboard-manager-1.0.0-rc1
shasum -a 256 -c SHA256SUMS                                          # every file
./install.sh --python python3.14 --wheelhouse wheelhouse --dev --smoke-test   # offline install
.venv/bin/python scripts/verify_install.py --dev                     # 32 passed
.venv/bin/python scripts/smoke_test.py                               # 6 passed
.venv/bin/python scripts/build_release.py verify . --installed --count-tests   # 22/22
./launch.sh                                                          # start (http://127.0.0.1:8501)
./launch.sh --status
./launch.sh --stop                                                   # shut down
```

**Changes (M8.6):** `install.sh` gained `--locked` and `--wheelhouse DIR` (offline, `--no-index`). `scripts/verify_m7_5_acceptance.py` now skips its git-only checks in a package without `.git` (STA-4, SEC-7 failed there in M8.5), walks the tree for the scan, and SEC-11 ignores fictional names. `.gitignore` gained `dist/`. New: `VERSION`, `requirements.lock.txt` (34 pins), `requirements-dev.lock.txt` (5 pins), `scripts/build_release.py`, `tests/test_release.py` (58 tests), `docs/handover/{RELEASE_NOTES,DISTRIBUTION_MANIFEST,DEVELOPER_GUIDE}.md`. Updated: `KNOWN_LIMITATIONS.md`, `INSTALLATION_GUIDE.md`, `TEST_EVIDENCE.md` (section 11), `MANAGER_HANDOVER.md`, `ACCEPTANCE_CHECKLIST.md`, `README.md`, `PROJECT_PLAN.md`, this file. No financial calculation, association logic, receiver safeguard or extension file was changed.

**Results (macOS Darwin arm64, Python 3.14.5, Node v26.5.0, Chrome 159; one machine only):**

| Check | Result |
|---|---|
| Development checkout pytest | **1044 passed, 0 failed, 0 skipped** |
| `verify_m7_5_acceptance.py` (checkout) | **52 passed, 0 failed, 1 skipped (VER-4: installed-extension run UNAVAILABLE), 0 warnings** |
| `verify_install.py --dev` / `smoke_test.py` | 32/32 / 6/6 |
| `verify_metrics.py` / `verify_dashboard.py` / `verify_m5_5_acceptance.py` | pass / 93 checks pass / pass (headless Chrome) |
| `verify_m6_4_acceptance.py` | installed-extension part UNAVAILABLE (labelled fixture fallback passes) |
| Unpacked package, offline install (dead proxy, `--no-index`) | verify_install 32/32, smoke 6/6, `pip freeze` = locks, `pip check` clean |
| `build_release.py verify . --installed --count-tests` (package) | 22/22 |
| Launcher lifecycle in package | start, status, health, stop OK; 0 listeners left |
| Package pytest | 1033 passed, 0 failed, **11 skipped** (they require `.git`; by design) |
| Package `verify_m7_5_acceptance.py` | 49 passed, 0 failed, 4 skipped (STA-4, PYT-2, VER-4, SEC-11) |
| Post-run: `HEAD`, extension, data/config | `HEAD` still `37b4b18`; `extension/` unmodified; private files unchanged |

**Open items (not fixed, not claimed):** L9 (a real Chrome sends no `Origin` on extension GET requests, so the receiver rejects `/identity` and `/config` and real pairing fails; owner/security decision); live ISC selector calibration; supervised pilot; production financial validation; the manager's acceptance; enterprise approvals and prerequisites E1–E10 / T1–T3 (RELEASE_NOTES section 5); extension not IBM-approved; Git history still contains real names (owner decision); wheels are cp314/macOS arm64 only; other devices/OS/browsers untested. Production collection remains gated by `gateProduction()`.

## M8.5 – Clean Installation and Offline Release Acceptance (COMPLETED OFFLINE; ONE OPEN BLOCKER)

Full commands, results, failures, fixes and skipped checks are in [`docs/handover/TEST_EVIDENCE.md`](docs/handover/TEST_EVIDENCE.md) section 10. Summary:

- **Scope and environment:** two isolated installs under `/tmp/m85` built only from the distributable file list (`git ls-files -co --exclude-standard`, 171 files; no `.venv`, `data/`, real config, secrets, logs or browser profile): install_A on the default **Python 3.15.2** and install_B on the documented **Python 3.14.5**. One machine only: macOS Darwin 25.6.0 arm64, Chrome 159.0.8154.113, Node v26.5.0. **No other device, OS or browser was tested.** Synthetic data only; nothing touched the live system.
- **All 17 requested areas** (fresh install, dependencies, directories, startup, dashboard and receiver readiness, synthetic onboarding, extension integration, six views, financial consistency, quarterly reporting, scoped reports, missing data, failed refresh, shutdown, repeated install, upgrade config preservation) were exercised; results per area are in the evidence file. Both installs: `verify_install` 32/32 and smoke test 6/6. All six views matched the recorded baseline (e.g. Entire Team 69 associated opportunities / $58,031,600 open pipeline); engine cross-check 0 mismatches; Q1–Q4 reconcile to annual; reports render offline with 0 network requests; six malformed/stale/mismatched submissions were each rejected for the intended reason and left the snapshot unchanged; install, re-install, rebuild and a documented code-only upgrade left all config/data byte-identical.
- **Regression:** development workspace **986 passed, 0 failed, 0 skipped**; install_B (before the two new tests) 984 passed; `verify_metrics`, `verify_dashboard` (93), `verify_m5_5_acceptance`, `benchmark_m7_3` pass; `verify_m6_4_acceptance` installed-extension part still UNAVAILABLE in its own harness; `verify_m7_5_acceptance` in the development checkout **52 passed, 0 failed, 1 skipped (VER-4)**. In install_B it reports 2 FAILs (STA-4, SEC-7) only because a copy has no `.git`.
- **Defects fixed in this milestone:**

| ID | Defect | Fix |
|---|---|---|
| F1 | `launch.sh --background` was not detached (died with the caller's shell, held a piped stderr open) | `scripts/launcher.py`: `start_new_session`, `stderr=DEVNULL` in background; test added |
| F2 | Launcher announced the receiver as active although it starts when a session selects **Browser extension** | Message corrected |
| F3 | Foreground Ctrl+C hung on Python 3.15.2 (re-entrant `proc.wait()` in the handler) | Handler only terminates and arms a 5 s kill timer; test added |
| F4 | Two onboarding remediation hints in `dashboard/onboarding.py` contained employee-ID slugs derived from real names (missed by SEC-11) | Replaced with fictional IDs; SEC-11 now also searches configured employee IDs |

- **Confidentiality:** a new install holds no real names, IDs, aliases, receiver secret, credentials, snapshots or backups (0 hits over 171 staged and 181 installed files; only the fictional sample product names appear). Git **history** still contains real names (owner decision, unchanged).
- **OPEN, BLOCKING (not fixed — owner decision):** the **real extension cannot pair**. Chrome 159 loads it via CDP `Extensions.loadUnpacked`, but sends no `Origin` header on the extension's `GET` requests, and the receiver deliberately returns 403 for Origin-less `GET /identity` and `GET /config`, which the extension's pairing and verification call first. Protocol-level `POST` pairing/storage/duplicate handling from the extension origin works, and the extension's production gate held (nothing collected). Candidate remedies change the receiver's authentication policy, so were recorded only (`docs/handover/KNOWN_LIMITATIONS.md` L9).
- **Skipped / not tested:** real `sudo` refusal (mocked only), live storage-write failure, double-click `.command`, install without network, other devices/OS/browsers, the extension's own pair→verify→collect path, Python 3.15 as a supported version (it worked but is outside 3.10–3.14).
- **Still outstanding (not claimed):** authorized live selector calibration, limited pilot testing, production financial validation, the manager's acceptance, and the live acceptance previously labelled M8.5. Production collection remains gated; the manifest's least privilege and the authenticated loopback receiver are unchanged.
- **Files changed by M8.5:** `scripts/launcher.py`, `dashboard/onboarding.py`, `scripts/verify_m7_5_acceptance.py`, `tests/test_launcher.py` (+2 tests, now 23), and the documentation (`docs/handover/TEST_EVIDENCE.md`, `docs/handover/KNOWN_LIMITATIONS.md`, this file, `PROJECT_PLAN.md`). No financial calculation, association logic, receiver safeguard or extension file was changed.

## M8.4 – User Documentation and Developer Handover (COMPLETED OFFLINE)

The M8.4 documentation package was written first; a **cleanup pass (2026-12-23, after the interrupted session)** then resolved the confidentiality findings, corrected the onboarding guide and re-verified everything. Code touched by the cleanup is listed under *M8.4 cleanup changes* below; no financial calculation, opportunity-association logic, team-target mode, analytical view or receiver safeguard was changed.

| Document (all under `docs/handover/`) | Purpose |
|---|---|
| `QUICK_START.md` | One-page install/start/sample-data/report/stop guide for a non-developer, with a "what is and is not working today" banner. |
| `USER_GUIDE.md` | Every screen: selectors, Entire Team, summary cards, quarterly performance, pipeline targets, breakdowns, report generation, data-source indicators, freshness and completeness, meaning of unavailable figures, troubleshooting, glossary. States that employee views are analytical filters, not account impersonation. |
| `INSTALLATION_GUIDE.md` | Prerequisites, `install.sh` steps and options, verification, start/stop, optional extension loading, uninstall, backups. |
| `CONFIGURATION_GUIDE.md` | File locations, `config/employees.json` rules and aliases, target form fields and rules, product classification, environment variables, backup/restore, intended Cadence scope. |
| `TROUBLESHOOTING.md` | Symptom → cause → action tables for start/stop, install, banners, numbers, targets, reports, extension/receiver. |
| `ARCHITECTURE.md` | Components, data models, Opportunity Team membership, de-duplication, financial aggregation rules, receiver authentication, storage, sample/production separation. |
| `SECURITY_AND_PRIVACY.md` | Data handled, network exposure, receiver controls, storage protections, retention, report sharing, open security items. |
| `TEST_EVIDENCE.md` | Exact commands and results of the 2026-12-23 re-verification, per-area test inventory, what is NOT evidenced. |
| `ACCEPTANCE_CHECKLIST.md` | Intended scope vs verified-offline vs outstanding items (P1–P9), 15-minute offline walkthrough, sign-off block for the manager. |
| `KNOWN_LIMITATIONS.md` | Live, calculation-assumption, security, platform and operations limitations. |
| `MANAGER_HANDOVER.md` | Status, repository map, operations, recommended path to production, upgrade/maintenance, regression commands, open decisions, handover checklist. |

### M8.4 verification (2026-12-23, macOS arm64, Python 3.14.5, Node v26.5.0, Chrome 159.0.8154.113) — re-run after the cleanup

| Command | Result |
|---|---|
| `.venv/bin/python -m pytest tests/ -q -p no:cacheprovider` | **984 passed**, 0 failed, 0 skipped (227 s) |
| `.venv/bin/python scripts/verify_install.py --dev` | 32 passed, 0 failed, 0 warnings (GIT-1 now also requires `config/backups/` in `.gitignore`) |
| `.venv/bin/python scripts/smoke_test.py` | 6 passed, 0 failed |
| `.venv/bin/python scripts/verify_metrics.py` | ALL CHECKS PASSED |
| `.venv/bin/python scripts/verify_dashboard.py` | ALL 93 CONSISTENCY CHECKS PASSED |
| `.venv/bin/python scripts/verify_m5_5_acceptance.py` | PASSED (headless Chrome, synthetic fixtures) |
| `.venv/bin/python scripts/verify_m6_4_acceptance.py` | Direct/fallback checks passed; **installed extension UNAVAILABLE** (not a pass; cause below) |
| `.venv/bin/python scripts/verify_m7_5_acceptance.py` | **52 passed, 0 failed, 1 skipped (VER-4 installed extension), 0 warnings**; SEC-11 now **PASS**; 984 tests inside the run; includes the M7.3 benchmark (PERF-1) |
| `./launch.sh --check-only` / `--status`, `scripts/onboarding.py` / `--validate` (M8.4 first pass) | Prerequisites OK / STOPPED / 10 of 10 areas / VALID |
| `compileall` of `app.py dashboard scripts tests`; `node --check dashboard/report_core.js` | Clean |

**Why the installed-extension acceptance is UNAVAILABLE (investigated).** Chrome 159 branded builds ignore `--load-extension` (removed in Chrome 137; `--disable-features=DisableLoadExtensionCommandLineSwitch` also did not load it). The extension ID Chrome would assign to `extension/` (`jaciclop…`) never appears; the only `…/background.js` workers present belong to Chrome-bundled extensions, and navigating to `chrome-extension://<that id>/popup.html` gives `net::ERR_FILE_NOT_FOUND` → `chrome-error://chromewebdata/`, where `chrome.runtime` is undefined. The older explanation ("CDP cannot expose `chrome.runtime`") was imprecise and the verifier messages were corrected. **Remaining requirement (as of M8.4):** Chrome for Testing/Chromium, a CDP `Extensions.loadUnpacked` harness, or a supervised manual *Load unpacked* run. *M8.5 update:* an ad-hoc `Extensions.loadUnpacked` harness did load the extension, and exposed the Origin-less `GET` pairing blocker above; the committed verifier scripts still report UNAVAILABLE/SKIPPED. Nothing here is reported as passed.

### M8.4 cleanup changes (confidentiality and accuracy)

| Area | Change |
|---|---|
| Finding A – `.gitignore` | Added `config/backups/`, `config/*.bak`, `config/*.local.json`, `config/*.backup.json` (example files still tracked), `.receiver_secret`, `.receiver_pairings.json`, `.dashboard.pid`. `git check-ignore` confirms `config/backups/x.json` and `config/employees.json` are ignored. `scripts/verify_install.py` GIT-1 now requires `config/backups/`. |
| Finding A – tracked files | `git ls-files` contains **no** sensitive file: only `config/employees.example.json` and `config/targets.example.json` (fictional) under `config/`; nothing under `data/`, `logs/`, `exports/`, no backups, keys, `.env`, CSV/XLSX/images. `config/backups/` did not exist, so no user backup was touched. |
| Finding B – source | `dashboard/onboarding.py`: removed the hard-coded real manager/direct-report constants; replaced by fictional `TEMPLATE_MANAGER_NAME` / `TEMPLATE_DIRECT_REPORTS`. `scripts/onboarding.py --init-template` gained `--manager-name` and repeatable `--direct-report`, so real names are supplied locally (stored only in git-ignored `config/employees.json`); it still never overwrites an existing file without `--force` and warns when placeholders are used. |
| Finding B – tests/docs | `dashboard/membership.py` docstrings and `tests/test_membership.py` now use fictional names; `tests/test_onboarding.py` updated + 2 new tests (CLI local names; guide text matches UI). README, PROJECT_PLAN, MILESTONE_5/8 handoffs and `docs/handover/` contain no real names; the product owner is referred to as "the manager". |
| Existing private config | `config/employees.json` was read only to detect leaked names (counts per file; contents never printed or modified). |
| Onboarding guide | `scripts/onboarding.py --guide` and the `dashboard/onboarding.py` status/validation remediation texts corrected (see below). |
| Verifier wording | `verify_m6_4_acceptance.py` / `verify_m7_5_acceptance.py` UNAVAILABLE messages now state the real cause. |

**Onboarding guide corrections:** "Click 'Request Pairing' in the popup" → the popup button is **Pair local receiver**; classification editor "in the dashboard sidebar" → the **Which products are Security / OEM?** expander on the main page (**Save classification**); the sidebar step now starts with `Load from` → **Browser extension**, then the sidebar **Extension pairing** expander (**Pending pairing** → tick **Confirm this pairing request** → **Approve pairing**), then return to the popup (**Verify configuration**, or **Import local employee config** if the configuration is missing); the claim "Extension receives local employee matching config" was replaced by what the popup really does. The `--init-template` instructions no longer print real names. `tests/test_onboarding.py::test_guide_text_matches_actual_interface` guards the wording.

### Confidentiality status after the cleanup

- **Working tree / next commit:** fictional names only (SEC-11 PASS, verified against the local `config/employees.json` without displaying it).
- **Git history (not rewritten, not force-pushed):** earlier commits `e7ef457`–`37b4b18` contain the real manager and direct-report names in `README.md`, `PROJECT_PLAN.md`, `MILESTONE_5_HANDOFF.md`, `dashboard/membership.py` and `tests/test_membership.py` (organisational names only; no targets, opportunity data, credentials or financial values). No sensitive file (config, data, backups, secrets) was ever committed. Owner decision required before the repository leaves the team.
- **Local-only, git-ignored and intentionally untouched:** `config/employees.json` (real names), `data/`.

### Other findings recorded during M8.4

1. `PROJECT_PLAN.md` M8.1 text said 31 verifier checks; the verifier runs 32 (corrected in the plan).
2. `.gitignore` excludes `*.png`/`*.jpg`/`*.jpeg`, so the guides use text mock-ups of synthetic data instead of image screenshots.
3. This handoff previously placed `gateProduction()` in `extension/background.js`; it is defined in `extension/collector_execution.js` (called from `extension/background.js`). Corrected below.

---

## 1. Supported Environment and Prerequisites

### A. Python Versions
- **Supported:** Python **3.10**, **3.11**, **3.12**, **3.13**, **3.14**.
- **Development & Verification Baseline:** Python **3.14.5** on macOS Darwin arm64.
- **Minimum Requirement:** Python >= 3.10 is required for standard typing features (`from __future__ import annotations`, PEP 604 union syntax `X | Y`, and modern `dataclasses`) and compatibility with current Streamlit/Pandas releases.
- **Standard Library:** Requires `venv` support (`python3 -m venv`).

### B. Operating System & Hardware
- **Primary Verified Platform:** **macOS**. Actually verified on Darwin 25.x, Apple Silicon arm64 only; other macOS releases and Intel x86_64 are expected to work but have not been verified.
- **Other Platforms:** Linux and other POSIX platforms can execute the Python backend and test suites, but browser extension integration and automated headless verification have been verified specifically on macOS. Non-macOS platforms are documented as unverified for extension UI loading.

### C. Browser Requirements
- **Supported Browsers:** **Google Chrome** or **Microsoft Edge** (Chromium-based, Manifest V3 unpacked extension support).
- **Extension Location:** Unpacked folder at `extension/`.
- **Dashboard Access:** Modern browser navigating to `http://127.0.0.1:8501`.

### D. Network & Loopback Bindings
- **Dashboard Port:** `127.0.0.1:8501` (Streamlit).
- **Receiver Port:** `127.0.0.1:8502` (authenticated local ingestion).
- **Security Constraint:** Strict loopback binding (`127.0.0.1` only). Neither service is exposed to the local network or internet.

### E. Development & Test Tooling (Optional)
- **Node.js:** v18+, v20+, v22+, v26+ (v26.5.0 verified) is required **only** for development/testing (`tests/js/parity_runner.js` and extension test harness). It is **not** required for end-user runtime dashboard operation.

---

## 2. Installation and Application Launch Commands

### A. One-Step End-User Installation (`install.sh`)

For standard local runtime installation on an IBM-managed workstation:

```bash
cd /Users/shaeshanibm/Documents/sales_dashboard_manager
./install.sh
```

Installation options:
```bash
./install.sh --dev --smoke-test       # Install dev tools (pytest) and run offline synthetic smoke test
./install.sh --check-only --dev       # Validate prerequisites without modifying files
./install.sh --venv /path/to/venv     # Custom virtual environment path
./install.sh --python /usr/bin/python3 # Custom Python binary
./install.sh --help                   # Display help message
```

### B. Simplified Application Launcher (`launch.sh`) – Recommended

```bash
# Standard Launch: verifies prerequisites, starts Streamlit + Receiver, waits for readiness, opens browser
./launch.sh

# Launch without opening browser automatically
./launch.sh --no-browser

# Launch in background and return
./launch.sh --background

# Check dashboard running status and loopback port availability
./launch.sh --status

# Gracefully stop running dashboard instance
./launch.sh --stop

# Verify prerequisites and port availability without starting
./launch.sh --check-only

# Launch with browser extension pairing allowed
./launch.sh --allowed-origins chrome-extension://<extension-id>

# Display full launcher help
./launch.sh --help
```

### C. macOS Double-Click Launch File (`Launch Sales Dashboard.command`)

For standard macOS workstation users preferring a desktop/Finder launch:
1. Locate `Launch Sales Dashboard.command` in the project root directory in Finder.
2. Double-click the file to open Terminal and launch the application.
3. The launcher will automatically verify environment prerequisites, start the dashboard on `127.0.0.1:8501`, wait for readiness, and open `http://127.0.0.1:8501` in the default browser.
4. To shut down, press `Ctrl+C` in the open Terminal window.
5. If an error occurs, the Terminal window will remain open with diagnostic error messages.

### D. Manager Onboarding and Configuration Management (`scripts/onboarding.py`)

```bash
# 1. Check comprehensive 10-area onboarding readiness status
.venv/bin/python scripts/onboarding.py

# 2. Run detailed configuration validation (employees, targets, classifications, pairings)
.venv/bin/python scripts/onboarding.py --validate

# 3. View step-by-step manager onboarding guide
.venv/bin/python scripts/onboarding.py --guide

# 4. Create a timestamped configuration backup archive
.venv/bin/python scripts/onboarding.py --backup [optional_name]

# 5. List available configuration backups in config/backups/
.venv/bin/python scripts/onboarding.py --list-backups

# 6. Restore configuration from a backup archive (creates safety backup first)
.venv/bin/python scripts/onboarding.py --restore config/backups/<backup_file>.json

# 7. Create config/employees.json with your own names (idempotent, never overwrites; names stay local and git-ignored)
.venv/bin/python scripts/onboarding.py --init-template --manager-name "<Manager Name>" \
    --direct-report "<Report 1>" --direct-report "<Report 2>" --direct-report "<Report 3>" --direct-report "<Report 4>"
```

### E. Standalone Python Verification and Smoke Test

```bash
# Standalone installation verification (32 checks)
.venv/bin/python scripts/verify_install.py --dev

# Standalone synthetic smoke test (6 deterministic steps)
.venv/bin/python scripts/smoke_test.py
```

### E. Manual Direct Streamlit Launch

```bash
.venv/bin/streamlit run app.py \
  --server.address 127.0.0.1 \
  --server.port 8501 \
  --server.headless true \
  --browser.gatherUsageStats false
```

---

## 3. Files Created and Modified

| File | Status | Purpose |
|---|---|---|
| `dashboard/onboarding.py` | New (M8.3) | Core onboarding, validation, backup, restoration, template initialization, and 10-area status reporting module. |
| `scripts/onboarding.py` | New (M8.3) | Standalone CLI manager onboarding and configuration utility (`--status`, `--validate`, `--backup`, `--restore`, `--list-backups`, `--init-template` [`--manager-name`, `--direct-report`, `--force`], `--guide`, `--json`). |
| `tests/test_onboarding.py` | New (M8.3), extended (M8.4 cleanup) | 14 automated unit and integration tests covering employee validation, duplicate ID / name conflict detection, target validation, classification checks, backup/restore lifecycle with safety backups, template initialization idempotency, 10-area status reporting, and CLI subcommands/JSON output. |
| `scripts/launcher.py` | New (M8.2) | Core application lifecycle manager: environment verification, loopback binding, port conflict detection, duplicate instance avoidance, readiness polling, browser opening, and graceful shutdown. |
| `launch.sh` | New (M8.2) | Portable POSIX/bash wrapper for `scripts/launcher.py` with standard CLI argument forwarding. |
| `Launch Sales Dashboard.command` | New (M8.2) | Double-clickable macOS launcher script adhering to enterprise workstation unprivileged execution policies. |
| `tests/test_launcher.py` | New (M8.2), extended (M8.5) | 23 automated tests covering prerequisite validation, port conflict handling, duplicate instance avoidance, PID lifecycle, readiness polling, shutdown, CLI flags, and safety constraints. |
| `install.sh` | New (M8.1) | Portable POSIX/bash installer script checking prerequisites, setting up `.venv`, installing dependencies, preparing directories safely, and validating. |
| `scripts/verify_install.py` | Modified (M8.3) | Standalone 32-point environment, dependency, permission, security, network, and core module verification tool (includes `dashboard.onboarding`). |
| `scripts/smoke_test.py` | New (M8.1) | Standalone 6-step synthetic offline smoke test verifying calculation, view-model, report generation, and receiver gate. |
| `tests/test_installation.py` | New (M8.1) | Automated test suite (15 tests) validating installation script syntax, verifier checks, smoke test, requirements separation, and idempotency. |
| `dashboard/paths.py` | Modified (M8.3) | Added `config_backup_dir()`, `example_employees_file()`, `example_targets_file()`, and `launcher_pid_file()`. |
| `dashboard/models.py` | Modified (M8.3) | Added `TeamTargetMode` Enum and `calculation_mode` / `include_manager` fields to `TargetConfig`. |
| `dashboard/metrics.py` | Modified (M8.3) | Added `resolve_aggregated_team_target()` and updated team metrics calculation for independent/aggregated target modes and missing-target transparency. |
| `dashboard/viewmodel.py` | Modified (M8.3) | Added aggregated team target resolution, source labeling, and KPI card formatting for incomplete known subtotals (withheld attainment). |
| `dashboard/target_editor.py` | Modified (M8.3) | Updated target editor values and `describe_target_methodology` for independent vs aggregated team targets. |
| `dashboard/report.py` | Modified (M8.3) | Updated standalone report target payload to include calculation methodology and incomplete status. |
| `dashboard/report_core.js` | Modified (M8.3) | Updated JavaScript aggregation to withhold unqualified attainment and gap when team targets are incomplete. |
| `app.py` | Modified (M8.3) | Added team target methodology selector with live aggregation breakdown and corrected responsive currency CSS (`white-space: nowrap; font-size: clamp(...)`). |
| `tests/test_targets.py` | Modified (M8.3) | Added regression tests for independent team targets, aggregated team targets, missing target subtotals, and manager inclusion. |
| `PROJECT_PLAN.md` | Modified (M8.3, M8.4) | Milestone 8 plan with M8.3 completion and cleanup details, startup/shutdown commands, and the M8.4 section. |
| `MILESTONE_8_HANDOFF.md` | Modified (M8.3, M8.4) | Handoff documentation covering M8.1–M8.4. |
| `.gitignore`, `scripts/verify_install.py`, `dashboard/membership.py`, `tests/test_membership.py`, `tests/test_onboarding.py`, `scripts/verify_m6_4_acceptance.py`, `scripts/verify_m7_5_acceptance.py` | Modified (M8.4 cleanup) | Confidentiality and accuracy changes listed above. |
| `scripts/launcher.py`, `dashboard/onboarding.py`, `scripts/verify_m7_5_acceptance.py`, `tests/test_launcher.py` | Modified (M8.5) | Defects F1–F4 listed in the M8.5 section. |
| `docs/handover/*.md` (11 files) | New (M8.4) | User, installation, configuration, troubleshooting, architecture, security, evidence, acceptance, limitations and manager handover documents (see the M8.4 section above). |
| `VERSION`, `requirements.lock.txt`, `requirements-dev.lock.txt` | New (M8.6) | Release version and exact verified dependency pins (34 runtime, 5 dev). |
| `scripts/build_release.py` | New (M8.6) | Release builder (`build`) and package verifier (`verify`). |
| `tests/test_release.py` | New (M8.6) | 58 tests (11 need `.git` and skip in a package) for the builder, manifest, exclusions, locks, wheelhouse and document consistency. |
| `docs/handover/RELEASE_NOTES.md`, `DISTRIBUTION_MANIFEST.md`, `DEVELOPER_GUIDE.md` | New (M8.6) | Release notes with exact commands and approval dependencies, manifest description, developer guide (docs now total 14). |
| `install.sh`, `scripts/verify_m7_5_acceptance.py`, `.gitignore`, `README.md`, `PROJECT_PLAN.md`, `MILESTONE_8_HANDOFF.md`, `docs/handover/{KNOWN_LIMITATIONS,INSTALLATION_GUIDE,TEST_EVIDENCE,MANAGER_HANDOVER,ACCEPTANCE_CHECKLIST}.md` | Modified (M8.6) | `--locked`/`--wheelhouse`, package-without-git handling, `dist/` ignore, RC documentation. |

---

## 4. Enterprise Safety and Security Compliance

1. **Unprivileged Execution**:
   - `install.sh`, `launch.sh`, `Launch Sales Dashboard.command`, and `scripts/launcher.py` verify that execution is strictly unprivileged.
   - Refuses execution if run as root or with `sudo` to protect enterprise device management policies.
2. **Strict Loopback Binding**:
   - Streamlit dashboard strictly binds to `127.0.0.1:8501` (`--server.address 127.0.0.1`).
   - Local receiver strictly binds to `127.0.0.1:8502`.
   - Never exposed to `0.0.0.0`, local network interfaces, or the public internet.
3. **Port Conflict Safeguards**:
   - The launcher checks ports 8501 and 8502 prior to launching.
   - If an unrelated process occupies either port, the launcher reports the conflict and refuses to start without terminating or killing unrelated processes.
4. **Duplicate Instance Avoidance**:
   - If the dashboard is already running and responsive on `127.0.0.1:8501`, the launcher detects the existing instance, reports its status, opens the browser if requested, and avoids spawning duplicate processes.
5. **No Privileged Software, Daemons, or Plist Installs**:
   - Does not install background daemons, launch agents, or system services (`com.salesdashboard.plist` remains an unused template).
   - Does not modify browser security policies or enterprise certificate stores.
6. **Non-Destructive Data & Configuration Preservation**:
   - Existing employee configuration (`config/employees.json`), targets (`config/targets.json`), classifications, and received sales data are never overwritten, modified, or cleared by the launcher or installer.
7. **Confidentiality & Distribution Guardrails**:
   - `.gitignore` protects `data/` (including `.dashboard.pid`), `config/employees.json`, `config/targets.json`, `config/backups/`, receiver secret/pairing files, `.env`, and log files.

---

## 5. Verification and Test Results

### A. Test Execution Summary

| Test Suite / Utility | Scope | Result |
|---|---|---|
| `tests/test_targets.py` | 27 target editor & aggregation tests (M8.3 Cleanup) | **27 passed, 0 failed** |
| `tests/test_onboarding.py` | 14 onboarding & validation tests (M8.3 + M8.4 cleanup) | **14 passed, 0 failed** |
| `tests/test_launcher.py` | 23 launcher & lifecycle tests (M8.2 + 2 in M8.5) | **23 passed, 0 failed** |
| `tests/test_installation.py` | 15 installation & deployment tests (M8.1) | **15 passed, 0 failed** |
| `tests/test_release.py` | 58 release builder / manifest / lock tests (M8.6) | **58 passed** in the checkout (47 passed + 11 skipped in a package) |
| Complete `pytest` suite | Full automated test suite (M1–M8.6; re-run 2026-12-23 in the development workspace) | **1044 passed, 0 failed, 0 skipped** (986 at M8.5) |
| `scripts/verify_install.py --dev` | 32 environment and installation checks | **32 passed, 0 failed, 0 warnings** |
| `scripts/smoke_test.py` | 6 synthetic offline execution steps | **6 passed, 0 failed** (0.8 s) |
| `scripts/verify_metrics.py` | Financial calculation engine (7 fixtures) | **ALL CHECKS PASSED** |
| `scripts/verify_dashboard.py` | Dashboard/report/JS consistency | **ALL 93 CHECKS PASSED** |

### B. Launcher Verification Highlights (`tests/test_launcher.py`)

- **Prerequisite Validation**: Verified clean passing, simulated root rejection (`os.geteuid() == 0`), missing Python detection, outdated Python (< 3.10) detection, and missing runtime dependency detection.
- **Port Conflict Handling**: Verified that an occupied port 8501 or 8502 by an unrelated process is reported clearly without terminating or killing the foreign process.
- **Duplicate Instance Avoidance**: Verified that when the dashboard is already running and healthy, `launcher.start()` reports existing status and does not spawn duplicate subprocesses.
- **PID File & Process Lifecycle**: Verified PID file creation in `data/`, automatic stale PID cleanup, and clean graceful shutdown (`SIGTERM` / `stop()`).
- **Readiness Polling**: Verified that premature exit / startup crashes are detected immediately without waiting for timeout.
- **CLI & Launch File Checks**: Verified `scripts/launcher.py`, `launch.sh`, and `Launch Sales Dashboard.command` syntax, unprivileged execution, and CLI options.
- **Security & Data Isolation**: Verified strict `--server.address 127.0.0.1` argument passing and non-destructive preservation of local configurations and data.

---

## 6. Deferred Work & Outstanding Items

The following items remain deferred pending explicit authorization and scheduling:

1. **Live ISC Selector Calibration**:
   - Supervised calibration of IBM Consulting Cadence navigation and filter selectors (CAN BU, Cybersecurity, NQ through NQ+3).
   - Opportunity Team page layout and member display name selector verification.
   - Products table field mapping.
2. **Supervised Live Pilot & Reconciliation (limited pilot testing and production financial validation)**:
   - Supervised pilot collection on authorized live workstation.
   - Reconciliation of collected opportunities, memberships, amounts, currencies, stages, and close dates against actual ISC records.
   - Formal sign-off on dashboard financial figures by the manager and stakeholders (the manager's acceptance is outstanding; sign-off block in `docs/handover/ACCEPTANCE_CHECKLIST.md`).
3. **Production Gate Replacement**:
   - Replacement of the unconditional production execution gate (`gateProduction()` in `extension/collector_execution.js`, called from `extension/background.js`) only after successful live calibration and explicit written authorization.
   - Preserving least-privilege manifest and authenticated loopback receiver controls.
