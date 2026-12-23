# IBM Sales Cloud Manager Dashboard

A local manager sales dashboard for a sales manager and four direct reports (names are configured locally in `config/employees.json`; examples in this repository are fictional).

## Release candidate 1.0.0-rc.2 (offline) — start here

Version `1.0.0-rc.2` (see `VERSION`) is an **offline release candidate**. It is **not production validated**: production collection stays gated (`gateProduction()` in `extension/collector_execution.js`) pending authorized live ISC selector calibration, a supervised pilot, production financial reconciliation and the manager's acceptance. Nothing is committed or pushed by the release tooling. One owner/security decision is open (L9): a real Chrome sends no `Origin` on extension GET requests, so the receiver rejects `/identity` and `/config` and real extension pairing does not complete. It is documented, not worked around.

Exact commands (macOS arm64, Python 3.14, Node.js; the package is built with `python3 scripts/build_release.py build --with-wheelhouse`):

```bash
# 1. Receive and check the package
shasum -a 256 -c sales-dashboard-manager-1.0.0-rc.2.tar.gz.sha256
tar -xzf sales-dashboard-manager-1.0.0-rc.2.tar.gz && cd sales-dashboard-manager-1.0.0-rc.2
shasum -a 256 -c SHA256SUMS
# 2. Install offline from the bundled wheelhouse (no network, no PyPI)
./install.sh --python python3.14 --wheelhouse wheelhouse --dev --smoke-test
# 3. Verify the installation
.venv/bin/python scripts/verify_install.py --dev          # 32 passed
.venv/bin/python scripts/smoke_test.py                    # 6 passed
.venv/bin/python scripts/build_release.py verify . --installed --count-tests
# 4. Start / stop
./launch.sh                    # http://127.0.0.1:8501 (add --background --no-browser to detach)
./launch.sh --status
./launch.sh --stop
```

Hand over with: `docs/handover/ASSOCIATE_PARTNER_QUICK_START.pdf` (one-page user guide) and `docs/handover/DEVELOPER_ONBOARDING_CHECKLIST.md` (setup session). Read next: `docs/handover/RELEASE_NOTES.md`, `docs/handover/MANAGER_HANDOVER.md`, `docs/handover/ACCEPTANCE_CHECKLIST.md`, `docs/handover/KNOWN_LIMITATIONS.md`, `docs/handover/DISTRIBUTION_MANIFEST.md` and `docs/handover/DEVELOPER_GUIDE.md`. Release evidence (M8.7, rc.2; rc1 evidence is M8.6): **1044 pytest tests collected** (1044 passed in the development checkout; 1033 passed and 11 skipped in an unpacked package because those 11 need `.git`), `verify_m7_5_acceptance.py` **52 passed, 0 failed, 1 skipped (VER-4), 0 warnings**, `verify_install` 32/32, `smoke_test` 6/6, package verification 22/22. Details and the honest skip list: `docs/handover/TEST_EVIDENCE.md` section 12 (rc.2) and section 11 (rc1).

## Architecture Overview

```
sales_dashboard_manager/
├── app.py                      # Streamlit dashboard application (port 8501)
├── report_template.html        # Interactive HTML report template
├── config/
│   ├── employees.example.json  # Committed template with fictional employees
│   ├── targets.example.json    # Committed template with target structure
│   └── employees.json          # Local gitignored employee configuration
├── dashboard/
│   ├── __init__.py             # Public package exports
│   ├── models.py               # Core data models & verification status enums
│   ├── membership.py           # Accent/case/whitespace name normalization & matcher
│   ├── association.py          # Opportunity association, deduplication & filtering
│   ├── config.py               # Configuration loaders & schema 3.0 payload parser
│   ├── receiver.py             # Authenticated loopback ingestion, validation, atomic persistence
│   ├── metrics.py              # Financial calculation engine & data quality diagnostics
│   ├── sample_data.py          # Deterministic synthetic data generator (Scenarios A-J)
│   ├── datasets.py             # Source loading (production / sample), empty & setup states
│   ├── viewmodel.py            # Streamlit-free adapter: views, filters, KPIs, tables (uses metrics.py)
│   ├── target_editor.py        # Target form validation / persistence helpers
│   ├── classification.py       # Security / OEM product classification storage
│   ├── paths.py                # Separate sample and production storage locations
│   ├── report.py               # Scoped, deduplicated HTML report builder
│   └── report_core.js          # JavaScript port of the calculation semantics used inside exported reports
├── VERSION                     # Release version (1.0.0-rc.2)
├── requirements.lock.txt       # Exact verified runtime pins (offline/reproducible install)
├── requirements-dev.lock.txt   # Exact verified test-tool pins
├── install.sh / launch.sh      # Installer and launcher (see docs/handover/)
├── docs/handover/              # User, developer, release and acceptance documentation
├── scripts/
│   ├── build_release.py        # M8.6 release builder and package verifier
│   ├── verify_metrics.py       # Milestone 3 calculation verification CLI
│   ├── verify_dashboard.py     # Milestone 4 dashboard/report/JS consistency verification CLI
│   ├── verify_m5_5_acceptance.py  # Milestone 5 offline extraction-to-dashboard acceptance (headless Chrome)
│   ├── verify_m6_4_acceptance.py  # Milestone 6 installed-extension attempt + labelled fixture fallback
│   ├── benchmark_m7_3.py       # Milestone 7 local synthetic performance benchmark
│   └── verify_m7_5_acceptance.py  # Milestone 7 consolidated offline acceptance runner
├── extension/                  # Chrome/Edge extension (offline extraction and fixture execution; live collection gated)
└── tests/                      # Automated test suite (counts in MILESTONE_5_HANDOFF.md; tests/js/parity_runner.js for node)
```

## Key Modules and Concepts

### 1. Opportunity Team Membership Inclusion (M5.1R)
Inclusion in manager and employee views is determined by **verified membership of each opportunity's own Opportunity Team**. It is never inferred from the Account Team, the Opportunity Owner alone, account ownership, or other opportunities of the same account.
- Every opportunity carries its own membership (`matched_employee_ids`, `verification_status`, `membership_source = "opportunity_team"`, extraction timestamp, optional roles) from an `OpportunityMembership` record.
- Opportunities under one account may have entirely different employee memberships. Accounts (`account_id`, name) remain metadata for filtering, reporting and distinct account counts only.
- Verified opportunities with no configured employee are excluded from every view; unverified ones (`UNVERIFIED`, `TIMEOUT`, `ACCESS_DENIED`, `PARSING_ERROR`, `LEGACY_UNAVAILABLE`) are unresolved, excluded from verified totals and counted in data-quality diagnostics.
- Legacy payloads (schema 1.0 / 2.0, account-level membership) are **never** treated as verified; a fresh opportunity-level collection (schema 3.0) is required.
- Production scope (authoritative): IBM Consulting Cadence, quarters NQ / NQ+1 / NQ+2 / NQ+3, IBM Cons Market = CAN BU, Offering Market = Cybersecurity, then each opportunity's Opportunity Team. The Cybersecurity offering-market filter selects *which opportunities are collected*; Security-only amounts are still decided by product classification. A Cadence collection is a **rolling-quarter pipeline snapshot**, not a complete annual performance dataset. Requested filters and observed (verified) filters are stored separately; relative quarters are never mapped to a fiscal calendar unless the visible UI provides the actual period.

### 2. Name Normalization & Matching (`dashboard/membership.py`)
- Unicode NFKD decomposition + accent/diacritical mark stripping.
- Case folding (`lower()`) and whitespace collapse/trimming.
- Exact normalized full-name matching against display names and configured aliases.
- Rejection of partial or first-name-only matches (e.g. `Jordan` will not match `Jordan Taylor`).
- Configuration conflict detection for duplicate identifiers or overlapping aliases.

### 3. Deduplication & Conflict Detection (`dashboard/association.py`)
- **Opportunities**: Deduplicated strictly by Salesforce opportunity record ID (`opportunity_id`). Name or account matching is never used.
  - Many-to-many employee associations are merged as a union.
  - Conflicting amounts or account IDs across duplicate records are detected and flagged.
- **Accounts**: Deduplicated strictly by Salesforce account record ID (`account_id`), preserving separate accounts that may have identical display names.

### 4. Deterministic Filtering Verification
Given opportunities with shared Opportunity Team memberships:
- Opportunity A ($1.0M CAD, Emp A & Emp B)
- Opportunity B ($0.5M CAD, Emp A)
- Opportunity C ($0.25M CAD, Emp B)
Results:
- **Employee A**: 2 opportunities = $1.5M CAD
- **Employee B**: 2 opportunities = $1.25M CAD
- **Entire Team**: 3 unique opportunities = $1.75M CAD (deduplicated)

### 5. Calculation Engine & Financial Formulas (`dashboard/metrics.py`)
- **Stage Normalization**: Explicit mappings for `Open`, `Closed Won`, `Closed Lost`, and `Unknown`. Unknown stages remain `Unknown` and are never assumed Open.
- **Qualified Pipeline**: Open opportunities meeting explicit stage criteria (`Qualify`, `Qualification`, `Proposal`, `Negotiation`). `Prospecting` is Open but not Qualified.
- **Weighted Pipeline**: `Sum(Opportunity CAD Amount * Normalized Probability)` for open opportunities with valid probabilities. Missing probabilities are tracked without inventing values.
- **Win Rate**: `Closed Won Count / (Closed Won Count + Closed Lost Count) * 100`. Returns `None` if no closed deals.
- **Pipeline Target Attainment (%)**: `Associated Open Pipeline / Pipeline Target * 100`. Not capped at 100%.
- **Pipeline Coverage (x)**: `Associated Open Pipeline / Annual Sales Quota`.
- **Official Quota Attainment (%)**: `Verified Credited Sales / Sales Quota * 100`. Returns `None` (unavailable) when credited sales is unverified, because Opportunity Team membership alone does not establish official sales credit.
- **Associated Closed-Won Proxy (%)**: `Associated Closed-Won Value / Sales Quota * 100` (clearly identified as an associated-sales proxy).
- **Security & OEM Calculations**: Product classifications are independent and may overlap. Product line amounts are extracted and joined by stable IDs without duplicating opportunity amounts.
- **Quarterly & Annual Performance**: Opportunities are assigned to quarters (Q1-Q4) by close date; quarterly and annual totals reconcile exactly.

### 6. Synthetic Data Generator (`dashboard/sample_data.py`)
- **Seed Determinism**: Fixed seed (`seed=42`) generates identical records and financial results.
- **Scale**: 125 fictional opportunities, 28 accounts, 5 employees, 206 product lines.
- **Scenarios A–J** (opportunity-level since M5.1R): Covers single-employee and shared Opportunity Teams, differently staffed opportunities under the same account, teams with no configured employee, unverified teams (all error states), owners who are not team members, overlapping Cadence periods, a rolling window spanning two calendar years, duplicate and conflicting IDs, duplicate account names, multi-currency (CAD, USD converted, EUR unconverted), missing targets, incomplete product extractions, and empty employee views.
- **Sample Isolation**: Persistent `SAMPLE DATA` banner and metadata tags prevent synthetic data from mixing with production data.

### 7. Milestone 4 – Manager Dashboard

**Status:** implemented and verified by automated tests; awaiting manual acceptance (checklist below).

**Employee views.** The sidebar/selector offers six mutually exclusive views: the manager's "My View", the four team members and Entire Team. Names come from the local `config/employees.json` in production and from fictional fixtures in sample mode. The manager view is the default; the selection persists across reruns, filter/basis/year changes, and switching never triggers extraction or network access. Entire Team is the deduplicated union of opportunities (shared opportunities are counted once). Clicking a row in the comparison table also selects that view.

**Financial architecture.** `dashboard/metrics.py` (validated Milestone 3 engine) -> `dashboard/viewmodel.py` (formatting, filtering, tables; no calculations of its own) -> `app.py` (layout only). Nothing is hard-coded. Shown: open, qualified and weighted pipeline, associated closed-won, opportunity/account counts, pipeline target, attainment, coverage, target gap, annual and quarterly performance. Official quota attainment appears only when verified credited sales exist; otherwise it is "unavailable" and an associated closed-won proxy is labelled as such. "N/A" (no target / unavailable amount) is always distinct from a verified `$0`.

**Dashboard sections.** Financial overview, quarterly performance, team comparison, target configuration, sales analytics (quarter / account / stage / owner filters, charts), Plan to Make Plan, opportunity table with subtotals, Security/OEM classification editor, data quality & collection completeness, report export. Amount basis: *Total opportunity* or *Security only*.

**Targets.** Edit per employee and for Entire Team, per plan year, in the "Target configuration" expander; nothing is saved until you press Save, and invalid values are rejected. Production targets go to `config/targets.json`, sample targets to `data/sample_targets.json` ("Reset sample data to baseline" removes only sample overrides). An unset target is `N/A`, never zero.

**Sample vs production.** Exactly two dashboard sources: *Browser extension* (default, production) and *Sample data*. Sample mode is deterministic (seed 42), always carries a SAMPLE DATA banner, and uses separate target/classification files. Production mode never falls back to sample or example data. The extension's production collection and POST remain gated; an empty production view has no synthetic values. Legacy payloads are never accepted by the receiver and cannot grant Opportunity Team membership.

**HTML export.** "Report export" builds a standalone interactive HTML file (bundled Plotly, no network references). Employee exports embed only that employee's opportunities and targets; the Entire Team export is deduplicated, needs explicit confirmation and carries a confidentiality warning. Scraped text is JSON-escaped and HTML-escaped at render time. The report's JavaScript (`dashboard/report_core.js`) is verified to equal the Python engine.

**Dashboard data location.** Production payload `data/opportunities.json`, employees `config/employees.json`, targets `config/targets.json`; all are gitignored. The receiver writes a separate `data/synthetic_received.json` for explicitly marked synthetic submissions. The generated receiver secret is private at `data/.receiver_secret` and is unrelated to IBM Sales Cloud credentials.

### Local receiver security (M6.1)

- The receiver binds only to `127.0.0.1:8502`; Streamlit stays on `127.0.0.1:8501`. It accepts only authenticated `POST /data` JSON requests with the exact loopback Host header. Authentication uses `X-Receiver-Token`; the random local secret is created on first launch, stored with restricted permissions, and can be revoked with **Revoke receiver secret** in the production sidebar.
- Requests without an Origin are allowed only after token authentication. Browser origins are denied unless explicitly listed in `SALES_DASHBOARD_ALLOWED_ORIGINS` as comma-separated exact Chrome extension origins (`chrome-extension://` plus the extension ID). A narrow `OPTIONS /data` preflight is allowed only for a listed origin. CORS is not authentication and no wildcard origin is used.
- The receiver accepts only complete schema 3.0 Cadence collections with all requested/observed filters, all four relative-quarter periods, stable opportunity IDs, locally re-derived configured employee matches, and consistent membership evidence. Partial, legacy, malformed, conflicting, or oversized payloads are rejected before writes. Request body is limited to 5 MiB; opportunity and membership lists to 5,000 each; products to 20,000; socket reads time out. Requests are serialized and persistence is additionally locked.
- Validated payloads are minimized, then atomically replaced with owner-only file permissions where supported. Synthetic and production snapshots have separate paths. Accepted collection IDs and content digests are retained in compact snapshot metadata, making repeated deliveries idempotent until the snapshot is explicitly cleared. Failed requests preserve the last valid snapshot.
- **Clear local sales data** requires confirmation and removes only the production payload and legacy receiver CSV exports. It preserves employee configuration, targets, product classifications, synthetic snapshots, and the receiver secret. Data is retained until replaced or explicitly cleared; no automatic age-based cleanup is implemented.
- Same-machine limits remain: this is not encrypted transport, and another process running as the same OS user can read the local token, call the receiver, or alter local files. Host and Origin checks do not defend against a compromised browser/extension, local malware, administrator access, or a compromised user account. Keep the workstation account protected and do not expose either port beyond loopback.

M6.1 verification on 2026-12-18: **510 pytest tests passed**. M6.2 verification on 2026-12-18: **513 pytest tests** passed. M6.3 verification on 2026-12-18: **518 pytest tests** passed. M6.4 verification on 2026-12-18: **521 pytest tests** passed. Installed-popup browser execution was unavailable in CDP, explicitly reported by `verify_m6_4_acceptance.py`; M5.5 headless-Chrome DOM acceptance passed separately. The metrics verifier passed; all **93 dashboard consistency checks** passed; Python compilation, JavaScript syntax, manifest JSON, and patch whitespace checks passed. See `MILESTONE_6_HANDOFF.md` for the detailed test record and remaining considerations.

## Installation prerequisites

- macOS (developed and verified on macOS arm64) with **Python 3.14.5**. Recommended: use the installer, which creates `.venv`, installs dependencies and can verify the result (see the release-candidate section above and `docs/handover/INSTALLATION_GUIDE.md`):

```bash
cd /Users/shaeshanibm/Documents/sales_dashboard_manager
./install.sh --dev --smoke-test            # online, latest compatible versions
./install.sh --locked --dev --smoke-test   # online, exact verified versions
# offline package: ./install.sh --python python3.14 --wheelhouse wheelhouse --dev --smoke-test
```

  Manual equivalent: `python3 -m venv .venv && .venv/bin/pip install -r requirements.txt -r requirements-dev.txt`. The bundled wheels are cp314 / macOS arm64 only.

- **Node.js** (v26.5.0 used; needs built-in `WebSocket`/`fetch`) for the extension and JavaScript parity tests.
- **Google Chrome** at `/Applications/Google Chrome.app` for the headless-render and M5.5/M6.4 browser checks. Without Node or Chrome those checks are skipped or mocked and are labelled as such, never reported as browser evidence.
- Free loopback ports **8501** (dashboard) and **8502** (receiver). Never run pytest, the verifier scripts and the acceptance runner at the same time.
- Real use additionally needs a local, gitignored `config/employees.json` (copy `config/employees.example.json` and replace the fictional names) and the unpacked extension (see *Extension pairing*).

## Testing and Verification

```bash
cd /Users/shaeshanibm/Documents/sales_dashboard_manager
.venv/bin/python scripts/verify_m7_5_acceptance.py     # consolidated offline acceptance (all checks below + security scan + benchmark)
.venv/bin/python -m compileall -q app.py dashboard scripts tests   # syntax
.venv/bin/python -m pytest -q                                       # full suite
.venv/bin/python scripts/verify_metrics.py                          # M3 engine verification
.venv/bin/python scripts/verify_dashboard.py                        # M4 dashboard/report/JS consistency
```

### Consolidated offline acceptance (Milestone 7.5)

`scripts/verify_m7_5_acceptance.py` runs the static checks, the complete pytest suite (counted from a JUnit file), the financial, dashboard-consistency, M5 and M6 verifiers, 12 direct business-acceptance assertions, a traceability check of ten business areas to executed tests, a repository security/confidentiality scan, the local benchmark and a check that real `data/`/`config/` files and Git `HEAD` were not changed. Every check is reported as **PASS**, **FAIL**, **SKIPPED** (with the reason) or **WARN**; the exit status is non-zero only when something FAILED. Options: `--skip-pytest`, `--skip-benchmark`, `--render`, `--json PATH`, `--junit PATH`. It uses fictional fixtures and temporary storage and never contacts IBM Sales Cloud.

Result on 2026-12-22 (macOS arm64, Python 3.14.5, Node v26.5.0, Chrome present): **51 passed, 0 failed, 1 skipped, 1 warning**.

- pytest: **929 passed, 0 failed, 0 skipped** (253 s). Of these, 321 are in Node-executing modules and 405 are the new Milestone 7 tests (regression, resilience, performance, usability).
- `verify_metrics.py`: all seven hand-calculated fixtures passed. `verify_dashboard.py`: all **93** consistency checks passed. `verify_m5_5_acceptance.py`: passed, executed in headless Chrome (same-account fixture: A $1,500,000, B $1,250,000, Entire Team 3 unique $1,750,000).
- **Skipped:** the M6.4 installed-extension run is *unavailable* here (Chrome CDP cannot expose `chrome.runtime` in `popup.html`); only its labelled fixture fallback passed.
- **Warning:** real employee names from the local configuration appear in committed documentation and a few tests (organisational names only; owner decision required, see `MILESTONE_7_HANDOFF.md`).
- Security scan of the 148 files that could be committed: no credentials, tokens, session ids, production opportunity data, confidential HTML captures or local snapshots found; manifest least privilege and the production collection gate unchanged.
- Measured performance (synthetic, one machine, no thresholds): at 5,000 opportunities a cold load is about 0.27 s, an employee-view toggle about 0.17 s with the cached dataset; at 1,000 about 0.03 s and 0.08 s. Details in `MILESTONE_7_HANDOFF.md`.

**These results prove offline behaviour on fictional fixtures only. They do not show that the extension works against the real IBM Sales Cloud and they do not verify the financial accuracy of production data.**

History of the suite: Milestone 4 **237**; M5.4R **483**; M6.1 **510**; M6.6 **524**; M7.1 **760**; M7.2 **858**; M7.3 **912**; M7.4/M7.5 **929**; M8.1–M8.5 **986**; M8.6 **1044** (current; the 929-test figures in the section above are the dated M7.5 record). Node.js is required for the JS parity tests and Chrome/Chromium for the headless render tests (they skip, with a reason, if unavailable). Streamlit AppTest does not execute the exported report's JavaScript; that is covered by the node parity tests and headless render.

## Launching the dashboard

```bash
cd /Users/shaeshanibm/Documents/sales_dashboard_manager
.venv/bin/streamlit run app.py \
  --server.address 127.0.0.1 \
  --server.port 8501 \
  --server.headless true \
  --browser.gatherUsageStats false
```
Open `http://127.0.0.1:8501`. Choose **Sample data** in the sidebar to explore with fictional data; **Browser extension** is the production source and remains empty until a verified schema 3.0 payload is accepted.

### Extension pairing

1. In Chrome or Edge, open `chrome://extensions` or `edge://extensions`, enable Developer mode, choose **Load unpacked**, and select `/Users/shaeshanibm/Documents/sales_dashboard_manager/extension`. Copy the exact `chrome-extension://...` origin shown for the loaded extension.
2. Confirm `config/employees.json` contains the approved local employee configuration. The committed `config/employees.example.json` is fictional and suitable only for offline testing.
3. Start or restart the dashboard with that exact extension origin (no wildcard):

```bash
cd /Users/shaeshanibm/Documents/sales_dashboard_manager
SALES_DASHBOARD_ALLOWED_ORIGINS=chrome-extension://<extension-id> \
.venv/bin/streamlit run app.py \
  --server.address 127.0.0.1 \
  --server.port 8501 \
  --server.headless true \
  --browser.gatherUsageStats false
```

4. Open the extension popup and choose **Pair local receiver**. In the dashboard's **Extension pairing** sidebar section, confirm the pending request and choose **Approve pairing**.
5. Return to the popup, choose **Verify configuration**, and review each readiness check. Pairing alone does not enable collection. Production collection remains blocked until approved live selector validation and a separate activation approval.

### Offline integration verification

All commands below use fictional records. The integration test starts an ephemeral loopback receiver, pairs a temporary credential, runs the fixture collector, verifies receiver validation and isolated persistence, then renders those accepted records through Streamlit AppTest. It does not write the real production data directory.

```bash
cd /Users/shaeshanibm/Documents/sales_dashboard_manager
.venv/bin/python -m pytest -q
.venv/bin/python -m pytest -q tests/test_extension_popup.py::test_synthetic_fixture_runs_through_paired_receiver_and_dashboard
.venv/bin/python scripts/verify_m5_5_acceptance.py
.venv/bin/python scripts/verify_m6_4_acceptance.py
.venv/bin/python scripts/verify_metrics.py
.venv/bin/python scripts/verify_dashboard.py
```

The M6.4 command attempts installed-extension execution and reports its environment limitation explicitly; the fixture fallback is separate evidence. The focused integration test exercises the trusted collector and real receiver API without claiming browser popup messaging.

### Manual acceptance checklist
- [ ] Sample data: SAMPLE DATA banner visible at all times; six views listed; manager view is the default.
- [ ] Switch through all six views: KPIs, quarterly table, charts, opportunity table and targets change; selection survives changing the filters/basis.
- [ ] Entire Team open pipeline is lower than the sum of the employees (deduplication explanation shown).
- [ ] Switch to *Security only*: amounts change consistently; quarter totals still equal annual.
- [ ] Employee with no target shows N/A (not $0); official quota shows unavailable, proxy labelled.
- [ ] Edit and save a target; it appears in the comparison table; "Reset sample data" restores it.
- [ ] Download an employee report and open it offline: only that employee's data; filters work; no other employee names.
- [ ] Download the Entire Team report (confirmation required): deduplicated, confidentiality warning present.
- [ ] Switch to *Browser extension* with no data: empty state, no fictional values.

## Milestone 5.1R – revised baseline and verification
M4 sample figures were produced with account-inherited membership and are superseded. Revised deterministic sample baseline (FY2027, Total basis): Entire Team 69 opportunities, 21 accounts, open $58,031,600, qualified $43,693,600, closed-won $18,613,600, target $40,000,000 (145.1%); Jordan Miller 15 / $24,760,720; Taylor Vance 19 / $15,365,280; Morgan Reed 27 / $20,524,000; Sam Casey 18 / $13,284,000; Riley Harper 16 / $11,062,000. The required regression fixture (`tests/test_opportunity_membership.py`): one account with five opportunities gives Employee A 2 / $1,500,000, Employee B 2 / $1,250,000, Entire Team 3 / $1,750,000, one account, completeness PARTIAL. Full commands and test counts: `MILESTONE_5_HANDOFF.md`.

## M6.2 local pairing procedure

1. Launch the dashboard and open `http://127.0.0.1:8501`.
2. Load or confirm `config/employees.json`. It must contain only the approved employee matching data.
3. Load the extension unpacked in Chrome and copy the exact extension origin shown on `chrome://extensions` (for example, `chrome-extension://aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa`).
4. Start the dashboard with `SALES_DASHBOARD_ALLOWED_ORIGINS=<exact-extension-origin> .venv/bin/streamlit run app.py`; the dashboard starts the receiver on `127.0.0.1:8502`. Do not use `*` or Salesforce origins in this setting.
5. Open the extension popup and click **Pair local receiver**. Confirm receiver identity and wait for the pending request indicator.
6. In the dashboard sidebar, open **Extension pairing**, select the pending pairing ID, confirm it, and click **Approve pairing**.
7. Return to the popup and click **Verify configuration**. Confirm each readiness indicator. Keep the production collection start button gated unless all checks, including approved selector configuration, are ready.

The receiver creates a random application-specific credential on approval. It stores only a SHA-256 digest, issue/expiry/revoke timestamps, and pairing identifiers on disk. The credential expires after 24 hours and is delivered once to the trusted extension context. Use **Revoke paired credentials** in the dashboard to revoke all current credentials. A new pairing is required after revocation or expiry. Credentials are never embedded in source files, URLs, logs, employee configuration, or Salesforce pages; pairing nonce/credential values never appear in URL query strings. Requests to `/pair/start`, `/pair/status`, `/identity`, `/config`, or `/data` require the exact loopback Host and exact configured Chrome extension Origin.

## M6.4 synthetic offline acceptance and installed-popup attempt

M6.4 is strictly synthetic offline testing. It uses fictional local fixtures, temporary storage, and an isolated loopback receiver; it is not live selector calibration or production acceptance. The installed-popup attempt may report unavailable in this Chrome/CDP environment. **Do not connect to IBM Sales Cloud** for these checks.

### Automated command

```bash
cd /Users/shaeshanibm/Documents/sales_dashboard_manager
.venv/bin/python scripts/verify_m6_4_acceptance.py
```

The utility starts only fictional HTTP fixture pages, an unpacked test extension, and an isolated loopback receiver. Actual environment result: Chrome exposes the unpacked MV3 service-worker target, but this headless/normal macOS CDP environment cannot load `chrome-extension://<id>/popup.html` with `chrome.runtime` available. The utility therefore reports **INSTALLED EXTENSION: UNAVAILABLE** and does not label popup-message execution as browser success. It separately runs `scripts/verify_m5_5_acceptance.py`, which executes the existing headless-Chrome Cadence/Opportunity/Team fixtures and the A-E/PARTIAL dashboard acceptance checks.

### Exact manual workflow

1. Serve fictional fixtures locally:

```bash
cd /Users/shaeshanibm/Documents/sales_dashboard_manager
.venv/bin/python -m http.server 8765 --bind 127.0.0.1
```

2. Open `chrome://extensions`, enable Developer mode, choose **Load unpacked**, and select `/Users/shaeshanibm/Documents/sales_dashboard_manager/extension`. Copy the exact `chrome-extension://<id>` origin shown.

3. Prepare isolated paths and install fictional employee configuration:

```bash
mkdir -p /tmp/sales-dashboard-m64/data /tmp/sales-dashboard-m64/config
cp config/employees.example.json /tmp/sales-dashboard-m64/config/employees.json
```

4. Start the isolated dashboard and receiver:

```bash
cd /Users/shaeshanibm/Documents/sales_dashboard_manager
SALES_DASHBOARD_DATA_DIR=/tmp/sales-dashboard-m64/data \
SALES_DASHBOARD_CONFIG_DIR=/tmp/sales-dashboard-m64/config \
SALES_DASHBOARD_ALLOWED_ORIGINS=chrome-extension://<id> \
.venv/bin/streamlit run app.py
```

Open `http://127.0.0.1:8501` and keep the data source on **Browser extension**.

5. Open `http://127.0.0.1:8765/tests/fixtures/cadence/cadence_filters_simultaneous.html`. It is fictional and must show CAN BU, Cybersecurity, NQ through NQ+3. Open only local fixture pages; do not navigate to IBM Sales Cloud.

6. Open the installed extension popup, click **Verify configuration**, then click **Pair local receiver**. In the dashboard sidebar **Extension pairing** panel, confirm and approve the pending request.

7. Return to the popup and verify every readiness row. Normal production **Start collection** remains gated and must not collect live pages.

8. The automated M6.4 utility is the synthetic execution path. It uses the real background fixture-message route when Chrome exposes the extension popup API. If browser popup testing is unavailable, use the documented limitation and run:

```bash
.venv/bin/python scripts/verify_m5_5_acceptance.py
```

9. Review the isolated accepted snapshot at `/tmp/sales-dashboard-m64/data/synthetic_received.json`; production remains at `/tmp/sales-dashboard-m64/data/opportunities.json` and must stay absent. Switch the dashboard source and confirm the employee A/B/C/D/E scopes only with accepted isolated synthetic payloads.

10. Cancellation: use **Stop collection** in the popup. A cancelled/partial/interrupted run must remain incomplete and must not replace a valid snapshot.

11. Failed authentication: revoke paired credentials in the dashboard or send a wrong `X-Receiver-Token`; the receiver must return `401 unauthorized` and preserve the last valid snapshot.

12. Invalid scope: wrong market, wrong offering, missing quarters, wrong origin, malformed payload, or oversized payload must be rejected. Verify no synthetic data appears in `opportunities.json`.

13. Clear local test data:

```bash
rm -f /tmp/sales-dashboard-m64/data/synthetic_received.json \
      /tmp/sales-dashboard-m64/data/opportunities.json \
      /tmp/sales-dashboard-m64/data/.receiver_pairings.json
```

Remove `/tmp/sales-dashboard-m64` when the manual session is complete.

## M6.3 collector execution status

M6.3 wires the existing M5.3R Cadence orchestrator and M5.4R payload/popup modules into a trusted background execution layer. It is still production-gated. The normal popup **Start collection** action is blocked unless and until a future separately approved live-selector stage replaces the execution gate. It never navigates live Cadence, Opportunity, Team, or Product pages in this stage.

Synthetic fixture execution is available only through the isolated trusted fixture message path used by tests. It requires explicit synthetic scope, exact fictional origin, matching pairing/configuration, exact fictional filters, and verified NQ through NQ+3 observations. Complete fixture runs submit one complete synthetic schema 3.0 payload to `127.0.0.1:8502/data`; cancelled, partial, failed, or interrupted runs do not submit or overwrite a valid production snapshot. Duplicate retry bodies preserve the same collection ID so the receiver remains idempotent.

The dashboard continues to consume accepted schema 3.0 payloads with six employee views, Opportunity Team membership, Entire Team deduplication, existing financial semantics, product classification, partial indicators, and scoped reporting. The Collection scope table displays source, requested/observed filters, period mappings, scope completeness, and collection timestamp.

## Known limitations
- Live ISC selector calibration, authorized production collection, and reconciliation against actual ISC records remain pending approved final acceptance. No live pilot session is currently scheduled, and no production evidence is claimed.
- M6.5 live selector calibration and pilot testing are deferred pending explicit authorization. M6.4 and the sanitized structural review use synthetic/offline evidence only.
- Exact live Cadence controls, period mapping, Opportunity Team navigation and completeness signals, and Products fields remain unverified. Production collection and submission remain gated; this verification did not change the gate.
- Installed-popup browser messaging could not be exercised by the current Chrome/CDP environment. `verify_m6_4_acceptance.py` reported unavailable; only its independently labeled fixture fallback and the focused Node-to-real-receiver test passed.
- Official quota attainment requires verified credited sales, which are not collected.
- Unconverted non-CAD amounts are excluded and flagged.
- Exported-report interactivity is verified through node parity tests and headless rendering, not scripted browser clicks.
- Financial totals have been verified only against hand-calculated synthetic fixtures; nothing has been reconciled with actual ISC records, so production financial accuracy is unverified.
- Measured performance covers local analytics and reporting on synthetic data (up to 5,000 opportunities, one machine); browser chart rendering and live ISC collection speed were not measured.
- Real employee names appear in committed documentation and tests (see the M7.5 security finding in `MILESTONE_7_HANDOFF.md`).

**Milestone 7 status:** M7.1–M7.5 are complete offline (regression and edge cases, failure handling and recovery, performance and consistency, Associate Partner usability, final integration and acceptance). Nothing is committed. Live acceptance is a separate, not-yet-started stage (proposed as Milestone 8): explicit authorization, live selector calibration, a supervised pilot, reconciliation against actual ISC records, and separate approval before production collection can be activated. Production collection stays gated until then. See `MILESTONE_7_HANDOFF.md` for the exact results, limitations and the deferred live-acceptance requirements.

## Milestone 5 plan and integration requirements
M5.1R scope correction and opportunity membership migration (done) -> M5.2R Opportunity Team extraction (done offline) -> M5.3R Cadence navigation, filters and collection orchestration (done offline) -> M5.4R popup, local configuration, progress and schema adapter (done; production gated) -> M5.5R offline end-to-end acceptance (complete offline; live collection remains gated).

M5.3R verification commands:

```bash
.venv/bin/python -m pytest -q tests/test_cadence_collection.py tests/test_cadence_fixtures.py
.venv/bin/python tests/cadence_fixture_builder.py
node --check extension/cadence_collect.js
```

The extension payload adapter emits schema 3.0 (`opportunities`, `products`, `opportunity_memberships`, and `metadata.cadence_scope`) compatible with the Python models. It retains relative `collection_periods`; membership records must use `source: "opportunity_team"`; the dashboard re-derives employee matches locally. Requested and observed filters remain separate, and Python derives verification. The adapter is tested through an isolated loopback receiver and parser; the production receiver is not contacted.

### Test the popup locally
1. Open `chrome://extensions` (or `edge://extensions`), enable Developer mode, choose **Load unpacked**, and select this repository's `extension/` folder.
2. Open the extension popup and import `config/employees.example.json`. This file contains fictional employees and is suitable for local UI checks. For an authorized local setup, import the gitignored `config/employees.json`; the extension stores the imported config in that browser profile's local extension storage.
3. Use **Verify configuration** on a non-production page to observe the not-ready state. Required filters are only read; the extension does not alter Cadence filters.
4. Choose **Start collection** to verify the production gate message, then close and reopen the popup to confirm the status remains visible. **Stop collection** always marks the run incomplete.
5. The popup cannot collect or send data in M5.4R. Do not connect it to IBM Sales Cloud as part of these local checks.

The manifest grants `activeTab`, `scripting`, and `storage`, with host access limited to `http://127.0.0.1:8502/*`. Salesforce/Force host permissions, cookies, tokens, session IDs, and credentials are not requested. Fixture pages remain in the Python/Chrome test harness and are not production extension permissions.

M5.4R verification on 2026-12-18: **483 passed, 0 failed, 0 skipped**; `verify_metrics.py`: **ALL CHECKS PASSED**; `verify_dashboard.py`: **ALL 93 CONSISTENCY CHECKS PASSED**. The configured local employee file loaded as 5 employees with 5 unique identifiers.

M5.5R adds a reproducible offline acceptance command that uses fictional headless-Chrome Cadence/Opportunity Team fixtures and an isolated loopback receiver. It verifies the A-E acceptance figures, repeated-quarter deduplication, schema 3.0 parsing, five employee/team scopes and `PARTIAL` completion. It does not use the static sample generator or write `data/opportunities.json`.

```bash
.venv/bin/python scripts/verify_m5_5_acceptance.py
.venv/bin/python -m pytest -q tests/test_m5_5_acceptance.py
```

M5.5R status on 2026-12-18: the acceptance utility passed in this workspace in fully executed local headless-Chrome mode. The same pure orchestration and DOM fallback behavior is covered by mocked Node/fixture tests; neither mode opened IBM Sales Cloud or verified real selectors.

```bash
.venv/bin/python -m compileall -q app.py dashboard scripts tests
.venv/bin/python -m pytest -q
.venv/bin/python -m pytest -q tests/test_extension_popup.py tests/test_cadence_collection.py tests/test_cadence_fixtures.py
.venv/bin/python scripts/verify_metrics.py
.venv/bin/python scripts/verify_dashboard.py
for f in extension/*.js tests/js/*.js; do node --check "$f"; done
node -e "JSON.parse(require('fs').readFileSync('extension/manifest.json', 'utf8'))"
```
