# Milestone 5 Handoff

Recovery date: 2026-12-17 (M5.4R completion update: 2026-12-18)

Status: **M5.1 is committed on HEAD. M5.1R through M5.5R are implemented offline in the modified/untracked working tree. Production collection and receiver POST remain gated.** No live IBM Sales Cloud collection has been performed.

Git state: `main` is one commit ahead of `origin/main` (`dd24b65`, M5.1); M5.1R/M5.2R work is uncommitted and the existing working tree is not clean. The next work must preserve these uncommitted files.

## Existing modified files

Modified source/docs: `MILESTONE_5_HANDOFF.md`, `PROJECT_PLAN.md`, `README.md`, `app.py`, `dashboard/{__init__,association,config,datasets,membership,metrics,models,report,sample_data,viewmodel}.py`, `extension/{background,manifest,opportunity_extract,popup,popup_state}.js`, `extension/popup.html`, `report_template.html`, `scripts/{verify_dashboard,verify_metrics}.py`, and relevant tests under `tests/`.

Untracked M5.2R implementation/tests: `extension/employee_match.js`, `extension/opportunity_team_extract.js`, `tests/team_fixture_builder.py`, `tests/test_opportunity_membership.py`, `tests/test_opportunity_team_extraction.py`, `tests/test_scope_and_terminology.py`, `tests/test_team_fixtures.py`, `tests/test_team_matching_parity.py`, and `tests/fixtures/opportunity_teams/`.

## Authoritative scope (M5.1R correction by the product owner (sales manager))

The earlier plan (All Opportunities -> Account Name -> Account Team) is **superseded. Do not implement the Account Team scraper.**

IBM Sales Cloud -> IBM Consulting Cadence (from the ISC main page) -> quarters NQ, NQ+1, NQ+2, NQ+3 -> IBM Cons Market = CAN BU -> Offering Market = Cybersecurity -> apply filters -> open each opportunity via its Opportunity hyperlink -> Opportunity Team -> check whether the manager or any of the four direct reports is a member -> keep verified matches, collect product details -> send to the local dashboard.

Membership comes **only** from each opportunity's own Opportunity Team. It is never inferred from Account Team, Opportunity Owner alone, account ownership or sibling opportunities.

**Exact Cadence selectors, filter controls, URLs and Opportunity Team page behaviour are unknown and remain pending approved live validation. No selector in this repository is verified.**

## Plan

| Step | Status |
|---|---|
| M5.1 Original opportunity/account hyperlink extraction | **Committed** (`dd24b65`) |
| M5.1R Scope correction and opportunity membership migration | **Implemented, uncommitted** |
| M5.2R Opportunity Team extraction | **Implemented offline, uncommitted** (fixture-only; selectors unverified) |
| M5.3R Cadence navigation, filters and collection orchestration | **Implemented offline; live selectors unverified** |
| M5.4R Extension popup, configuration, progress and payload adapter | **Complete offline; production collection gated** |
| M5.5R Offline end-to-end testing | **Complete offline** |

## M5.2R – Opportunity Team extraction (implemented offline; selectors UNVERIFIED)

**Nothing below was observed on the real IBM Sales Cloud.** Every label, header, message pattern, link shape and marker is a configurable assumption (`DEFAULT_CONFIG` in `extension/opportunity_team_extract.js`) that was exercised only against fictional fixtures. No live collection, no network access, no commit.

### New files
| M5.4R | Extension popup, configuration, progress and payload adapter | **Complete offline; production collection gated** |
| M5.5R | Offline end-to-end testing | **Complete offline** |
|---|---|
| `extension/opportunity_team_extract.js` (`SFOppTeamExtract`) | Opportunity Team extractor (3 layers, below) |
| `extension/employee_match.js` (`SFEmployeeMatch`) | JavaScript port of `normalize_name` + `EmployeeMatcher` |
| `tests/team_fixture_builder.py` + `tests/fixtures/opportunity_teams/*.html` (25) | Generator and generated fictional fixtures |
| `tests/test_opportunity_team_extraction.py` (35), `tests/test_team_fixtures.py` (3), `tests/test_team_matching_parity.py` (8) | Tests |

Modified: `extension/opportunity_extract.js` (exports `makeDom`, `findScroller`, `readPagination`, `sleep`, `HEADING_SEL`; `toPayload(extraction, memberships?)` now accepts membership records and drops records for opportunities that are not sent), `tests/extension_harness.py` (`run_team_fixture`, `team_request`, `TEAM_EMPLOYEES`), `tests/js/extract_unit_runner.js` (`match`, `team` modules). The manifest, background script and popup were **not** changed (wiring is M5.4R).

### Design

1. **Pure helpers** (node-testable): label matching with `(n)` counts, `identityFromUrl`, `evaluateIdentity`, `validateRequest`, `validateRelatedListUrl`, `parseUserLink`, `matchMembers`, `verificationFor`, `toMembershipRecord`.
2. **`extractOpportunityTeamOnPage(request, scope, config, opts)`** – the opportunity page is already displayed:
   - validates the scope (`SFCollectionScope.validateScope`), the request (a verified `/lightning/r/Opportunity/<id>/view` hyperlink on the approved origin whose id equals `opportunity_id`) and the page origin before reading anything;
   - **identity**: the page URL must name the expected opportunity; a visible page record marker or (when `expected_name` is given) the page heading must not contradict it; checked before reading and again before deciding; a mismatch returns `identity_mismatch` with no members read;
   - finds the Opportunity Team **card/table by visible labels and accessible attributes** (`aria-label`, headings, header text – no CSS-class or generated ids). A table that shows a "View All" control in its own card is treated as a *preview* and the full list is opened first; an in-page control is clicked once; a real-destination link is **never clicked** – it is validated (same origin, https, same opportunity id, optional `relatedListPathPattern`) and returned as `navigation_required` + `navigation.next_url`;
   - waits for delayed rendering, scrolls for lazy/virtual rows, follows in-page pagination (bounded by `scope.maxPages`, member limit, round limit, `scope.maxMinutes`);
   - counts, page info and "Next" controls are read only inside the Opportunity Team's own card (other cards' counts/controls are ignored); hidden tables are ignored; other related lists with a "Name" column (Products, Contact Roles) are never read.
3. **`collectOpportunityTeam(request, scope, config, adapter, opts)`** – navigation through a configurable adapter (`navigate(url)`, `document()`, `currentUrl()`) supplied by the orchestrator (M5.3R). Only the verified opportunity hyperlink and at most two validated related-list hops are ever passed to `navigate`; adapter failures become `timeout` / `navigation_failed`.

### Statuses (extraction status -> dashboard `verification_status`)

| Extraction status | Verification status | Meaning |
|---|---|---|
| `complete_verified` + ≥1 match | `verified_matched` | complete list proven (displayed count, heading count or last page) |
| `complete_verified` + 0 match | `verified_no_match` | complete list proven, no configured employee |
| `empty_verified` | `verified_empty` | empty state shown under the Opportunity Team label (or "0 items") |
| `access_denied` | `access_denied` | denial message in the team card or page level |
| `timeout` | `timeout` | page/list never rendered, deadline, or navigation timeout |
| `parsing_error` | `parsing_error` | unrecognised columns, truncated/blank member names, ambiguous tables/controls, identifier conflict, exception |
| `incomplete` | `unverified` | fewer rows than announced, lower-bound count, stalled/unfollowed pagination, limits, no completeness evidence |
| `identity_mismatch`, `control_missing`, `navigation_required/blocked/failed`, `request_rejected`, `scope_rejected`, `wrong_page_origin`, `configuration_error` | `unverified` | could not be checked; never "no match" |

Positive observations inside a list that could not be verified are reported only as `observed_employee_ids` (diagnostics) and never grant membership.

### Matching, retention and credit

- Matching uses `employee_match.js`, a port of `normalize_name`/`EmployeeMatcher` (NFKD, strip combining marks, lowercase, Python's whitespace set, exact full-name or explicit alias). Python/JS equality is tested on 46 names (accents, decomposed forms, full-width, NBSP/ideographic/NEL/BOM, dotted I, partial/reversed names) and 6 configuration-conflict cases.
- If a configured employee has `salesforce_user_id` and the row shows a verified (checksummed, `005…`) user link: equal id → `user_id_confirmed`; different id → `parsing_error`. The Python matcher still matches by name only (unchanged); identifier checking is an extension-side safeguard.
- **Retained:** only configured-employee matches (id, displayed name, role text, user id). Names/roles/ids of all other members are discarded after matching; the result carries counts (`members_read`). Asserted by tests (other members' names and user ids never appear in the result).
- `toMembershipRecord` builds the schema 3.0 `opportunity_memberships` record: names/ids only for `verified_matched`; `member_roles` are display text. **No sales credit, quota or attainment is inferred** (asserted by test).

### Fixture coverage (all in `tests/fixtures/opportunity_teams`)

Same account with three differently staffed opportunities; one match; multiple matches; no match; accented/normalised names and aliases (plus near-miss "Alex", "Alex Alphabet"); incorrect identity (page marker, URL, origin, heading); hidden stale tables; pagination (match on page 2), stalled pagination; lazy loading (12 members); delayed rendering; never-ending spinner; empty team; access denial; missing control; incomplete count; lower-bound count; unrecognised columns; truncated names; ambiguous tables; ambiguous controls; identifier conflict; real related-list link (followed through a fixture adapter), foreign-origin link, link to another opportunity; full list already displayed. Distractor cards (Products, Contact Roles) list configured names on every page and are never read.

### M5.2R test results (actual)

- `.venv/bin/python -m pytest -q tests/test_opportunity_team_extraction.py tests/test_team_fixtures.py tests/test_team_matching_parity.py` -> **46 passed** (~80 s, headless Chrome).
- `.venv/bin/python -m pytest -q` (full) -> **459 passed, 0 failed, 0 skipped** (was 413 after M5.1R; +46).
- `scripts/verify_metrics.py` -> ALL CHECKS PASSED; `scripts/verify_dashboard.py` -> ALL 93 CONSISTENCY CHECKS PASSED (baseline unchanged).
- `.venv/bin/python -m compileall -q app.py dashboard scripts tests` OK; `node --check` on `extension/*.js` and `tests/js/*.js` OK.
- No existing test was modified or weakened for M5.2R (the existing M5.1 extension tests pass unchanged against the extended `toPayload`).

### Unresolved selectors / assumptions (all pending approved live validation)

- How the Opportunity Team is reached: related-list card with a "View All" control vs a quick link vs a tab vs a separate page; its label text; whether `View All` is a button or a link and its URL (`relatedListPathPattern` is unset by default, so any same-origin `/lightning/r/<opportunity id>/…` link naming the same opportunity is accepted).
- Table markup: the header text of the member and role columns (`memberHeaders`/`roleHeaders` defaults), whether member names are links to `/lightning/r/User/<005 id>/view`, how a table is labelled (`aria-label`, heading, caption), name format ("First Last" is assumed; "Last, First" will not match).
- Count/pagination evidence: "N items", "(N)" in the heading, "Page x of y", a "Next" control; lazy loading by scroll.
- Empty-state and access-denied wording (`emptyPatterns`, `accessDeniedPatterns`); page-level record markers (`data-recordid` on a non-link element) and the page heading as identity evidence (the URL is the only mandatory evidence).
- Whether Opportunity Team roles / credit information exist and whether team members can be restricted by role.
- Spinner/loading indicators (`.slds-spinner`, `aria-busy`, "Loading…") as used by the M5.1 extractor.

### Known limitations

- Fully identical team rows (same name, role and id) are collapsed, so a displayed count above the unique-row count is reported `incomplete` rather than guessed.
- A name that cannot be fully read (truncated with "…" and no full title) or an unreadable row makes the whole opportunity `parsing_error` (a truncated name could hide an employee).
- The extractor is not wired into `background.js`, `popup.*` or `manifest.json`, has no popup configuration for employees and does not post to the receiver (M5.4R). The receiver is still not hardened.

## M5.3R files created or modified

Created: `extension/cadence_collect.js`, `tests/cadence_fixture_builder.py`, `tests/test_cadence_collection.py`, `tests/test_cadence_fixtures.py`, and `tests/fixtures/cadence/*.html`.

Modified: `tests/extension_harness.py`, `tests/js/extract_unit_runner.js`, `MILESTONE_5_HANDOFF.md`, `PROJECT_PLAN.md`, and `README.md`.

## Remaining obsolete account-level logic

- `AccountMembership`, `associate_opportunities()`, and account-level payload membership are removed from the active M5.1R model/filter path.
- Legacy account memberships are deliberately rejected in `dashboard/config.py` for schema 1.0/2.0 payloads and marked in diagnostics.
- Remaining account-team wording in `dashboard/sample_data.py` describes synthetic scenario profiles only. The generator now creates `OpportunityMembership` independently per opportunity and explicitly deviates from the account profile; account records remain metadata, not membership.
- No active live extraction or dashboard association path inherits membership from accounts or sibling opportunities.

## M5.3R implementation and handoff

- Added `extension/cadence_collect.js` (`SFCadenceCollect`) with configurable Cadence-link discovery, observed-filter extraction, requested-versus-observed verification, table-refresh detection, simultaneous/exclusive quarter plans, opportunity deduplication/conflict reporting, opportunity-ID cache semantics, bounded retries, cancellation hooks, membership orchestration and product gating.
- The module reuses `SFOppExtract.extractOpportunityTable` and `SFOppTeamExtract.collectOpportunityTeam` through supplied adapters/functions. It does not contain verified production selectors or perform live navigation.
- Cadence and Opportunity Team records remain opportunity-level. The cache key is the verified 18-character opportunity ID; account ID/name is never a cache key or membership inheritance source.
- Rolling-quarter periods are preserved in `collection_periods`. Duplicate rows merge only compatible values and conflicting amounts/account IDs are diagnosed, not silently accepted.
- Product extraction runs only for a verified matched membership record. Product failure is recorded as extraction failure, never as verified zero.
- Added fictional fixtures under `tests/fixtures/cadence/` and generators/tests for navigation, both quarter modes, wrong/unobserved filters, stale tables, grouping/subtotals, duplicates, different teams, unrelated/unverified opportunities, product failure, partial periods and cancellation.
- M5.3R is complete as an offline implementation. Production wiring and live selector calibration remain M5.4R/live validation prerequisites; do not proceed to live collection or M5.4R without the later authorized stage.

## Existing implementation retained

Manifest V3 extension; local receiver `127.0.0.1:8502`; JSON persistence; Streamlit dashboard and its six views (including Entire Team); the validated financial engine (`dashboard/metrics.py`, no calculation changed); report generation and `report_core.js`; name matching (`EmployeeMatcher`); verification states; target/classification storage; M5.1 hyperlink/table extractor (`collection_scope.js`, `opportunity_extract.js`) and its fixtures; local employee config remains gitignored; synthetic fixtures use fictional names.

## Files modified in M5.1R

Source: `dashboard/models.py`, `association.py`, `config.py`, `__init__.py`, `metrics.py`, `sample_data.py`, `datasets.py`, `viewmodel.py`, `report.py`, `membership.py` (docstring), `app.py`, `report_template.html`, `extension/opportunity_extract.js` (`toPayloadV2` -> `toPayload`, schema 3.0).
Scripts: `scripts/verify_metrics.py`, `scripts/verify_dashboard.py` (revised baseline).
Tests modified: `test_association.py` (rewritten), `test_models.py`, `test_config.py`, `test_sample_data.py`, `test_viewmodel.py`, `test_app_ui.py`, `test_datasets.py`, `test_metrics.py`, `test_report.py`, `test_targets.py`, `test_js_parity.py`, `test_extension_extraction.py`, `conftest.py` (docstring).
Tests added: `tests/test_opportunity_membership.py` (13, required regression fixture), `tests/test_scope_and_terminology.py` (15).
Docs: `PROJECT_PLAN.md`, `README.md`, `MILESTONE_5_HANDOFF.md`.

## Architecture changes

- `AccountMembership` and `associate_opportunities()` removed. Membership attaches to `Opportunity` through `apply_opportunity_memberships()` (matched by opportunity record ID, source must be `opportunity_team`; error states preserved).
- `AccountRecord` (id + name) is metadata for filtering, reporting and distinct account counts.
- `parse_payload()` returns `(opportunities, products, opportunity_memberships, metadata)`. It re-derives matches locally from `raw_member_names`; payload-claimed IDs/statuses are not trusted.
- `filter_by_employee` / `filter_entire_team`: verified opportunity-level membership only; Entire Team is the deduplicated union (shared opportunities counted once, values never multiplied).
- `deduplicate_opportunities` merges `collection_periods` and membership metadata for opportunities seen in overlapping Cadence periods.
- `calculate_data_quality(..., collection_scope=)`: unverified, mismatched or non-complete scope prevents "complete".
- Dashboard: Opportunity Team wording; production empty state describes Cadence plan + pending validation; collection-scope table in *Data quality*; `viewmodel.scope_rows/scope_summary_text`; report meta `collectionScope`; explicit note that the Cybersecurity offering filter is not the Security-only product basis.

## Revised data schema (payload `schema_version` "3.0")

```json
{
  "schema_version": "3.0",
  "metadata": {
    "collected_at": "...", "collection_scope": "...", "completion_status": "completed|partial|failed|stopped",
    "cadence_scope": {
      "source": "ibm_consulting_cadence",
      "requested": {"ibm_cons_market": "CAN BU", "offering_market": "Cybersecurity",
                    "relative_quarters": ["NQ", "NQ+1", "NQ+2", "NQ+3"]},
      "observed_filters": {"ibm_cons_market": "...", "offering_market": "...", "quarters": ["..."]},
      "periods": [{"relative_label": "NQ", "actual_label": "...", "start_date": "...", "end_date": "...", "mapping_verified": false}],
      "collected_at": "...", "completeness_status": "complete|partial|..."
    },
    "diagnostics": {}
  },
  "opportunities": [{"opportunity_id": "006...", "account_id": "001...", "account_name": "...", "owner": "...",
                     "stage": "...", "original_amount": 0, "original_currency": "CAD", "cad_amount": 0,
                     "close_date": "YYYY-MM-DD", "collection_periods": ["NQ"], "...": "unchanged M5.1 fields"}],
  "opportunity_memberships": [{"opportunity_id": "006...", "raw_member_names": ["..."],
                               "verification_status": "verified_matched|verified_no_match|verified_empty|unverified|timeout|access_denied|parsing_error",
                               "extracted_at": "...", "source": "opportunity_team", "member_roles": {"name": "role"}, "diagnostics": "..."}],
  "products": [{"opportunity_id": "006...", "product_name": "...", "original_amount": 0, "original_currency": "CAD", "cad_amount": 0}]
}
```

- `verification_status` of the scope is **derived** (`verified` only when observed filters equal requested filters); a claimed value is ignored.
- Schemas 1.0 / 2.0 / unknown: all opportunities `LEGACY_UNAVAILABLE`; account-level membership ignored (diagnostics `legacy_membership_rejected`, `legacy_schema_version`, `legacy_account_membership_records_ignored`). A v3 opportunity with no membership record is `UNVERIFIED`.
- Plan-year and calendar-quarter reporting is unchanged. Cadence relative quarters are normalized (`relative_quarter_offset`), never hard-coded to a calendar quarter, and no IBM fiscal calendar is defined.

## Synthetic verification results (revised deterministic baseline, seed 42, FY2027, Total basis)

The 125 opportunities / 28 accounts / 206 product lines and every amount, stage, date and product are **unchanged**; only per-opportunity membership changed (independent RNG stream), so the M4 figures (Entire Team 83 opps / $71,482,800, etc.) are superseded. Status mix: verified_matched 78, verified_no_match 17, verified_empty 3, unverified 10, access_denied 6, parsing_error 6, timeout 5.

| View | Opps | Accts | Open | Qualified | Closed-won | Target | Attainment |
|---|---:|---:|---:|---:|---:|---:|---:|
| Jordan Miller | 15 | 7 | $24,760,720 | $18,807,720 | $0 | $10,000,000 | 247.6% |
| Taylor Vance | 19 | 8 | $15,365,280 | $13,091,280 | $3,604,150 | $8,000,000 | 192.1% |
| Morgan Reed | 27 | 11 | $20,524,000 | $10,717,000 | $10,054,450 | $8,000,000 | 256.6% |
| Sam Casey | 18 | 9 | $13,284,000 | $9,029,000 | $3,981,150 | $8,000,000 | 166.1% |
| Riley Harper | 16 | 7 | $11,062,000 | $7,903,000 | $4,994,150 | n/a | n/a |
| Entire Team | 69 | 21 | $58,031,600 | $43,693,600 | $18,613,600 | $40,000,000 | 145.1% |

Team quarterly open: Q1 $15,173,000, Q2 $20,723,600, Q3 $14,332,000, Q4 $7,803,000. Individual sum $84,996,000 vs deduplicated $58,031,600. Data quality: 27 unverified opportunities, 20 verified unrelated, 78 relevant, 7 unconverted currencies, 5 unknown stages, 6 product extraction failures, 1 missing target, 2 conflicting duplicates; completeness PARTIAL.

**Required regression fixture** (one account, five opportunities; `tests/test_opportunity_membership.py`): Employee A 2 opps / $1,500,000; Employee B 2 / $1,250,000; Entire Team 3 unique / $1,750,000; one associated account; D excluded; E unresolved and excluded; completeness PARTIAL. A guard test shows that account inheritance would give 5 opps / $6,750,000, so the assertions fail if inheritance returns. The same figures are confirmed in JavaScript.

### Old tests whose expectations legitimately changed (requirement change, not weakened)

- Hard-coded sample figures: `test_viewmodel.py` (BASELINE, team quarters, overlap, unverified count 20 -> 27), `test_app_ui.py`, `test_report.py` (row counts 30/95/83 -> 23/78/69), `test_targets.py`, `test_datasets.py`, `scripts/verify_dashboard.py`.
- `test_sample_data.py`: Scenario A–D/F rewritten from account-level to opportunity-level; payload export asserts schema 3.0.
- `test_config.py`: the v2 "account membership inherited" test replaced by v3 membership and legacy-rejection tests.
- `test_extension_extraction.py`: `toPayloadV2`/"2.0" -> `toPayload`/"3.0"; test renamed `..._until_opportunity_team_is_verified`.
- `test_js_parity.py::test_js_rounds_half_up_like_python_decimal`: the old 246.465% tie no longer exists in the re-baselined sample; a deterministic tie is constructed (15,365,280 / 54,400,000 = 28.245% -> 28.25; naive JS rounding would give 28.24).

## Actual test results (2026-12-17 recovery verification)

- `.venv/bin/python -m compileall -q app.py dashboard scripts tests` -> OK.
- `.venv/bin/python -m pytest -q` -> **473 passed, 0 failed, 0 skipped** (128.22 s). This includes 14 M5.3R-focused pure and headless-Chrome Cadence tests.
- `.venv/bin/python scripts/verify_metrics.py` -> **ALL CHECKS PASSED**. All 7 deterministic fixtures passed; revised sample: Entire Team 69 opportunities / $58,031,600 open pipeline, and overall data quality status PARTIAL.
- `.venv/bin/python scripts/verify_dashboard.py` -> **ALL 93 CONSISTENCY CHECKS PASSED**, including 84 Python-versus-JavaScript cases.
- `node --check extension/*.js tests/js/*.js` -> OK; no JavaScript syntax failures.

No tests were modified to make this recovery baseline pass.

## Commands to verify

```bash
cd ~/Documents/sales_dashboard_manager
.venv/bin/python -m compileall -q app.py dashboard scripts tests
.venv/bin/python -m pytest -q                      # ~100 s (extension tests drive headless Chrome)
.venv/bin/python -m pytest -q tests/test_cadence_collection.py tests/test_cadence_fixtures.py
.venv/bin/python -m pytest -q tests/test_opportunity_membership.py tests/test_scope_and_terminology.py
.venv/bin/python scripts/verify_metrics.py
.venv/bin/python scripts/verify_dashboard.py
for f in extension/*.js tests/js/*.js; do node --check "$f"; done
.venv/bin/python tests/cadence_fixture_builder.py
```

## Outstanding assumptions / issues

- Unknown until approved live validation: Cadence page structure and URL, filter controls (quarter, IBM Cons Market, Offering Market) and how applied filters can be observed, the mapping of NQ..NQ+3 to actual periods, Opportunity Team page layout/member name format, and whether roles/credit metadata exist (modelled as optional `member_roles`).
- The popup/background expose read-only configuration verification, employee configuration import, persisted count-only progress, and a schema 3.0 payload adapter. Production collection/navigation/POST intentionally remain disabled; no unverified selector is run.
- The receiver in `app.py` remains unhardened: it accepts an unbounded POST body without schema/origin validation and writes to `data/opportunities.json`. No M5.4R code contacted it; M6 hardening and approval are required before enabling production POST.
- `opportunity_extract.toPayload` now preserves relative `collection_periods`; the M5.4R adapter adds `cadence_scope`, timestamps, diagnostics and completeness while retaining only Opportunity Team membership records.
- Pre-existing quirks left unchanged: `parse_payload` turns a missing amount into 0.0 and a displayed 0% probability into `None`.
- A Cadence collection is a rolling-quarter pipeline snapshot; annual attainment figures computed from it cover only the collected opportunities.
- Opportunity Team membership is not official sales credit; quota attainment remains unavailable without verified credited sales.

## (Superseded) M5.1R handoff for M5.2R – completed above

1. Build an offline-fixture-first extractor in `extension/` (new file, e.g. `opportunity_team_extract.js`) that, given a visible Opportunity Team page, returns `{opportunity_id, raw_member_names[], roles?, status, reasons}` using `assertNavigable` for any navigation. Statuses map onto existing verification states: verified_matched/no_match/empty (decided locally by the dashboard from names), `timeout`, `access_denied`, `parsing_error`, `unverified`.
2. Never claim an empty team unless an explicit empty state is observed; unreadable/ambiguous tables -> `parsing_error`/`unverified`.
3. Emit `opportunity_memberships` records (`source: "opportunity_team"`, `extracted_at`) and add them to `toPayload`; leave employee matching to `parse_payload`.
4. Fictional fixtures only (new folder under `tests/fixtures/`), reuse `tests/extension_harness.py` and `tests/js/cdp_runner.js`; selectors must be labelled as unverified assumptions until the user approves a live run.
5. Do not touch Cadence navigation/filters (M5.3R) or the popup/receiver (M5.4R).

## M5.4R – completion record (2026-12-18)

**Status:** Complete offline. Production collection, navigation, and POST are intentionally gated. No actual IBM Sales Cloud page was opened, no Salesforce API/import was used, and no production storage was written. Do not proceed to M5.5R in this task.

**Files modified for M5.4R:**

- `extension/popup.html`, `extension/popup.js`, `extension/popup_state.js`: manager popup, read-only readiness/filter display, employee-config import/validation, persisted count-only progress, payload builder and validator.
- `extension/background.js`: read-only active-tab verification; Start writes a blocked/incomplete state; Stop writes a stopped/incomplete state. It has no collector navigation, scraping, or receiver POST path.
- `extension/cadence_collect.js`: privacy-preserving progress callbacks for quarter periods, opportunity/team counts, product counts, failures, and completion state.
- `extension/opportunity_extract.js`: schema 3.0 payload now preserves per-opportunity `collection_periods`.
- `extension/manifest.json`: removed broad Salesforce/Force host permissions; retains `activeTab`, `scripting`, `storage`, and the exact loopback receiver host. No cookies, credentials, tokens or session identifiers.
- `tests/js/extract_unit_runner.js`, `tests/test_extension_popup.py`: popup state/config, payload/model, cancellation/interruption, isolated receiver and production-isolation tests.
- `README.md`, `PROJECT_PLAN.md`, `MILESTONE_5_HANDOFF.md`: completion status, gate, verification and local popup steps.

**Payload contract:** Reuses schema 3.0 and `SFOppExtract.toPayload`; carries collection timestamp, Cadence source, requested filters, observed filters (Python derives verification), relative opportunity periods, optional actual period metadata, opportunities, Opportunity Team membership, stable employee IDs, product lines, diagnostics and completeness. Non-`opportunity_team` memberships are dropped. Partial/stopped/interrupted runs cannot be labelled complete. The test adapter parses generated payloads through `dashboard.config.parse_payload` and an isolated loopback receiver; the production receiver was not contacted.

**Progress/privacy:** Popup state persists under `chrome.storage.local` and survives closing/reopening. Progress records contain stage/status and counts only; no opportunity names, record IDs, product names, or unrelated team-member names are included. A stop/interruption is always incomplete.

**Actual results:**

- `.venv/bin/python -m compileall -q app.py dashboard scripts tests` -> OK.
- `.venv/bin/python -m pytest -q` -> **484 passed, 0 failed, 0 skipped** (136.62 s).
- `.venv/bin/python -m pytest -q tests/test_extension_popup.py tests/test_cadence_collection.py tests/test_cadence_fixtures.py` -> **24 passed**.
- `.venv/bin/python scripts/verify_metrics.py` -> **ALL CHECKS PASSED**.
- `.venv/bin/python scripts/verify_dashboard.py` -> **ALL 93 CONSISTENCY CHECKS PASSED**.
- `for f in extension/*.js tests/js/*.js; do node --check "$f"; done` -> all passed.
- `node -e "JSON.parse(require('fs').readFileSync('extension/manifest.json', 'utf8'))"` -> passed.
- Python local employee config loader -> **5 employees, 5 unique identifiers**; no names/IDs printed.
- Isolated receiver adapter accepted schema 3.0 and surfaced a simulated HTTP 503; no payload was written to production storage.

**Local popup test (no IBM connection):** From `chrome://extensions` or `edge://extensions`, enable Developer mode and Load unpacked from this repository's `extension/` folder. Open the popup, import `config/employees.example.json`, verify on a non-production tab, click Start to see the explicit production gate, close/reopen to confirm persisted status, and click Stop to confirm incomplete status. Do not use IBM Sales Cloud for this test.

## M5.5R – Offline end-to-end acceptance (COMPLETE OFFLINE)

Status: complete offline. This stage composes the existing fictional Cadence, opportunity-table, Opportunity Team, payload-adapter, loopback receiver and Python dashboard engines. It does not open IBM Sales Cloud, use Salesforce APIs, write production data, or claim live selector validation.

Added:

- `scripts/verify_m5_5_acceptance.py`: reproducible acceptance utility.
- `tests/test_m5_5_acceptance.py`: pytest wrapper for the utility.
- Null-currency guard in `dashboard/metrics.py`: failed or incomplete product records no longer crash financial calculation. This defect was found and fixed by the acceptance run; it is covered by M5.5R end-to-end verification.

The utility executed the local Cadence and Opportunity Team fixtures in headless Chrome in this workspace. It also ran Node orchestration and payload checks. The A-E fixture produced Employee A 2 / $1,500,000, Employee B 2 / $1,250,000, Entire Team 3 / $1,750,000 / 1 account, excluded D, unresolved E and overall PARTIAL. Repeating A in NQ+1 was deduplicated to one financial record.

**Production readiness limitations:** Actual Cadence URL/DOM, filters and quarter controls, table refresh/pagination, Opportunity Team navigation/completeness, financial fields/fiscal mapping, official credited sales/quotas, browser approval and secure receiver integration remain unverified live assumptions. M5.5R does not authorize live collection.

**Remaining gate:** `app.py` still has its original unhardened receiver. M6 security work and explicit approval are required before enabling production collection or POST. Cadence/Opportunity Team selectors still require approved live validation. Production collection remains gated through Milestone 6.
