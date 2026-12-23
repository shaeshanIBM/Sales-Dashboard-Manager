# Sales Dashboard Manager — Architecture

**Audience:** engineers who will maintain, extend or audit the dashboard.
**Scope of this document:** how the software is built today. Statements about behaviour are about the **offline, synthetic-data** behaviour proven by the test suite (see [TEST_EVIDENCE.md](TEST_EVIDENCE.md)). The interaction with the live IBM Sales Cloud / IBM Consulting Cadence is **designed but unverified** and **disabled** (see [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md)).

---

## 1. Purpose and boundaries

A local, single-user dashboard for one IBM Consulting Associate Partner to see opportunities associated with themselves and their direct reports **through each opportunity's Opportunity Team**, with financial summaries, quarterly views, internal pipeline targets and an exportable HTML report.

Design boundaries:

- Runs only on the user's workstation, bound to `127.0.0.1`.
- Read-only toward Sales Cloud: nothing in the repository writes to Sales Cloud.
- Holds **no IBM or Salesforce credentials**. The browser extension runs inside the user's own signed-in browser session.
- Employee views are **analytical filters over locally stored opportunities**, not account impersonation.
- Sample and production data never share a file.

## 2. System overview

```mermaid
flowchart LR
    subgraph Browser["User's browser (own signed-in session)"]
        EXT["Chrome/Edge extension<br/>extension/"]
    end
    subgraph Local["Local workstation: 127.0.0.1 only"]
        RCV["Local receiver :8502<br/>dashboard/receiver.py"]
        DATA[("data/opportunities.json<br/>data/.receiver_secret<br/>data/.receiver_pairings.json")]
        CFG[("config/employees.json<br/>config/targets.json")]
        APP["Streamlit dashboard :8501<br/>app.py"]
        CORE["dashboard/ package<br/>datasets, association, metrics,<br/>viewmodel, report"]
    end
    EXT -- "POST /data + token (production collection is gated OFF)" --> RCV
    RCV --> DATA
    CFG --> CORE
    DATA --> CORE
    CORE --> APP
    APP -- "Download report (HTML)" --> USER["User"]
    SAMPLE["dashboard/sample_data.py<br/>(synthetic, in memory)"] --> CORE
```

Two data sources feed the same calculation path:

| Source | Origin | Status |
|---|---|---|
| **Sample data** | `dashboard/sample_data.py` (fixed seed 42: 125 opportunities, 28 accounts, 5 fictional employees, 206 product lines). Never written to production files. | Working; this is what the offline verification used. |
| **Browser extension** (production) | A schema-3.0 payload posted by the extension to the local receiver and stored as `data/opportunities.json`. | Receiver and ingestion verified offline with synthetic payloads. The extension's production collection is **gated off** until live selector calibration is approved. |

## 3. Components and responsibilities

### 3.1 Python application

| Component | File | Responsibility |
|---|---|---|
| Presentation (layout only) | [`app.py`](../../app.py) | Streamlit page: sidebar, selectors, cards, charts, forms, report export. Starts the receiver once per process (`start_receiver()`, cached). Contains no business rules. |
| View model | [`dashboard/viewmodel.py`](../../dashboard/viewmodel.py) | Streamlit-free adapter: view options, KPI cards and their status wording, filters, comparison rows, opportunity table, freshness badge, notices, plan-to-make-plan rows. Unit-tested without a browser. |
| Calculation engine | [`dashboard/metrics.py`](../../dashboard/metrics.py) | Stage mapping, amounts, pipeline, qualified, won/lost, weighted pipeline, win rate, targets, attainment, gap, coverage, quarterly metrics, team comparison, data-quality counts. `Decimal` arithmetic. |
| Datasets | [`dashboard/datasets.py`](../../dashboard/datasets.py) | Builds a `DashboardDataset` for Sample or Production, applies membership and classification, computes staleness (24 h), caches by content (not by time). |
| Association | [`dashboard/association.py`](../../dashboard/association.py) | Applies Opportunity Team membership per opportunity; de-duplicates by opportunity ID; `filter_by_employee`, `filter_entire_team`. |
| Name matching | [`dashboard/membership.py`](../../dashboard/membership.py) | Name normalisation and the `EmployeeMatcher` (exact match on normalised names/aliases; duplicate IDs and ambiguous names rejected). |
| Models | [`dashboard/models.py`](../../dashboard/models.py) | Dataclasses and enums (section 4). |
| Config and parsing | [`dashboard/config.py`](../../dashboard/config.py) | Loads/validates `employees.json` and targets; `parse_payload` for schema 3.0; saves targets; employee-config fingerprint. |
| Receiver | [`dashboard/receiver.py`](../../dashboard/receiver.py) | Authenticated loopback HTTP listener, payload validation, atomic persistence, pairing, status (section 7). |
| Classification | [`dashboard/classification.py`](../../dashboard/classification.py) | Security/OEM product decisions, stamped onto copies of product lines. |
| Target editing | [`dashboard/target_editor.py`](../../dashboard/target_editor.py) | Validation and conversion for the target form (rejects zero/negative; equal quarter allocation = annual ÷ 4). |
| Report | [`dashboard/report.py`](../../dashboard/report.py), [`dashboard/report_core.js`](../../dashboard/report_core.js), [`report_template.html`](../../report_template.html) | Builds the self-contained offline HTML report (selected employee or Entire Team). The template sits at the repository root. |
| Onboarding | [`dashboard/onboarding.py`](../../dashboard/onboarding.py) | Validation of team/targets/classification/pairing files, backups, restore, production team template, status report. |
| Paths | [`dashboard/paths.py`](../../dashboard/paths.py) | Single place for every file location; honours `SALES_DASHBOARD_DATA_DIR` / `SALES_DASHBOARD_CONFIG_DIR`. |
| Sample data | [`dashboard/sample_data.py`](../../dashboard/sample_data.py) | Deterministic synthetic dataset. |

### 3.2 Operations scripts

| Script | Purpose |
|---|---|
| [`install.sh`](../../install.sh) | Unprivileged installer (venv, dependencies, local folders, example team file, verification). |
| [`launch.sh`](../../launch.sh) → [`scripts/launcher.py`](../../scripts/launcher.py) | Start/stop/status/check with port-conflict protection and PID file. [`Launch Sales Dashboard.command`](../../Launch%20Sales%20Dashboard.command) is the macOS double-click wrapper. |
| [`scripts/onboarding.py`](../../scripts/onboarding.py) | CLI for status, validation, backup/restore, template, guide. |
| [`scripts/verify_install.py`](../../scripts/verify_install.py) | 32-check installation verifier. |
| [`scripts/smoke_test.py`](../../scripts/smoke_test.py) | 6-check offline synthetic smoke test. |
| [`scripts/verify_metrics.py`](../../scripts/verify_metrics.py), [`scripts/verify_dashboard.py`](../../scripts/verify_dashboard.py) | Independent re-computation checks of the engine and dashboard consistency. |
| `scripts/verify_m5_5_acceptance.py`, `verify_m6_4_acceptance.py`, `verify_m7_5_acceptance.py`, `benchmark_m7_3.py` | Historical milestone acceptance runners and the performance benchmark. |

### 3.3 Browser extension (`extension/`)

Manifest v3 "Cadence Collection Manager" v0.4. Permissions: `activeTab`, `scripting`, `storage`; host permission only `http://127.0.0.1:8502/*`.

| File | Responsibility |
|---|---|
| `manifest.json`, `popup.html`, `popup.js`, `popup_state.js` | Popup UI (Pair local receiver, Verify configuration, Import local employee config, Start/Stop collection) and its state. |
| `background.js` | Service worker: talks to the receiver, pairing, orchestration. |
| `collector_execution.js` | Execution gate. `gateProduction()` returns the reason `production_collection_disabled_pending_approved_live_selectors`, so **no production collection can start**. |
| `cadence_collect.js`, `collection_scope.js` | Requested scope (CAN BU, Cybersecurity, NQ…NQ+3), read-back of observed filters, period records. |
| `opportunity_extract.js`, `opportunity_team_extract.js`, `scrape.js` | Row and Opportunity Team extraction logic. **Selectors are not calibrated against the live system.** |
| `employee_match.js` | JavaScript port of `dashboard/membership.py` (exact normalised full-name match against display names and aliases; first-name-only and partial matches rejected). Python/JavaScript parity is tested in `tests/test_team_matching_parity.py`. |

## 4. Data models (`dashboard/models.py`)

| Model | Key fields / meaning |
|---|---|
| `Employee` | `employee_id`, `display_name`, `role` (`manager` / `direct_report`), `aliases`, optional `salesforce_user_id`. |
| `MembershipVerificationStatus` | `verified_matched`, `verified_no_match`, `verified_empty` (the three **verified** states); `access_denied`, `timeout`, `parsing_error`, `unverified`, `legacy_unavailable`. |
| `OpportunityMembership` | One record per opportunity: raw member names, matched employee IDs, status, source (`opportunity_team`), optional roles. `grants_membership` is true only for verified-matched records from the Opportunity Team. |
| `Opportunity` | `opportunity_id` (stable record ID), name, account, owner, stage, `original_amount` / `original_currency` / `cad_amount` (**`None` = unavailable, never zero**), close date, probability, matched employee IDs, verification status, `product_extraction_status` (`extracted`/`empty`/`pending`/`failed`), products, `collection_periods` (NQ…NQ+3 it appeared under), `is_sample_data`. A non-CAD amount with no `cad_amount` stays unconverted. |
| `ProductLine` | Product name, original/CAD amounts (`None` = unavailable), classification flags in `raw_attributes`. |
| `AccountRecord` | Account ID and name. Metadata only; never a source of membership. |
| `CadenceCollectionScope` | **Requested** vs **observed** scope: IBM Cons Market, Offering Market, relative quarters, `QuarterPeriod` records. Verification status (`verified`, `partially_verified`, `unverified`, `mismatch`) is always **derived** from requested-vs-observed; any status claimed in a payload is ignored. |
| `CollectionMetadata` | Schema version, `collected_at`, completion status, diagnostics, scope. |
| `TargetConfig` | Entity ID, year, annual/quarterly quotas and pipeline targets (`None` = not configured; negatives rejected), coverage multiplier (default 4.0), `verified_credited_sales` (not persisted by the form), team `calculation_mode` (`independent`/`aggregated`), `include_manager`. |

Payload schema version: **`3.0`** (`PAYLOAD_SCHEMA_VERSION`). Only 3.0 carries opportunity-level membership. Older 1.0/2.0 data load as `legacy_unavailable` ("Membership unavailable"); the receiver accepts only 3.0.

Defaults: `DEFAULT_CONS_MARKET = "CAN BU"`, `DEFAULT_OFFERING_MARKET = "Cybersecurity"`, `REQUESTED_RELATIVE_QUARTERS = ("NQ", "NQ+1", "NQ+2", "NQ+3")`.

## 5. Opportunity Team-based membership

Rules (`association.py`, `models.py`):

1. An opportunity is associated with an employee **only** through that opportunity's own, **verified** Opportunity Team record whose names match the configured team (`verified_matched`).
2. Never inferred from the **opportunity owner**, the **account**, or **sibling opportunities** of the same account.
3. Missing membership, a record from another source, or any unverified/error status grants nothing. Error states (`access_denied`, `timeout`, `parsing_error`, `legacy_unavailable`) stay distinguishable from "verified, but nobody on my team" (`verified_no_match`) and "verified, empty team" (`verified_empty`).
4. Name matching is exact on normalised text (case, accents, extra spaces ignored) against `display_name` or `aliases` (`membership.py`).
5. `team_roles` (a role/credit text shown on the team) is informational and never implies official sales credit.
6. The receiver additionally keeps, for verified-matched records, **only the names that matched configured employees**; other people's names are not stored.

## 6. De-duplication and aggregation

### 6.1 Opportunity de-duplication

- Key: the stable opportunity record ID (`opportunity_id`) — **never** the opportunity name or account name.
- Duplicates merge: union of matched employees, union of `collection_periods`, union of product lines by name, verified membership wins over unverified.
- Conflicting account IDs or CAD amounts (tolerance 0.01) between duplicates are reported as conflicts and surfaced in Data quality.
- The receiver separately rejects "Conflicting duplicate opportunity records" within one payload.

### 6.2 Views

- **Selected employee** = opportunities where that employee is a verified member (`filter_by_employee`).
- **Entire Team** = the de-duplicated union of opportunities with at least one configured employee on a verified Opportunity Team (`filter_entire_team`); each opportunity counted once, so amounts are never multiplied. The team total is therefore ≤ the sum of the individual totals; the difference is the overlap.

### 6.3 Financial aggregation rules (`metrics.py`)

| Rule | Behaviour |
|---|---|
| Arithmetic | `Decimal`, rounded half-up to cents. |
| Amount basis **Total** | Opportunity `cad_amount` (or CAD original amount). Missing amount or non-CAD without verified CAD → **unavailable** (excluded from sums and counted in diagnostics, never treated as 0). |
| Amount basis **Security only** | Sum of verified CAD amounts of product lines classified Security. `0.0` if products were extracted and none are Security, or the product list is empty; **unavailable** if extraction failed/pending with no products, or any Security line lacks a verified CAD amount. |
| Stage mapping | Explicit lookup, no substring matching: Open = prospecting, qualify, qualification, proposal, negotiation; Won = won / closed won / closed_won; Lost = lost / closed lost / closed_lost; anything else = **Unknown** (not counted as open/won/lost; flagged). |
| Qualified pipeline | Open stages qualify, qualification, proposal, negotiation. This is a working assumption; IBM's official stage definitions are not confirmed. |
| Weighted pipeline | Open amount × probability; probability above 1 is read as a percent. Opportunities without a probability are excluded and counted, never given an invented value. |
| Win rate | Won ÷ (Won + Lost) by count; `None` if the denominator is 0. |
| Pipeline target attainment | Open pipeline ÷ pipeline target × 100; not capped; `None` if no target or ≤ 0. |
| Target gap | Target − open pipeline (negative means above target). |
| Coverage | Open pipeline ÷ annual sales quota. |
| Derived pipeline target | Annual sales quota × coverage multiplier, only when no explicit pipeline target is stored. |
| Official quota attainment | Credited sales ÷ quota; requires `verified_credited_sales`, which has no source, so it is **Unavailable**. The "associated closed-won ÷ quota" figure is labelled a proxy, not official attainment. |
| Quarterly | Calendar quarter (Q1–Q4) of the close date within the plan year. The relative NQ…NQ+3 labels describe the collection window and are not mapped to calendar quarters. |
| Team target modes | *Independent* (own team target) or *Aggregated* (sum of individual targets; direct reports only unless `include_manager`). If any included person has no target, the sum is a labelled **known subtotal** and attainment/gap are withheld. |
| Accounts | Count of distinct account IDs in the view. |

## 7. Local receiver and authentication (`dashboard/receiver.py`)

| Property | Detail |
|---|---|
| Binding | `127.0.0.1:8502` only; `create_receiver_server` rejects any other host. |
| Start | Once per Streamlit server process when a session loads with the **Browser extension** source. |
| Host check | Exactly one `Host` header equal to `127.0.0.1:<port>`. |
| Origin | Exact `chrome-extension://` + 32 characters a–p, from `SALES_DASHBOARD_ALLOWED_ORIGINS`. `*` or malformed values stop the receiver from starting. Requests with a non-allowed `Origin` get 403. |
| Authentication for `/data` | One `X-Receiver-Token` header equal to the locally generated **receiver secret** (`data/.receiver_secret`, 32 random bytes, file mode 0600) **or** a valid **paired credential** (constant-time comparisons). |
| Pairing | Extension calls `/pair/start` (origin required) → user approves in the dashboard sidebar (**Extension pairing**) → extension picks up the credential once via `/pair/status` using a one-time nonce. Pairing requests live 10 minutes; credentials 24 hours. Only SHA-256 hashes of nonces, approval codes and credentials are stored in `data/.receiver_pairings.json`. Revocable from the sidebar. An unreadable pairing store fails closed (503, nothing written). |
| Endpoints | `POST /data`, `POST /pair/start`, `POST /pair/status`, `GET /identity`, `GET /config` (token required; returns only the minimum team-matching package, never targets or quotas), `OPTIONS` for approved combinations. All other methods 405. |
| Limits | Body 5 MiB; 5,000 opportunities; 5,000 memberships; 20,000 products; 100 member names per opportunity; text 2,000 characters; 5-second socket timeout; JSON with duplicate keys or non-standard numbers rejected. |
| Validation | Schema 3.0 only; matching employee-config fingerprint; valid UUID `collection_id`; `completion_status` `completed`; scope requested = CAN BU / Cybersecurity / NQ…NQ+3 **and** observed filters verify it **and** all four period records present; opportunity IDs match the Salesforce 15/18-character `006…` form; every opportunity has exactly one verified Opportunity Team record with complete extraction evidence; synthetic records never accepted into production storage. A partial or unverified collection is **rejected as a whole** and leaves the previous snapshot unchanged. |
| Idempotency and ordering | Same `collection_id` with the same content → `duplicate` (HTTP 200); same ID with different content → rejected; a submission older than the stored snapshot → rejected as stale. The last 50 collection IDs are remembered. |
| Storage | Atomic replace (temp file + fsync), mode 0600, directory 0700. |
| Outcome record | `data/receiver_status.json` holds sanitised last-attempt/last-success per mode (no submitted content). |
| Responses | `200`/`201` success; `400` malformed; `401` bad token; `403` host/origin; `404`; `405`; `411`/`415`/`413`; `422` contract violation; `503` receiver storage unavailable. |

## 8. Local storage and data separation

| Path | Content | Mode |
|---|---|---|
| `data/opportunities.json` | Latest **production** snapshot with `_receiver` bookkeeping. | 0600 |
| `data/synthetic_received.json` | Latest snapshot received in `synthetic` mode (testing only). | 0600 |
| `data/security_products.json` | Production product classification. | |
| `data/sample_security_products.json`, `data/sample_targets.json` | **Sample-only** classification and targets. | |
| `data/.receiver_secret`, `data/.receiver_pairings.json`, `data/receiver_status.json`, `data/.dashboard.pid` | Receiver and launcher state. | secrets 0600 |
| `config/employees.json`, `config/targets.json` | Production team and targets (git-ignored). | |
| `config/backups/` | Configuration backups. Git-ignored (M8.4 cleanup). | file 0600, dir 0700 |

Separation guarantees:

- Sample mode writes only `data/sample_*.json`; production mode never reads them.
- Production never falls back to fictional data (a missing team file → "Setup required", no snapshot → "Waiting for browser extension data").
- The receiver refuses records marked synthetic when the payload claims production.
- Sample reports carry a `SAMPLE_` file-name prefix and a banner.
- `.gitignore` covers `data/`, `config/employees.json`, `config/targets.json`, `.venv/` and similar; only the `*.example.json` templates are committed.

## 9. Request/data flow (production, as designed)

1. User starts the dashboard; a session with source **Browser extension** starts the receiver.
2. Extension verifies its own configuration, imports the local team package (`/config`), pairs (`/pair/*`).
3. *(Gated off today.)* Extension reads Cadence rows for NQ…NQ+3 with CAN BU / Cybersecurity, opens each opportunity's Opportunity Team, matches names to the team package, builds a schema-3.0 payload.
4. Extension `POST /data`; receiver validates and atomically stores `data/opportunities.json`.
5. **Refresh** in the dashboard re-reads that file (content-keyed cache); the page shows freshness (24 h rule) and completeness.
6. Selecting a person or Entire Team applies the association filters; metrics are computed; the report can be exported.

## 10. Extension points and cautions

- New metric: implement in `metrics.py`, expose through `viewmodel.py`, render in `app.py`, add tests, and add an independent recomputation to `scripts/verify_metrics.py`.
- Changing stage mappings (`STAGE_MAPPING`, `DEFAULT_QUALIFIED_STAGES`) changes every pipeline figure; update tests and the user-facing wording.
- Never add a membership shortcut based on owner or account. The tests in `tests/test_m7_employee_association.py` exist to catch exactly that.
- The extension selectors and the real ISC stage vocabulary are **unverified**; do not lift the production gate without the approved live calibration process (see [MANAGER_HANDOVER.md](MANAGER_HANDOVER.md)).
- The original baseline's `com.salesdashboard.plist` is kept as an **unused, uninstalled** launchd template; the application installs no background service.
