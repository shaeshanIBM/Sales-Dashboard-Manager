# IBM Sales Cloud Manager Dashboard

A local manager sales dashboard for **Dhruva Suthar** and the sales team (Christian Couture, Steve Drennan, Serge Mélone, Himanshu Sawhney).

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
│   ├── config.py               # Configuration loaders & v1/v2 payload parser
│   ├── metrics.py              # Financial calculation engine & data quality diagnostics
│   ├── sample_data.py          # Deterministic synthetic data generator (Scenarios A-J)
│   ├── datasets.py             # Source loading (production / sample), empty & setup states
│   ├── viewmodel.py            # Streamlit-free adapter: views, filters, KPIs, tables (uses metrics.py)
│   ├── target_editor.py        # Target form validation / persistence helpers
│   ├── classification.py       # Security / OEM product classification storage
│   ├── paths.py                # Separate sample and production storage locations
│   ├── report.py               # Scoped, deduplicated HTML report builder
│   └── report_core.js          # JavaScript port of the calculation semantics used inside exported reports
├── scripts/
│   ├── verify_metrics.py       # Milestone 3 calculation verification CLI
│   └── verify_dashboard.py     # Milestone 4 dashboard/report/JS consistency verification CLI
├── extension/                  # Chrome/Edge extension (Opportunity Team extraction + Cadence orchestration = Milestone 5.2R–5.4R)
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
- Rejection of partial or first-name-only matches (e.g. `Christian` will not match `Christian Couture`).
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

**Sample vs production.** Exactly two sources: *Browser extension* (default, production) and *Sample data*. Sample mode is deterministic (seed 42), always carries a SAMPLE DATA banner, and uses separate target/classification files. Production mode never falls back to sample or example data: with no employee configuration it shows a setup message; with no payload it shows an empty waiting state with no values; a legacy (v1/v2) extension payload loads but states that Opportunity Team membership is unavailable and does not assign by owner or account.

**HTML export.** "Report export" builds a standalone interactive HTML file (bundled Plotly, no network references). Employee exports embed only that employee's opportunities and targets; the Entire Team export is deduplicated, needs explicit confirmation and carries a confidentiality warning. Scraped text is JSON-escaped and HTML-escaped at render time. The report's JavaScript (`dashboard/report_core.js`) is verified to equal the Python engine.

**Dashboard data location.** Production payload `data/opportunities.json`, employees `config/employees.json`, targets `config/targets.json`; all are gitignored.

## Testing and Verification

```bash
cd /Users/shaeshanibm/Documents/sales_dashboard_manager
.venv/bin/python -m compileall -q app.py dashboard scripts tests   # syntax
.venv/bin/python -m pytest -q                                       # full suite
.venv/bin/python scripts/verify_metrics.py                          # M3 engine verification
.venv/bin/python scripts/verify_dashboard.py                        # M4 dashboard/report/JS consistency
```

Actual results at the end of Milestone 4: **237 passed, 0 failed, 0 skipped** (35 Streamlit AppTest, 74 view-model, 22 targets, 14 report/export including 2 headless-Chrome renders of exported HTML, 6 node JavaScript parity, 13 datasets, 73 Milestone 1-3). `verify_metrics.py`: all checks passed. `verify_dashboard.py`: 93 consistency checks passed (including 84 Python-vs-JavaScript cases). Node.js is required for the JS parity tests and Chrome/Chromium for the two headless render tests (they skip, with a reason, if unavailable). Streamlit AppTest does not execute the exported report's JavaScript; that is covered by the node parity tests and headless render.

## Launching the dashboard

```bash
cd /Users/shaeshanibm/Documents/sales_dashboard_manager
.venv/bin/streamlit run app.py
```
Open `http://127.0.0.1:8501`. Choose **Sample data** in the sidebar to explore with fictional data; **Browser extension** is the production source (empty until Milestone 5 delivers verified Opportunity Team data).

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

## Known limitations
- M5.4R adds the extension popup, local employee-config import, read-only filter verification, persisted count-only progress, and a schema 3.0 payload adapter. Start remains gated: no collection, navigation, or receiver POST occurs until Cadence selectors are approved and Milestone 6 receiver hardening is complete. Exact Cadence selectors and Opportunity Team page behaviour remain **unverified**.
- The existing `app.py` receiver still writes directly to production storage and is not hardened. The extension cannot reach it in this milestone; receiver security work and approval are required before collection is enabled.
- Official quota attainment requires verified credited sales, which are not collected.
- Unconverted non-CAD amounts are excluded and flagged.
- Exported-report interactivity is verified through node parity tests and headless rendering, not scripted browser clicks.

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
