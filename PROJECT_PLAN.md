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
  - `Employee`, `AccountMembership` (removed in M5.1R, replaced by `OpportunityMembership`), `Opportunity`, `ProductLine`, `CollectionMetadata`, and `TargetConfig` dataclasses.
  - `TargetConfig` validates non-negative quotas/targets, supports independent annual/quarterly targets and coverage multipliers, and provides safe division helpers.
- **Employee Opportunity Association & Deduplication (`dashboard/association.py`)**:
  - `associate_opportunities()` linked opportunities to Account Team members by Salesforce account ID (**removed in M5.1R**; membership is now opportunity-level).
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
| Live collection (superseded Account Team plan → Opportunity Team) | **Not in scope – Milestone 5** | `extension/` unchanged |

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

- Production data requires Milestone 5 (schema 3.0 payload with Opportunity Team membership; originally planned as Account Team). Until then a legacy extension payload loads but shows "membership unavailable" and assigns nothing by owner.
- Official quota attainment is unavailable until verified credited sales exist (Opportunity Team membership is not sales credit).
- Non-CAD amounts without a configured conversion are excluded and flagged, not converted.
- Interactive behaviour of the exported report is verified by headless render and node parity tests, not by scripted browser clicks; Streamlit AppTest does not execute the embedded JavaScript.
- Manual visual acceptance (README checklist) has not been performed by the maintainer yet.

## Milestone 5 – Cadence collection with verified Opportunity Team membership (IN PROGRESS)

**Scope correction (authoritative from M5.1R).** Dhruva Suthar clarified the production workflow. The earlier plan (All Opportunities -> Account Name -> Account Team) is **superseded and must not be implemented**:

1. Open IBM Sales Cloud and navigate to **IBM Consulting Cadence** from the ISC main page.
2. Select the quarters **NQ, NQ+1, NQ+2, NQ+3** (a rolling future window; NQ is never hard-coded to a calendar quarter).
3. Set **IBM Cons Market = CAN BU** and **Offering Market = Cybersecurity**; apply and read the opportunity table.
4. Open each relevant opportunity through its Opportunity hyperlink -> **Opportunity Team**.
5. Determine whether Dhruva or any of her four direct reports is a member of that opportunity's team.
6. Keep verified matching opportunities, collect product details, send the membership-aware dataset to the local dashboard.

Membership is authoritative **only** from each opportunity's own Opportunity Team. It is never inferred from Account Team, Opportunity Owner alone, account ownership, or other opportunities of the same account.

**Exact Cadence selectors, filter controls, URLs and the Opportunity Team page behaviour are NOT known and remain pending approved live validation.** Nothing in this repository claims a verified selector.

Sub-milestones:

- **M5.1R – Scope correction and opportunity membership migration (IMPLEMENTED – not committed).** Details below.
- **M5.2R – Opportunity Team extraction (COMPLETE OFFLINE).** Offline-fixture-first extractor for the Opportunity Team page; emits `opportunity_memberships`; live selectors remain unverified.
- **M5.3R – Cadence navigation, filters and collection orchestration (COMPLETE OFFLINE).** Configurable link/filter observation, requested-versus-observed verification, rolling-quarter plans, opportunity-ID deduplication, Team orchestration and product gating are implemented through `extension/cadence_collect.js`; production selectors and popup wiring remain gated.
- **M5.4R – Extension popup, configuration, progress and payload adapter (COMPLETE; production gated).** Popup and read-only preflight, local employee configuration import, persisted count-only progress, schema 3.0 adapter and isolated receiver/parser tests. No production collection or POST; receiver hardening and selector approval remain prerequisites.
- **M5.5R – Offline end-to-end testing (COMPLETE OFFLINE).** Reproducible browser-fixture-to-payload-to-dashboard acceptance is implemented with an isolated receiver; live IBM collection remains gated.

(Milestone 5.1 – improved opportunity/account hyperlink extraction – was completed earlier and is retained; its All-Opportunities list reader still produces opportunity rows but, on its own, yields UNVERIFIED membership.)

### M5.1R – what changed

- **Model:** `AccountMembership` removed. Added `OpportunityMembership` (opportunity record ID, raw member names, matched employee IDs, verification status, extraction timestamp, source `opportunity_team`, optional member roles), `AccountRecord` (metadata only), `QuarterPeriod`, `ScopeVerificationStatus` and `CadenceCollectionScope`. `Opportunity` gained `membership_source`, `membership_extracted_at`, `team_roles`, `collection_periods`. Existing verification states are kept, now meaning *opportunity-level* verification.
- **Payload schema 3.0** (`PAYLOAD_SCHEMA_VERSION`): `opportunity_memberships` replaces `account_memberships`; `metadata.cadence_scope` carries requested filters, observed filters, periods and completeness. Schemas 1.0 / 2.0 / unknown are **legacy**: every opportunity is `LEGACY_UNAVAILABLE`, account-level membership is ignored and the dashboard shows "membership unavailable" until a fresh opportunity-level collection arrives.
- **Local re-verification:** `parse_payload` re-derives matches from `raw_member_names` with `EmployeeMatcher`; claimed IDs/statuses in a payload are never trusted; a wrong membership source never verifies.
- **Filtering:** `filter_by_employee` / `filter_entire_team` use verified opportunity-level membership only. Entire Team is the deduplicated union; shared opportunities are counted once. Accounts remain metadata for filters, reports and distinct counts.
- **Scope model:** requested vs observed filters are separate; `verification_status` is derived (never claimed); relative quarters are normalized (`NQ`, `NQ+1`..); period actual labels/dates are kept when visible and flagged `mapping_verified=False` otherwise; no IBM fiscal calendar is invented. Plan-year / calendar-quarter annual reporting is unchanged.
- **Dashboard/report:** Opportunity Team terminology everywhere; production empty-state describes the Cadence plan and the pending validation; collection-scope table in *Data quality*; report metadata `collectionScope`; the Cybersecurity offering filter is explicitly *not* the Security-only product amount basis; a Cadence collection is labelled a rolling-quarter pipeline snapshot, not a complete annual performance dataset.
- **Extension:** `toPayloadV2` -> `toPayload` emitting schema 3.0 with empty `opportunity_memberships` (rows are UNVERIFIED until M5.2R). No scraping logic was added.
- **Synthetic data:** membership is generated per opportunity by an independent RNG stream, so amounts/stages/dates/products are **unchanged** (125 opportunities, 28 accounts, 206 product lines). Includes accounts with differently-staffed opportunities, shared teams, no-configured-employee teams, unverified teams (all error states), owners who are not on the team, opportunities in overlapping Cadence periods, and a rolling window spanning 2027-2028 (labelled "synthetic", mapping unverified).
- **Required regression fixture:** `generate_membership_regression_fixture()` / `tests/test_opportunity_membership.py` (one account, five opportunities A-E): Employee A 2 / $1,500,000; Employee B 2 / $1,250,000; Entire Team 3 / $1,750,000, one account; D excluded; E unresolved and excluded; completeness PARTIAL. A guard test proves these assertions fail under account inheritance.

**Revised deterministic synthetic baseline (FY2027, Total basis, seed 42).** The M4 figures were produced by account-inherited membership and are superseded; they changed only because membership changed:

| View | Opps | Accounts | Open | Qualified | Closed-won | Target |
|---|---:|---:|---:|---:|---:|---:|
| Jordan Miller (manager) | 15 | 7 | $24,760,720 | $18,807,720 | $0 | $10,000,000 |
| Taylor Vance | 19 | 8 | $15,365,280 | $13,091,280 | $3,604,150 | $8,000,000 |
| Morgan Reed | 27 | 11 | $20,524,000 | $10,717,000 | $10,054,450 | $8,000,000 |
| Sam Casey | 18 | 9 | $13,284,000 | $9,029,000 | $3,981,150 | $8,000,000 |
| Riley Harper | 16 | 7 | $11,062,000 | $7,903,000 | $4,994,150 | not configured |
| Entire Team | 69 | 21 | $58,031,600 | $43,693,600 | $18,613,600 | $40,000,000 |

Entire Team quarterly open: Q1 $15,173,000 / Q2 $20,723,600 / Q3 $14,332,000 / Q4 $7,803,000. Sum of individual open $84,996,000 vs deduplicated team $58,031,600 (overlap $26,964,400). The 7 hand-calculated fixtures in `verify_metrics.py` are unchanged.

Old tests whose expectations legitimately changed (business requirement change, not weakened): hard-coded sample figures in `test_viewmodel.py`, `test_app_ui.py`, `test_report.py`, `test_targets.py`, `test_datasets.py`, `scripts/verify_dashboard.py`; Scenario A-D/F tests in `test_sample_data.py` (account-level -> opportunity-level); the v2 account-inheritance test in `test_config.py`; `toPayloadV2`/"2.0" assertions in `test_extension_extraction.py`; the half-up rounding parity test (the old 246.465% tie no longer exists in the sample, so a deterministic tie 15,365,280 / 54,400,000 = 28.245% is constructed instead); `unverified_opportunities` 20 -> 27 (opportunity-level error states).

Outstanding assumptions / pending live validation: Cadence page structure, filter control behaviour, quarter-to-fiscal-period mapping, Opportunity Team page layout and member display names (all unknown); whether Opportunity Team roles/credit metadata exist (modelled as optional); the local receiver is not yet hardened (M5.4R).

## Milestone 5.4R – Popup and payload integration (COMPLETE OFFLINE; PRODUCTION GATED)

- The popup shows Cadence page readiness, required/observed IBM Cons Market, Offering Market and NQ–NQ+3 filters, local employee config status/count, Opportunity Team source, collection stage, count-only progress, and completion/error status.
- Employee config is imported from the existing JSON configuration and validated with the extension's existing employee matcher. It is stored only in local browser extension storage; no competing checked-in config/schema is introduced.
- Verify is read-only. No filter automation or Cadence navigation is performed. The Start action reports the explicit gate; background code does not scrape, navigate, or POST. Stop marks the run incomplete. Progress values contain counts/status only and persist in `chrome.storage.local` across popup reopen.
- The payload adapter reuses `SFOppExtract.toPayload`, emits schema 3.0 and Cadence metadata, preserves relative opportunity periods, excludes non-Opportunity-Team membership, and cannot mark partial/interrupted work completed. The Python parser re-derives employee matches.
- The extension no longer requests Salesforce/Force host permissions. It uses `activeTab`, `scripting`, `storage`, and the exact loopback receiver host. No cookies, Salesforce tokens, session IDs, or credentials are requested.
- The existing receiver in `app.py` remains unhardened and unchanged. Production collection/POST is gated pending Milestone 6 security hardening, approved selectors, and explicit approval. No IBM Sales Cloud connection or production storage write is part of M5.4R.
- Verification: `tests/test_extension_popup.py` uses fictional employee data, schema parsing, and an isolated loopback test receiver; no synthetic records are written to production storage.
- Actual verification (2026-12-18): **483 passed, 0 failed, 0 skipped**; metric verification passed; **93 dashboard consistency checks passed**; Python compileall, all extension/test JavaScript syntax checks, and manifest JSON parsing passed. The local employee loader reported five employees and five unique identifiers.

## Milestone 5.5R – offline end-to-end acceptance (COMPLETED OFFLINE)

- Cadence filter verification, opportunity extraction, opportunity-ID deduplication, Opportunity Team extraction, employee matching, product extraction/gating, schema 3.0 payload, Python parsing, isolated loopback receiving and dashboard/financial assertions are connected in `scripts/verify_m5_5_acceptance.py`.
- The utility ran fictional fixtures in headless Chrome and reports browser-executed versus mocked fallback explicitly.
- The deterministic A-E acceptance totals pass without static sample-data substitution.
- Repeated Opportunity A across NQ and NQ+1 remains unique for financial totals.
- M5.5R verification: utility passed; complete suite and remaining verifiers will be recorded in `MILESTONE_5_HANDOFF.md`.
- Live Cadence URLs/selectors, approved live navigation, official credited sales and secure receiver integration are unresolved; Milestone 6 is not started.

## Milestone 6 – Polish and documentation

- Final documentation, full regression verification, manual acceptance.

## How to run

```bash
cd /Users/shaeshanibm/Documents/sales_dashboard_manager
.venv/bin/streamlit run app.py          # http://127.0.0.1:8501
.venv/bin/python -m pytest -q           # Run full automated test suite (see MILESTONE_5_HANDOFF.md for the current count)
.venv/bin/python scripts/verify_metrics.py
.venv/bin/python scripts/verify_dashboard.py
```
