# Milestone 6 Final Handoff

Date: 2026-12-19

Status: **M6.1–M6.6 offline implementation and verification complete.** M6.5 updated fictional structural fixtures from sanitized manual observations only. The Streamlit dashboard remains bound to `127.0.0.1:8501`; its receiver is restricted to `127.0.0.1:8502`. Production extension collection and POST remain gated. No live IBM Sales Cloud access, production sales collection, commit, push, or Milestone 7 work was performed. Live ISC selector calibration, authorized production collection, and reconciliation against actual ISC records remain pending approved final acceptance; a live pilot is not currently scheduled.

## Completed

- Replaced the raw, wildcard-CORS listener in `app.py` with the receiver in `dashboard/receiver.py`. Only `POST /data` accepts payloads. The request Host must exactly match the bound loopback address and port. Other methods and routes fail closed.
- Receiver authentication uses a random local secret in `data/.receiver_secret`, created with owner-only permissions where supported. It is not derived from or related to IBM credentials. The production sidebar has a confirmed secret-revocation action. Requests without an Origin still require authentication; configured browser origins use an exact allowlist from `SALES_DASHBOARD_ALLOWED_ORIGINS`. Preflight is restricted to `OPTIONS /data` and listed origins. There is no wildcard CORS.
- Bounded accepted bodies to 5 MiB, opportunities and memberships to 5,000 each, products to 20,000, text fields to 2,000 characters, and socket reads to five seconds. Duplicate JSON keys, non-standard numeric constants, and non-ASCII authentication values are rejected. The HTTP server processes requests serially and persistence also uses a lock. Receiver request logging is disabled; responses do not echo tokens or payload data.
- Added strict schema 3.0 validation on top of the existing parser/models and `EmployeeMatcher`. It checks collection UUID/timestamp/source mode, the expected IBM Consulting Cadence identity, exact requested and observed CAN BU / Cybersecurity / NQ through NQ+3 scope, four period records, stable Salesforce record IDs, employee configuration references, membership source/status/evidence, products linked to known opportunities, finite financial values/currencies, complete collection status, duplicate conflicts, and replay identity. Claimed employee IDs are re-derived from local configured names. Verified no-match and verified-empty require distinct supporting evidence. Partial and legacy/account-level membership payloads are rejected.
- Successful payloads are minimized before storage. Only configured employee names/roles are retained; unrelated Opportunity Team names, raw attributes, extractor diagnostics, and URLs are discarded. Existing report escaping was verified with hostile opportunity text.
- Persistence uses atomic replacement, fsync where supported, and restrictive directory/file modes. Production and synthetic deliveries go to distinct snapshots. A collection ID with matching content is idempotent; reuse with different content is rejected. Accepted IDs and SHA-256 digests are retained in compact snapshot metadata until that snapshot is cleared. Failed validation or writes leave the previous snapshot unchanged.
- The confirmed **Clear local sales data** action removes `data/opportunities.json` and the legacy opportunity/product CSV exports only. It preserves employee configuration, targets, product classifications, synthetic snapshots, and the receiver secret.
- Updated the schema adapter to emit collection identity/source mode and bounded membership completeness evidence. Updated the README and project plan.

## Main Files

- `dashboard/receiver.py`: auth, request policy, validation, minimized serialization, replay handling, atomic persistence, and clear-data scope.
- `dashboard/paths.py`: controlled production/synthetic snapshot and receiver-secret paths.
- `app.py`: receiver startup plus confirmed clear and secret-revocation controls.
- `extension/popup_state.js` and `extension/opportunity_team_extract.js`: collection identity/source metadata and membership evidence.
- `tests/test_receiver.py`, `tests/test_app_ui.py`, and `tests/test_extension_popup.py`: receiver, clear-action, and adapter contract tests.
- `README.md` and `PROJECT_PLAN.md`: operator documentation and milestone status.

## Verification Results

All tests and fixtures use fictional data and isolated temporary storage.

- `.venv/bin/python -m pytest -q`: **521 passed**.
- `.venv/bin/python -m pytest -q tests/test_receiver.py tests/test_extension_popup.py`: **38 passed** after M6.2 pairing and readiness changes.
- `.venv/bin/python scripts/verify_m5_5_acceptance.py`: **M5.5R OFFLINE ACCEPTANCE: PASSED**, headless Chrome executed; A/B/team results were 2 / $1,500,000, 2 / $1,250,000, and 3 / $1,750,000 across one account.
- `.venv/bin/python scripts/verify_metrics.py`: **ALL CHECKS PASSED**, including all seven hand-calculated fixtures.
- `.venv/bin/python scripts/verify_dashboard.py`: **ALL 93 CONSISTENCY CHECKS PASSED**.
- `.venv/bin/python -m compileall -q app.py dashboard scripts tests`: passed.
- `node --check` for `extension/*.js` and `tests/js/*.js`: passed.
- Extension manifest JSON parsing: passed.
- `git diff --check`: passed.

## M6.2 Local Pairing and Configuration

Status: **M6.2 implemented and verified offline.** No live ISC access or production collection was performed.

- The dashboard can approve short-lived pairing requests initiated explicitly from the trusted extension popup.
- Pairing challenges expire after ten minutes. Approved application credentials expire after 24 hours and are stored only as SHA-256 digests on disk; revocation can invalidate one pairing or all pairings. Credential plaintext is delivered once to the extension and never written to source files or request URLs.
- `/identity` confirms receiver identity, readiness, schema 3.0, and the employee configuration fingerprint. `/pair/start` and `/pair/status` implement nonce-authenticated challenge/approval delivery. `/config` requires a valid pairing credential or legacy receiver secret and returns only employee IDs, names, aliases, roles, and Salesforce user IDs needed for matching.
- Payloads require the exact local employee configuration fingerprint. Target quotas, targets, classifications, credentials, and unrelated records are not included in the extension package.
- Browser origin and Host checks remain exact allowlist/loopback controls. Pairing and privileged routes do not accept arbitrary message types or caller-supplied tab/navigation destinations. The background worker accepts runtime messages only from `chrome-extension://<own-runtime-id>/` and keeps production start blocked until every readiness state passes.
- Manifest V3 retains only `activeTab`, `scripting`, and `storage`, plus loopback host permission. It has no live Salesforce host permission, `all_urls`, cookies, webRequest, debugger, broad navigation, or privileged cookie/session access.
- The popup displays receiver connectivity, pairing, employee configuration, schema compatibility, cadence scope, approved selector configuration, and production readiness as separate checks with remediation text.

### Exact setup and pairing procedure

1. Use the project environment and launch the dashboard: `SALES_DASHBOARD_ALLOWED_ORIGINS=<exact-extension-origin> .venv/bin/streamlit run app.py`.
2. Open `http://127.0.0.1:8501` and confirm `config/employees.json` is the intended local configuration.
3. Load the unpacked extension and copy its exact `chrome-extension://...` origin from `chrome://extensions`.
4. Add that exact origin only to `SALES_DASHBOARD_ALLOWED_ORIGINS` before starting the dashboard.
5. Open the extension popup and click **Pair local receiver**.
6. In the dashboard sidebar, open **Extension pairing**, select the pending request, confirm, and click **Approve pairing**.
7. Wait for the popup to complete credential pickup. Click **Verify configuration** and resolve every failed readiness row.
8. Use **Revoke paired credentials** to invalidate all application credentials, or revoke/rotate the legacy receiver secret from the existing production controls.

No live IBM Sales Cloud navigation or production collection is authorized by this stage.

## M6.3 Collector Execution

Status: **M6.3 implemented and verified offline.** The existing M5.3R orchestration is now the execution owner. M6.3 adds a trusted execution layer around it without adding a second collector or enabling live navigation.

- `extension/collector_execution.js` gates production and fixture modes, runs the existing `SFCadenceCollect.orchestrate()` path, builds schema 3.0 through `SFPopupState.buildPayload`, and submits only the fixed loopback `/data` endpoint.
- Production `start` is blocked in both the popup and `background.js`. `gateProduction()` rejects every production start until a later separately approved live-selector stage. It has no force-start or hidden bypass.
- Synthetic fixture execution requires exact fictional origin, explicit user-confirmed scope, a pairing credential, an employee fingerprint, exact CAN BU/Cybersecurity/NQ-through-NQ+3 observations, and synthetic source mode.
- A single active controller rejects concurrent runs. Stop cancellation marks the run stopped/incomplete. Service-worker suspension marks it interrupted and performs no restart or resume.
- Fixture/relevant-opportunity teams use per-opportunity deduplication/cache behavior from the existing Cadence orchestrator. Partial, cancelled, failed, or interrupted runs are not submitted. Only complete synthetic fixture payloads reach the isolated receiver.
- Submission uses `X-Receiver-Token`, retries at most twice with the same collection ID and identical body, and reports success only for receiver HTTP 200/201 with `stored` or `duplicate` status.
- Live Cadence navigation, live Opportunity/Team/Product page adapters, and approved production selectors remain disabled and unverified. No live ISC access was performed.

### Exact M6.3 setup

M6.3 fixture execution is test-only and synthetic. It is not exposed as a live production button. Run the isolated suites below against fictional data and temporary receiver storage. There is no setup that enables live collection.

## M6.4 Synthetic Offline Acceptance and Installed-Popup Attempt

Status: **M6.4 is strictly synthetic offline acceptance.** The utility uses fictional local fixtures, temporary employee/data paths, and an isolated loopback receiver. It does not access IBM Sales Cloud or collect production data. Its optional installed-popup attempt is unavailable in this environment: Chrome exposes the unpacked MV3 service-worker target, but CDP cannot load `popup.html` with `chrome.runtime` available; it remains on `chrome-error://chromewebdata/`. This is not represented as browser-message success.

- Actual M6.4 utility result: **INSTALLED EXTENSION: UNAVAILABLE**.
- Separate M5.5 headless-Chrome result: **PASSED**, including Cadence filter observation, Opportunity extraction, Opportunity Team fixtures, repeated-quarter deduplication, A-E dashboard figures, and one isolated receiver POST.
- Direct/mock separation: Node and DOM fixture tests execute extraction logic locally; they do not prove Chrome popup-to-background messaging.
- Browser test uses only the unpacked extension, local HTTP fictional Cadence fixtures, isolated temporary data/config paths, and loopback receiver `127.0.0.1:8502`.
- No live IBM Sales Cloud URL, credentials, cookies, session data, or production payload was used.
- Synthetic fixture data is sent to `synthetic_received.json`; `opportunities.json` must remain absent.
- Production `start` remains gated in the background and popup. No hidden force mode or live selector activation exists.

### M6.4 manual offline workflow

Use fictional fixtures and isolated paths only. **Do not connect to IBM Sales Cloud.** The workflow below verifies local setup and pairing; it does not enable production collection.

1. In one terminal, serve only the repository's fictional fixtures:

```bash
cd /Users/shaeshanibm/Documents/sales_dashboard_manager
.venv/bin/python -m http.server 8765 --bind 127.0.0.1
```

2. In Chrome or Edge, load the unpacked `extension/` directory from the repository. Copy its exact `chrome-extension://<id>` origin from the extensions page.

3. Prepare temporary data and fictional employee configuration:

```bash
mkdir -p /tmp/sales-dashboard-m64/data /tmp/sales-dashboard-m64/config
cp /Users/shaeshanibm/Documents/sales_dashboard_manager/config/employees.example.json \
	/tmp/sales-dashboard-m64/config/employees.json
```

4. Start an isolated dashboard and receiver, substituting the exact extension ID:

```bash
cd /Users/shaeshanibm/Documents/sales_dashboard_manager
SALES_DASHBOARD_DATA_DIR=/tmp/sales-dashboard-m64/data \
SALES_DASHBOARD_CONFIG_DIR=/tmp/sales-dashboard-m64/config \
SALES_DASHBOARD_ALLOWED_ORIGINS=chrome-extension://<extension-id> \
.venv/bin/streamlit run app.py \
	--server.address 127.0.0.1 \
	--server.port 8501 \
	--server.headless true \
	--browser.gatherUsageStats false
```

5. Open `http://127.0.0.1:8765/tests/fixtures/cadence/cadence_filters_simultaneous.html`. Confirm that the fixture presents CAN BU, Cybersecurity, and NQ through NQ+3. Use only this local fixture page.

6. In the extension popup, use **Pair local receiver** and **Verify configuration**; approve the pending request in the dashboard's **Extension pairing** section. Do not treat pairing or readiness as collection approval. The normal production **Start collection** action remains blocked.

7. Run the synthetic automated acceptance from another terminal. It uses its own temporary storage and reports installed-popup unavailability distinctly when the browser cannot expose the popup API:

```bash
cd /Users/shaeshanibm/Documents/sales_dashboard_manager
.venv/bin/python scripts/verify_m6_4_acceptance.py
.venv/bin/python scripts/verify_m5_5_acceptance.py
.venv/bin/python -m pytest -q \
	tests/test_extension_popup.py::test_synthetic_fixture_runs_through_paired_receiver_and_dashboard
```

The focused integration test proves authenticated submission, receiver validation, synthetic-only persistence, and dashboard rendering. It does not prove installed-popup messaging or live selectors. Keep `/tmp/sales-dashboard-m64` isolated; do not copy any synthetic snapshot into production storage.

M6.5 live selector calibration and pilot testing remain deferred pending explicit authorization. The current offline fixture workflow is not live acceptance evidence.

### M6.4 acceptance fixture

The M5.5 acceptance fixture remains authoritative for the independent A-E dataset:

- A: $1,000,000, Employees A and B
- B: $500,000, Employee A
- C: $250,000, Employee B
- D: unrelated and excluded
- E: unverified
- Employee A: 2 opportunities / $1,500,000
- Employee B: 2 opportunities / $1,250,000
- Entire Team: 3 unique opportunities / $1,750,000
- Repeated Opportunity A across NQ/NQ+1 remains deduplicated
- Collection completeness: PARTIAL

### Security and interruption coverage

The existing receiver, popup, and orchestration suites cover unpaired/wrong/revoked credentials, configuration mismatch, wrong market/offering, missing quarters, untrusted messages, malformed/oversized payloads, duplicate collections, interrupted runs, cancellation, and snapshot preservation. Synthetic data is isolated from production storage. Live production execution remains disabled.

## M6.5 Sanitized Structural Review (Offline Complete; Live Work Deferred)

Date: 2026-12-19. The following comparison uses only the user's sanitized notes; no live ISC page was accessed in this work and no actual sales records were read.

| Area | Manual note | Existing offline implementation | Assessment |
|---|---|---|---|
| Cadence navigation | Not supplied | Fictional home fixture assumes a link labelled IBM Consulting Cadence / Consulting Cadence | Still unknown; no selector or destination confirmed. |
| Market filter | Not supplied | Fixtures mark IBM Cons Market = CAN BU and assume an observable filter value | Value is in project scope, but control, label, apply interaction, and observation method are not confirmed by these notes. |
| Offering filter | Not supplied | Fixtures mark Offering Market = Cybersecurity and assume an observable filter value | Same status as market filter; UI mechanism remains unknown. |
| Quarter selection | Multiple quarters | `cadence_filters_simultaneous` models all four requested quarters selected together | Compatible with the observation. Exact control type, labels, and quarter selection states remain unverified. |
| Filter refresh | Yes | Existing refresh logic rejects a still-loading or unchanged table; added a fictional apply/refresh fixture | Behavior is compatible at the structural level. The fixture only tests the generic refresh guard, not the live interface. |
| Opportunity Team navigation | Click opportunity hyperlink; on the opportunity page, a right-side Related List Quick Links area lists Opportunity Team | Earlier fixtures modeled a team card/View All or a validated same-record related-list destination. Added `team_related_list_quick_links`, where the exact visible Team link opens a fictional team list | Structural difference is covered offline. Real link role, href, click result, page transition, and navigation policy still need validation. |
| Membership headings | Not supplied | Existing fixtures assume Team Member / Team Role (or recognized alternatives) | No heading change is justified. Member and role headings are unverified. |
| Opportunity Team pagination | N/A in the reviewed case | Fixtures cover both no-pagination lists and bounded pagination | Compatible for the reviewed case only. Whether larger lists paginate or are capped is unknown. |
| Products | Products are present after opening an opportunity | Existing Team fixtures contain Products distractor cards; there is no verified live product-page/section extractor | Presence is compatible, but product labels, fields, section behavior, and extraction are not established by the note. Do not collect product data until separately validated. |

Fixture changes: generated `tests/fixtures/cadence/cadence_multi_quarter_refresh.html` exercises multiple selected quarters and a simulated apply/refresh; generated `tests/fixtures/opportunity_teams/team_related_list_quick_links.html` models the right-side Related List Quick Links structure and a separate Products section. Tests verify the generic team control can be activated and that the refresh guard detects changed table content. These are fictional compatibility fixtures, not production selector evidence. No production selector, readiness gate, or navigation behavior was changed.

M6.5 focused verification: `python -m pytest tests/test_cadence_fixtures.py tests/test_team_fixtures.py tests/test_opportunity_team_extraction.py -q` -> **47 passed**. Expanded adjacent regressions (`test_cadence_collection.py`, `test_team_matching_parity.py`, `test_extension_popup.py`, and `test_m5_5_acceptance.py` included) -> **78 passed**. `python scripts/verify_m5_5_acceptance.py` -> **PASSED**, headless Chrome executed, A/B/team results 2 / $1,500,000, 2 / $1,250,000, 3 / $1,750,000, PARTIAL. Python compilation, workspace diagnostics, and `git diff --check` passed. The fixture generators are the source of truth; regenerate with `python tests/cadence_fixture_builder.py` and `python tests/team_fixture_builder.py`.

The offline structural review does not constitute live selector calibration or pilot acceptance. Live M6.5 calibration and pilot testing are deferred until explicitly authorized; no live session is scheduled and no production evidence is claimed.

### Remaining selector validation requirements

- Confirm the Cadence entry point's visible name and exact approved destination from the ISC main page.
- Identify the actual market and offering controls, their selected-value representation, the apply action, and a reliable post-refresh table completion signal.
- Confirm how multiple relative quarters are selected, how NQ through NQ+3 are observed, and how the table maps to each requested period.
- Confirm the opportunity link target and whether clicking the Related List Quick Links Opportunity Team item expands in place, navigates to a same-record related list, or opens another approved route. Record the exact safe route pattern before permitting navigation.
- Confirm Opportunity Team member/role column headings, complete-list evidence, and whether the reviewed no-pagination case is representative or conditional on team size.
- Confirm the Products section location, column headings, fields and completeness signals. Product extraction remains unverified and must not be enabled based on section presence alone.
- Validate all above only in an explicitly approved live-selector validation stage. Until then, production collection stays gated and only fictional fixtures may be used.

## Remaining Security Considerations

- This is a same-machine boundary, not a defense against another process running as the same OS user. Such a process can read the local secret, submit data, or modify local files. A compromised browser/extension, local malware, administrator access, or compromised OS account is outside the threat model.
- The receiver uses plain HTTP on loopback, not TLS. Host and Origin checks are defense-in-depth and are not authentication. With no configured extension-origin allowlist, browser-origin requests are denied; a local non-browser client still needs the secret.
- The token has restrictive file permissions where supported, but local account compromise exposes it. Rotate it from the production sidebar to revoke prior values.
- Replay identifiers are kept in the active snapshot metadata without an age limit. This grows modestly with accepted collections and is removed when production sales data is explicitly cleared. There is no automatic data-retention cleanup.
- Partial collections are rejected instead of staged. The last accepted complete snapshot remains active until replaced or cleared.
- Cadence selectors, live filter behavior, and Opportunity Team page behavior remain unverified. The extension still does not submit production data; M6.1 does not authorize or enable live collection.

## M6.6 Final Secure Integration Verification

Date: 2026-12-19. M6.6 completed the remaining offline verification and corrected one fixture-path defect without weakening production controls.

- The synthetic payload adapter now marks each synthetic opportunity. The strict receiver requires this marker whenever `source_mode` is `synthetic`; before this fix, the fixture controller's schema-3 payload was rejected despite unit tests using a permissive mock receiver.
- Added `tests/test_extension_popup.py::test_synthetic_fixture_runs_through_paired_receiver_and_dashboard`. It uses fictional employee/opportunity records, the real pairing APIs, a temporary authenticated loopback receiver, and isolated test storage. The existing collector builds and submits the fixture payload; the receiver validates it and stores it only in `synthetic_received.json`. The production `opportunities.json` remains absent.
- The test loads that same synthetic snapshot through the dashboard dataset/render path using a test-only path redirect. Streamlit AppTest renders Employee A **2 / $1,500,000**, Employee B **2 / $1,250,000**, and Entire Team **3 unique / $1,750,000** across one account. The test does not copy synthetic data to the real production path.
- The A-E offline acceptance remains passing: A and B have the expected amounts, C completes the three-opportunity team total, D is excluded, E remains unresolved, repeated A across NQ/NQ+1 is deduplicated, and completeness is PARTIAL.

### Actual M6.6 Verification Results

- `.venv/bin/python -m pytest -q`: **524 passed, 0 failed, 0 skipped** (165.85 s).
- `.venv/bin/python -m pytest -q tests/test_extension_popup.py tests/test_receiver.py`: **41 passed** (16.29 s).
- `.venv/bin/python scripts/verify_metrics.py`: **ALL CHECKS PASSED**, including all seven hand-calculated fixtures and the shared-opportunity totals.
- `.venv/bin/python scripts/verify_dashboard.py`: **ALL 93 CONSISTENCY CHECKS PASSED**, including annual/quarterly reconciliation, employee/team scopes, report rows, and 84 Python/JavaScript cases.
- `.venv/bin/python scripts/verify_m5_5_acceptance.py`: **M5.5R OFFLINE ACCEPTANCE: PASSED**, headless Chrome executed; one schema-3 payload accepted by its isolated loopback fixture receiver.
- `.venv/bin/python scripts/verify_m6_4_acceptance.py`: **M6.4 INSTALLED EXTENSION: UNAVAILABLE** because this Chrome/CDP environment cannot expose `chrome.runtime` in `popup.html`. The utility clearly reported the limitation; its separate M5.5 fallback passed. No popup-to-background browser success is claimed.
- The focused secure integration test passed: pairing, fixture collector, authenticated receiver validation, isolated persistence, and Streamlit rendering from the same accepted synthetic snapshot.

### Operator Commands

Start the dashboard and receiver on loopback:

```bash
cd /Users/shaeshanibm/Documents/sales_dashboard_manager
.venv/bin/streamlit run app.py \
	--server.address 127.0.0.1 \
	--server.port 8501 \
	--server.headless true \
	--browser.gatherUsageStats false
```

For extension pairing, load the unpacked `extension/` directory in Chrome/Edge and copy its exact extension origin. Ensure the intended local `config/employees.json` exists, then restart with the allowlisted origin:

```bash
cd /Users/shaeshanibm/Documents/sales_dashboard_manager
SALES_DASHBOARD_ALLOWED_ORIGINS=chrome-extension://<extension-id> \
.venv/bin/streamlit run app.py \
	--server.address 127.0.0.1 \
	--server.port 8501 \
	--server.headless true \
	--browser.gatherUsageStats false
```

Open the popup, choose **Pair local receiver**, approve the pending request in the dashboard's **Extension pairing** section, then choose **Verify configuration** in the popup. Pairing does not enable production collection; the gate remains closed.

Run the end-to-end offline acceptance and all required verifiers:

```bash
cd /Users/shaeshanibm/Documents/sales_dashboard_manager
.venv/bin/python -m pytest -q
.venv/bin/python -m pytest -q tests/test_extension_popup.py::test_synthetic_fixture_runs_through_paired_receiver_and_dashboard
.venv/bin/python scripts/verify_m5_5_acceptance.py
.venv/bin/python scripts/verify_m6_4_acceptance.py
.venv/bin/python scripts/verify_metrics.py
.venv/bin/python scripts/verify_dashboard.py
```

All verification uses fictional data and isolated temporary storage. The installed-extension command may report popup execution unavailable on this machine; do not interpret its fixture fallback as browser integration success.

### Deferred Acceptance and Readiness

Pending final approved acceptance: live ISC selector calibration and pilot testing; authorized production collection; reconciliation of collected results against actual ISC records; validation of Cadence quarter/filter behavior, Opportunity Team and product extraction, and dashboard figures; explicit approval for any later production activation. No live evidence has been fabricated, and no acceptance session is currently scheduled.

**Milestone 7 readiness:** offline M6 implementation and verification are complete, with no known offline blocker. This does not authorize or begin M7. Final live acceptance and its approvals remain prerequisites, and production collection remains gated.
