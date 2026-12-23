# Sales Dashboard Manager – Project Plan

Enhanced IBM Sales Cloud manager dashboard for a sales manager and four direct reports. Work is done in incremental milestones inside this workspace only.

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

**Scope correction (authoritative from M5.1R).** The product owner (the sales manager) clarified the production workflow. The earlier plan (All Opportunities -> Account Name -> Account Team) is **superseded and must not be implemented**:

1. Open IBM Sales Cloud and navigate to **IBM Consulting Cadence** from the ISC main page.
2. Select the quarters **NQ, NQ+1, NQ+2, NQ+3** (a rolling future window; NQ is never hard-coded to a calendar quarter).
3. Set **IBM Cons Market = CAN BU** and **Offering Market = Cybersecurity**; apply and read the opportunity table.
4. Open each relevant opportunity through its Opportunity hyperlink -> **Opportunity Team**.
5. Determine whether the manager or any of the four direct reports is a member of that opportunity's team.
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

Outstanding assumptions / pending live validation at the M5.1R handoff: Cadence page structure, filter control behaviour, quarter-to-fiscal-period mapping, Opportunity Team page layout and member display names (all unknown); whether Opportunity Team roles/credit metadata exist (modelled as optional). The receiver was not yet hardened at that point; M6.1 subsequently implemented its security controls offline.

## Milestone 5.4R – Popup and payload integration (COMPLETE OFFLINE; PRODUCTION GATED)

- The popup shows Cadence page readiness, required/observed IBM Cons Market, Offering Market and NQ–NQ+3 filters, local employee config status/count, Opportunity Team source, collection stage, count-only progress, and completion/error status.
- Employee config is imported from the existing JSON configuration and validated with the extension's existing employee matcher. It is stored only in local browser extension storage; no competing checked-in config/schema is introduced.
- Verify is read-only. No filter automation or Cadence navigation is performed. The Start action reports the explicit gate; background code does not scrape, navigate, or POST. Stop marks the run incomplete. Progress values contain counts/status only and persist in `chrome.storage.local` across popup reopen.
- The payload adapter reuses `SFOppExtract.toPayload`, emits schema 3.0 and Cadence metadata, preserves relative opportunity periods, excludes non-Opportunity-Team membership, and cannot mark partial/interrupted work completed. The Python parser re-derives employee matches.
- The extension no longer requests Salesforce/Force host permissions. It uses `activeTab`, `scripting`, `storage`, and the exact loopback receiver host. No cookies, Salesforce tokens, session IDs, or credentials are requested.
- At M5.4R completion, the receiver had not yet been hardened; M6.1 subsequently implemented receiver security. Production collection/POST remains gated pending approved selectors and explicit activation. No IBM Sales Cloud connection or production storage write was part of M5.4R.
- Verification: `tests/test_extension_popup.py` uses fictional employee data, schema parsing, and an isolated loopback test receiver; no synthetic records are written to production storage.
- Actual verification (2026-12-18): **483 passed, 0 failed, 0 skipped**; metric verification passed; **93 dashboard consistency checks passed**; Python compileall, all extension/test JavaScript syntax checks, and manifest JSON parsing passed. The local employee loader reported five employees and five unique identifiers.

## Milestone 5.5R – offline end-to-end acceptance (COMPLETED OFFLINE)

- Cadence filter verification, opportunity extraction, opportunity-ID deduplication, Opportunity Team extraction, employee matching, product extraction/gating, schema 3.0 payload, Python parsing, isolated loopback receiving and dashboard/financial assertions are connected in `scripts/verify_m5_5_acceptance.py`.
- The utility ran fictional fixtures in headless Chrome and reports browser-executed versus mocked fallback explicitly.
- The deterministic A-E acceptance totals pass without static sample-data substitution.
- Repeated Opportunity A across NQ and NQ+1 remains unique for financial totals.
- M5.5R verification: utility passed; complete suite and remaining verifiers will be recorded in `MILESTONE_5_HANDOFF.md`.
- At M5.5R close, Milestone 6 had not yet started. M6.1–M6.6 are now complete offline; live selector validation and approved final acceptance remain pending.

## Milestone 6 – Secure receiver and release readiness

### M6.1 – Secure local receiver, payload validation and persistence (IMPLEMENTED OFFLINE)

- Replaced the raw receiver with authenticated `127.0.0.1:8502/data`; exact Host validation, optional exact extension-origin allowlist, no wildcard CORS, bounded JSON requests, method/route restrictions, and no request-body or authentication logging.
- Receiver secret is generated locally, stored separately from sales data with restricted permissions where supported, and revocable from the production sidebar. The extension's production submission remains gated.
- Schema 3.0 payloads are validated against the existing parser/models and local employee matcher. The gate checks verified Cadence scope and all four requested quarters, unique stable IDs, membership evidence/configured IDs, products, currencies and financial values, complete collection status, duplicate conflicts, and replay identity.
- Valid payloads are minimized and atomically persisted with restricted permissions. Synthetic and production snapshots are separate. Failed or partial requests never replace the last valid snapshot. A confirmed **Clear local sales data** action removes production payloads and legacy receiver exports only.
- Added offline receiver tests using fictional records and temporary storage. Complete regression results and any residual findings are recorded in `MILESTONE_6_HANDOFF.md`.

M6.1 verification (2026-12-18): **510 passed** in the complete pytest suite; receiver-focused tests **25 passed**; `verify_m5_5_acceptance.py` passed in headless Chrome; `verify_metrics.py` passed all fixtures; `verify_dashboard.py` passed all **93 consistency checks**; Python compilation, JavaScript syntax, manifest JSON, and `git diff --check` passed.

### M6.2 – Pairing and configuration (COMPLETED OFFLINE)

- Added explicit extension pairing with expiring challenges, one-time credential delivery, revocation, exact origin checks, and employee-configuration fingerprinting. The extension receives only employee matching data; targets and classifications remain local.
- Production start remains blocked even when preliminary readiness checks pass.

### M6.3 – Trusted fixture execution (COMPLETED OFFLINE; PRODUCTION GATED)

- Added the trusted background execution boundary around existing Cadence orchestration. Fixture runs require explicit synthetic scope, pairing, matching configuration, and verified filters; partial, stopped, or interrupted runs do not submit.
- Production navigation and collection are unconditionally disabled pending approved live selector validation and separate activation approval.

### M6.4 – Synthetic offline acceptance (COMPLETE; INSTALLED-POPUP ATTEMPT UNAVAILABLE)

- M6.4 is strictly synthetic offline acceptance using fictional fixtures, temporary storage, and an isolated loopback receiver. It is not live selector calibration or production acceptance.
- `scripts/verify_m6_4_acceptance.py` attempted the installed MV3 extension route. Chrome exposed the service worker but CDP could not load the popup with `chrome.runtime`; the utility reported **INSTALLED EXTENSION: UNAVAILABLE** and did not claim browser-message success. **Do not connect to IBM Sales Cloud** for M6.4 checks.
- Its separate M5.5 fixture fallback passed in headless Chrome. This is not installed-popup evidence.

### M6.5 – Sanitized structural review (OFFLINE COMPLETE; LIVE CALIBRATION AND PILOT DEFERRED)

- Compared sanitized user observations with fictional Cadence and Opportunity Team fixtures. No production selectors or readiness gates were changed based on those fixtures.
- Live ISC selector calibration and pilot testing are deferred pending explicit authorization. Authorized production collection and reconciliation against actual records remain pending approved final acceptance; no live pilot is currently scheduled.

### M6.6 – Final secure integration verification (COMPLETED OFFLINE)

- Fixed a schema boundary defect: synthetic fixture payload rows now carry the marker required by strict receiver validation.
- Added an integration test that runs the existing fixture collector with a real temporary pairing credential and the real loopback receiver, verifies schema-3 validation and `synthetic_received.json` persistence while `opportunities.json` remains absent, then renders the same snapshot with Streamlit AppTest.
- The same-account fixture passes: Employee A **2 / $1,500,000**, Employee B **2 / $1,250,000**, Entire Team **3 unique / $1,750,000**. Existing financial calculations and employee views are unchanged.
- Actual verification on 2026-12-19: full pytest **524 passed, 0 failed, 0 skipped**; receiver and extension-popup focused suites **41 passed**; metrics verifier passed all seven fixtures; dashboard verifier passed all **93** consistency checks; M5.5 headless-Chrome offline acceptance passed. M6.4 installed popup remains unavailable as noted above.
- No production readiness gate was removed. No live ISC access, production collection, commit, push, or Milestone 7 work was performed.

## Milestone 7 – Regression, hardening and acceptance (COMPLETED OFFLINE)

### M7.1 – Comprehensive regression and edge-case testing (COMPLETED OFFLINE)

- Added three deterministic, fictional suites (236 tests) with shared builders in `tests/m7_support.py`: `test_m7_employee_association.py` (employee association), `test_m7_cadence_scope.py` (cadence scope) and `test_m7_financial_edge_cases.py` (financial calculations). No ISC connection; no production collection gate was modified.
- Rule enforced: unavailable information is never treated as zero, and a verified empty result (schema 3.0, completed, verified and complete scope, zero opportunities) is distinguished from a missing, unreadable, legacy, partial, failed, or scope-unverified dataset.
- Defects found by the new tests and fixed (details in `MILESTONE_7_HANDOFF.md`): missing opportunity/product amounts were stored as 0; probability `0` became missing; a missing currency defaulted to CAD and non-CAD product lines defaulted to a CAD amount; an unconverted Security line was silently ignored; payloads without cadence-scope metadata were labelled "complete"; Security/OEM KPIs said "complete" despite unclassified product lines; a product line repeated by several quarter snapshots was counted twice.
- The same-account fixture is preserved: Employee A **2 / $1,500,000**, Employee B **2 / $1,250,000**, Entire Team **3 unique / $1,750,000**, completeness PARTIAL.
- Verification on 2026-12-20: full pytest **760 passed, 0 failed, 0 skipped** (524 prior + 236 new); metrics verifier passed all seven fixtures; dashboard verifier passed all **93** consistency checks; M5.5 offline acceptance passed; M6.4 installed popup remains unavailable. compileall, `node --check`, manifest parse and `git diff --check` are clean.
- Not committed at the end of M7.1.

### M7.2 – Failure handling, data integrity and recovery (COMPLETED OFFLINE)

- Receiver (`dashboard/receiver.py`): authenticated submission outcomes are recorded in a sanitized `data/receiver_status.json`; storage failures return 503 `storage_unavailable` (validation rejections stay 422); stale (older-than-stored) submissions are rejected; replay metadata is capped at 50; an expired pending pairing is rejected; an unreadable pairing store fails closed (503 `receiver_unavailable`) with a confirm-guarded reset; `pairing_summary()` exposes counts only. `clear_local_sales_data()` also removes the production status record (returned count unchanged).
- Dashboard: "Last successful collection" timestamp and completeness badge, a separate "Latest refresh failed" warning, a stale-snapshot notice (older than 24 h, missing timestamp, or employee configuration changed), a generic corrupt-snapshot message, sanitized sidebar errors (receiver start failure, pairing store, clear/rotate actions). Production mode never substitutes sample data. A failed product extraction now makes the collection partial.
- Extension: only network errors and 5xx are retried (cap 2, never 4xx); reasons are limited to controlled codes (`receiver_unreachable`, `receiver_unauthorized`, …).
- Added `tests/test_m7_failure_recovery.py` (88 tests); one existing assertion in `tests/test_receiver.py` changed from 422 to 503 for an interrupted write. No production collection gate, authentication, validation, or storage safeguard was relaxed.
- Verification on 2026-12-20: full pytest **848 passed, 0 failed, 0 skipped** (760 + 88); metrics verifier passed all seven fixtures; dashboard verifier passed all **93** checks; M5.5 offline acceptance passed (same-account fixture $1,500,000 / $1,250,000 / $1,750,000 preserved); M6.4 INSTALLED EXTENSION: UNAVAILABLE (unchanged); compileall, `node --check`, manifest parse and `git diff --check` are clean.
- Not committed. M7.3 was not started.
- **Recovery session (2026-12-20):** after an interrupted session, the M7.2 implementation was re-verified from the working tree (848 passed before any change) and the remaining small items were completed: extension pairing failures now return controlled codes with fixed messages (`extension/background.js`), the classification-editor product total no longer counts unavailable lines as `$0`, the duplicate-conflict message says "unavailable" instead of `$None`, and an unreadable employee configuration no longer shows operating-system text. +10 tests. Final verification: pytest **858 passed, 0 failed, 0 skipped**; metrics verifier passed; dashboard verifier **93** checks passed; M5.5 acceptance passed; M6.4 installed popup still UNAVAILABLE. Do not run the verifier scripts concurrently with pytest (fixed port 8502). Details in `MILESTONE_7_HANDOFF.md`.
### M7.3 – Dashboard performance and financial consistency (COMPLETED OFFLINE)

- Scope: local analytics and reporting only (no live ISC, no collection permission or production safeguard change). All benchmarks/tests use locally generated deterministic fictional datasets of ~100 / 500 / 1,000 / 5,000 opportunities (6 employees, overlapping membership, shared accounts, product lines, duplicate rows).
- Measured (before any change) load, dedup, employee view, Entire Team, financial aggregation, view-model preparation and report generation: all roughly linear (e.g. 5,000 opportunities: load ≈ 0.2 s, one employee view ≈ 75 ms, team report payload ≈ 33 ms). Bottlenecks fixed: the snapshot was re-read, re-parsed and recalculated on **every Streamlit rerun**; `viewmodel.filter_options` was quadratic in the number of accounts (16,000 accounts: 2,546 ms → 7.8 ms); the prepared-report "Download" offer did not notice a replaced snapshot, new targets or a changed classification.
- Changes: content-keyed production dataset cache `load_dataset_cached` with a derived-value memo (invalidated by any change to snapshot, employee configuration, targets, classification or plan year; sample data never cached; time-dependent refresh-failure/stale notices recomputed on every hit); `filter_options` made linear; `parse_close_date_quarter` memoised; report signature now includes a dataset content digest. Financial semantics unchanged.
- Measured result at 5,000 opportunities (real Streamlit runs, before → after): employee toggle 496 → 114 ms, revisit 549 → 105 ms, sort change 441 → 107 ms; cold load/first run unchanged within noise. Small sizes change by tens of milliseconds, partly within noise. Timings are machine-dependent; no thresholds are guaranteed.
- Added `tests/test_m7_performance.py` (54 tests: Entire Team dedup union, quarterly/annual reconciliation, tables vs cards, report scope, amount basis, sample/production isolation, cache invalidation, AppTest toggles), `tests/m7_perf_support.py`, `scripts/benchmark_m7_3.py`.
- Verification on 2026-12-21: full pytest **912 passed, 0 failed, 0 skipped** (858 + 54); metrics verifier passed; dashboard verifier **93** checks passed; M5.5 acceptance passed; M6.4 installed popup still UNAVAILABLE; compileall, `node --check` and `git diff --check` clean. Details, before/after tables and limitations in `MILESTONE_7_HANDOFF.md`. Not committed.

### M7.4 – Associate Partner Dashboard Usability and Presentation (COMPLETED OFFLINE)

- **Audience Workflow Enhancements**: Streamlined manager workflow for Associate Partner usage:
  1. Default manager view (`Jordan Miller — My View`) on load with clear role badge and scope context.
  2. Enhanced employee selector visibility and selected-state clarity with explicit confirmation that view switching filters local records based on Opportunity Team membership (no account impersonation or access grant).
  3. Clear distinction between **Pipeline Target Attainment** (open pipeline vs pipeline target), **Official Sales Quota Attainment** (verified credited sales vs sales quota; unavailable without credited sales), and **Associated Closed-Won ÷ Annual Sales Quota** (explicitly labeled as a proxy indicator, not sales credit).
  4. Header metadata displaying view name, plan year, data source, collection timestamp, completeness badge, data freshness badge (`Fresh <24h` / `Stale >24h`), and an explicit scope distinction notice separating the **4-quarter rolling Cadence collection window (NQ–NQ+3)** from the **calendar FY reporting scope**.
  5. Responsive refresh button with instant confirmation flash feedback.
  6. Financial overview with structured, readable KPI layout (Pipeline Volume & Revenue in row 1, Targets & Attainment in row 2, Secondary metrics in an expander).
  7. Entire Team comparison with prominent pipeline overlap callout (individual sum vs deduplicated team vs overlap difference), clear deduplication explanation, sorting controls, and row selection navigation.
  8. Quarterly performance charts and tables with clear currency formatting, quarterly target display, and annual-to-quarterly reconciliation verification.
  9. Opportunity tables and analytical filters with active filter indicators, reset action, formatted currency columns, optional column selector, and reconciled subtotals bar.
  10. Polished empty states, partial collection warnings, and scoped report export (Selected Employee vs Entire Team with confidentiality acknowledgement).
  11. Responsive presentation tailored for standard laptop screens (1366x768 to 1920x1080) with clean typography, contrast, and layout.
- Added `tests/test_m7_usability.py` (17 tests covering roles, freshness badges, refresh feedback, team overlap metrics, terminology distinctions, empty states, target summaries, and report authorization).
- Verification on 2026-12-21: full pytest **929 passed, 0 failed, 0 skipped**; metrics verifier passed; dashboard verifier passed all **93** consistency checks; M5.5 offline acceptance passed; compileall, `node --check` and `git diff --check` clean. Not committed.

### M7.5 – Final offline integration and acceptance verification (COMPLETED OFFLINE)

- Added the consolidated runner `scripts/verify_m7_5_acceptance.py`. It executes, sequentially and with explicit **PASS / FAIL / SKIPPED / WARN** reporting: compileall, `node --check`, manifest least-privilege assertion, `git diff --check`, the complete pytest suite (counted from a JUnit file), the financial (`verify_metrics.py`), dashboard-consistency (`verify_dashboard.py`), M5 (`verify_m5_5_acceptance.py`) and M6 (`verify_m6_4_acceptance.py`) verifiers, 12 direct business-acceptance assertions, traceability of 10 business areas to executed tests, a repository security/confidentiality scan, the M7.3 benchmark, and a check that real `data/`/`config/` files and Git `HEAD` are unchanged. Exit status is non-zero only when something FAILED; skips and warnings are always listed.
- **Final result (2026-12-22): 51 passed, 0 failed, 1 skipped, 1 warning.** pytest **929 passed, 0 failed, 0 skipped** (253 s); `verify_metrics.py` all seven fixtures passed; `verify_dashboard.py` all **93** checks passed; M5.5 acceptance passed in headless Chrome (A $1,500,000 / B $1,250,000 / Entire Team $1,750,000 preserved). **Skipped:** M6.4 installed-extension execution is UNAVAILABLE in this environment (its labelled fixture fallback passed). **Warning:** real employee names appear in committed documentation and tests (organisational names only; owner decision required).
- Business acceptance confirmed on fictional fixtures: six views; Opportunity Team association; shared-opportunity deduplication; four-quarter Cadence scope with CAN BU and Cybersecurity; annual/quarterly reconciliation; configurable targets with honest missing/zero handling; official quota unavailable without verified credited sales; product-level (Security) amounts; scoped reports; completeness diagnostics; loopback-only authenticated receiver; separation of synthetic and production data.
- Security/confidentiality review of the 148 committable files found no credentials, tokens, session ids, production opportunity data, confidential HTML captures or local snapshots; manifest least privilege and the production collection gate are unchanged.
- Measured (synthetic, one machine, no thresholds): at 5,000 opportunities a cold load ≈ 0.27 s and an employee-view toggle ≈ 0.17 s with the cached dataset (≈ 0.03 s and ≈ 0.08 s at 1,000).
- One intermittent failure was observed in an earlier full run (`test_m64_utility_reports_browser_limitation_or_browser_execution`: the Node runner exited silently). It did not recur in 3 isolated runs or 2 full runs; `verify_m6_4_acceptance.py` now reports such a run as UNAVAILABLE instead of crashing. Details in `MILESTONE_7_HANDOFF.md`.
- **This is offline acceptance on synthetic fixtures only.** It is not evidence of ISC compatibility or of production financial accuracy. Not committed. Milestone 8 has not been started.

## Milestone 8 – Installation, Deployment Preparation & Authorized Live Acceptance (M8.1–M8.6 COMPLETED OFFLINE; ONE OPEN BLOCKER; LIVE ACCEPTANCE OUTSTANDING)

### M8.1 – Installation and Deployment Preparation (COMPLETED OFFLINE)

- **Supported Environment**:
  - Python: Python >= 3.10 (3.10, 3.11, 3.12, 3.13, 3.14 supported; developed and verified on Python 3.14.5).
  - Operating System: macOS Darwin (Apple Silicon arm64 / Intel x86_64) verified as primary development and runtime platform. Non-macOS POSIX environments are documented as unverified for browser extension loading.
  - Browser: Google Chrome or Microsoft Edge (Chromium-based, Manifest V3 unpacked extension support).
  - Network: Strictly local loopback ports (127.0.0.1:8501 for dashboard, 127.0.0.1:8502 for authenticated receiver).
- **Automated Installation Script (`install.sh`)**:
  - Unprivileged execution check: explicitly refuses execution with root/`sudo` to adhere to enterprise device policies.
  - Prerequisite detection: verifies Python 3.10+, `venv` module, platform architecture, port availability, and Chromium browser.
  - Virtual environment creation / reuse: creates `.venv` or reuses an existing healthy virtual environment.
  - Runtime vs Development dependency separation: installs `requirements.txt` by default; installs `requirements-dev.txt` (`pytest`) only when `--dev` is specified.
  - Idempotent and non-destructive filesystem preparation: creates `data/`, `config/`, `.streamlit/` with restricted permissions; initializes `config/employees.json` from example template only if absent, strictly preserving existing local employee and target configurations without overwriting.
  - Validation: executes `scripts/verify_install.py` to confirm module imports, directory permissions, Streamlit loopback configuration, and `.gitignore` coverage.
  - Synthetic smoke test: executes `scripts/smoke_test.py` when `--smoke-test` is requested.
  - Clear failure messages: provides actionable remediation steps for missing prerequisites or configuration issues.
- **Environment & Installation Verifier (`scripts/verify_install.py`)**:
  - Standalone verification utility with 32 checks across prerequisites, runtime/dev dependencies, core module imports, directory permissions, configuration templates, Streamlit loopback binding, `.gitignore` protections, port availability, and Chromium browser presence. Supports `--dev`, `--json`, and `--quiet`.
- **Synthetic Offline Smoke Test (`scripts/smoke_test.py`)**:
  - Standalone deterministic smoke test verifying: (1) synthetic data generation (seed 42), (2) view-model 6-view resolution, (3) financial calculation engine & deduplication, (4) self-contained HTML report builder (Plotly bundle, 0 external network dependencies), (5) loopback receiver authentication gate (ephemeral port), and (6) data isolation (zero production file writes). Supports `--json` and `--quiet`.
- **Automated Test Suite (`tests/test_installation.py`)**:
  - 15 new automated tests covering verifier checks, outdated Python detection, privilege checks, missing dependency detection, smoke test execution and isolation, shell installer syntax and CLI options (`--help`, `--check-only`), requirements separation, config preservation, `.gitignore` protections, and Streamlit loopback settings.
  - Full pytest suite expanded to **944 passed, 0 failed, 0 skipped**.
- **Deferred Live Acceptance**:
  - Live ISC selector calibration, live pilot testing, and manager acceptance testing remain pending explicit authorization. Production collection remains gated.

### M8.2 – Simplified Application Launcher (COMPLETED OFFLINE)

- **Application Launcher Core (`scripts/launcher.py`)**:
  - Automatically resolves and uses the project Python environment (`.venv/bin/python` default, `--python`, `--venv`, or active interpreter).
  - Verifies runtime prerequisites (Python >= 3.10, unprivileged execution, required packages `streamlit`, `pandas`, `plotly`, `numpy`, and essential directory structure) before starting.
  - Enforces strict local loopback binding (`127.0.0.1:8501` for Streamlit dashboard, `127.0.0.1:8502` for authenticated receiver). Never exposes either service to the local network or internet.
  - Detects port conflicts on ports 8501 and 8502 without terminating unrelated processes.
  - Prevents starting duplicate application instances by querying application health and checking the PID file (`data/.dashboard.pid`).
  - Polls Streamlit readiness endpoint (`http://127.0.0.1:8501/_stcore/health`) and opens the dashboard URL in the user's browser once ready (unless `--no-browser` is specified).
  - Reports early process crashes, timeout failures, and configuration errors with clear, actionable remediation.
  - Supports clean shutdown procedures: interactive `SIGINT` (Ctrl+C) handling and programmatic shutdown via `--stop`.
  - Strictly preserves existing employee configurations (`config/employees.json`), targets, classifications, and locally stored sales data without overwriting.
- **Convenient Shell Wrapper (`launch.sh`)**:
  - Portable POSIX/bash script forwarding flags and options to `scripts/launcher.py`.
  - Supports `--no-browser`, `--stop`, `--status`, `--background` (`-b`), `--check-only`, `--allowed-origins`, `--port`, `--quiet`, and `--help`.
- **macOS Double-Click Launcher (`Launch Sales Dashboard.command`)**:
  - Standard macOS launch file with execution permissions (`chmod +x`).
  - Automatically resolves workspace directory (`cd "$(dirname "$0")"`), starts `./launch.sh`, and keeps Terminal open with diagnostic instructions on startup errors.
  - Requires standard unprivileged user execution; adheres to enterprise workstation policies.
- **Automated Test Suite (`tests/test_launcher.py`)**:
  - 21 automated tests covering prerequisite validation, privilege checks, outdated Python detection, dependency checks, port conflict detection, unrelated process preservation, duplicate instance avoidance, PID file lifecycle, readiness polling, premature exit reporting, CLI flags, shell launcher syntax, macOS `.command` file safety, loopback address enforcement, and data preservation.
  - Full automated pytest suite expanded to **965 passed, 0 failed, 0 skipped**.

### M8.3 – Manager Configuration and Onboarding (COMPLETED OFFLINE)

- **Manager Onboarding & Configuration Module (`dashboard/onboarding.py`)**:
  - Implements comprehensive validation, status reporting, template generation, backup, and restoration across all 10 implementation areas:
    1. **Manager identity configuration**: Validates manager object in `config/employees.json`, display name, employee ID, role (`manager`), and aliases.
    2. **Direct-report configuration**: Validates 4 direct reports (names are configured locally in `config/employees.json`; documentation uses fictional examples such as `Jordan Taylor`, `Morgan Lee`, `Casey Smith`, `Sam Patel`) for standard 5 configured individuals + 1 deduplicated Entire Team view.
    3. **Pipeline target and quota configuration**: Multi-year quota and pipeline target validation in `config/targets.json`; enforces strict distinction between Pipeline Target Attainment and Official Quota Attainment (requires verified credited sales; returns unavailable otherwise).
    4. **Fiscal-year reporting configuration**: Multi-year plan allocation and reporting scope (default FY2027, close dates Jan 1 – Dec 31).
    5. **Product classification configuration**: Independent Security (Yes/No) and OEM (Yes/No) classification management in `data/security_products.json`.
    6. **Approved browser extension installation**: Unpacked Manifest V3 extension in `extension/` with least-privilege permissions.
    7. **Existing local receiver pairing**: Loopback receiver pairing workflow (`127.0.0.1:8502`) with secret key and pairings store validation.
    8. **Configuration validation**: In-depth JSON schema, cross-employee name conflict detection via `EmployeeMatcher`, duplicate identifier checks, numeric constraint verification, and filesystem permission checks.
    9. **Configuration backup and restoration**: Creates permission-restricted (0600 file, 0700 dir), timestamped JSON backup archives in `config/backups/`, lists available backups, and provides safe restoration with automatic pre-restore safety backups.
    10. **Safe handling of missing or invalid configuration**: Graceful degradation to setup-required / not-configured states without crashes, OS path leakage, or synthetic data substitution in production mode.
- **Dedicated CLI Onboarding Utility (`scripts/onboarding.py`)**:
  - Command-line tool supporting `--status` (default 10-area report), `--validate` (detailed configuration validation), `--backup [NAME]`, `--restore PATH`, `--list-backups`, `--init-template` (idempotent; `--manager-name` / `--direct-report` supply real names locally, otherwise fictional placeholders), `--guide` (step-by-step onboarding walkthrough), `--json`, and `--quiet`.
- **M8.3 Cleanup — Entire Team Target Calculation Transparency and Responsive UI Formatting**:
  - **Team Target Calculation Modes**: Supports two explicitly identified team target calculation modes:
    1. `independent` ("Independently configured team target"): directly uses the independently configured team quota and pipeline targets.
    2. `aggregated` ("Sum of applicable individual targets"): dynamically sums applicable individual member targets.
  - **Configurable Manager Inclusion**: In aggregated mode, allows explicitly configuring whether the manager's target is included (`include_manager=True`) or direct reports only (`include_manager=False`, default).
  - **Missing Target Transparency & Safeguards**: If applicable individual targets are missing, displays the known subtotal with an incomplete target configuration warning. Never treats missing targets as zero and withholds unqualified attainment percentages (`N/A`) to prevent misleading inflated attainment figures.
  - **Deduplication and Quota Safeguards**: Strictly preserves opportunity-level deduplication independently of target aggregation and maintains official sales quota safeguards.
  - **Responsive Currency Formatting**: Corrected financial summary card styling (`white-space: nowrap; font-size: clamp(17px, 1.3vw, 22px); overflow: hidden; text-overflow: ellipsis;`) to prevent large currency amounts from splitting final digits across multiple lines on laptop displays.
- **Automated Test Suite**:
  - 12 onboarding tests (`tests/test_onboarding.py`) and 27 target tests (`tests/test_targets.py`) covering independent team targets, aggregated team targets, missing target subtotals, manager inclusion, report exports, and JS parity.
  - Full automated pytest suite expanded to **982 passed, 0 failed, 0 skipped** (984 after the M8.4 cleanup added two onboarding tests).


### M8.4 – User Documentation and Developer Handover (COMPLETED OFFLINE)

- **Handover package created under `docs/handover/`** (documentation only; no application code changed): `QUICK_START.md`, `USER_GUIDE.md`, `INSTALLATION_GUIDE.md`, `CONFIGURATION_GUIDE.md`, `TROUBLESHOOTING.md`, `ARCHITECTURE.md`, `SECURITY_AND_PRIVACY.md`, `TEST_EVIDENCE.md`, `ACCEPTANCE_CHECKLIST.md`, `KNOWN_LIMITATIONS.md`, `MANAGER_HANDOVER.md`.
- **User documentation** is written for a non-developer Associate Partner: prerequisites, startup/shutdown, manager and direct-report selectors (employee views are analytical filters, not account impersonation), Entire Team view, summary cards, quarterly performance, pipeline targets, opportunity and product breakdowns, report generation, data source indicators, freshness and completeness, meaning of unavailable figures, and troubleshooting. Examples are synthetic text mock-ups (`.gitignore` excludes image files, so no screenshots are committed).
- **Technical documentation** covers architecture and component responsibilities, data models, Opportunity Team-based membership, opportunity de-duplication, financial aggregation rules, local receiver authentication, local storage, sample/production separation, configuration files, verification and regression commands, and upgrade/maintenance procedures.
- **Verification re-run on 2026-12-23 after the M8.4 cleanup (macOS arm64, Python 3.14.5, Node v26.5.0, Chrome 159):** full pytest **984 passed, 0 failed, 0 skipped**; `verify_install.py --dev` 32/32; `smoke_test.py` 6/6; `verify_metrics.py` passed; `verify_dashboard.py` 93 checks passed; `verify_m5_5_acceptance.py` passed; `verify_m6_4_acceptance.py` direct/fallback checks passed with **installed extension UNAVAILABLE (not a pass)**; `verify_m7_5_acceptance.py` **52 passed, 0 failed, 1 skipped (VER-4), 0 warnings** (SEC-11 PASS). Cause of UNAVAILABLE: branded Chrome 159 ignores `--load-extension` (removed in Chrome 137), so the unpacked extension is never loaded; remaining requirement is Chrome for Testing/Chromium, a CDP `Extensions.loadUnpacked` harness, or a supervised manual *Load unpacked* run.
- **M8.4 cleanup (confidentiality and accuracy):**
  - *Finding A resolved:* `config/backups/` and other private runtime files (`config/*.bak`, `config/*.local.json`, receiver secret/pairings, launcher PID) added to `.gitignore`; `verify_install.py` GIT-1 enforces `config/backups/`. No sensitive file is tracked by Git; no user backup was touched.
  - *Finding B resolved in the working tree:* real names removed from `dashboard/onboarding.py` (fictional `TEMPLATE_*` constants), `dashboard/membership.py`, tests, README, this plan and the handoffs. `scripts/onboarding.py --init-template` accepts `--manager-name` / `--direct-report` so the manager and four direct reports are configured locally without editing source; existing configuration is never overwritten. SEC-11 now PASSES. **Real names remain in earlier Git commits** (organisational names only); history was not rewritten - owner decision.
  - *Onboarding guide corrected:* **Pair local receiver** (not "Request Pairing"); classification editor is the **Which products are Security / OEM?** expander on the main page (not the sidebar); pairing steps verified against `app.py` and `extension/popup.html`.
  - The M8.1 check count in this plan was corrected from 31 to 32.
- **Intended production functionality is not verified functionality.** The IBM Consulting Cadence scope (NQ, NQ+1, NQ+2, NQ+3; IBM Cons Market = CAN BU; Offering Market = Cybersecurity; Opportunity Team membership) is documented as intended. Only offline, synthetic-fixture behavior has been verified.
- **Still outstanding (not claimed as verified):** authorized live selector calibration, limited pilot testing, production financial validation, and the manager's acceptance. Production collection remains gated.
- Not committed. M8.4 and its cleanup were followed by M8.5 (below); the *live* acceptance that earlier versions of this plan called M8.5 has not been started.

### M8.5 – Clean Installation and Offline Release Acceptance (COMPLETED OFFLINE; ONE OPEN BLOCKER)

- **Method:** two isolated installs under `/tmp/m85` built only from the distributable file list (`git ls-files -co --exclude-standard`, 171 files; no `.venv`, `data/`, real employee config, secrets, snapshots, logs or browser profiles). install_A used the default Python 3.15.2; install_B used the documented Python 3.14.5. Development workspace digests (private files, tree, `git status`, `HEAD`) were recorded before and compared after. **macOS Darwin 25.6.0 arm64, Chrome 159.0.8154.113, Node v26.5.0 on one machine only; no other device, OS or browser was tested.** Full evidence: `docs/handover/TEST_EVIDENCE.md` section 10.
- **Verified (offline, synthetic):** fresh install, dependency install, directory creation and permissions (`data/`, `config/` `0700`; secret `0600`), start/readiness/shutdown, loopback-only receiver, synthetic onboarding (status, validate, template, backup, restore), all six views against the recorded baseline, financial consistency (0 mismatches), quarterly reconciliation, employee and Entire Team reports (offline, 0 network requests), missing-data and missing-config handling, six failed-refresh cases each leaving the snapshot unchanged, repeated install, rebuild of the venv, and a documented code-only upgrade that left all config/data byte-identical.
- **Regression:** development workspace **986 passed, 0 failed, 0 skipped**; `verify_m7_5_acceptance.py` **52 passed, 0 failed, 1 skipped (VER-4)**; `verify_install` 32/32; `smoke_test` 6/6; `verify_metrics` and `verify_dashboard` (93) pass; `verify_m5_5_acceptance` passes; `verify_m6_4_acceptance` installed-extension part still UNAVAILABLE in its own harness; benchmark completes. (In an unpacked copy without `.git`, M7.5's STA-4 and SEC-7 fail by design of the check; they pass in the checkout.)
- **Defects found and fixed:** F1 `--background` not detached; F2 premature "receiver active" message; F3 foreground Ctrl+C hang on Python 3.15.2; F4 employee-ID slugs derived from real names in two onboarding hints (SEC-11 extended to employee IDs). Two launcher tests added (23 total).
- **Confidentiality:** no real names, IDs, aliases, secrets or credentials in any new install. Git history still contains real names (owner decision).
- **OPEN BLOCKER (owner decision, not fixed):** the real extension (loaded in Chrome 159 via CDP `Extensions.loadUnpacked`) cannot pair because Chrome sends no `Origin` on its `GET` requests while the receiver rejects Origin-less `GET /identity` and `/config`. Protocol-level POST pairing/storage works; the production gate held. See `docs/handover/KNOWN_LIMITATIONS.md` L9.
- **Not tested:** real `sudo` refusal (mocked only), live storage-write failure, double-click `.command`, install without network, other devices/OS/browsers, the extension's own pair→verify→collect path.
- **Still outstanding (not claimed):** authorized live selector calibration, limited pilot testing, production financial validation, the manager's acceptance, and the live acceptance step. Production collection remains gated.
- Not committed. Work stops after M8.5.

### M8.6 – Final Offline Release Candidate and Handover Preparation (COMPLETED OFFLINE; ONE OPEN BLOCKER; NOT PRODUCTION VALIDATED)

- **Release candidate:** `1.0.0-rc1` (`VERSION`). `scripts/build_release.py build --with-wheelhouse` writes a deterministic `.tar.gz`, its `.sha256`, `RELEASE_MANIFEST.json` and `SHA256SUMS` under git-ignored `dist/`. The file list is `git ls-files -co --exclude-standard`; the build refuses virtual environments, `data/` and credential/secret files, real `config/*.json`, logs, browser profiles, caches and temporary files, and any local real employee name. Contents: source, extension source, `install.sh`/`launch.sh`/launcher, fictional examples, 14 handover documents, tests, exact runtime/dev lock files and a macOS arm64 / cp314 wheelhouse for offline installation.
- **Reproducibility:** `requirements.lock.txt` (34 runtime pins) and `requirements-dev.lock.txt` (5 pins). `install.sh` gained `--locked` and `--wheelhouse DIR` (offline, `--no-index`). `verify PATH [--installed] [--count-tests]` checks archive, manifest, hashes, exclusions, lock/wheel agreement, test-count and document consistency.
- **Tests:** 58 tests added in `tests/test_release.py` (986 -> **1044**). 11 of them need `.git` and skip in an unpacked package, so a package run is 1033 passed / 11 skipped by design. `verify_m7_5_acceptance.py` now skips its two git-only checks (STA-4, SEC-7) in a package instead of failing.
- **Verified (offline, synthetic):** development checkout 1044 passed, 0 failed, 0 skipped; `verify_m7_5` **52 passed, 0 failed, 1 skipped (VER-4), 0 warnings**; `verify_install` 32/32; `smoke_test` 6/6; `verify_metrics`; `verify_dashboard` (93); `verify_m5_5_acceptance`. Unpacked package with a dead proxy and `--no-index`: offline install, `pip freeze` equal to the locks, `pip check` clean, `verify . --installed` 22/22, launcher start/status/health/stop with no listener left behind. Evidence: `docs/handover/TEST_EVIDENCE.md` section 11.
- **Documents:** new `RELEASE_NOTES.md`, `DISTRIBUTION_MANIFEST.md`, `DEVELOPER_GUIDE.md`; updated `KNOWN_LIMITATIONS.md`, `INSTALLATION_GUIDE.md`, `TEST_EVIDENCE.md`, `MANAGER_HANDOVER.md`, `ACCEPTANCE_CHECKLIST.md`, `README.md`, `MILESTONE_8_HANDOFF.md` and this plan.
- **Unchanged by design:** `extension/`, the receiver, calculation and association code, and every security safeguard. `gateProduction()` still blocks live collection. L9 (no `Origin` on extension GET requests -> real pairing fails) is still open and needs an owner/security decision.
- **Not done / not claimed:** live ISC selector calibration, supervised pilot, production financial validation, the manager's acceptance, enterprise approvals (RELEASE_NOTES E1-E10, T1-T3), IBM approval of the extension, other devices/OS/browsers, Python versions other than 3.14. Git history still contains real names (owner decision).
- Not committed or pushed. Work stops after M8.6.

### M8.7 – Corrected Release Candidate `1.0.0-rc.2` and Assisted-Handover Materials (OFFLINE; NOT PRODUCTION VALIDATED)

- The M8.6 candidate above is recorded as `1.0.0-rc1`. Tag `v1.0.0-rc.1` (`5b73ee3`) predates the M8 files committed in `4a7507b` and is **not moved**; `VERSION` is now `1.0.0-rc.2`. See `docs/handover/RELEASE_NOTES.md` section 0.
- New: `docs/handover/ASSOCIATE_PARTNER_QUICK_START.html`/`.pdf` (one page), `docs/handover/DEVELOPER_ONBOARDING_CHECKLIST.md`; builder requires them. No application code changed. Evidence: `TEST_EVIDENCE.md` section 12.
- Not committed, pushed, published or distributed. Live ISC collection stays gated.

## How to run

```bash
cd /Users/shaeshanibm/Documents/sales_dashboard_manager

# 0. Release candidate (1.0.0-rc.2): build, verify, install offline
python3 scripts/build_release.py build --with-wheelhouse     # -> dist/ (archive, .sha256, manifest); run from a git checkout
python3 scripts/build_release.py verify dist/sales-dashboard-manager-1.0.0-rc.2.tar.gz
./install.sh --python python3.14 --wheelhouse wheelhouse --dev --smoke-test   # inside the unpacked package, no network
.venv/bin/python scripts/build_release.py verify . --installed --count-tests

# 1. Installation & Environment Verification
./install.sh                            # Standard local runtime installation
./install.sh --locked --dev             # Exact verified versions from requirements.lock.txt
./install.sh --dev --smoke-test         # Install dev tools and run synthetic smoke test
./install.sh --check-only --dev         # Validate environment without modifying files
.venv/bin/python scripts/verify_install.py --dev   # Standalone 32-point environment verification
.venv/bin/python scripts/smoke_test.py             # Standalone synthetic offline smoke test

# 2. Manager Onboarding & Configuration
.venv/bin/python scripts/onboarding.py             # Check 10-area onboarding readiness status
.venv/bin/python scripts/onboarding.py --validate  # Run detailed configuration validation
.venv/bin/python scripts/onboarding.py --guide     # Display step-by-step onboarding guide
.venv/bin/python scripts/onboarding.py --backup    # Create secure configuration backup archive
.venv/bin/python scripts/onboarding.py --list-backups # List available configuration backups
.venv/bin/python scripts/onboarding.py --init-template --manager-name "<Name>" --direct-report "<Name>" ...  # Create team configuration locally (never overwrites)

# 3. Simplified Dashboard Launch (Recommended)
./launch.sh                             # Start dashboard, wait for readiness, and open in browser
./launch.sh --no-browser                # Start dashboard without opening browser
./launch.sh --background                # Start in background
./launch.sh --status                    # Check running status of dashboard and ports
./launch.sh --stop                      # Gracefully stop running dashboard instance
./launch.sh --check-only                # Verify prerequisites and port status only

# macOS Double-Click Option (Finder)
# Double-click "Launch Sales Dashboard.command" in Finder to launch via Terminal.

# 4. Direct Streamlit Launch
.venv/bin/streamlit run app.py \
  --server.address 127.0.0.1 \
  --server.port 8501 \
  --server.headless true \
  --browser.gatherUsageStats false

# 5. Full Offline Test & Verification Suite
.venv/bin/python -m pytest -q           # 1044 passed in M8.6 verification (2026-12-23); 1033 passed + 11 skipped in an unpacked package
.venv/bin/python scripts/verify_metrics.py
.venv/bin/python scripts/verify_dashboard.py
.venv/bin/python scripts/verify_m5_5_acceptance.py
.venv/bin/python scripts/verify_m6_4_acceptance.py
.venv/bin/python scripts/benchmark_m7_3.py   # local synthetic performance benchmark (add --render for Streamlit runs)
.venv/bin/python scripts/verify_m7_5_acceptance.py   # consolidated offline acceptance (never run concurrently with pytest or the verifiers)
```

Load the unpacked extension from `extension/`, copy its exact `chrome-extension://<id>` origin, and restart Streamlit with `SALES_DASHBOARD_ALLOWED_ORIGINS=chrome-extension://<id>` before pairing. Approve the pending request in the dashboard's **Extension pairing** section, then verify configuration in the popup. Pairing does not activate production collection.

Handover documentation for managers and developers is in `docs/handover/` (start with `docs/handover/QUICK_START.md` or `docs/handover/MANAGER_HANDOVER.md`).

**Milestone 7 status:** M7.1 (offline regression and edge-case testing), M7.2 (failure handling, data integrity and recovery), M7.3 (dashboard performance and financial consistency), M7.4 (Associate Partner dashboard usability and presentation) and M7.5 (final offline integration and acceptance) are complete and verified offline (929 tests passing; consolidated runner 51 passed, 0 failed, 1 skipped, 1 warning). Nothing is committed. Authorized live acceptance, selector calibration and actual-record reconciliation remain prerequisites for production use and are not claimed by any synthetic result; production collection remains gated until its separate approvals. See `MILESTONE_7_HANDOFF.md`.
