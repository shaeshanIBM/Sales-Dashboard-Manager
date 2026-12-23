# Sales Dashboard Manager — Test Evidence

**Purpose:** record exactly what was run, what it proves, and what it does **not** prove.

> **Read this first.** Every result below comes from **offline runs on synthetic (fictional) data and local test fixtures**. Nothing here was run against the live IBM Sales Cloud or IBM Consulting Cadence, and nothing here validates production financial figures. "Passed" means *the software behaves as designed on synthetic input*, not *the live system is supported*.

---

## 1. Environment of the runs

| Item | Value |
|---|---|
| Run date | 2026-12-23 (M8.4 re-verification; M8.5 clean-install acceptance in section 10; **M8.6 release-candidate verification in section 11, which supersedes the counts below**) |
| Machine | macOS (Darwin), arm64 |
| Python | 3.14.5 (project `.venv`) |
| Node.js | v26.5.0 (`/opt/homebrew/bin/node`) — used by the extension unit tests |
| Chrome | Installed locally — used by headless-Chrome fixture and report-render tests |
| Git state | Working tree with uncommitted M8 changes; **no commit was made** by the verification runs (the M7.5 runner checks that `HEAD` did not move) |
| Data used | Synthetic only. The consolidated runner uses temporary `SALES_DASHBOARD_DATA_DIR`/`SALES_DASHBOARD_CONFIG_DIR` and confirms the real local `data/` and `config/` files were unchanged (POST-1). |

Tests that need Node.js or Chrome **skip** (they do not fail) when those are missing. The runs below had both, so nothing was skipped in the development checkout: **1044 passed, 0 skipped** (M8.6 count; section 11; 986 at M8.5). A machine without Node.js/Chrome will show fewer passes and some skips.

## 2. Results at a glance

| # | Command | Result (2026-12-23; development checkout, re-run in M8.6) |
|---|---|---|
| 1 | `.venv/bin/python scripts/verify_install.py --dev` | **32 passed, 0 failed, 0 warnings** |
| 2 | `.venv/bin/python scripts/smoke_test.py` | **6 passed, 0 failed** (about 0.8 s) |
| 3 | `./launch.sh --check-only` | Prerequisites OK; ports 8501 and 8502 free |
| 4 | `./launch.sh --status` | "Dashboard is STOPPED." (nothing was left running) |
| 5 | `.venv/bin/python scripts/onboarding.py` | 10 of 10 setup areas configured |
| 6 | `.venv/bin/python scripts/onboarding.py --validate` | **VALID** — 2 passed, 2 informational, 0 warnings, 0 errors |
| 7 | `.venv/bin/python scripts/verify_metrics.py` | **ALL CHECKS PASSED** |
| 8 | `.venv/bin/python scripts/verify_dashboard.py` | **ALL 93 CONSISTENCY CHECKS PASSED** |
| 9 | `.venv/bin/python -m pytest -q -p no:cacheprovider` | **1044 passed**, 0 failed, 0 skipped (about 234 s inside the M7.5 runner; 986 at M8.5 — M8.6 added the 58 release-build tests) |
| 10 | `.venv/bin/python scripts/verify_m5_5_acceptance.py` | **PASSED** (headless Chrome, synthetic fixtures) |
| 11 | `.venv/bin/python scripts/verify_m6_4_acceptance.py` | Direct extraction checks **passed**; **"M6.4 INSTALLED EXTENSION: UNAVAILABLE"** (see 4.2) |
| 12 | `.venv/bin/python scripts/verify_m7_5_acceptance.py` | **52 passed, 0 failed, 1 skipped (VER-4), 0 warnings** (281 s; includes a full 1044-test pytest run). Since M8.6, in a package without `.git` it SKIPs the two git-only checks instead of failing (section 11.3) — "OFFLINE ACCEPTANCE: PASSED (with the SKIPPED/WARN items listed above)" |
| 13 | `.venv/bin/python scripts/benchmark_m7_3.py` | Completed (exit 0); timings in section 6 |
| 14 | `.venv/bin/python -m compileall -q app.py dashboard scripts tests` | No errors |
| 15 | `node --check` on every `extension/*.js` and `dashboard/report_core.js` | No syntax errors |

Not claimed: any run against the live system (section 8).

## 3. Automated test suite (1044 tests)

Run it with the dashboard stopped and no other test run in progress (several tests bind the fixed loopback port 8502):

```bash
.venv/bin/python -m pytest -q -p no:cacheprovider
```

| Area | Test files (count) | What they establish |
|---|---|---|
| Calculation engine | `test_metrics` (17), `test_m7_financial_edge_cases` (109), `test_targets` (27), `test_models` (13) | Stage mapping, open/qualified/won/lost, weighted pipeline, win rate, attainment, gap, coverage, derived and aggregated targets, unavailable-vs-zero, non-CAD handling, rounding, quarter assignment, negative/zero rejection. |
| Opportunity Team membership and de-duplication | `test_association` (13), `test_opportunity_membership` (13), `test_membership` (7), `test_m7_employee_association` (55), `test_team_matching_parity` (8) | Association only through verified Opportunity Team records; never via owner/account/sibling; dedup by opportunity ID; Entire Team counts each deal once; Python/JavaScript name-matching parity. |
| Cadence scope | `test_m7_cadence_scope` (74), `test_cadence_collection` (10), `test_cadence_fixtures` (8), `test_scope_and_terminology` (15) | Requested vs observed scope (CAN BU, Cybersecurity, NQ…NQ+3), derived verification status, period records, wording. |
| Extension logic (Node/Chrome fixtures) | `test_extension_extraction` (123), `test_opportunity_team_extraction` (36), `test_extension_popup` (13), `test_team_fixtures` (3), `test_js_parity` (6), `test_fixtures` (7) | Extraction and parsing against **fictional fixture pages**; popup logic; the production gate. |
| Receiver and ingestion | `test_receiver` (28), `test_m7_failure_recovery` (96) | Loopback binding, host/origin/token/pairing, limits, schema-3.0 rejection cases, idempotency, stale rejection, atomic writes, recovery from corrupt/missing files, partial-failure behaviour. |
| Dashboard, view model, datasets | `test_viewmodel` (74), `test_app_ui` (36), `test_datasets` (13), `test_config` (16), `test_sample_data` (18), `test_baseline` (7), `test_m7_usability` (17) | KPI wording, selectors, banners and freshness, setup-required state, sample/production separation, UI rendering via Streamlit's test harness, deterministic sample data. |
| Reports | `test_report` (14) | Self-contained HTML, selected-employee and Entire Team content, confidentiality prompt, headless render. |
| Installation and operations | `test_installation` (15), `test_launcher` (23), `test_onboarding` (12) | Installer/verifier behaviour, launcher safety (never kills unrelated processes, port conflicts), onboarding, backup/restore. |
| Release packaging (M8.6) | `test_release` (58) | Exclusion rules, manifest and checksum verification, tamper detection, deterministic archive, installed-folder mode, refusal to build with private values, lock files, installer offline options. Skipped (11) when run from a package without `.git`. |
| Performance | `test_m7_performance` (54) | Scaling behaviour on synthetic data up to thousands of opportunities. |
| Historic acceptance | `test_m5_5_acceptance` (1), `test_m6_4_acceptance` (3) | Earlier milestone acceptance fixtures. |

Total: 1044 collected and 1044 passed in the development checkout (986 at M8.5; 984 at M8.4; M8.5 added two launcher tests, M8.6 added `test_release`).

## 4. Verification scripts

### 4.1 Installation and operations

- `verify_install.py` — 32 checks of the Python environment, packages, files, folders, permissions and configuration.
- `smoke_test.py` — 6 offline steps on synthetic data: SMK-1 synthetic data generation (seed 42); SMK-2 employee view-model resolution; SMK-3 financial calculations and de-duplication; SMK-4 standalone HTML report builder; SMK-5 authenticated loopback receiver gate (unauthenticated and wrong-token requests rejected); SMK-6 synthetic/production data isolation.
- `launch.sh --check-only` — prerequisite and port check; starts nothing.

### 4.2 Milestone acceptance scripts

- `verify_m5_5_acceptance.py` — headless-Chrome run against fictional pages. Example synthetic outcome it prints: Employee A 2 opportunities / $1,500,000; Employee B 2 / $1,250,000; Entire Team **3 opportunities / $1,750,000 / 1 account** (a deal shared by A and B counted once); an unmatched opportunity excluded; an unresolved one flagged; collection status PARTIAL; one schema-3.0 payload accepted by an isolated loopback receiver.
- `verify_m6_4_acceptance.py` — prints **"M6.4 INSTALLED EXTENSION: UNAVAILABLE"** because the unpacked extension is **not loaded** in the installed Chrome (159.0.8154.113). Diagnosis (M8.4 cleanup): the extension ID Chrome would assign to `extension/` on this path (`jaciclop…`) is absent from the browser's targets; the only `…/background.js` service workers present belong to Chrome-bundled extensions, and `chrome-extension://<bundled id>/popup.html` returns `net::ERR_FILE_NOT_FOUND`, leaving the page at `chrome-error://chromewebdata/` where `chrome.runtime` is undefined. The cause is Google's removal of `--load-extension` from branded Chrome from version 137 (a Chrome 137 Enterprise release note; the `--disable-features=DisableLoadExtensionCommandLineSwitch` workaround was also tried and did not load it). It is not a defect in the extension or its manifest. **This is not a pass.** To obtain real installed-extension evidence the run needs Chrome for Testing or Chromium (where `--load-extension` still works; neither is installed here), a CDP `Extensions.loadUnpacked` based harness, or a supervised manual *Load unpacked* session. The harness's extension-ID discovery also matches any `background.js` worker and should match the expected ID before such a run is trusted. The pairing popup and background worker are covered only by Node/fixture tests, never by a real installed-extension run by this script. **M8.5 update:** the CDP `Extensions.loadUnpacked` route named above *was* tried in M8.5 with an ad-hoc harness and does load the extension in Chrome 159 (section 10.6), so "cannot be loaded" no longer applies; what failed is the extension's pairing (missing `Origin` on `GET`).
- `verify_m7_5_acceptance.py` — consolidated offline acceptance. Categories and results this run:

| Category | Pass | Fail | Skipped | Warn |
|---|---:|---:|---:|---:|
| preflight | 3 | 0 | 0 | 0 |
| static | 4 | 0 | 0 | 0 |
| pytest | 3 | 0 | 0 | 0 |
| javascript | 1 | 0 | 0 | 0 |
| verifier | 5 | 0 | 1 | 0 |
| business | 12 | 0 | 0 | 0 |
| traceability | 10 | 0 | 0 | 0 |
| security | 11 | 0 | 0 | 0 |
| performance | 1 | 0 | 0 | 0 |
| isolation | 2 | 0 | 0 | 0 |
| **Total** | **52** | **0** | **1** | **0** |

  - **SKIPPED (VER-4):** installed unpacked extension pairing/collection — unavailable here (same limitation as above).
  - **SEC-11 (PASS after the M8.4 cleanup):** no configured employee/alias name appears in any committable working-tree file. (Before the cleanup this was a WARN; the names still exist in earlier Git commits, which the check cannot and does not rewrite.)
  - The runner's own description: *synthetic fixtures only; not ISC compatibility or production financial accuracy.*
  - `SEC-10` confirms production collection remains unconditionally gated.
  - POST-1/POST-2 confirm real local files were unchanged and no commit was made.

### 4.3 Calculation checks

- `verify_metrics.py` checks the Milestone 3 engine against the deterministic synthetic dataset and fixtures (five employee views, Entire Team, comparison table, quarterly metrics, de-duplication, data-quality diagnostics).
- `verify_dashboard.py` independently re-derives dashboard figures and compares them across layers (view model vs engine; annual vs sum of Q1–Q4; Entire Team vs de-duplicated union; table subtotals; exported report rows). 93 conditions.

## 5. Synthetic example figures used in the guides

These values are produced by the built-in sample dataset (fixed random seed 42: 125 opportunities, 28 accounts, 5 fictional employees, 206 product lines), fiscal year 2027, amount basis **Total**. They illustrate behaviour; **they are not real results.**

| View | Opportunities | Accounts | Open pipeline | Qualified | Closed-won | Pipeline target | Attainment |
|---|---:|---:|---:|---:|---:|---:|---:|
| Jordan Miller (manager) | 15 | 7 | $24,760,720 | $18,807,720 | $0 | $10,000,000 | 247.6% |
| Taylor Vance | 19 | 8 | $15,365,280 | $13,091,280 | $3,604,150 | $8,000,000 | 192.1% |
| Morgan Reed | 27 | 11 | $20,524,000 | $10,717,000 | $10,054,450 | $8,000,000 | 256.6% |
| Sam Casey | 18 | 9 | $13,284,000 | $9,029,000 | $3,981,150 | $8,000,000 (derived) | 166.1% |
| Riley Harper | 16 | 7 | $11,062,000 | $7,903,000 | $4,994,150 | none | N/A |
| **Entire Team** | **69** | **21** | **$58,031,600** | $43,693,600 | $18,613,600 | $40,000,000 | 145.1% (coverage 5.80x) |

The five individual open-pipeline figures add up to $84,996,000; the de-duplicated Entire Team figure is $58,031,600; the difference ($26,964,400) is deals counted on more than one person's team. The sample collection reports **"Partial collection"** by design (6 failed product extractions, 7 non-CAD amounts without a verified conversion, 27 unverified memberships, 5 unmapped stages) so that the warning paths are exercised.

## 6. Performance (synthetic)

From `scripts/benchmark_m7_3.py` (median milliseconds, 5 repeats, Python 3.14.5, Apple Silicon; two runs within seconds of each other agreed closely):

| Stage | 100 opps | 500 | 1,000 | 5,000 |
|---|---:|---:|---:|---:|
| Load (read + parse + dedup + classify) | 3.0 | 15.2 | 30.9 | 208.2 |
| Entire Team full view | 4.0 | 18.0 | 35.1 | 178.8 |
| Dashboard run (view + comparison) | 3.6 | 15.2 | 29.2 | 155.1 |
| Dashboard run, cached dataset | 0.9 | 4.1 | 6.8 | 36.1 |
| Team report payload | 0.5 | 2.4 | 5.0 | 25.5 |

Interpretation: with 5,000 synthetic opportunities (the receiver's maximum) the computation steps remain well under a second. This does **not** include browser rendering time or live collection time.

## 7. How to reproduce

```bash
cd /Users/shaeshanibm/Documents/sales_dashboard_manager
./install.sh --dev                                        # once; installs pytest
./launch.sh --stop                                        # make sure nothing holds ports 8501/8502
.venv/bin/python scripts/verify_install.py --dev
.venv/bin/python scripts/smoke_test.py
.venv/bin/python scripts/onboarding.py --validate
.venv/bin/python scripts/verify_metrics.py
.venv/bin/python scripts/verify_dashboard.py
.venv/bin/python -m pytest -q -p no:cacheprovider          # about 4 minutes
.venv/bin/python scripts/verify_m7_5_acceptance.py         # about 4.5 minutes; refuses to start if 8501/8502 are busy
```

Run these **one after another**, never at the same time.

## 8. What is NOT evidenced

| Item | Status |
|---|---|
| Authorised live selector calibration against IBM Consulting Cadence | **Not done** |
| Any collection from the live IBM Sales Cloud | **Not done** — the extension's production gate is closed on purpose |
| Real stage names, currencies, Opportunity Team layouts, filter values on the live pages | **Unverified** |
| Mapping of NQ, NQ+1, NQ+2, NQ+3 to real calendar periods | **Unverified** |
| Limited pilot with real users | **Not done** |
| Production financial validation (dashboard totals reconciled to IBM-authoritative figures) | **Not done** |
| Installed-extension pairing in a real browser | **Fails** — M8.5 loaded the real extension via CDP `Extensions.loadUnpacked`; its own pairing/verify step cannot succeed because Chrome 159 sends no `Origin` on its `GET` requests (KNOWN_LIMITATIONS L9, section 10.6). M6.4 stays UNAVAILABLE and VER-4 SKIPPED. |
| Cross-platform behaviour (Windows, Linux, Intel Mac) | **Not tested**; macOS arm64 only |
| Other browsers' behaviour (Edge, other Chrome versions) | **Not tested** |
| Security review by IBM | **Not done** |
| The manager's acceptance | **Outstanding** (see [ACCEPTANCE_CHECKLIST.md](ACCEPTANCE_CHECKLIST.md)) |

## 9. Earlier recorded figures (history only)

- M7.5 consolidated runner on the M7 baseline: 51 passed / 0 failed / 1 skipped / 1 warning with 929 tests (2026-12-22). The 984-test run above supersedes it.
- Test count: 929 at the end of M7 (recorded 2026-12-21/22 in `PROJECT_PLAN.md`); 982 after M8.3 cleanup; 984 after the M8.4 cleanup (`MILESTONE_8_HANDOFF.md`) and in the M8.4 re-run; 986 after the M8.5 launcher tests. (An older comment in `PROJECT_PLAN.md` mentioning 977 is superseded.)

## 10. M8.5 — Clean installation and offline release acceptance (2026-12-23)

Everything below ran on **one machine: macOS (Darwin 25.6.0), arm64, Chrome 159.0.8154.113 (branded), Node v26.5.0**. No other physical device, operating system, CPU architecture or browser was used. All data was synthetic. Nothing was run against the live IBM Sales Cloud or IBM Consulting Cadence.

### 10.1 Isolated test environment

- Two throw-away installations under `/tmp/m85` (outside the development workspace), each built from **only the distributable file list**: `git ls-files -co --exclude-standard` (171 files) copied with `rsync --files-from`. Nothing else was copied: no `.venv`, no `data/`, no `config/employees.json` or `config/targets.json`, no backups, no receiver secret or pairings, no logs, no browser profile, no `sales_dashboard_share_prompt.md`.
- **install_A** — default `python3`, which on this machine is **Python 3.15.2** (outside the documented 3.10–3.14 range; see KNOWN_LIMITATIONS O11).
- **install_B** — `./install.sh --dev --python /opt/homebrew/bin/python3.14` = **Python 3.14.5**, the documented baseline; used for the regression runs.
- Both resolved identical packages from PyPI (network was available; an install **without** network was **not** tested): streamlit 1.69.0, pandas 3.1.2, plotly 7.2.0, numpy 2.5.5, pytest 9.2.0.
- Browser checks used headless Chrome driven over the DevTools protocol with throw-away profiles (no real profile, no sign-in). The driver scripts are ad-hoc Node files kept in `/tmp/m85` and are **not** part of the repository.
- Before and after the whole exercise, SHA-256 digests of the development workspace's private files (`config/employees.json`, `data/*`, `.receiver_secret`), its tree (181 files excluding `.venv` and `.git`) and `git status`/`HEAD` were recorded and compared (section 10.9).

### 10.2 Verification matrix (the 17 requested areas)

| # | Area | How | Result |
|---|---|---|---|
| 1 | Fresh installation | `./install.sh --dev --smoke-test` on A and B with no `.venv`/`data/` present | **Pass** both (about 25–27 s each) |
| 2 | Dependency installation | Same run; then `scripts/verify_install.py --dev` | **Pass**: 32 passed / 0 failed / 0 warnings on both |
| 3 | Local directories | `stat` of created paths | **Pass**: `data/` and `config/` created `0700`; fresh `data/.receiver_secret` `0600` and different from the development secret; `config/employees.json` created from the **fictional example** and byte-identical to it. No `logs/` or `exports/` directory is created by the installer (none is needed) |
| 4 | Application start | `./launch.sh --background` then `./launch.sh --status` / `--stop` | **Pass** after fixes F1–F3 (10.5) |
| 5 | Dashboard readiness | `curl http://127.0.0.1:8501/_stcore/health` → `ok`; page rendered in headless Chrome | **Pass** |
| 6 | Secure receiver readiness | Loopback bind inspection (`lsof`), then requests to `127.0.0.1:8502` | **Pass**, with a caveat: the receiver starts **when a session selects "Browser extension"** (default), not when the launcher starts. It listens on `127.0.0.1:8502` only (the LAN address times out on both ports). Unauthenticated or wrong-token `POST /data` → 401; `GET /data` → 405; cross-origin `OPTIONS` → 403 |
| 7 | Synthetic configuration onboarding | `scripts/onboarding.py` status, `--validate`, `--init-template` (refuses to overwrite; with `--force` and invented names "Pat Example", "Robin Sample"…), `--backup`, `--list-backups`, `--restore` | **Pass**: 10 of 10 areas; VALID; backups `0600` in a `0700` directory; restore writes `pre_restore_safety_backup.json`; restored file has the same fingerprint (`0b8ae82bab39…`) and `0600` mode but a different byte hash (backups store sorted keys); the dashboard then flags the older snapshot "employee configuration has changed" |
| 8 | Existing offline extension integration | Fixture/Node tests and `verify_m5_5_acceptance.py` on B; real extension loaded via CDP (10.6) | Fixture integration **Pass**. Real-extension pairing **FAILS** (blocking finding, 10.6). Production gate **held** |
| 9 | All six dashboard views | Sample data, headless Chrome, text of each view captured | **Pass** — figures below |
| 10 | Financial consistency | Engine cross-check, scope reconciliation | **Pass**, 0 mismatches — figures below |
| 11 | Quarterly reporting | Q1–Q4 for each scope vs annual | **Pass**: Q1–Q4 reconcile to the annual total |
| 12 | Scoped report generation | Employee report and Entire Team report generated through the UI, then rendered offline | **Pass** — details below |
| 13 | Missing-data handling | Empty `data/`; and `config/employees.json` removed | **Pass** — details below |
| 14 | Failed-refresh handling | Six rejected submissions and one storage case | **Pass** for six; storage failure not reproducible live (skipped, 10.8) |
| 15 | Shutdown | `./launch.sh --stop`; foreground Ctrl+C | **Pass** after fix F3; nothing left listening, PID file removed |
| 16 | Repeated installation | `./install.sh --dev` again; `rm -rf .venv && ./install.sh --dev` | **Pass**: venv reused/rebuilt; all 11 pre-existing config/data files byte-identical |
| 17 | Config preservation on supported upgrade | Documented procedure (MANAGER_HANDOVER 7.1/7.4): stop, `--backup pre-upgrade`, code-only `rsync` of the distributable list, `./install.sh --dev`, `--check-only` | **Pass**: all pre-existing config/data byte-identical; the only new file was `config/backups/pre-upgrade.json`. Synthetic targets and classification survived (UI showed manager target $777,000 and Entire Team target $1,234,567) |

**Views (Sample data, install A and B, identical).**

| View | Associated opportunities | Open pipeline |
|---|---|---|
| Jordan Miller (manager) | 15 | $24,760,720 |
| Taylor Vance | 19 | $15,365,280 |
| Morgan Reed | 27 | $20,524,000 |
| Sam Casey | 18 | $13,284,000 |
| Riley Harper | 16 | $11,062,000 |
| Entire Team | 69 | $58,031,600 |

All six match the recorded baseline exactly. "Opportunities" is the **Associated opportunities** card (FY2027 close dates). The individual open pipelines sum to $84,996,000; the difference from the Entire Team figure ($26,964,400) is shared opportunities counted once in the team view. 78 unique opportunity IDs across the five member scopes equal the size of the Entire Team scope (the card's 69 counts only FY2027 close dates). Quarterly Entire Team open pipeline: 15,173,000 + 20,723,600 + 14,332,000 + 7,803,000 = 58,031,600; opportunities 14 + 20 + 21 + 14 = 69.

**Reports.** Employee report: 4,853,957 bytes, self-contained; other employees' names appear only as opportunity-owner values, no team data; rendered offline in headless Chrome with **0 network requests**. Entire Team report: button disabled until the "I understand…" acknowledgement is ticked; contains the CONFIDENTIAL text and an employee selector; rendered offline with 0 network requests. From the Entire Team view only the Entire Team report is offered. The bundled Plotly library contains its own attribution links as text; nothing is loaded from them.

**Missing data.** With no received snapshot the dashboard shows "No production data received" and every KPI as **Unavailable** (never 0). With `config/employees.json` removed it shows "Setup required … Local employee configuration not found" and no traceback.

**Failed refresh.** Each case was sent to the running receiver with a valid paired credential, rejected for its intended reason (read back from `receiver_status.json`), and left the stored snapshot's hash unchanged; the dashboard then shows "Latest refresh failed at …: … still showing the last successful snapshot".

| Case | HTTP | Recorded reason |
|---|---|---|
| Malformed JSON | 400 | not valid JSON |
| `opportunities` missing | 422 | `opportunities must be a list…` |
| Wrong schema version | 422 | only schema 3.0 accepted |
| Older than stored snapshot | 422 | older than the stored snapshot |
| Employee configuration fingerprint mismatch | 422 | fingerprint mismatch |
| Negative amount | 422 | `cad_amount must be finite and non-negative` |

### 10.3 Regression suite and existing verification scripts

| Where | Command | Result |
|---|---|---|
| install_B (3.14.5) | `.venv/bin/python -m pytest tests/ -q -p no:cacheprovider` | **984 passed**, 0 failed, 0 skipped (226.7 s) — before the two M8.5 tests existed |
| install_B | `scripts/verify_install.py --dev` / `scripts/smoke_test.py` | 32/0/0 / 6 of 6 |
| install_B | `scripts/verify_metrics.py` / `scripts/verify_dashboard.py` | ALL CHECKS PASSED / ALL 93 PASSED |
| install_B | `scripts/verify_m5_5_acceptance.py` | PASSED (A 2 / $1,500,000; B 2 / $1,250,000; Entire Team 3 / $1,750,000 / 1 account) |
| install_B | `scripts/verify_m6_4_acceptance.py` | Direct checks passed; installed-extension part **UNAVAILABLE** in its own harness (`--load-extension`) — not a pass |
| install_B | `scripts/benchmark_m7_3.py` | exit 0 (5,000 synthetic opportunities: Entire Team full view 182.1 ms, dashboard run 161.9 ms) |
| install_B | `scripts/verify_m7_5_acceptance.py` | 50 passed, **2 failed**, 1 skipped — both FAILs are because install_B has **no `.git`** (10.4) |
| Development workspace (3.14.5) | `.venv/bin/python -m pytest tests/ -q -p no:cacheprovider` | **986 passed** (224 s), after the M8.5 fixes |
| Development workspace | `.venv/bin/python scripts/verify_m7_5_acceptance.py` | **52 passed, 0 failed, 1 skipped (VER-4), 0 warnings**, exit 0; STA-4, SEC-7, SEC-11, POST-1, POST-2 pass |
| install_A (3.15.2) | `.venv/bin/python -m pytest tests/ -q -p no:cacheprovider` | **986 passed**, 0 failed, 0 skipped (245.7 s) — after syncing the M8.5 fixes and tests into the install |

Run one at a time (ports 8501/8502 are shared).

### 10.4 The two git-dependent failures on install_B

`verify_m7_5_acceptance.py` checks STA-4 (`git diff --check`) and SEC-7 (`git check-ignore` on the private paths) call `git`. A distributable copy has no repository, so both fail there; they are **not** product failures. The same two checks **pass in the development workspace** (10.3). The release candidate is checked by running that script in the git checkout; it is not meant to be run in an unpacked copy.

### 10.5 Defects found and fixed during M8.5

| ID | Finding | Fix |
|---|---|---|
| F1 | `./launch.sh --background` was not detached: the child stayed in the caller's process group, died when the calling shell ended, and held a piped stderr open (a `| tail` hung). | `scripts/launcher.py`: `start_new_session=True` and `stderr=DEVNULL` in background mode. Verified across separate commands and with a pipe. New test `test_background_start_is_detached_from_the_calling_shell`. |
| F2 | The launcher printed "Authenticated receiver active at :8502" although the receiver starts lazily when a session selects **Browser extension**. | Message now says it starts when "Browser extension" is selected. |
| F3 | Foreground Ctrl+C hung on Python 3.15.2: the signal handler called `proc.wait()` re-entrantly. (Worked on 3.14.5 in about 5 s.) | The handler only calls `terminate()` and arms a 5 s kill timer; the main wait returns and cleans up. Verified: exit 0 in 0.5 s (3.15.2) and 0.8 s (3.14.5), PID file removed, nothing listening. New test `test_foreground_ctrl_c_stops_child_and_returns`. |
| F4 | **Confidentiality:** two remediation hints in `dashboard/onboarding.py` embedded employee-ID slugs derived from real names. The M8.4 cleanup and SEC-11 (names and aliases only) missed them. | Replaced by `emp_fictional_manager` / `emp_fictional_rep_1`; SEC-11's needle set in `scripts/verify_m7_5_acceptance.py` now also includes configured employee IDs. |

Port-conflict behaviour was also checked: with 8501 or 8502 occupied by an unrelated listener, `launch.sh` refuses to start with exit 1 and a message, and never signals the other process. A duplicate start reuses the same PID. (An earlier observation that an 8502 conflict "still starts" was an artefact of a test listener that did not accept connections and was withdrawn.)

### 10.6 Real extension loading — OPEN BLOCKING FINDING (not fixed)

- Chrome 159 (branded) **can** load the unpacked extension when started with `--remote-debugging-pipe --enable-unsafe-extension-debugging` and the CDP command `Extensions.loadUnpacked` (extension ID for `/tmp/m85/install_A/extension` was `akhfbapnfhjbepkemojpbnkokmpfcccl`); `chrome.runtime` and the service worker worked.
- **Chrome 159 sends no `Origin` header on the extension's `GET` requests** (captured with the CDP Network domain, also in `cors` mode); it does send `Origin: chrome-extension://…` on `POST`.
- The receiver deliberately answers Origin-less `GET /identity` and `GET /config` with 403. The extension's `startPairing()` and `verify` begin with `GET /identity`. **Result: with the real extension, popup readiness shows all checks "Failed" and pairing "Failed".** Fixture tests never caught this because they do not use a real Chrome.
- Fixing it would alter the receiver's authentication policy, so it was **recorded, not changed** (KNOWN_LIMITATIONS L9). Candidate remedies: allow Origin-less read-only `GET /identity`, or make the extension's checks POST-based.
- With the endpoints that carry an Origin, the protocol-level flow worked against install_A (requests sent by the harness from the extension's origin, **not** by the extension's own pairing code): `POST /pair/start` → 201; `/pair/status` pending, then approved in the sidebar (Approve is disabled until "Confirm this pairing request" is ticked); `POST /data` with a wrong token → 401; with the paired credential → 201 stored; the same payload again → 200 duplicate. The dashboard then showed 1 opportunity / $120,000 with a STALE (>24 h) and then FRESH badge. The payload came from the fictional `tests.test_receiver.make_payload` generator.
- **Production gate held:** clicking Start in the real extension gave "Collection blocked by failed readiness checks. Nothing was collected or sent." and no snapshot file was created.
- The extension's own pair → verify → collect path is therefore **not verified end to end**.

### 10.7 Confidentiality audit of a new installation

- Search needles built from the development workspace (never printed): configured names and aliases, employee IDs, the receiver secret, and the production product-classification names.
- Staged distributable tree (171 files) and installed tree A (181 files excluding `.venv` and `__pycache__`): **0 hits** for names, IDs, aliases or the development secret, and **0 hits** for credential patterns (tokens, keys, secrets). The only product-name match is `dashboard/sample_data.py`, which holds the 15 fictional sample product names (committed since M3).
- The one real leak found (F4) was fixed and the audit repeated clean.
- A new install's `config/employees.json` is the fictional example; its receiver secret is freshly generated; there is no snapshot, pairing store, backup or log.
- **Still true:** earlier Git **commits** contain the real names (owner decision; unchanged).

### 10.8 Skipped, not tested, and not claimed

| Item | Why |
|---|---|
| Real root/`sudo` refusal | Only exercised through a mocked test; no real `sudo` run |
| Live reproduction of a snapshot-storage write failure | `chmod 500 data/` did not stop the write on this machine; the behaviour is covered by the existing `test_m7_failure_recovery` tests |
| Double-click of `Launch Sales Dashboard.command` | Not performed; only its existence, mode and syntax are tested |
| Install without network access | PyPI was reachable; an offline wheel-cache install was not tested |
| Other devices, Windows, Linux, Intel Mac, Edge, other Chrome versions | Not tested; one arm64 Mac only |
| Extension's own pairing, verify and collect path | Fails on `GET` Origin (10.6) |
| Live Cadence calibration, pilot, production financial validation, the manager's acceptance | Outstanding; not part of M8.5 |
| Python 3.15 as a supported version | Worked, but is outside the documented range (KNOWN_LIMITATIONS O11) |

### 10.9 Development workspace integrity

After the work, `config/employees.json`, `data/*` and `.receiver_secret` digests, `git status` and `HEAD` (`37b4b18caeed`) were compared with the values recorded beforehand: **the SHA-256 digests of `config/employees.json`, `data/.receiver_secret`, `data/sample_targets.json` and `data/security_products.json` are identical to the values recorded before; `HEAD` is unchanged and nothing was committed; a before/after comparison of the whole tree (excluding `.venv`, `.git` and `__pycache__`) shows exactly eight changed files — `dashboard/onboarding.py`, `scripts/launcher.py`, `scripts/verify_m7_5_acceptance.py`, `tests/test_launcher.py`, `MILESTONE_8_HANDOFF.md`, `PROJECT_PLAN.md`, `docs/handover/KNOWN_LIMITATIONS.md` and `docs/handover/TEST_EVIDENCE.md`.** No dashboard process was left running and ports 8501/8502 were free.

## 11. M8.6 — Final offline release candidate 1.0.0-rc1 (2026-12-23)

Everything below ran on **one machine: macOS (Darwin 25.6.0), arm64, CPython 3.14.5 (Homebrew `python3.14`), Chrome 159.0.8154.113 (branded), Node v26.5.0**. Synthetic data only. Nothing contacted IBM Sales Cloud or IBM Consulting Cadence. No commit or push was made (`HEAD` stays `37b4b18`).

### 11.1 Method

1. Code and tests were frozen (no code change after the evidence runs below); documentation was then finalised.
2. `scripts/build_release.py build --with-wheelhouse` built the package from the distributable file list (`git ls-files --cached --others --exclude-standard`): **179 files** plus **38 wheels and `WHEELHOUSE_INFO.txt`** = 218 manifest entries (+ `RELEASE_MANIFEST.json`, `SHA256SUMS`), about 99.7 MB, archive about 96.9 MB.
3. The `.tar.gz` was checked against its `.sha256`, extracted to an empty folder **outside the workspace**, every file checked with `shasum -a 256 -c SHA256SUMS`, then installed **offline** and exercised there (11.3).
4. The final documentation was added in a second build of the same code. The evidence in 11.3 was gathered on the first build; the second build was verified and shown to differ from it **only in `.md` files** (11.6).

### 11.2 Development checkout (code under release)

| # | Command | Result |
|---|---|---|
| 1 | `.venv/bin/python -m compileall -q app.py dashboard scripts tests`; `node --check` on `extension/*.js`, `dashboard/report_core.js`, `tests/js/*.js`; manifest JSON parse; `bash -n install.sh launch.sh`; `git diff --check` | All clean |
| 2 | `scripts/verify_install.py --dev` | **32 passed, 0 failed, 0 warnings** |
| 3 | `scripts/smoke_test.py` | **6 passed, 0 failed** |
| 4 | `./launch.sh --check-only`; `scripts/onboarding.py --validate` | Prerequisites OK, ports free; **VALID** (2 passed, 2 informational, 0 warnings, 0 errors) |
| 5 | `scripts/verify_metrics.py` | **ALL CHECKS PASSED** |
| 6 | `scripts/verify_dashboard.py` | **ALL 93 CONSISTENCY CHECKS PASSED** |
| 7 | `scripts/verify_m5_5_acceptance.py` | **PASSED**, executed in headless Chrome (A $1,500,000 / B $1,250,000 / Entire Team 3 unique $1,750,000 / PARTIAL) |
| 8 | `scripts/verify_m6_4_acceptance.py` | Direct/fallback checks passed; **installed extension UNAVAILABLE** (not a pass) |
| 9 | `scripts/verify_m7_5_acceptance.py` (includes full pytest and the benchmark) | **52 passed, 0 failed, 1 skipped (VER-4), 0 warnings**; pytest **1044 passed, 0 failed, 0 skipped**; 321 Node-executing and 405 M7 tests all passed; SEC-1…SEC-11 PASS (SEC-11 compared against the real local team names without displaying them); POST-1 (real `data/`/`config/` digests unchanged) and POST-2 (`HEAD` unchanged) PASS |
| 10 | `pytest tests/test_release.py tests/test_installation.py` (during development) and the full suite above | Pass |

### 11.3 Extracted package, offline install (the release candidate as delivered)

| # | Check | Result |
|---|---|---|
| 1 | Archive `shasum -a 256 -c` | `OK` |
| 2 | `shasum -a 256 -c SHA256SUMS` in the extracted folder | 0 lines not `OK`; `install.sh`, `launch.sh`, `Launch Sales Dashboard.command` executable |
| 3 | `./install.sh --python python3.14 --wheelhouse wheelhouse --dev --smoke-test` with `--no-index` **and** `HTTP(S)_PROXY` pointed at a dead address, so any network attempt would fail | Exit 0; "Offline mode" reported; `verify_install` **32 passed, 0 failed**; smoke test **6 passed, 0 failed** |
| 4 | `pip freeze` of the new venv compared with `requirements.lock.txt` + `requirements-dev.lock.txt`; `pip check` | **Identical (38 packages)**; "No broken requirements found" |
| 5 | `scripts/build_release.py verify . --installed --count-tests` | **22 passed, 0 failed, 0 skipped** (manifest, hashes, exclusions, required components, safeguards, locks, wheelhouse, version, links, documented test count 1044 = manifest 1044 = pytest collected 1044) |
| 6 | `./launch.sh --check-only`; `./launch.sh --background --no-browser`; `./launch.sh --status`; health endpoint; `./launch.sh --stop`; `--status` | OK; READY at 127.0.0.1:8501; RUNNING; `ok`; only 127.0.0.1:8501 listening; stopped cleanly; STOPPED; 0 listeners on 8501/8502 afterwards |
| 7 | `scripts/onboarding.py --validate` | **VALID** (example team file copied by the installer) |
| 8 | `python -m pytest tests/ -q -p no:cacheprovider` in the package | **1033 passed, 0 failed, 11 skipped** (233 s). The 11 skips are the `test_release.py` tests that need a Git checkout; they are skipped by design and pass in the checkout |
| 9 | `scripts/verify_m7_5_acceptance.py` in the package | **49 passed, 0 failed, 4 skipped, 0 warnings**. Skipped: STA-4 (`git diff --check`, no `.git`), PYT-2 (the 11 tests above), VER-4 (installed extension UNAVAILABLE), SEC-11 (the package holds only the fictional team file, so there are no non-fictional names to compare). SEC-1…SEC-10 PASS (including SEC-10 production gate) over the package tree |

### 11.4 Reconciliation of the numbers

986 (M8.5) + 58 (`tests/test_release.py`) = **1044** collected in the checkout = documented in `RELEASE_NOTES.md` = recorded in the manifest = collected from the package. Package run: 1044 − 11 skipped = **1033** passed. Package runner total 49 + 4 = 53 checks = checkout runner total 52 + 1 (the checkout runs STA-4 and SEC-11 and has no PYT-2 skip; the package skips them).

### 11.5 Problems found while preparing the release, and what was done

| # | Finding | Resolution |
|---|---|---|
| 1 | M8.5 recorded that `verify_m7_5_acceptance.py` **FAILED** STA-4 and SEC-7 in a copy without `.git` | The runner now SKIPS `git diff --check` and the `git check-ignore` half of SEC-7 when there is no `.git`, scans the package tree instead of `git ls-files`, and compares only non-fictional names in SEC-11. Behaviour in the checkout is unchanged (52/0/1/0) |
| 2 | The first draft of `build_release.py verify` judged an **installed** folder (`.venv`, `data/`, `config/employees.json`, caches) as if it were a pristine package, and flagged runtime-created `config/backups/…` file names mentioned in the docs | Added `--installed` (local run-time state is ignored and counted as INS-1; distributed files are still checked) and allowed the documented `config/backups/` examples; covered by `tests/test_release.py` |
| 3 | The default `python3` on this machine is 3.15.2, which cannot use the CPython 3.14 wheelhouse | The offline install command now includes `--python python3.14` everywhere it is documented |
| 4 | Unpinned dependencies made the install non-reproducible | `requirements.lock.txt` / `requirements-dev.lock.txt` (exact versions), `install.sh --locked`, `install.sh --wheelhouse` |

No defect was found in any financial calculation, association rule, receiver safeguard or extension file, and none of them was changed.

### 11.6 Final package and the "evidence build" versus the "final build"

The tests and runners above were executed on the first build of this code. After the documentation was finalised the package was rebuilt; the two builds' manifests were compared programmatically: every entry that is **not a `.md` file has an identical SHA-256** (the changed entries are documentation only). The final build was then verified (`build_release.py verify` on the archive and on the folder), re-installed offline and re-checked (`verify_install`, smoke test, `verify --installed --count-tests`, launcher lifecycle). The final archive's SHA-256 is printed by the build and reported with the hand-off message; it cannot be recorded inside the package it describes. Building the same tree twice produced byte-identical archives.

### 11.7 Production gate and confidentiality confirmation

- `extension/` was **not modified** in M8.6 (`git status` shows no change under `extension/`). `gateProduction()` still returns `ok:false` with `production_collection_disabled_pending_approved_live_selectors`: SEC-10 PASS (checkout and package), `build_release.py verify` SAF-2 PASS, and the production-gate tests in the 1044-test suite pass. The extension manifest still requests only `activeTab`, `scripting`, `storage` and `http://127.0.0.1:8502/*` (STA-3, SAF-1).
- No security safeguard was disabled or relaxed. The release tooling only reads files and writes under `dist/` or a directory you choose.
- Package confidentiality: no `.venv`, `data/`, real team/target file, backup, receiver secret, pairing file, log, cache or image/spreadsheet (EXC-1); no local employee name or receiver secret value in any file (EXC-2 passed in the checkout where real names exist; SEC-2…SEC-5, SEC-11 PASS). Git **history** of the repository still contains real names in earlier commits (owner decision) — the package has no history.

### 11.8 Skipped, not tested, and not claimed

| Item | Why |
|---|---|
| Authorised live selector calibration, limited pilot, production financial validation, the manager's acceptance, IBM approvals | Outstanding; not part of any offline work |
| Real installed-extension pairing/collection | Fails in a real Chrome (L9, section 10.6); committed verifiers report UNAVAILABLE/SKIPPED |
| Install from a **network** index of the locked set on a second machine; locked install on Python 3.10–3.13 or 3.15; Intel Mac, Windows, Linux | Not tested; the wheelhouse is CPython 3.14 / macOS arm64 only |
| Double-click of `Launch Sales Dashboard.command`; real `sudo` refusal | Not performed (only existence/mode/syntax and a mocked check) |
| Vulnerability scan of pinned dependencies; code signing of the archive | Not provided |
| The 11 release-build tests inside the package | Skipped by design (no `.git`); pass in the checkout |
| A second, independent person installing the package | Not done; single operator |

### 11.9 Workspace integrity after the runs

`HEAD` unchanged (`37b4b18caeed`); nothing committed or pushed. The M7.5 runner's POST-1 compared the real `data/` and `config/` file digests before and after the whole run: unchanged. New generated output is under the git-ignored `dist/` only; temporary copies lived under `/tmp` and are not part of the workspace.

## 12. M8.7 — Corrected release candidate 1.0.0-rc.2 (2026-12-23)

Same single machine as section 11: **macOS (Darwin 25.6.0), arm64, CPython 3.14.5 (Homebrew `python3.14`), Chrome 159.0.8154.113 (branded), Node v26.5.0**. Synthetic data only. Nothing contacted IBM Sales Cloud or IBM Consulting Cadence. **Nothing was committed, pushed, published or distributed**; `HEAD` stays `4a7507b`.

### 12.1 Why a new candidate, and what was compared

- Git tag `v1.0.0-rc.1` (commit `5b73ee3`) contains no `VERSION`, `install.sh`, `launch.sh`, `Launch Sales Dashboard.command`, `dashboard/onboarding.py` or lock files (`git show v1.0.0-rc.1:VERSION` fails). The tag was not moved or rewritten.
- The local rc1 build (`dist/sales-dashboard-manager-1.0.0-rc1`, manifest `git_head` `37b4b18`, `uncommitted_changes: true`) was compared file by file with `git ls-files` at `4a7507b`: **179 tracked files = 179 non-wheel entries in the rc1 manifest, identical SHA-256 for every one**. So the rc1 *contents* already matched the committed implementation; what was wrong was the metadata (name `1.0.0-rc1` vs tag `v1.0.0-rc.1`, `git_head` of an older commit, tag on an incomplete commit). The rc1 wheelhouse (38 wheels + info file) is byte-identical to the rc.2 wheelhouse.

### 12.2 Changes made for rc.2 (all uncommitted; for review)

| File | Change |
|---|---|
| `VERSION` | `1.0.0-rc1` → `1.0.0-rc.2` |
| `requirements.lock.txt`, `requirements-dev.lock.txt` | Header comment only (version name); pins unchanged. Lock hashes in the manifest changed accordingly |
| `docs/handover/RELEASE_NOTES.md` | Version marker `1.0.0-rc.2`; new section 0 (why rc.2 exists); title, commands, document table |
| `docs/handover/DISTRIBUTION_MANIFEST.md`, `INSTALLATION_GUIDE.md`, `DEVELOPER_GUIDE.md`, `MANAGER_HANDOVER.md`, `ACCEPTANCE_CHECKLIST.md`, `README.md` | Current-release references changed from `1.0.0-rc1` to `1.0.0-rc.2`; evidence pointers |
| `MILESTONE_8_HANDOFF.md`, `PROJECT_PLAN.md` | New M8.7 section; M8.6 text deliberately left as the record of `1.0.0-rc1`; "How to run" commands use rc.2 |
| `scripts/build_release.py` | `REQUIRED_FILES` now also requires `DEVELOPER_ONBOARDING_CHECKLIST.md` and the quick-start `.html` and `.pdf` (48 → 51 required entries counted by CMP-1); everything under `docs/` is categorised `documentation` |
| `scripts/verify_m7_5_acceptance.py` | `HTML_ALLOWED` gained exactly one path, `docs/handover/ASSOCIATE_PARTNER_QUICK_START.html` (see 12.4, finding 1) |
| New | `docs/handover/ASSOCIATE_PARTNER_QUICK_START.html` (+ `.pdf`, one page, Letter, rendered with headless Chrome), `docs/handover/DEVELOPER_ONBOARDING_CHECKLIST.md` |

No application, calculation, association, receiver, authentication or extension file was changed (`git status` shows none under `app.py`, `dashboard/`, `extension/`).

### 12.3 Results

| # | Check | Result |
|---|---|---|
| 1 | `compileall`; `node --check` on all extension, report and test JS files; `bash -n` on `install.sh`, `launch.sh`, `.command`; `git diff --check`; extension manifest JSON | All clean |
| 2 | `pytest tests/` in the development checkout | **1044 passed, 0 failed, 0 skipped** (230 s) |
| 3 | `verify_install.py --dev`; `smoke_test.py`; `launch.sh --check-only`; `onboarding.py --validate` (checkout) | **32 passed, 0 failed**; **6 passed, 0 failed**; OK, ports free; **VALID** |
| 4 | `verify_metrics.py`; `verify_dashboard.py`; `verify_m5_5_acceptance.py`; `verify_m6_4_acceptance.py` | **ALL CHECKS PASSED**; **ALL 93 CONSISTENCY CHECKS PASSED**; **PASSED**; fixture/direct part **PASSED**, **installed extension UNAVAILABLE** (not a pass) |
| 5 | `verify_m7_5_acceptance.py`, checkout, final code | **52 passed, 0 failed, 1 skipped (VER-4), 0 warnings**; pytest 1044/0/0; SEC-1…SEC-11 PASS (SEC-11 compared against the real local team names without displaying them); POST-1 and POST-2 PASS |
| 6 | `build_release.py build --with-wheelhouse` | 221 manifest entries (183 files + 38 wheels; the info file is one of the 183), 1044 tests collected |
| 7 | `build_release.py verify <archive>` | **21 passed, 0 failed, 0 skipped** (ARC-1 included; DOC-5 needs `--count-tests` and the extracted folder) |
| 8 | `shasum -a 256 -c` for the `.sha256`, then `shasum -a 256 -c SHA256SUMS` after extraction to `/tmp` (outside the workspace) | Archive `OK`; 0 lines not `OK`; `install.sh`, `launch.sh`, `.command` executable; no `.venv`, `data/`, real config, backups or logs present |
| 9 | `./install.sh --python python3.14 --wheelhouse wheelhouse --dev --smoke-test` with `HTTP(S)_PROXY` pointed at a dead address | Exit 0; "Offline mode"; `verify_install` **32 passed, 0 failed**; smoke **6 passed, 0 failed** |
| 10 | `pip freeze` vs the two lock files; `pip check` | **38 packages, identical** (compared case/underscore-normalised); "No broken requirements found" |
| 11 | `build_release.py verify . --installed --count-tests` | **22 passed, 0 failed, 0 skipped** (includes DOC-5: collected 1044 = documented 1044) |
| 12 | `./launch.sh --background --no-browser`; `--status`; health endpoint; `--stop`; `--status` | RUNNING; `ok`; only `127.0.0.1:8501` listening; stopped cleanly; STOPPED; 0 listeners on 8501/8502 afterwards |
| 13 | `pytest tests/` in the extracted package | **1033 passed, 0 failed, 11 skipped** (the 11 `test_release.py` tests that need `.git`; skipped by design) |
| 14 | `verify_m7_5_acceptance.py` in the extracted package | **49 passed, 0 failed, 4 skipped, 0 warnings**. Skipped: STA-4 (no `.git`), PYT-2 (the 11 above), VER-4 (UNAVAILABLE), SEC-11 (package holds only the fictional team file) |
| 15 | Quick-start PDF | One page (PDF page tree counted), Letter, rendered and inspected visually; contains no real names, only the fictional sample-data names |

### 12.4 Problems found, and what was done

| # | Finding | Resolution |
|---|---|---|
| 1 | The first `verify_m7_5_acceptance.py` run on the checkout **FAILED SEC-1** (51 passed, 1 failed, 1 skipped): the new quick-start `.html` is an HTML file outside the verifier's allow-list (which exists to catch captured ISC pages) | Allow-listed exactly that one path; re-run: 52 / 0 / 1. No other HTML path is allowed |
| 2 | Real `config/targets.json` cannot be entered through the dashboard while the Browser-extension source has no verified snapshot (`app.py` stops before **Target configuration**) | Not changed (out of scope). Documented in the onboarding checklist section 5 |

### 12.5 Evidence build versus final build

Items 2–5 ran on the checkout; items 6–14 ran on the **evidence build** (archive SHA-256 `f26565f5…149a7`). The evidence in this section and the README pointer were added afterwards and the package was rebuilt. The two builds' manifests were compared: see the hand-off message for the result and the final archive SHA-256 (it cannot be stored inside the package it describes).

### 12.6 Skipped, not tested, and not claimed

| Item | Why |
|---|---|
| **Production ISC compatibility; actual sales accuracy** | Not validated. Live selector calibration, limited pilot, production financial reconciliation, IBM approvals and the manager's acceptance are outstanding. The production gate is unchanged |
| Double-click of `Launch Sales Dashboard.command` (including any macOS Gatekeeper prompt); real `sudo` refusal | Not performed; only existence, mode and syntax (and a mocked check) |
| Real installed-extension pairing/collection | Fails in a real Chrome (L9); committed verifiers report UNAVAILABLE/SKIPPED |
| Install on a second machine, another macOS/Python version, Intel Mac, Windows, Linux; network install of the locked set; Python 3.15 as a supported version | Not tested; the wheelhouse is CPython 3.14 / macOS arm64 only |
| Vulnerability scan of pinned packages; code signing of the archive | Not provided |
| A non-technical person following the quick-start; a second, independent installer | Not done (single operator); the checklist section 12 records this at the handover session |
| Re-rendering of the quick-start in other viewers/printers | Only Chrome's PDF output was inspected |
