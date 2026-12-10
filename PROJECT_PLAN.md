# Sales Dashboard Manager – Project Plan

Enhanced IBM Sales Cloud manager dashboard for Dhruva Suthar. Work is done in incremental milestones inside this workspace only.

## Constraints (apply to every milestone)

- No Salesforce APIs, credentials, tokens or session IDs.
- No external hosting; everything binds to `127.0.0.1`.
- No unauthorized data collection; development and tests use synthetic data only.
- No persistent startup agents (the original `com.salesdashboard.plist` is kept as an **unused, uninstalled** template).
- Actual employee and target configurations remain local and excluded from Git (`.gitignore`). Committed examples use fictional data.

## Milestone 1 – Establish the baseline application (COMPLETED)

Completed work:

- Extracted original baseline source from `sales_dashboard_share_prompt.md` into the workspace (`app.py`, `report_template.html`, `requirements.txt`, `extension/*`, `com.salesdashboard.plist`).
- Python 3.14.5 virtual environment at `.venv`.
- Installed dependencies: `streamlit`, `pandas`, `plotly`, `numpy`, `openpyxl` (`requirements.txt`) and `pytest` (`requirements-dev.txt`).
- Disabled Salesforce API functionality in `app.py`: removed the "Salesforce API" source option, login/token/password inputs, `SOQL`, `load_salesforce()`, the `os` import, and the `simple-salesforce` requirement.
- Configured local-only Streamlit runtime (`.streamlit/config.toml` on `127.0.0.1:8501`).
- Baseline tests in `tests/test_baseline.py` (6 passing tests).

## Milestone 2 – Employee Configuration and Account Membership Data Models (COMPLETED)

Completed work:

- **Centralized Employee Configuration**: Created `config/employees.example.json` with fictional data and `config/targets.example.json` with null defaults. Local `config/employees.json` created and excluded via `.gitignore`.
- **Name Normalization & Matching Module (`dashboard/membership.py`)**:
  - Implemented `normalize_name()` with Unicode NFKD decomposition, diacritical mark removal, case folding, and whitespace normalization.
  - Implemented `EmployeeMatcher` with exact normalized full-name matching, alias support, duplicate ID checks, and configuration conflict detection. Rejects ambiguous first-name-only or partial matches.
- **Data Models & Verification States (`dashboard/models.py`)**:
  - `MembershipVerificationStatus` Enum with full verification state coverage (`VERIFIED_MATCHED`, `VERIFIED_NO_MATCH`, `VERIFIED_EMPTY`, `ACCESS_DENIED`, `TIMEOUT`, `PARSING_ERROR`, `UNVERIFIED`, `LEGACY_UNAVAILABLE`) and helper properties.
  - `Employee`, `AccountMembership`, `Opportunity`, `ProductLine`, `CollectionMetadata`, and `TargetConfig` dataclasses.
  - `TargetConfig` validates non-negative quotas/targets, supports independent annual/quarterly targets and coverage multipliers, and provides safe division helpers.
- **Employee Opportunity Association & Deduplication (`dashboard/association.py`)**:
  - `associate_opportunities()` links opportunities to Account Team members by Salesforce account ID.
  - `deduplicate_opportunities()` deduplicates by Salesforce opportunity ID (`opportunity_id`), preserves many-to-many employee associations and product splits, and flags conflicting amounts or account IDs.
  - `deduplicate_accounts()` deduplicates by account record ID, distinguishing different accounts that share identical display names.
  - `filter_by_employee()` and `filter_entire_team()` for individual and deduplicated team views.
- **Configuration & Payload Parsing (`dashboard/config.py`)**:
  - `load_employee_config()` and `load_target_config()` loaders with validation.
  - `parse_payload()` safely handling legacy v1 payloads (marked `LEGACY_UNAVAILABLE`, unassigned) and versioned v2 payloads.
- **Automated Test Suite**:
  - 34 passing tests across `tests/test_baseline.py`, `tests/test_membership.py`, `tests/test_models.py`, `tests/test_association.py`, and `tests/test_config.py`.
  - Programmatically validated deterministic $1.75M deduplication test case (Emp A: $1.5M, Emp B: $1.25M, Entire Team: $1.75M).

## Milestone 3 – Synthetic Data and Sales Calculation Engine (COMPLETED)

Completed work:

- **Deterministic Synthetic Data Generator (`dashboard/sample_data.py`)**:
  - Deterministic generation using a fixed random seed (`seed=42`).
  - Generates 125 fictional opportunities across 28 fictional accounts, 5 employees, and 206 product lines.
  - Multi-year generation (2027 plan year across Q1–Q4, plus 2026/2028 and missing close dates).
  - Complete scenario coverage: Scenario A (single employee), Scenario B (shared memberships), Scenario C (unrelated accounts), Scenario D (unverified error states), Scenario E (duplicate IDs and conflicts), Scenario F (duplicate account names with distinct IDs), Scenario G (multi-currency: CAD, USD converted, EUR unconverted), Scenario H (missing targets), Scenario I (failed/empty product extractions), and Scenario J (empty employee view fixture).
  - Versioned v2 payload exporter (`to_payload_dict()`) with persistent `SAMPLE DATA` indicators.
- **Financial Calculation Engine (`dashboard/metrics.py`)**:
  - Independent, presentation-agnostic calculation architecture.
  - Opportunity stage normalization with explicit mappings (`Open`, `Closed Won`, `Closed Lost`, `Unknown`) and qualified stage rules.
  - Currency normalization supporting CAD conversion verification and exclusion of unconverted amounts.
  - Core financial metrics: open pipeline, qualified pipeline, closed-won opportunity value, closed-lost opportunity value, weighted pipeline with probability tracking, win rate, average opportunity value, unique account count, and target gaps.
  - Quota attainment and coverage: pipeline coverage multiplier, pipeline target attainment, official quota attainment (requires verified credited sales; returns unavailable when unverified), and associated closed-won proxy.
  - Independent Security and OEM product calculations supporting overlaps and reconciliation diagnostics without opportunity amount multiplication.
  - Quarterly and annual performance aggregation and exact reconciliation.
  - Team comparison engine calculating all 5 individual views and the deduplicated Entire Team view.
  - Structured data quality reporting (`DataQualityReport`).
- **Developer Verification Utility (`scripts/verify_metrics.py`)**:
  - Command-line tool verifying synthetic data generation, hand-calculated deterministic fixtures, team comparison table, quarterly metrics, and data quality diagnostics.
- **Automated Test Suite**:
  - 72 passing tests across unit, integration, baseline, and deterministic validation suites.
  - Independently verified all 7 hand-calculated deterministic fixtures (Fixtures 1–7).

## Milestone 4 – Manager Dashboard Views & Interactive Presentation (IMPLEMENTED – ready for manual acceptance and commit)

Status (verified from the workspace and by executed tests; see "Actual test results" below).

| Requirement | Status | Where |
|---|---|---|
| Six mutually exclusive views (manager "My View", 4 employees, Entire Team), manager default, persistence across reruns | Done, tested | `app.py`, `dashboard/viewmodel.py` (`view_options`, `default_view_id`), `tests/test_app_ui.py` |
| Entire Team deduplicated (never a sum of employees) | Done, tested | `dashboard/association.py`, `viewmodel.scope_for_view`, `scripts/verify_dashboard.py` check [3] |
| Dashboard uses the validated M3 engine (no duplicate maths) | Done, tested | `dashboard/viewmodel.py` -> `dashboard/metrics.py` |
| Open / qualified / weighted pipeline, closed-won, counts, targets, attainment, coverage, gaps, annual + quarterly | Done, tested | `viewmodel.build_kpis`, `quarterly_rows` |
| Official quota only with verified credited sales; associated closed-won shown as a labelled proxy | Done, tested | `viewmodel.official_quota_text` / `proxy_text` |
| Missing target vs unavailable amount vs verified zero distinguishable | Done, tested | `KPI.status`, `fmt_*`, "N/A" vs `$0` |
| Employee comparison table, Entire Team included, row click selects the view | Done, tested | `viewmodel.comparison_rows` |
| Per-employee and Entire Team target editor (explicit save, validation, isolated files) | Done, tested | `dashboard/target_editor.py`, `config.save_target_config` |
| Quarter / account / stage / owner filters (reset, pruned on view change) | Done, tested | `viewmodel.AnalyticalFilters` |
| Security vs Total amount basis; editable Security / OEM classification | Done, tested | `dashboard/classification.py` |
| Plan to Make Plan, opportunity table + subtotals | Done, tested | `viewmodel.plan_to_make_plan`, `table_subtotals` |
| Data-quality and collection-completeness indicators | Done, tested | `viewmodel.collection_status`, `quality_rows` |
| Production empty / setup / legacy-payload states (no synthetic values) | Done, tested | `dashboard/datasets.py`, `tests/test_datasets.py` |
| Standalone interactive HTML export (employee scope, deduplicated team scope, escaped scraped text, offline) | Done, tested incl. real headless Chrome | `dashboard/report.py`, `report_template.html`, `dashboard/report_core.js` |
| Python == JavaScript financial semantics | Done, tested with node | `tests/test_js_parity.py`, `tests/js/parity_runner.js` |
| Sample / production isolation (separate target + classification files, persistent SAMPLE DATA label) | Done, tested | `dashboard/paths.py`, `dashboard/datasets.py` |
| Live Account Team extraction | **Not in scope – Milestone 5** | `extension/` unchanged |

Key design points:

- **Calculation architecture**: `dashboard/metrics.py` (M3 engine, single source of truth) -> `dashboard/viewmodel.py` (pure, Streamlit-free adapter: formatting, filters, KPIs, tables) -> `app.py` (layout only). Reports embed `dashboard/report_core.js`, a JavaScript port of the same semantics that is proven equal to Python by `tests/test_js_parity.py`. No expected values are hard-coded in the dashboard.
- **Selection**: the selected view lives in `st.session_state["view_id"]`; changing filters/basis/year does not reset it; switching views performs no extraction or network call.
- **Targets**: stored per entity and plan year in `config/targets.json` (production) or `data/sample_targets.json` (sample); both gitignored. An unset target is `None` (shown "N/A"), never `0`.
- **Report export scope**: an employee export contains only that employee's opportunities/targets; Entire Team export is deduplicated, requires confirmation and carries a confidentiality warning. Reports have no external references.
- **Test infrastructure**: `tests/conftest.py` redirects data/config directories (`SALES_DASHBOARD_DATA_DIR`, `SALES_DASHBOARD_CONFIG_DIR`) to temp folders so tests never touch real files; `tests/minifix.py` is a small hand-calculated fixture.

Actual test results (executed at the end of Milestone 4):

- `python -m compileall app.py dashboard scripts tests`: OK.
- `pytest`: **237 passed, 0 failed, 0 skipped** (Python 3.14.5, node v26.5.0, Google Chrome present).
  - Streamlit AppTest UI: 35; view-model: 74; targets: 22; report/export: 14 (incl. 2 headless-Chrome renders of the exported HTML); JS parity (node): 6; datasets: 13; M1-M3 suites: 73.
- `python scripts/verify_metrics.py`: ALL CHECKS PASSED (7 deterministic fixtures; Entire Team FY2027 Total: 83 opps, 21 accounts, open $71,482,800, qualified $57,144,800, closed-won $22,584,600, target $40,000,000, attainment 178.7%; quarterly open Q1 $18,419,200 / Q2 $23,789,600 / Q3 $19,147,000 / Q4 $10,127,000 – identical to the M3 baseline).
- `python scripts/verify_dashboard.py`: ALL 93 CONSISTENCY CHECKS PASSED (view-model vs engine, annual vs quarters for 12 view/basis combos, deduplication, table subtotals, report rows, 84 JS-vs-Python cases).

Known limitations / not done in Milestone 4:

- Production data requires Milestone 5 (v2 payload with Account Team). Until then a legacy extension payload loads but shows "membership unavailable" and assigns nothing by owner.
- Official quota attainment is unavailable until verified credited sales exist (Account Team membership is not sales credit).
- Non-CAD amounts without a configured conversion are excluded and flagged, not converted.
- Interactive behaviour of the exported report is verified by headless render and node parity tests, not by scripted browser clicks; Streamlit AppTest does not execute the embedded JavaScript.
- Manual visual acceptance (README checklist) has not been performed by the maintainer yet.

## Milestone 5 – Account Team extraction via the visible browser UI (NEXT)

- Update the browser extension to extract Account Team membership from the visible IBM Sales Cloud interface (navigation: Sales → Opportunities → All Opportunities → Account Name → Related List Quick Links → Account Team).
- Post versioned v2 payload to local receiver on `127.0.0.1:8502`.
- Harden local receiver (payload validation, origin restrictions).
- Integration requirements from M4: the payload must be the v2 shape parsed by `dashboard/config.parse_payload` (`schema_version` "2.0" with `opportunities`, `products`, `account_memberships`, `metadata`); the receiver must write `data/opportunities.json`; employee matching uses `dashboard/membership.EmployeeMatcher` against local `config/employees.json`; verified/unverified membership states must be preserved so the dashboard can show collection completeness. No other dashboard code should need to change.

## Milestone 6 – Polish and documentation

- Final documentation, full regression verification, manual acceptance.

## How to run

```bash
cd /Users/shaeshanibm/Documents/sales_dashboard_manager
.venv/bin/streamlit run app.py          # http://127.0.0.1:8501
.venv/bin/python -m pytest -q           # Run full automated test suite (237 tests)
.venv/bin/python scripts/verify_metrics.py
.venv/bin/python scripts/verify_dashboard.py
```
