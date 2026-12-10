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

## Milestone 4 – Manager Dashboard Views & Interactive Presentation (NEXT)

- Implement UI toggle buttons for Dhruva Suthar, Christian Couture, Steve Drennan, Serge Mélone, Himanshu Sawhney, and Entire Team in Streamlit sidebar.
- Connect `filter_by_employee` and `filter_entire_team` to the Streamlit view rendering logic and team comparison table.
- Implement opportunity deduplication and metric summarization in the interactive HTML report using Milestone 3 calculation semantics.
- Surface structured data quality diagnostics.

## Milestone 5 – Account Team extraction via the visible browser UI

- Update the browser extension to extract Account Team membership from the visible IBM Sales Cloud interface (navigation: Sales → Opportunities → All Opportunities → Account Name → Related List Quick Links → Account Team).
- Post versioned v2 payload to local receiver on `127.0.0.1:8502`.
- Harden local receiver (payload validation, origin restrictions).

## Milestone 5 – Employee-specific pipeline metrics and configurable quotas

- Per-employee quota vs pipeline views and target tracking.
- Interactive local target editing and persistence (`config/targets.json`).

## Milestone 6 – Polish and documentation

- Export per view, final documentation, full regression verification.

## How to run

```bash
cd /Users/shaeshanibm/Documents/sales_dashboard_manager
.venv/bin/streamlit run app.py          # http://127.0.0.1:8501
.venv/bin/python -m pytest -v           # Run full automated test suite (34 tests)
```
