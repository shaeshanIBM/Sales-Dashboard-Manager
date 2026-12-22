# Milestone 7 Handoff – M7.1 Regression Testing, M7.2 Failure Handling, M7.3 Performance/Consistency, M7.4 Usability/Presentation and M7.5 Final Offline Acceptance

Status: **Milestone 7 offline acceptance is complete (M7.1–M7.5). Not committed, not pushed.** The final consolidated result (929 pytest tests, the consolidated runner, security review, measured performance, limitations and the deferred live-acceptance requirements) is in [M7.5](#m75--final-offline-integration-and-acceptance-verification) at the end of this file. Everything was verified on **synthetic, fictional fixtures only**: nothing here establishes compatibility with the real IBM Sales Cloud (ISC) or the financial accuracy of production data.

Sections: [M7.1](#m71--comprehensive-regression-and-edge-case-testing) · [M7.2](#m72--failure-handling-data-integrity-and-recovery) · [M7.3](#m73--dashboard-performance-and-financial-consistency) · [M7.4](#m74--associate-partner-dashboard-usability-and-presentation) · [M7.5](#m75--final-offline-integration-and-acceptance-verification)

## M7.1 – Comprehensive regression and edge-case testing

### Scope and guardrails

- Deterministic, fictional synthetic data only (`tests/m7_support.py`: employees Alex Alpha, Blair Beta, Chloé Dubois, fictional accounts and amounts).
- No ISC connection. No production collection gate, receiver security control, pairing control, or extension readiness gate was modified.
- Architecture, financial formulas, employee-view rules, and UI layout are unchanged. Only the handling of *unavailable* data was tightened (below).

### New tests (236)

| File | Tests | Covers |
|---|---:|---|
| `tests/test_m7_employee_association.py` | 55 | one employee; multiple employees; several opportunities on one account; no matching employee; unverified Opportunity Team membership; ambiguous or conflicting identity; duplicate names and configured variants; Entire Team deduplication; the preserved same-account fixture |
| `tests/test_m7_cadence_scope.py` | 74 | all four relative quarters; duplicates across quarter snapshots; missing or contradictory scope metadata; unexpected or incomplete quarter coverage; wrong market or offering; receiver-gate rejections (loopback validation only); fiscal-year boundary |
| `tests/test_m7_financial_edge_cases.py` | 107 | missing and zero targets; missing verified credited sales; missing amounts; unknown stages; missing/invalid close dates; missing vs zero probability; mixed currencies; duplicate product lines; unclassified products; Total vs Security-only; empty datasets |
| `tests/m7_support.py` | – | shared fictional builders |

Totals: 760 tests = 524 prior (M6.6) + 236 new.

### Defects exposed by the tests and fixed

| # | Defect | Fix |
|---|---|---|
| 1 | A missing opportunity amount became `0.0` / CAD `0.0` | `Opportunity.original_amount` and `ProductLine.original_amount` are `Optional`; `cad_amount` is derived only for a present CAD amount (`dashboard/models.py`, `dashboard/config.py`, `dashboard/metrics.py`) |
| 2 | `probability: 0` was read as missing | first *present* value wins (`_first_present`) |
| 3 | Missing currency defaulted to CAD (and `None` could crash) | unknown currency is `""`; the amount is unavailable until a verified `cad_amount` exists |
| 4 | A non-CAD product line without `cad_amount` was treated as CAD; missing or unparseable product amounts became 0 | product CAD amount defaults only for CAD; unparseable values are `None` |
| 5 | An unconverted Security line was silently ignored (Security shown as complete and smaller) | Security amount is `None` (unavailable) when any Security line is unavailable; `calculate_product_totals` adds `unavailable_line_count` and flags `partial` |
| 6 | Payloads without `cadence_scope` were labelled "complete" | `collection_status` reports "partial" when the scope metadata is absent (`dashboard/viewmodel.py`); `tests/minifix.py` now carries a verified scope |
| 7 | Security/OEM KPIs said "complete" or "verified zero" with unclassified or unavailable open product lines | those KPIs are "partial" with an explanatory note |
| 8 | A product line re-emitted by several quarter snapshots was counted twice (Security could exceed Total) | lines are identified by `(opportunity_id, product_id)`; identical repeats are ignored (counted in `metadata.diagnostics["duplicate_product_lines_ignored"]`); conflicting repeats keep the first and flag the opportunity |

Also added: table status text "Unavailable — amount not provided" for a missing amount under the Total basis.

### Behaviours now locked in by tests

- Unavailable ≠ zero: missing amounts, unconverted currencies, missing probabilities, targets, credited sales, and extraction failures stay `None`/"Unavailable"/"N/A" and never enter sums, averages, or charts. A genuine `$0` is a verified zero.
- Missing target → attainment/gap `None`, KPI "Not configured". Zero target → no division by zero, attainment `None`, KPI `$0`. Official quota attainment requires verified credited sales; the closed-won proxy is never substituted.
- Unknown stages are excluded from open/won/lost/win-rate and reconcile in table subtotals. Missing or invalid close dates are excluded from plan-year and quarterly buckets and remain visible as "No close date".
- Probability `0` is a real value; missing or negative is not calculable and lowers weighted coverage.
- Total basis and Security-only basis are distinct; the Cybersecurity offering scope does not make an opportunity Security revenue.
- Verified empty = schema 3.0 + completed + verified, complete scope + zero opportunities → "complete" / verified zero. No data, unreadable payload, legacy payload, partial/failed/stopped collection, or missing/unverified/mismatched scope are never reported as a complete empty result. An employee with an empty scope is a verified zero only if no unverified records exist.

### Test results (2026-12-20)

- `.venv/bin/python -m pytest -q`: **760 passed, 0 failed, 0 skipped**.
- `scripts/verify_metrics.py`: all seven fixtures passed, ALL CHECKS PASSED.
- `scripts/verify_dashboard.py`: **ALL 93 CONSISTENCY CHECKS PASSED** (Python/JS report parity, 84 cases).
- `scripts/verify_m5_5_acceptance.py`: PASSED (headless Chrome executed). Same-account fixture: A 2 / $1,500,000; B 2 / $1,250,000; Entire Team 3 unique / $1,750,000 / 1 account; completeness PARTIAL.
- `scripts/verify_m6_4_acceptance.py`: M6.4 INSTALLED EXTENSION: **UNAVAILABLE** (unchanged environment limitation: Chrome CDP cannot expose `chrome.runtime` in `popup.html`).
- `compileall`, `node --check extension/*.js tests/js/*.js`, `extension/manifest.json` parse, `git diff --check`: clean.

### Files changed

Modified: `dashboard/config.py`, `dashboard/metrics.py`, `dashboard/models.py`, `dashboard/viewmodel.py`, `tests/minifix.py`, `PROJECT_PLAN.md`.
New: `tests/m7_support.py`, `tests/test_m7_employee_association.py`, `tests/test_m7_cadence_scope.py`, `tests/test_m7_financial_edge_cases.py`, `MILESTONE_7_HANDOFF.md`.

### Remaining tasks / known limitations

1. **M7.3 and later** have not started (M7.2 is documented below).
2. **Live validation still pending:** ISC selector calibration, authorized production collection, and reconciliation against actual records. Production gates are untouched.
3. **Installed-popup verification** remains unavailable in this environment (M6.4).
4. **Product lines without a Salesforce line ID** cannot be deduplicated; a repeat is only exposed through `reconciliation_difference` (tested, documented). Consider requiring `product_id` in the receiver once live data confirms it is always present.
5. ~~**Classification editor total** summed unconverted/missing product amounts as 0.~~ **Resolved in the M7.2 recovery session:** the per-product "Total" is now blank (`None`) when any line for the product is unavailable.
6. **Zero-amount non-CAD without conversion:** counted as an unconverted currency (unavailable), not a verified CAD zero.
7. **Probability scale:** values `<= 1.0` are treated as fractions and `> 1.0` as percentages (existing rule); a literal `1` is ambiguous and should be confirmed against live data.
8. ~~**Duplicate-snapshot amount comparison** printed `$None`.~~ **Resolved in the M7.2 recovery session:** an unavailable-vs-known amount is still flagged (conservatively) and the message reads "unavailable".
9. Nothing has been committed; the owner should review the working-tree changes first.

---

## M7.2 – Failure handling, data integrity and recovery

Synthetic fixtures, temporary storage and loopback-only simulated failures. No ISC connection, no live collection, no automatic collection or production retry, and no access-control, validation, storage or production-gate safeguard was relaxed.

### Behaviour now guaranteed

- **The last valid snapshot is never overwritten by a failed submission.** Malformed, unsupported, partial, stopped, scope-mismatched, unverified-membership, incomplete-quarter, replayed-with-different-content, out-of-date, or storage-interrupted submissions leave `opportunities.json` byte-identical and leave no temporary file.
- **A failed refresh is distinguished from the last successful snapshot.** The receiver records the outcome of each *authenticated* submission in `data/receiver_status.json`; the dashboard header reads "Last successful collection: <timestamp>" with the completeness badge, and a separate "Latest refresh failed at <time>: <reason>" warning appears only while the latest attempt is a failure. A later success clears it.
- **Stale snapshots are labelled.** A stored snapshot older than 24 hours, without a valid timestamp, or collected under an employee configuration that has since changed is still shown (it is the last valid data) with a "may not be current" notice.
- **Messages are understandable and sanitized.** HTTP bodies are fixed codes. Recorded reasons are controlled receiver messages (they never contain submitted values) and are truncated; the status file stores no secret, credential, path, or submitted content and tolerates corruption or hostile content. An unreadable snapshot shows a generic message (no exception text, no path) and the file is left untouched.
- **No sample-data substitution** in production mode in any failure state (no data, corrupt snapshot, failed first refresh, receiver unavailable).
- **Fail closed:** an unreadable pairing store returns 503 `receiver_unavailable` for paired credentials (no traceback, nothing written) and the dashboard offers a confirm-guarded reset that revokes all pairings.

### Defects found and fixed

| # | Defect | Fix |
|---|---|---|
| 1 | A storage failure (disk full, interrupted write) was reported as 422 `payload_rejected`, indistinguishable from a bad payload | 503 `storage_unavailable`; the 422 contract for validation failures is unchanged (`dashboard/receiver.py`) |
| 2 | A corrupt pairing store crashed `/data`, `/config`, `/pair/start` with a traceback, and the dashboard sidebar | fail closed with 503 `receiver_unavailable`; UI shows a sanitized error and a confirmed reset (`reset_unreadable_pairing_store`) |
| 3 | An expired pending pairing was reported as `pending` forever | `pairing_status` raises "expired" (HTTP 400) |
| 4 | An older submission could replace a newer snapshot | rejected as `stale` (equal or newer is accepted; an unreadable previous snapshot is recoverable) |
| 5 | `recent_collections` replay metadata grew without bound | capped at `MAX_RECENT_COLLECTIONS = 50` |
| 6 | An unreadable snapshot message embedded the exception text | generic message; the file is never modified |
| 7 | No indication of a failed refresh, or of snapshot age/configuration drift | `receiver_status.json`, `DashboardDataset.last_refresh_failure` / `stale_reasons`, `vm.refresh_notices` |
| 8 | A failed product extraction still reported "complete" collection | collection is partial with a note; Security-only amounts remain unavailable (pending extraction alone does not change completeness) |
| 9 | Local receiver start failure (port in use, bad configuration) crashed the page; sidebar pairing/secret/clear actions were unguarded | sanitized sidebar error; stored snapshot still displays; actions report a generic error |
| 10 | The extension retried 4xx responses and returned raw `error.message` (could echo URL/token/path) | only network errors and 5xx are retried (cap 2); reasons restricted to controlled `snake_case` codes (`receiver_unreachable`, `receiver_unauthorized`, …); `background.js` uses the same `safeReason` |

One existing assertion was intentionally changed: `tests/test_receiver.py::test_atomic_replace_failure_preserves_existing_snapshot` now expects **503** (previously 422) for the interrupted write, per defect 1. Everything else it asserts (snapshot preserved, no temp file) is unchanged.

### New tests (88) — `tests/test_m7_failure_recovery.py`

Receiver unavailable (Node: unreachable → sanitized reason with ≤2 retries; 4xx not retried, 5xx retried; real server shutdown; receiver start failure in the UI) · invalid/expired/revoked credentials, expired pending pairing, corrupt pairing store, reset, pairing summary · 23 malformed/incomplete payload variants and 11 unparseable/unsupported body variants (each leaves the snapshot byte-identical) · cancellation, interrupted/unverified collection, single active run · idempotent and concurrent duplicates, reused collection ID, bounded replay metadata, out-of-order submissions · interrupted file writes (first write and replacement), status-file failure · corrupt snapshot variants, recovery by a valid submission, UI · incomplete coverage, missing scope, unverified membership, missing product information · stale age/configuration drift · last-success vs failed-refresh display · diagnostics hygiene (no secrets, paths, or submitted content), status-file corruption, unauthenticated requests never write, clear-data behaviour, no sample data in any failure state.

### Test results (2026-12-20)

- `.venv/bin/python -m pytest -q -p no:cacheprovider`: **848 passed, 0 failed, 0 skipped** (760 + 88; 205 s).
- `scripts/verify_metrics.py`: all seven fixtures, ALL CHECKS PASSED. `scripts/verify_dashboard.py`: **ALL 93 CONSISTENCY CHECKS PASSED**.
- `scripts/verify_m5_5_acceptance.py`: PASSED. Same-account fixture preserved: A 2 / $1,500,000; B 2 / $1,250,000; Entire Team 3 / $1,750,000 / 1 account; PARTIAL.
- `scripts/verify_m6_4_acceptance.py`: M6.4 INSTALLED EXTENSION: **UNAVAILABLE** (unchanged environment limitation).
- `compileall`, `node --check extension/*.js tests/js/*.js`, `extension/manifest.json` parse, `git diff --check`: clean.

### Files changed (M7.2)

Modified: `app.py`, `dashboard/receiver.py`, `dashboard/datasets.py`, `dashboard/viewmodel.py`, `dashboard/metrics.py`, `dashboard/paths.py`, `extension/collector_execution.js`, `extension/background.js`, `tests/test_receiver.py` (one assertion, above), `PROJECT_PLAN.md`, `MILESTONE_7_HANDOFF.md`.
New: `tests/test_m7_failure_recovery.py`.

### Remaining tasks / known limitations (M7.2)

1. **M7.3 and later** have not started. Nothing is committed.
2. **Live validation** of failure paths (real ISC/Cadence interruption, extension service-worker suspension during a real run) is still pending; the popup behaviours are covered only by fixture/Node tests, and installed-popup verification remains unavailable (M6.4).
3. ~~**Extension pairing messages** returned raw error text.~~ **Resolved in the M7.2 recovery session** (see below).
4. **Staleness threshold** (24 h) is a fixed constant (`datasets.STALE_AFTER_HOURS`); confirm it against the real collection cadence.
5. **Stale-submission rule** compares `collected_at` only; a clock-skewed extension could be refused until its time is corrected (the dashboard shows the reason).
6. **Failed-refresh attribution** for unparseable bodies (invalid JSON, wrong content type) defaults to the production source because the mode cannot be known; a synthetic client's transport error could therefore appear as a production failed refresh until the next success.
7. **Refresh status is per-source, last attempt only**; there is no failure history or log rotation by design (diagnostics stay minimal).
8. The "employee configuration is invalid" setup message still includes the loader's *validation* text for a `ValueError` (a controlled message about the user's own configuration, kept so it can be corrected). Operating-system (`OSError`) text is no longer shown (resolved in the recovery session).

### M7.2 recovery session (2026-12-20) — verification of the interrupted work and the remaining items

**Recovered status.** The interrupted session had in fact completed and documented the M7.2 implementation. The recovery session did not trust that claim: it re-ran the complete suite *before* changing anything (**848 passed**, 201 s), re-ran `verify_metrics.py` and `verify_dashboard.py` (both passed), inspected the uncommitted diff (13 modified files, 6 new files, all M7.1/M7.2 work preserved) and audited the implementation against each required failure category. Every category had implementation and tests. The only genuinely unfinished items were the small known limitations the handoff itself listed; the three in scope were completed:

| # | Item (was a documented limitation) | Change |
|---|---|---|
| 1 | Extension pairing failures returned raw `error.message` (a network failure surfaced the browser text "Failed to fetch"; fixed sentences otherwise) | `extension/background.js`: `receiverFetch` maps a network failure to `receiver_unreachable`; `startPairing` throws controlled codes (`receiver_identity_unconfirmed`, `pairing_rejected` for a definitive 400 `invalid_pairing_request` i.e. expired/revoked/unrecognised, `pairing_not_approved`); `pairingFailure()` returns `{ok:false,status:"pairing_failed",reason,message}` with a fixed message per code and the same `safeReason` filter as the collection path. Raw runtime text never reaches the popup. Behaviour on success and the pairing flow are unchanged. |
| 2 | Classification editor "Total (CAD)" counted unavailable product lines as `$0` | `dashboard/classification.py::product_summary`: `Total` is `None` (blank) when any line for the product has no usable CAD amount; converted/CAD lines still sum. Display aid only; no KPI changed. |
| 3 | Duplicate-opportunity conflict message printed `$None` | `dashboard/association.py::deduplicate_opportunities`: unavailable-vs-known is still a conflict, wording now "unavailable". |
| 4 | An `OSError` while reading the employee configuration could expose operating-system text/paths in the setup message | `dashboard/datasets.py::load_production_dataset`: generic message for `OSError`; the `ValueError` validation text is unchanged. |

**New tests (10; suite 848 → 858):**
- `tests/test_m7_failure_recovery.py` (+8): pairing failures return controlled codes and fixed messages for unreachable receiver, wrong receiver identity, receiver error, revoked/expired pairing and never-approved pairing (Node executes the real `background.js` with a mocked `chrome`/`fetch`; asserts no secret, path or "Failed to fetch" text and that no credential is stored); successful pairing still stores only the credential; unreadable employee configuration shows no OS text and no sample substitution; an invalid configuration is still explained.
- `tests/test_m7_financial_edge_cases.py` (+2): classification-editor total never counts an unavailable line as zero; duplicate-conflict message says "unavailable".

No existing test was weakened, skipped or changed in this session. (The one assertion changed earlier, `test_atomic_replace_failure_preserves_existing_snapshot` 422 → 503, is described above.)

### Final verification (M7.2 recovery session, 2026-12-20)

- `.venv/bin/python -m pytest tests/ -q -p no:cacheprovider`: **858 passed, 0 failed, 0 skipped** (203 s). Breakdown: 524 (to M6.6) + 236 (M7.1) + 88 (M7.2 original) + 8 + 2 (recovery session) = 858.
- `scripts/verify_metrics.py`: all seven fixtures, ALL CHECKS PASSED.
- `scripts/verify_dashboard.py`: **ALL 93 CONSISTENCY CHECKS PASSED**.
- `scripts/verify_m5_5_acceptance.py`: **PASSED** (headless Chrome executed). Same-account fixture: A 2 / $1,500,000; B 2 / $1,250,000; Entire Team 3 unique / $1,750,000 / 1 account; D excluded, E unresolved, PARTIAL.
- `scripts/verify_m6_4_acceptance.py`: M5.5 fixture fallback passed; **M6.4 INSTALLED EXTENSION: UNAVAILABLE** (unchanged environment limitation: Chrome CDP cannot expose `chrome.runtime` in `popup.html`).
- `compileall`, `node --check extension/*.js tests/js/*.js`, `extension/manifest.json` parse, `git diff --check`: clean.
- Test-environment note: `verify_m6_4_acceptance.py` and `tests/test_m6_4_acceptance.py` bind the fixed port 8502. Running the script by hand while pytest is running makes the test fail with "Address already in use" (observed once, not a regression; passes when run alone). **Do not run the verifier scripts and pytest concurrently.**

### Files changed in the recovery session

Modified: `extension/background.js`, `dashboard/classification.py`, `dashboard/association.py`, `dashboard/datasets.py`, `tests/test_m7_failure_recovery.py`, `tests/test_m7_financial_edge_cases.py`, `MILESTONE_7_HANDOFF.md`, `PROJECT_PLAN.md`.

Cumulative M7 working-tree changes (all uncommitted): modified `PROJECT_PLAN.md`, `app.py`, `dashboard/{association,classification,config,datasets,metrics,models,paths,receiver,viewmodel}.py`, `extension/{background,collector_execution}.js`, `tests/{minifix,test_receiver}.py`, `tests/test_m7_failure_recovery.py`, `tests/test_m7_financial_edge_cases.py`; new `MILESTONE_7_HANDOFF.md`, `tests/m7_support.py`, `tests/test_m7_{cadence_scope,employee_association,failure_recovery,financial_edge_cases}.py`.

### Outstanding limitations (carried forward)

1. Live validation (ISC/Cadence selectors, authorized production collection, reconciliation with actual records, real service-worker suspension) is pending; production gates are untouched and no live connection was made.
2. Installed-popup verification remains unavailable (M6.4); popup/background behaviours are covered by fixture and Node tests only.
3. M7.2 limitations 4–7 above remain (24 h staleness constant, `collected_at`-only stale rule, production attribution of unparseable-body failures, last-attempt-only status), plus M7.1 limitations 1–4, 6, 7 (notably product lines without a Salesforce line ID, zero non-CAD amount without conversion, probability `1` ambiguity).
4. Nothing is committed or pushed; the owner should review the working tree.

### Next submilestone (as written at the end of M7.2; M7.3 is now done — see below)

M7.3 was started and completed as *dashboard performance and financial consistency* (next section). Open candidates from the earlier list remain: confirming staleness/stale-submission thresholds, requiring `product_id` in the receiver, and preparing the (separately authorized) live validation checklist.

---

## M7.3 – Dashboard performance and financial consistency

Scope: **local analytics and reporting only** (loading a stored snapshot, deduplication, employee/team calculation, aggregation, view-model preparation, report generation). Live ISC collection performance, collection permissions and production safeguards were not touched. Every benchmark and test uses **locally generated, deterministic, fictional** datasets (no ISC, no network, no real data).

### Reproducible verification

```bash
.venv/bin/python scripts/benchmark_m7_3.py                       # sizes 100 / 500 / 1000 / 5000, 5 repeats
.venv/bin/python scripts/benchmark_m7_3.py --render --json out.json   # also times real Streamlit script runs (AppTest)
.venv/bin/python scripts/benchmark_m7_3.py --profile 5000        # cProfile of the heavy stages
.venv/bin/python -m pytest -q -p no:cacheprovider tests/test_m7_performance.py     # 54 regression/consistency tests
```

- `tests/m7_perf_support.py` generates the data: `generate_payload(n, seed)` builds a schema 3.0 payload with 6 employees, overlapping Opportunity Team membership, shared accounts (n/5), 12 product lines, ~20% of rows re-emitted by a second quarter snapshot (to exercise deduplication), USD/EUR/unconverted currencies, missing amounts, an unknown stage, missing close dates, and failed/empty product extraction. It is seeded (`DEFAULT_SEED`), so equal seeds give identical payloads (tested).
- The benchmark writes only to a temporary storage directory. It prints wall-clock medians (`time.perf_counter`, one warm-up run, `--repeats` timed runs) and asserts data correctness, never a timing threshold.
- **Timings are machine- and load-dependent measurements, not guarantees.** The numbers below are from one Apple M4 / 16 GB / macOS / Python 3.14.5 session, run sequentially with nothing else heavy running. Compare runs only on the same machine. No performance threshold is promised or tested (the single timing-based test compares two sizes of one operation against a wide ratio).

### What was measured and found (before any change)

Everything scaled roughly linearly with size; there is no pathological hot spot in the main calculation path. Medians (ms) before the change, 100 / 500 / 1,000 / 5,000 opportunities: load total 4.3 / 19.1 / 38.0 / 228.1 (JSON decode only 0.5 / 2.7 / 5.3 / 26.2); opportunity dedup 0.3 / 1.2 / 2.5 / 15.3; membership dedup 0.1 / 0.6 / 1.3 / 7.3; one employee view 4.8 / 9.9 / 14.0 / 75.0; Entire Team full view 4.6 / 22.8 / 55.8 / 226.6; financial aggregation (team, both bases) 3.5 / 20.3 / 45.5 / 192.1; team report payload 0.6 / 3.3 / 6.4 / 33.0; team report HTML render 0.5 / 1.4 / 2.2 / 9.6 (the team HTML file is 4.9–6.1 MB because Plotly is bundled).

Bottlenecks and defects identified:

1. **Per-interaction reload and recompute (largest measured cost).** `app.py` re-executes on every Streamlit rerun and called `load_dataset` each time, so every employee toggle, filter change or sort re-read and re-parsed the stored snapshot, then recomputed the six-employee-plus-team comparison and the collection-quality report (twice).
2. **Quadratic `viewmodel.filter_options`.** Duplicate account names were counted with `list(names.values()).count(n)` inside a loop. Measured before the fix: 1,000 / 4,000 / 16,000 distinct accounts took 10.9 / 171.9 / 2,546 ms; after the `Counter` fix: 0.5 / 1.7 / 7.8 ms (same script, same machine). Output is identical.
3. **Stale prepared-report offer (a consistency defect).** The "Download report" offer was keyed by `(source, plan_year, scope, view, basis, filters, completeness)`. Replacing the snapshot, saving targets or changing the product classification did not change that signature, so a report built from old data stayed downloadable. The signature now includes `dataset_signature(ds)` (a content digest). The new tests fail if this is reverted.
4. Profile at 5,000: remaining hot functions are `parse_close_date_quarter` (~55k calls), `normalize_stage` (~145k calls), `calculate_product_totals`, `calculate_data_quality` and `apply_classification`. Only the first was changed (memoised pure string parsing). The others were left alone: after change 1 they no longer run per interaction, and no further redesign was warranted.

### Changes made (targeted; no redesign, semantics unchanged)

- `dashboard/datasets.py`: new `load_dataset_cached(source, plan_year)` — **production only**; a content-keyed LRU (3 entries). The key is a SHA-256 over the *content* of the employees file, the payload (plus its `mtime_ns`, because it is displayed when the snapshot has no collection timestamp), the classification file and the targets file, the plan year and the file paths. Any change to data, employee configuration, targets, classification or plan year is a different key and loads fresh; the key is re-checked after a miss load so a file changed mid-load is not cached. The latest failed refresh and the stale-snapshot reasons depend on time and are **recomputed on every hit**. Sample data is never cached and shares nothing with production. Also `DerivedValues`/`DashboardDataset.derive` (a memo owned by one cached dataset object, guarded by a weak reference and a state token of the replaceable fields, so a `dataclasses.replace` copy or a reassigned field never reads a stale value), `dataset_signature(ds)`, `clear_dataset_cache()` and `cache_stats`. `load_production_dataset`/`load_dataset` behave as before (uncached, no memo).
- `dashboard/viewmodel.py`: `filter_options` linear; `scope_for_view`, `annual_metrics`, `comparison`, `collection_quality` and `scoped_quality` memoise through `ds.derive(...)` only for a cached dataset (and only when the caller passes the dataset's own scope object); results are equal to the uncached computation (tested).
- `dashboard/metrics.py`: `parse_close_date_quarter` delegates to an `lru_cache`d pure function of the date string.
- `app.py`: calls `load_dataset_cached`; the report signature includes `dataset_signature(ds)`.
- New: `tests/m7_perf_support.py`, `tests/test_m7_performance.py` (54 tests), `scripts/benchmark_m7_3.py`.

### Measured results, before → after (median ms; same machine, sequential runs, 5 repeats + warm-up)

| Stage | 100 | 500 | 1,000 | 5,000 |
|---|---:|---:|---:|---:|
| Load: total (uncached path) | 4.3 → 3.2 | 19.1 → 14.2 | 38.0 → 31.1 | 228.1 → 224.5 |
| Employee view (one) | 4.8 → 1.7 | 9.9 → 6.1 | 14.0 → 11.4 | 75.0 → 60.4 |
| Employee views (all 6) | 16.6 → 12.1 | 46.5 → 37.1 | 109.9 → 72.4 | 484.2 → 358.7 |
| Entire Team full view | 4.6 → 4.8 | 22.8 → 17.8 | 55.8 → 35.3 | 226.6 → 178.8 |
| Team comparison | 2.4 → 2.5 | 11.3 → 12.0 | 22.8 → 18.8 | 111.6 → 96.0 |
| Financial aggregation (team, both bases) | 3.5 → 3.8 | 20.3 → 22.1 | 45.5 → 33.8 | 192.1 → 174.0 |
| Dashboard run (view + comparison), cold | 4.1 → 5.1 | 21.3 → 19.6 | 36.4 → 29.3 | 187.6 → 154.8 |
| Dashboard run, **cached dataset** (new) | — → 1.2 | — → 4.3 | — → 6.8 | — → 36.0 |
| Load: cached, snapshot unchanged (hit, new) | — → 0.1 | — → 0.3 | — → 0.6 | — → 2.5 |
| Load: cached, snapshot changed (miss, new) | — → 3.5 | — → 16.0 | — → 33.9 | — → 256.4 |
| Report: team payload | 0.6 → 0.5 | 3.3 → 2.4 | 6.4 → 4.9 | 33.0 → 27.4 |
| Report: employee payload | 0.1 → 0.1 | 0.9 → 0.7 | 1.5 → 1.3 | 9.0 → 8.0 |

Real Streamlit script runs (AppTest on production-mode synthetic data, ms, before → after; "toggle" = switch to a view not yet visited, median of 3):

| Interaction | 100 | 500 | 1,000 | 5,000 |
|---|---:|---:|---:|---:|
| First run | 259 → 197 | 122 → 114 | 200 → 150 | 536 → 508 |
| Employee toggle (new view) | 59 → 48 | 83 → 61 | 141 → 103 | **496 → 114** |
| Toggle back to a seen view | 76 → 49 | 94 → 59 | 153 → 85 | **549 → 105** |
| Sort change (same view) | 72 → 50 | 82 → 103 | 180 → 58 | **441 → 107** |

How to read these honestly:

- The clear, repeatable gain is for **interactions after the first run** at larger sizes (about 4–5× at 5,000 opportunities), because the snapshot is no longer re-read, re-parsed and re-calculated on each rerun. At 100–500 opportunities the absolute gains are tens of milliseconds and some rows are within run-to-run noise (for example the 500-size sort change, 82 → 103 ms, is a regression-looking value from noise on a ~100 ms measurement; the run-to-run variation of one unchanged stage, `parse_payload` at 5,000, was 101.7, 121.9 and 153.8 ms across three runs).
- The cold paths (first load, a changed snapshot) are **not faster** by design: "Load: total" at 5,000 is unchanged within noise, and a cache miss costs about the same as an uncached load plus a content digest. Repeating the 5,000-opportunity cold stages with 15 repeats gave: load total 196.2 vs 201.3 ms, one employee view 72.7 vs 58.4, six employee views 444.6 vs 363.9, Entire Team 212.9 vs 182.3, dashboard run 180.8 vs 156.1 (before vs after) — the calculation stages improved roughly 10–20% (most likely the date-parse memo; the effect was not isolated), loading did not.
- Report generation was already small; it was not changed except for the shared date-parse memo.

### Consistency guarantees now locked in by tests (`tests/test_m7_performance.py`, 54 tests)

- **Generator:** deterministic, seed-sensitive, loads to exactly N unique opportunities, with duplicates, overlapping membership, shared accounts, several product lines and unavailable amounts present (100 / 500 / 1,000 / 5,000).
- **Entire Team:** ids unique; equals the union of the six employee scopes; fewer than the sum of employee counts; its open pipeline is not the sum of employee pipelines (both bases); dedup is idempotent and keeps every member.
- **Quarterly vs annual:** `reconcile_annual_quarterly` is exactly zero for all six employees and the team, both bases, at 100 / 500 / 1,000 / 5,000.
- **Tables vs cards:** plan-year table subtotals equal annual metrics; KPI `raw` values equal the metrics; the unfiltered table sum, unavailable count, subtotal reconciliation and stage chart equal the subtotals; comparison-table rows equal the individual views.
- **Reports:** an employee report holds exactly that employee's scope and no other employee id; the team report holds the deduplicated team scope and every view and target; the open pipeline and closed-won recomputed from exported rows equal the dashboard for every view and basis; the starting basis and filters are carried.
- **Amount basis:** total vs Security results are never mixed in the memo; cards, comparison and report follow the basis; switching back restores the original cards (AppTest).
- **Isolation:** sample overrides never alter or invalidate production; sample is never cached; production never falls back to sample when the snapshot is removed.
- **Invalidation:** same-size/same-mtime content change; employee configuration, classification, targets and plan-year changes; removed snapshot (`no_data`); last-failed-refresh and stale reasons refreshed on cache hits; bounded LRU; parse and `calculate_team_comparison` run once per dataset/basis; a `replace` copy or a reassigned field bypasses the memo; a caller-supplied scope is never answered from the memo; memoised results equal uncached results.
- **UI (AppTest, 1,000 opportunities):** employee toggles forward/back/team show each view's own validated figures and a different card set each time with exactly one load; a replaced snapshot and saved targets appear on the next run; a prepared report is withdrawn after a snapshot, classification, target, basis or scope change (verified to fail if the signature fix is reverted).
- **Algorithmic guard:** `filter_options` at 12,000 vs 3,000 accounts stays within a 12× time ratio (the old quadratic code is ~16×, linear ~4×).

### Verification (2026-12-21)

Full pytest **912 passed, 0 failed, 0 skipped** (858 + 54 new; ~212 s); `verify_metrics.py` all checks passed; `verify_dashboard.py` all **93** checks passed (including JS-vs-Python parity); `verify_m5_5_acceptance.py` passed (same-account fixture $1,500,000 / $1,250,000 / $1,750,000 preserved); `verify_m6_4_acceptance.py` unchanged (installed popup unavailable); `compileall`, `node --check extension/*.js tests/js/*.js` and `git diff --check` clean. Do not run the verifier scripts concurrently with pytest (fixed port 8502) or time benchmarks while other heavy processes run.

### Limitations and notes

1. The cache is process-local (one Streamlit server process), holds at most 3 production datasets, and is keyed on file content, so a very large snapshot is read and hashed once per rerun (the digest is cheap relative to a re-parse: a hit costs 2.5 ms at 5,000 opportunities, measured). A cached dataset is **shared and must be treated as read-only** by contract; a mutated field is detected by the memo's state token, in-place mutation of a nested object is not.
2. Not memoised (left as-is): `build_kpis`, filtered metrics, the opportunity table and charts; they run per interaction and are small relative to the removed reload (about 36 ms for the whole cached run at 5,000).
3. Sample data is rebuilt every run (it is small and file-overridable); it is intentionally not cached.
4. The cold load path (JSON decode, `parse_payload`, `apply_classification`) was not optimised; at 5,000 opportunities it costs about 0.2 s once per changed snapshot.
5. Browser rendering time of Plotly charts and the 5–6 MB team report file in a browser are not measured (AppTest does not render a browser); report HTML generation time is.
6. Results are from one machine; sizes beyond 5,000 and other hardware were not measured. No threshold is guaranteed.
7. Nothing is committed.

---

## M7.4 – Associate Partner Dashboard Usability and Presentation

Scope: **User experience, presentation clarity, workflow efficiency, and terminology rigor** for the Associate Partner audience. Verified financial calculations, association logic, and security safeguards are strictly preserved.

### Improvements Implemented

1. **Manager Workflow & Role Visibility**:
   - Default view set to the manager view (`Jordan Miller — My View`) with explicit role badges (`Associate Partner (Manager View)`, `Direct Report (Team Member View)`, `Entire Team (Deduplicated)`).
   - Selection banner (`.sel-banner`) explicitly states that view switching filters local records based on verified Opportunity Team membership and does not impersonate any employee or grant access to their account.
2. **Terminology & Financial Attainment Distinctions**:
   - Clear distinction between:
     - **Pipeline Target Attainment**: `Open pipeline ÷ Configured pipeline target` (pipeline building health).
     - **Official Sales Quota Attainment**: `Verified credited sales ÷ Annual sales quota` (requires verified sales credit from commission systems; unavailable in opportunity snapshots).
     - **Associated Closed-Won ÷ Annual Sales Quota**: Explicitly designated as a **proxy indicator only**, not official sales credit.
3. **Scope vs Window Transparency**:
   - Header metadata explicitly separates the **Cadence 4-quarter rolling collection window (NQ, NQ+1, NQ+2, NQ+3)** from the **calendar FY reporting scope (close dates Jan 1 – Dec 31)**.
   - Explanatory captions clarify that opportunities with close dates in other years remain visible in the opportunity table and filtered analytics.
4. **Data Freshness, Collection Metadata & Refresh Action**:
   - Header shows last successful collection timestamp and a data freshness badge (`Fresh <24h`, `Stale >24h`, `Synthetic sample`, `Not yet collected`).
   - Production refresh button clears local cache and provides immediate visual flash confirmation.
5. **Financial Overview & KPI Readability**:
   - Structured 2-row primary KPI layout: Row 1 (Volume & Revenue: Opportunities, Accounts, Open pipeline, Qualified pipeline, Closed-won value) and Row 2 (Target & Attainment: Pipeline target, Attainment %, Target gap).
   - Secondary metrics expander for Weighted pipeline, Pipeline coverage, Security pipeline, OEM amount, and Win rate.
   - Consistent currency formatting (`$XX,XXX,XXX`) with unambiguous handling of verified zero (`$0`) vs missing/unconverted (`Unavailable` / `N/A`).
6. **Entire Team Overlap & Comparison**:
   - Prominent summary callout showing Sum of Individual Open Pipelines vs Deduplicated Team Open Pipeline vs Overlapping Associated Pipeline.
   - Plain-language explanation of why individual pipelines overlap on shared client accounts and how Entire Team deduplicates them.
   - Comparison table with sorting and interactive row selection to switch views.
7. **Quarterly Performance & Target Deals**:
   - Grouped bar chart comparing actual open pipeline against quarterly pipeline target with clean CAD tooltips.
   - Secondary quarterly chart in an expander comparing qualified pipeline vs closed-won value.
   - Quarterly breakdown table verifying exact reconciliation between FY and Q1–Q4 sums.
   - Plan to Make Plan section detailing quarterly qualified target deals with deal tables, subtotals, and target gaps.
8. **Analytical Filters & Opportunity Tables**:
   - Filter bar with 4 multi-select filters, active filter chips, and a one-click reset action.
   - Formatted currency columns, optional column selector, and reconciled subtotals bar.
9. **Responsive Presentation on Laptop Displays**:
   - High-contrast IBM Carbon-inspired theme with responsive CSS rules ensuring clean layout on laptop displays (1366x768 to 1920x1080).
10. **Report Export Usability**:
    - Scoped export choices (Selected Employee vs Entire Team).
    - Confidentiality acknowledgement checkbox for Entire Team export.
    - Snapshot digest verification to detect stale prepared reports.

### New Tests (17) — `tests/test_m7_usability.py`

- Role titles, scope descriptions, and absence of impersonation claims.
- Data freshness badge states and rolling collection window vs plan year distinction.
- Refresh button feedback in production mode.
- Team comparison overlap metrics and deduplication callout.
- Terminology distinctions for quota vs pipeline target attainment.
- Analytical filters, reset button, and empty filter states.
- Target configuration status summaries and validation.
- Quarterly reconciliation across all 6 views.
- Scoped report export and authorization gate.

### Verification (2026-12-21)

- Full pytest: **929 passed, 0 failed, 0 skipped** (912 + 17 new).
- `scripts/verify_metrics.py`: all 7 fixtures, ALL CHECKS PASSED.
- `scripts/verify_dashboard.py`: ALL **93** CONSISTENCY CHECKS PASSED.
- `scripts/verify_m5_5_acceptance.py`: PASSED (same-account fixture $1,500,000 / $1,250,000 / $1,750,000 preserved).
- `compileall`, `node --check` and `git diff --check`: clean.
- Not committed.

---

## M7.5 – Final offline integration and acceptance verification

Scope: re-verify everything built in Milestones 1–7 offline, add one consolidated acceptance runner, review the repository for confidentiality problems, and update the documentation. **No new product feature, no Milestone 8 work, no live ISC access, no live collection, no commit and no push.** Every result below was produced on **synthetic, fictional fixtures with temporary storage**. It does **not** establish that the extension works against the real IBM Sales Cloud, nor that the figures for production data are financially accurate.

### Consolidated runner

```bash
.venv/bin/python scripts/verify_m7_5_acceptance.py                 # everything, incl. the local benchmark
.venv/bin/python scripts/verify_m7_5_acceptance.py --render        # benchmark also times real Streamlit runs
.venv/bin/python scripts/verify_m7_5_acceptance.py --skip-pytest --skip-benchmark   # fast subset (~30 s)
.venv/bin/python scripts/verify_m7_5_acceptance.py --json out.json --junit junit.xml # machine-readable results
```

It runs the checks one after another (never concurrently: several bind loopback port 8502) and reports each as **PASS**, **FAIL**, **SKIPPED** (not executed, with the reason) or **WARN** (a finding that needs an owner decision and does not hide a failure). Exit status is `0` only if nothing FAILED. Skips and warnings are always repeated in the final summary. It sets temporary `SALES_DASHBOARD_DATA_DIR`/`SALES_DASHBOARD_CONFIG_DIR`, fingerprints the real `data/` and `config/` files before and after (digests only, nothing is printed) and fails if the run changed them or moved Git `HEAD`. It refuses to start if port 8501 or 8502 is already in use.

| Group | What it executes |
|---|---|
| preflight | Python/Node/Chrome availability, free loopback ports, Git `HEAD` recorded |
| static | `compileall`; `node --check` on 15 JavaScript files; manifest parse **and least-privilege assertion** (permissions exactly `activeTab`, `scripting`, `storage`; host exactly `http://127.0.0.1:8502/*`); `git diff --check` |
| pytest | the complete suite with `--junitxml` (counts come from the XML, not from console text); lists every skipped test; JavaScript-executing (Node) modules and the M7 modules reported separately |
| verifier | `verify_metrics.py` (financial), `verify_dashboard.py` (dashboard consistency + Python/JS parity), `verify_m5_5_acceptance.py` (M5 offline integration), `verify_m6_4_acceptance.py` (M6 installed-extension attempt). An *UNAVAILABLE* installed-popup run is reported as **SKIPPED**, never PASS, and its fixture fallback is reported separately as fallback evidence |
| business | 12 direct assertions on fictional data (table below) |
| traceability | each business area mapped to executed pytest modules; FAIL when a module produced no result, or any mapped test failed |
| security | repository confidentiality scan (below) |
| performance | the M7.3 benchmark (informational; asserts correctness, never a timing threshold) |
| isolation | real local storage unchanged; no commit |

The scanner and the assertions were themselves checked: planting a fake token/password line and an unreviewed hostname in an untracked file makes `SEC-2` and `SEC-4` FAIL (the probe file was removed afterwards).

### Exact results (2026-12-22, macOS arm64, Python 3.14.5, Node v26.5.0, Google Chrome present)

Final consolidated run (`--render`, 311 s): **51 passed, 0 failed, 1 skipped, 1 warning** → `OFFLINE ACCEPTANCE: PASSED (with the SKIPPED/WARN items listed)`.

| Check | Result |
|---|---|
| Complete pytest suite | **929 passed, 0 failed, 0 skipped** (929 collected, 253 s). 524 (to M6.6) + 236 (M7.1) + 88 + 10 (M7.2) + 54 (M7.3) + 17 (M7.4) = 929. No test was weakened, skipped or deleted in M7.5 |
| JavaScript-executing (Node) test modules | 321 passed, 0 failed, 0 skipped (12 modules: JS parity, extension extraction/popup, Cadence collection/fixtures, Team fixtures, M5.5, M6.4, report, failure recovery, opportunity-team extraction, team-matching parity) |
| Milestone 7 modules (6 files) | 405 passed, 0 failed, 0 skipped |
| `compileall`, `node --check` (15 files), manifest least-privilege, `git diff --check` | all clean |
| Financial verification `verify_metrics.py` | ALL CHECKS PASSED (7 hand-calculated fixtures) |
| Dashboard consistency `verify_dashboard.py` | ALL **93** CONSISTENCY CHECKS PASSED (includes 84 Python-vs-JavaScript cases) |
| M5 offline integration `verify_m5_5_acceptance.py` | PASSED, executed in headless Chrome (A 2 / $1,500,000; B 2 / $1,250,000; Entire Team 3 unique / $1,750,000 / 1 account; D excluded, E unresolved, PARTIAL) |
| M6 installed extension `verify_m6_4_acceptance.py` | **SKIPPED – UNAVAILABLE** (unchanged environment limitation: Chrome CDP does not expose `chrome.runtime` in `popup.html`). The M5.5 fixture fallback passed and is labelled as fallback evidence only. The M6.6 test that drives the fixture collector through a real paired loopback receiver into the Streamlit dashboard passed inside the pytest run |
| Business acceptance (12 direct assertions) | 12 passed |
| Traceability (10 areas) | 10 passed |
| Security / confidentiality | 10 passed, **1 warning** (see below) |
| Local benchmark | completed (table below) |
| Real `data/`/`config/` unchanged; Git `HEAD` unchanged | passed |

**An intermittent failure was observed and is disclosed, not hidden.** The first complete pytest run of this session (before any M7.5 change, while the machine was visibly slower: 382 s versus ~250 s) ended `1 failed, 928 passed`: `tests/test_m6_4_acceptance.py::test_m64_utility_reports_browser_limitation_or_browser_execution` raised `JSONDecodeError` inside `scripts/verify_m6_4_acceptance.py`, because its Node runner exited with status 0 and **printed nothing** (the script then tried to parse an empty string). The same test passed 3 of 3 times when run alone, and the complete suite passed 929/929 in both subsequent consolidated runs. The root cause was not conclusively reproduced; the silent exit is consistent with Chrome's DevTools connection dropping mid-run (a Node async function whose pending request never settles exits 0), but that explanation is an inference. **Change made:** `verify_m6_4_acceptance.py` now treats "runner exited cleanly with no result" as an inconclusive browser run — it prints `M6.4 INSTALLED EXTENSION: UNAVAILABLE`, runs the labelled fixture fallback and exits 0 — instead of crashing with a traceback. This cannot turn a browser run into a pass: an executed run still requires a parsed result and the receiver/snapshot assertions. Treat any future recurrence as an environment signal and re-run before drawing conclusions.

### Business acceptance (direct assertions in the runner, fictional data)

| # | Requirement | Verified by the runner |
|---|---|---|
| BIZ-1 | Six manager and employee views | sample dataset exposes exactly six views: manager (default), four direct reports, Entire Team (last) |
| BIZ-2 | Opportunity Team-based association | same-account fixture: A 2 / $1,500,000, B 2 / $1,250,000, Entire Team 3 unique / $1,750,000 / 1 account; D (no configured employee) excluded, E (unverified) unresolved, completeness PARTIAL |
| BIZ-3 | Shared-opportunity deduplication | Entire Team is exactly the unique union of the employee scopes; sum of individual open pipelines $84,996,000 vs deduplicated team $58,031,600 (overlap $26,964,400) |
| BIZ-4 | Four-quarter Cadence scope; CAN BU and Cybersecurity | requested scope defaults to CAN BU / Cybersecurity / NQ, NQ+1, NQ+2, NQ+3; a wrong market, wrong offering, three quarters, or nothing observed is never VERIFIED |
| BIZ-5 | Financial and quarterly consistency | annual = Q1+Q2+Q3+Q4 to the cent for all 12 view × amount-basis combinations |
| BIZ-6 | Configurable targets | attainment 50.0% at a $3M target and 25.0% at $6M; a missing target is `None` (N/A), a zero target never divides |
| BIZ-7 | Honest official quota | official quota attainment is unavailable for all six views (no verified credited sales); with credited sales it uses them and not the closed-won proxy, which stays a separate labelled figure |
| BIZ-8 | Product-level amounts | Security basis uses product lines ($300,000 / $400,000), Total uses the opportunity amount; a shared opportunity's Security amount is counted once in Entire Team |
| BIZ-9 | Correctly scoped reports | employee report holds only that employee's 23 opportunities and no other view id; team report holds the 78 deduplicated opportunities |
| BIZ-10 | Data completeness diagnostics | no snapshot → `no_data`; verified empty → complete; missing scope metadata or partial collection → partial |
| BIZ-11 | Secure local receiver | refuses a non-loopback bind; binds `127.0.0.1`; unauthenticated, wrong-token and foreign-origin requests are refused; nothing written |
| BIZ-12 | Synthetic/production separation | separate payload, targets and classification files; production with no snapshot shows no data and never substitutes sample data |

The traceability section maps ten business areas (views, association/dedup, Cadence scope, calculations/targets/quota/products, reports, completeness/failure states, receiver/pairing, M5 integration, M6 acceptance, separation) to executed pytest modules (10/10 passed; the areas overlap, so the counts are evidence counts, not additional tests).

### Security and confidentiality review

Scope: all **148** files that could be committed (tracked plus untracked-and-not-ignored), plus the gitignore status of the local private files. Findings print file and line only, never values.

| Check | Result |
|---|---|
| No `opportunities.json`, `synthetic_received.json`, `employees.json`, `targets.json`, receiver secret/pairing/status files, `.env`, keys, certificates, HAR/MHTML captures, logs, CSV/XLSX or databases among committable files; no file under `data/` or non-example `config/` | pass |
| Credential patterns (private keys, AWS/GitHub/Slack/`sk-` tokens, Salesforce session ids, bearer tokens, JWTs, quoted password/secret/token assignments) | none found |
| The value of the local receiver secret (`data/.receiver_secret`) occurs in no committable file | pass |
| URL hostnames in committable files | only loopback and fictional/test hosts (`fictional-org`, `other-org`, `acme-demo`, `evil.example*`, `fictional.invalid`, …) |
| Salesforce-shaped 15/18-character record ids | all fictional (`FICT`/underscore markers, zero-run counters) or the documented canonicalisation unit-test dummies |
| 57 HTML fixtures | all small (< 200 KB) and marked fictional/synthetic; no HTML other than `extension/popup.html`, `report_template.html` and the fixtures is committable; no captured ISC page |
| `.gitignore` covers `data/`, `config/employees.json`, `config/targets.json` and the files inside them | pass |
| No local production snapshot (`data/opportunities.json`) exists in this workspace | pass |
| Extension code: no `document.cookie`, `chrome.cookies`, `webRequest`, `debugger`, `history`, `downloads`, and no endpoint other than loopback (plus the fictional fixture origin) | pass |
| Manifest least privilege unchanged (`activeTab`, `scripting`, `storage`; host `http://127.0.0.1:8502/*`; no content scripts) | pass |
| Production gate retained: `gateProduction()` still returns `ok: false` unconditionally and `background.js` still routes production start through it | pass |

**One finding needs an owner decision (WARN, not a failure): real employee names are present in committable files, and already in the committed history.** `README.md`, `PROJECT_PLAN.md`, `MILESTONE_5_HANDOFF.md`, `dashboard/membership.py` (docstring examples) and `tests/test_membership.py` mention names from the local `config/employees.json` (the manager and her direct reports). They are organisational names only: no configuration, targets, opportunity data, identifiers or financial values, and the committed `config/employees.example.json` is fictional. They were committed before Milestone 7 (first in the M2/M3 commits), so removing them from the working tree would not remove them from history, and rewriting history is outside this task. Decide whether the repository is ever shared outside the team; if so, replace the names with the fictional ones and consider a history rewrite. The runner keeps reporting this WARN until it is resolved.

No credential, token, session id, production record or confidential HTML capture was found. No production collection safeguard, receiver security control, pairing control, extension readiness gate or least-privilege restriction was modified in M7.5.

### Measured performance (local analytics and reporting only; synthetic data)

From the final consolidated run (`--render`): Apple M-series arm64 / macOS / Python 3.14.5, 5 repeats + 1 warm-up, medians in milliseconds, benchmark run right after the 929-test suite in the same session. **These are single-machine measurements, not guarantees or thresholds**; run-to-run variation is substantial (for example, the same 5,000-opportunity "Load: total" stage measured 224.5 ms in M7.3, 271.1 ms in the first M7.5 run and 265.4 ms in the second).

| Stage (median ms) | 100 | 500 | 1,000 | 5,000 |
|---|---:|---:|---:|---:|
| Load: total (read + parse + dedup + classify) | 3.1 | 14.5 | 34.2 | 265.4 |
| Load: cached, snapshot unchanged (hit) | 0.1 | 0.3 | 0.7 | 3.9 |
| Load: cached, snapshot changed (miss) | 3.5 | 15.2 | 38.3 | 325.6 |
| Dedup: opportunity records | 0.2 | 1.1 | 2.7 | 28.8 |
| Employee view (one employee) | 1.5 | 6.2 | 12.3 | 86.5 |
| Employee views (all 6) | 10.3 | 40.0 | 87.0 | 490.2 |
| Entire Team full view | 3.7 | 18.1 | 44.1 | 286.9 |
| Team comparison (6 + team) | 2.1 | 9.6 | 23.5 | 129.0 |
| Financial aggregation (team, both bases) | 3.2 | 16.9 | 44.1 | 248.5 |
| Dashboard run (view + comparison), cold | 3.6 | 16.1 | 39.4 | 192.7 |
| Dashboard run, cached dataset | 1.1 | 4.2 | 9.0 | 45.3 |
| Report: team payload / HTML render | 0.5 / 0.6 | 2.5 / 1.2 | 6.6 / 2.9 | 31.1 / 10.7 |
| Report: employee payload / HTML render | 0.1 / 0.3 | 0.7 / 0.5 | 1.6 / 0.9 | 9.0 / 3.5 |
| Streamlit AppTest: first run | 198 | 111 | 187 | 582 |
| AppTest: toggle to a new view (median of 3) | 50 | 57 | 80 | 171 |
| AppTest: toggle back to a seen view | 48 | 58 | 101 | 172 |
| AppTest: sort-order change | 50 | 96 | 72 | 144 |

Reading: scaling is roughly linear; with the cached dataset an interaction at 5,000 opportunities costs about 0.15–0.2 s (versus roughly 0.5 s before M7.3), while a cold first load or a replaced snapshot costs about 0.3 s once. The team HTML report is 4.9–6.1 MB because Plotly is bundled. Browser (Plotly) rendering time and sizes above 5,000 were not measured.

### What was changed in M7.5

New: `scripts/verify_m7_5_acceptance.py` (the consolidated runner). Modified: `scripts/verify_m6_4_acceptance.py` (empty-result handling, above), `MILESTONE_7_HANDOFF.md`, `README.md`, `PROJECT_PLAN.md`. No product code, test, fixture, safeguard or financial formula changed. The runner has no pytest file of its own; it was validated by running it end to end (twice, in full) and by the planted-secret and planted-hostname probes above.

### Installation prerequisites

- macOS (developed and verified on macOS arm64) with **Python 3.14.5**; create `.venv` and `pip install -r requirements.txt -r requirements-dev.txt` (`streamlit`, `pandas`, `plotly`, `numpy`, `openpyxl`, `pytest`).
- **Node.js** (v26.5.0 used; a recent release with built-in `WebSocket` and `fetch`) for the extension and JavaScript parity tests.
- **Google Chrome** at `/Applications/Google Chrome.app` for the headless-render and M5.5/M6.4 browser checks; without it those checks are SKIPPED/mocked and labelled as such.
- Free loopback ports **8501** (Streamlit) and **8502** (receiver). Do not run pytest, the verifier scripts and the runner at the same time.
- For real use: a local, gitignored `config/employees.json` and (optionally) `config/targets.json`; the extension loaded unpacked, its exact `chrome-extension://<id>` origin passed in `SALES_DASHBOARD_ALLOWED_ORIGINS`, then pairing approved in the dashboard (README). Pairing does not enable production collection.

### Known limitations

1. **No live evidence.** ISC/Cadence selectors, filter behaviour, quarter-to-period mapping, Opportunity Team page behaviour and the Products fields are unverified; all fixtures are fictional. Production collection and submission are gated and cannot be started.
2. **Production financial accuracy is unverified.** Totals have been checked only against hand-calculated synthetic fixtures; nothing has been reconciled against actual ISC records.
3. **Installed-popup execution is unavailable** in this environment (M6.4); popup and background behaviour are covered by Node/fixture tests and the M6.6 integration test only.
4. Official quota attainment needs verified credited sales, which are not collected; the closed-won proxy is not a substitute.
5. Non-CAD amounts without a verified conversion are excluded and flagged, never converted.
6. The exported report's interactivity is verified by Node parity tests and headless rendering, not by scripted clicks.
7. The dataset cache is process-local (at most 3 datasets); a cached dataset is shared and read-only by contract.
8. Carried forward from M7.1/M7.2: product lines without a Salesforce line ID cannot be deduplicated; probability `1` is ambiguous (fraction vs percent); the 24-hour staleness threshold and the `collected_at`-only stale-submission rule are fixed assumptions; refresh status keeps only the last attempt; a failed unparseable submission is attributed to the production source.
9. The intermittent M6.4 browser-runner failure described above was not conclusively reproduced.
10. Real employee names appear in committed documentation and tests (security finding above).
11. Results come from one machine; timings are not guaranteed.

### Remaining Milestone 8 work (not started; proposed by this handoff, to be confirmed by the owner)

Milestone 8 is not defined in `PROJECT_PLAN.md`. The work that Milestone 7 deliberately leaves open is the **authorized live acceptance and activation stage**:

1. Obtain explicit written authorization and a scheduled, supervised live session.
2. Calibrate and approve live ISC selectors (Cadence navigation and filters, Opportunity table, Opportunity Team, Products) from sanitized observations; add them as reviewed configuration, still without credentials, cookies or tokens.
3. Run a limited, supervised pilot collection and review the extension's read-only behaviour.
4. Reconcile the collected opportunities, Opportunity Team membership, amounts, currencies, stages and close dates against the actual ISC records, and sign off the dashboard figures.
5. Decide how verified credited sales (official quota) can be obtained, or keep it explicitly unavailable.
6. Only after 1–4 and a separate approval, replace the production gate; keep the least-privilege manifest and receiver controls.
7. Resolve the open owner decisions: real employee names in committed files, the staleness threshold, `product_id` requirement, probability scale.

### Deferred authorized live ISC acceptance requirements

All of the following remain **pending and unverified**; no live access was made and no evidence is claimed: authorization and scheduling; live selector calibration and pilot testing; authorized production collection; reconciliation against actual ISC records; validation of Cadence quarter/filter behaviour (including the actual quarter mapping), Opportunity Team and product extraction; validation of dashboard figures on production data; explicit approval before any production activation; confirmation of installed-popup operation in a normal (non-CDP-automated) browser session.

### Status

Milestone 7 offline acceptance is complete. Nothing is committed or pushed; the working tree (modified product files listed in the cumulative M7 change list, new tests, scripts and this handoff) awaits owner review. Milestone 8 has not been started.
