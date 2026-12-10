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
├── extension/                  # Chrome/Edge extension (Account Team extraction = Milestone 5)
└── tests/                      # Automated test suite (237 tests; tests/js/parity_runner.js for node)
```

## Key Modules and Concepts

### 1. Account Team Membership Inclusion
Inclusion in manager and employee views is determined by **Account Team membership**, not Opportunity Owner alone.
- An opportunity belongs to an Account (by Salesforce `account_id`).
- When the Account Team is verified, the opportunity inherits the matched configured employee IDs.
- Opportunities on verified accounts with no configured employees are excluded from individual views.
- Unverified accounts (`UNVERIFIED`, `TIMEOUT`, `ACCESS_DENIED`, `PARSING_ERROR`, `LEGACY_UNAVAILABLE`) are distinguished from verified empty / no-match accounts.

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
Given opportunities with shared account memberships:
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
- **Official Quota Attainment (%)**: `Verified Credited Sales / Sales Quota * 100`. Returns `None` (unavailable) when credited sales is unverified, because Account Team membership alone does not establish official sales credit.
- **Associated Closed-Won Proxy (%)**: `Associated Closed-Won Value / Sales Quota * 100` (clearly identified as an associated-sales proxy).
- **Security & OEM Calculations**: Product classifications are independent and may overlap. Product line amounts are extracted and joined by stable IDs without duplicating opportunity amounts.
- **Quarterly & Annual Performance**: Opportunities are assigned to quarters (Q1-Q4) by close date; quarterly and annual totals reconcile exactly.

### 6. Synthetic Data Generator (`dashboard/sample_data.py`)
- **Seed Determinism**: Fixed seed (`seed=42`) generates identical records and financial results.
- **Scale**: 125 fictional opportunities, 28 accounts, 5 employees, 206 product lines.
- **Scenarios A–J**: Covers single employee associations, shared memberships, unrelated accounts, unverified access error states, duplicate and conflicting IDs, duplicate account names, multi-currency (CAD, USD converted, EUR unconverted), missing targets, incomplete product extractions, and empty employee views.
- **Sample Isolation**: Persistent `SAMPLE DATA` banner and metadata tags prevent synthetic data from mixing with production data.

### 7. Milestone 4 – Manager Dashboard

**Status:** implemented and verified by automated tests; awaiting manual acceptance (checklist below).

**Employee views.** The sidebar/selector offers six mutually exclusive views: the manager's "My View", the four team members and Entire Team. Names come from the local `config/employees.json` in production and from fictional fixtures in sample mode. The manager view is the default; the selection persists across reruns, filter/basis/year changes, and switching never triggers extraction or network access. Entire Team is the deduplicated union of opportunities (shared opportunities are counted once). Clicking a row in the comparison table also selects that view.

**Financial architecture.** `dashboard/metrics.py` (validated Milestone 3 engine) -> `dashboard/viewmodel.py` (formatting, filtering, tables; no calculations of its own) -> `app.py` (layout only). Nothing is hard-coded. Shown: open, qualified and weighted pipeline, associated closed-won, opportunity/account counts, pipeline target, attainment, coverage, target gap, annual and quarterly performance. Official quota attainment appears only when verified credited sales exist; otherwise it is "unavailable" and an associated closed-won proxy is labelled as such. "N/A" (no target / unavailable amount) is always distinct from a verified `$0`.

**Dashboard sections.** Financial overview, quarterly performance, team comparison, target configuration, sales analytics (quarter / account / stage / owner filters, charts), Plan to Make Plan, opportunity table with subtotals, Security/OEM classification editor, data quality & collection completeness, report export. Amount basis: *Total opportunity* or *Security only*.

**Targets.** Edit per employee and for Entire Team, per plan year, in the "Target configuration" expander; nothing is saved until you press Save, and invalid values are rejected. Production targets go to `config/targets.json`, sample targets to `data/sample_targets.json` ("Reset sample data to baseline" removes only sample overrides). An unset target is `N/A`, never zero.

**Sample vs production.** Exactly two sources: *Browser extension* (default, production) and *Sample data*. Sample mode is deterministic (seed 42), always carries a SAMPLE DATA banner, and uses separate target/classification files. Production mode never falls back to sample or example data: with no employee configuration it shows a setup message; with no payload it shows an empty waiting state with no values; a legacy (v1) extension payload loads but states that Account Team membership is unavailable and does not assign by owner.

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
Open `http://127.0.0.1:8501`. Choose **Sample data** in the sidebar to explore with fictional data; **Browser extension** is the production source (empty until Milestone 5 delivers Account Team data).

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

## Known limitations
- Live Account Team extraction is not implemented (Milestone 5); production views stay empty/"membership unavailable" until then.
- Official quota attainment requires verified credited sales, which are not collected.
- Unconverted non-CAD amounts are excluded and flagged.
- Exported-report interactivity is verified through node parity tests and headless rendering, not scripted browser clicks.

## Milestone 5 integration requirements
The extension must post a v2 payload (`schema_version` "2.0": `opportunities`, `products`, `account_memberships`, `metadata`) to the local receiver, which writes `data/opportunities.json`. Matching uses `dashboard/membership.EmployeeMatcher`; verification states must be preserved. The dashboard needs no other changes.
