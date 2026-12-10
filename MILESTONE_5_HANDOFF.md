# Milestone 5 Handoff

Status: **M5.1 complete (uncommitted).** M5.2 not started.

## M5.1 – completed

- Bounded collection scope (preflight): `extension/collection_scope.js`
  - Requires an explicit `approvedOrigin` (https, `*.force.com` / `*.salesforce.com`, no port or credentials), `listName`, `purpose`, `confirmedByUser`, and the limits `maxOpportunities` (≤1000), `maxAccounts` (≤500), `maxPages` (≤40) and `maxMinutes` (≤30). There are no defaults and no org-wide mode.
  - `checkSalesforceId` accepts 15- or 18-character IDs. It validates the checksum and returns the 18-character form.
  - `parseRecordUrl` and `assertNavigable` accept only `/lightning/r/{Opportunity|Account}/<id>/view` on the approved origin. They check the record type and ID prefix.
- Opportunity table extractor: `extension/opportunity_extract.js` (`extractOpportunityTable(scope, opts)`)
  - Selects the visible table by header labels, list name and verified record links. Hidden Lightning tables are ignored. Ambiguous tables are refused.
  - Maps columns by header text, so reordered columns work. Captures separate opportunity and account links per row. Owner links are never recorded as record links.
  - Extracts the fields listed below. Missing values stay `null`.
    - Opportunity record ID, legacy ID, name and URL.
    - Account name, ID and URL.
    - Stage, owner, next step and close date.
    - Original amount and currency.
    - CAD equivalent, only when explicit or when the original currency is CAD.
    - Probability, only when displayed.
  - Handles scrolling, virtual rows, lazy loading, "Next" pagination, empty states, delayed rendering and duplicate rows. Rows with unsafe or missing links are logged and kept without a record ID.
  - Completeness is judged from the displayed count, the page info or the last page. It is never judged from "no new rows appeared". Statuses:
    - `complete_verified`, `empty_verified`, `partial`, `unverified`;
    - `no_table`, `ambiguous_table`, `list_name_mismatch`;
    - `scope_rejected`, `wrong_page_origin`, `timeout`.
  - `toPayloadV2` and `groupAccounts` build the v2 payload for `dashboard.config.parse_payload` and the account grouping for the later Account Team stage.
- Fictional fixtures: `tests/fixtures/opportunity_tables/` (18 HTML files; fictional org `fictional-org.lightning.force.com`).
  - Cover repeated accounts, duplicate account names with different IDs, duplicate opportunities, hidden tables and reordered columns.
  - Cover missing fields, multiple currencies, empty and unproven-empty lists, virtual scroll, lazy loading, pagination (including stalled), delayed render and the first-50-only trap.
- Test harness
  - `tests/extension_harness.py`: Node and Chrome runners plus an independent Python ID canonicaliser.
  - `tests/js/cdp_runner.js`: real-time headless-Chrome runner over CDP. `--virtual-time-budget` could not drive scroll or lazy-load tests.
  - `tests/js/extract_unit_runner.js`: pure-function calls through Node.

## Modified / new files

New only. No existing file was changed.

- `extension/collection_scope.js`
- `extension/opportunity_extract.js`
- `tests/extension_harness.py`
- `tests/test_extension_extraction.py`
- `tests/js/cdp_runner.js`
- `tests/js/extract_unit_runner.js`
- `tests/fixtures/opportunity_tables/*.html`
- `MILESTONE_5_HANDOFF.md`

## Tests executed

- Baseline before changes: `.venv/bin/python -m pytest -q` → 237 passed.
- `.venv/bin/python -m pytest -q` after M5.1 → **360 passed** (123 new), 0 failed, about 100 s.
- `python -m compileall -q app.py dashboard scripts tests` → OK.
- `node --check` on both new JS files → OK.
- The new tests need Node and Google Chrome. They skip when either is missing.

## Outstanding issues

- The extractor is **not wired** into `background.js`, `popup.*` or `manifest.json`. The original `scrape.js` and its flow are unchanged.
- The receiver in `app.py` is not hardened for v2 payloads.
- `parse_payload` (outside M5.1 scope) turns a missing amount into `0.0`. It also turns a displayed 0% probability into `None`.
- A scope cap smaller than the list yields an arbitrary subset. It is correctly marked `partial`, but the UI has to say so.
- Opportunity URLs are stored as displayed. They may contain a 15- or 18-character ID, while `opportunity_id` is always the 18-character form.
- Without Account Team data, opportunities stay "unverified" in the dashboard.

## Unverified Salesforce DOM assumptions (fixtures only; none checked against real IBM Sales Cloud)

- Record links look like `/lightning/r/<Object>/<id>/view` and resolve to the approved origin.
- Cells expose `data-label`, and rows or links may expose `data-recordid`. Header text is the fallback.
- The table's `aria-label`, caption or nearby heading equals the list name.
- Count text looks like "N items", "50+ items" or "Showing a-b of N". Pagination uses a "Next" button and "Page x of y" text.
- The empty state reads "No items to display". Loading uses `slds-spinner`.
- An "Amount (converted)" style column holds the CAD equivalent.
- Displayed dates are parseable. Numeric dates such as `03/04/2026` are flagged ambiguous, not guessed.
- The Opportunity Legacy ID column is informational. Its relation to the record ID is never assumed.

## Next stage – M5.2

1. Wire the scope preflight (popup) and `extractOpportunityTable` (background and content script) into the extension.
2. Navigate only through `assertNavigable`. Collect Account Team members per unique account.
3. Match employees locally with `EmployeeMatcher`. Extract products. Add a hardened v2 receiver. Test it with fixtures only until the user approves a live run.
