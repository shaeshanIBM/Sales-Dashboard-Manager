# Sales Dashboard Manager — Known Limitations

**Purpose:** a plain list of what the dashboard does not do, cannot yet claim, or does with an assumption. Read together with [ACCEPTANCE_CHECKLIST.md](ACCEPTANCE_CHECKLIST.md) and [TEST_EVIDENCE.md](TEST_EVIDENCE.md).

Severity: **Blocker** = prevents production use until resolved; **Important** = affects trust in figures or safe operation; **Minor** = convenience.

---

## 1. Live functionality (all Blockers for production)

| # | Limitation | Detail |
|---|---|---|
| L1 | **No live data is collected.** | The extension's production collection is deliberately disabled: `gateProduction()` in `extension/collector_execution.js` returns `production_collection_disabled_pending_approved_live_selectors`. The **Browser extension** source therefore shows "Waiting for browser extension data". Only **Sample data** shows figures. |
| L2 | **Authorised live selector calibration has not been done.** | The page selectors and parsing in `extension/` were developed and tested against **fictional fixture pages**. They have never been run on IBM Consulting Cadence or on a real Opportunity Team page. They may need changes. |
| L3 | **Cadence filters and periods are unverified live.** | The intended scope (IBM Cons Market = CAN BU, Offering Market = Cybersecurity, NQ…NQ+3) is built into the requested scope and is only *reported* as verified when read back from the page. That read-back has never occurred on the live system. The real calendar period behind each of NQ, NQ+1, NQ+2, NQ+3 is unknown. |
| L4 | **No limited pilot has been run.** | No real user has used the tool with real data. |
| L5 | **Production financial validation has not been done.** | No dashboard total has been reconciled to IBM-authoritative figures. Every dollar figure in the documentation is from synthetic data. |
| L6 | **The manager's acceptance is outstanding.** | See the sign-off block in the checklist. |
| L7 | **Installed-extension behaviour is only partly exercised.** | Chrome 159 (branded) no longer honours `--load-extension` (removed in Chrome 137), so `verify_m6_4_acceptance.py` reports UNAVAILABLE and `verify_m7_5_acceptance.py` check VER-4 is SKIPPED. In M8.5 an ad-hoc (not committed) harness did load the real extension with `--remote-debugging-pipe --enable-unsafe-extension-debugging` and CDP `Extensions.loadUnpacked`, but its own pairing/verify/collect path **failed** (see L9). Pairing/popup/background logic is otherwise covered only by Node and fixture tests. |
| L8 | **No IBM security/compliance review** of the extension or of local storage of client data. |
| L9 | **OPEN, BLOCKING for real extension use (found in M8.5; not fixed, owner decision):** the real installed extension cannot pair. | Chrome 159 sends **no `Origin` header on the extension's `GET` requests** (it does on `POST`). The receiver deliberately answers Origin-less `GET /identity` and `GET /config` with 403, and the extension's pairing and verification start with `GET /identity`, so popup readiness and pairing show "Failed". Direct `POST /pair/start`, `/pair/status` and `/data` from the extension origin did work (pair, approve, store, duplicate). Candidate remedies, each a change to the receiver's authentication policy: allow Origin-less read-only `GET /identity`, or make the extension's checks POST-based. Fixture tests never caught this because they do not use a real Chrome. |

## 2. Data and calculation assumptions (Important)

| # | Limitation | Detail |
|---|---|---|
| D1 | **Stage vocabulary is an assumption.** | Open = prospecting, qualify, qualification, proposal, negotiation; Won = won/closed won/closed_won; Lost = lost/closed lost/closed_lost. Any other stage is **Unknown** and is not counted as open, won or lost (shown as "Unmapped stage"). Real ISC stage names may differ, which would leave real opportunities unmapped until the mapping (`STAGE_MAPPING` in `dashboard/metrics.py`) is updated. |
| D2 | **"Qualified pipeline" is a working definition.** | Open stages qualify, qualification, proposal, negotiation (prospecting is excluded). IBM's official definition is unconfirmed. |
| D3 | **Quarters are calendar quarters of the close date.** | The dashboard's Q1–Q4 follow Jan–Mar … Oct–Dec of the selected plan year. They are not the Cadence relative quarters, and not a fiscal calendar other than Jan 1 – Dec 31. |
| D4 | **Probability scale is inferred.** | Values above 1 are read as percentages, 1 or below as fractions. |
| D5 | **Only CAD figures are used.** | A non-CAD opportunity without a verified CAD value is excluded and flagged (never converted by guess). Totals are then "known partial totals". |
| D6 | **Official quota attainment is unavailable.** | There is no source for verified credited sales. Pipeline target attainment is an **internal planning indicator**, not quota attainment. The "associated closed-won ÷ quota" figure is a labelled proxy. |
| D7 | **Association is not credit.** | Being on an Opportunity Team does not mean the person received sales credit. Roles shown are informational. |
| D8 | **Names must match exactly.** | Matching is exact on normalised full names/aliases (no fuzzy or first-name matching). A person listed on a team under an unlisted spelling is not found until an alias is added. |
| D9 | **Security-only basis depends on classification.** | Products not yet classified are not counted as Security; a Security line without a CAD amount makes that opportunity's Security amount unavailable. |
| D10 | **All-or-nothing ingestion.** | The receiver accepts only a complete, fully verified schema-3.0 collection. A partially verified collection is rejected as a whole and the previous snapshot stays. This protects accuracy but means a single unverifiable Opportunity Team blocks the update. |
| D11 | **Staleness threshold is 24 hours** (`STALE_AFTER_HOURS` in `dashboard/datasets.py`) and has not been confirmed with the owner. **Refresh** only re-reads the local file; it never contacts IBM. |
| D12 | **Single plan year at a time**, defaulting to 2027 in onboarding checks; targets are stored per year. |

## 3. Security and privacy gaps

| # | Limitation | Severity |
|---|---|---|
| S1 | ~~`config/backups/` not git-ignored.~~ **Resolved in M8.4 cleanup:** `config/backups/` (plus `config/*.bak`, `config/*.local.json`, receiver secret/pairing files and the launcher PID file) are now in `.gitignore`, and `scripts/verify_install.py` (GIT-1) fails if `config/backups/` is missing from it. No sensitive file is tracked by Git. Backups still contain real team names and targets: keep them out of shared folders and out of any hand-made zip/copy of the project folder. | Resolved |
| S2 | Real employee names were removed from the working tree (source, tests, docs, `--init-template`). They **remain in earlier Git commits** (`README.md`, `PROJECT_PLAN.md`, `MILESTONE_5_HANDOFF.md`, `dashboard/membership.py`, `tests/test_membership.py`). History was not rewritten. Owner decision required before the repository is shared outside the team. | Important (history only) |
| S3 | The receiver trusts any process running as the same macOS user that can read `data/.receiver_secret`. | Minor (accepted design limit) |
| S4 | `requirements.txt` is unpinned. Since M8.6 an exact, verified set is available (`requirements.lock.txt`, `./install.sh --locked`, offline wheelhouse), but it is verified for CPython 3.14.5 / macOS arm64 only and there is **no automated vulnerability scan** of the pinned packages. | Minor |
| S5 | No encryption at rest beyond file permissions; rely on FileVault. | Minor |
| S6 | An Entire Team report contains all team data; the tick-box is an acknowledgement, not an access control. | Important (operational) |

## 4. Platform and operations

| # | Limitation | Detail |
|---|---|---|
| O1 | **macOS (Apple Silicon) only is verified.** Windows, Linux and Intel Macs are untested; the installer warns on non-macOS. |
| O2 | **Chrome/Edge only** for the extension; other browsers and other Chrome versions untested. |
| O3 | **Single user, single machine.** No shared hosting, no multi-user access control, no deployment. The Deploy toolbar is hidden on purpose. |
| O4 | **Fixed ports 8501 and 8502.** If either is busy the launcher refuses to start (it never closes other programs). The 8502 receiver port is also fixed in the extension. |
| O5 | **The receiver is started by the dashboard page, not by the launcher.** It starts when a browser session loads the dashboard with the **Browser extension** source selected (the default). If it cannot start (for example port 8502 is busy) the sidebar shows "Local receiver unavailable" and no extension submission can be received. |
| O6 | **No auto-start and no scheduler.** Collection (when enabled) is user-initiated. The old `com.salesdashboard.plist` is an unused template. |
| O7 | **Tests must be run one at a time** (several bind port 8502). Full suite takes about 4 minutes. |
| O8 | ~~`scripts/onboarding.py --guide` wording.~~ **Corrected in M8.4 cleanup:** it now says **Pair local receiver** and points to the **Which products are Security / OEM?** expander on the main page. | Resolved |
| O9 | ~~`PROJECT_PLAN.md` said the verifier runs 31 checks.~~ **Resolved:** the plan, handoff and documentation all say **32**. | Resolved |
| O10 | Screenshots are **not** included. `.gitignore` excludes image files (`*.png`, `*.jpg`, `*.jpeg`), so the guides use text mock-ups of fictional data instead. |
| O11 | **Python 3.15 is outside the documented range (3.10–3.14).** | In M8.5 a clean install, smoke test, dashboard and the full test suite were also run on Python 3.15.2 (the machine's default `python3`) and worked, but only 3.14.5 is the documented, recommended baseline. Use `./install.sh --python /path/to/python3.14` to pin it. |

### 4.1 Release packaging (added in M8.6)

| # | Limitation | Detail |
|---|---|---|
| R1 | **The offline wheelhouse is platform-specific.** | It holds wheels built for CPython 3.14.5 on macOS arm64 (`cp314`, `macosx_*_arm64`). Another Python version, an Intel Mac or another OS needs `./install.sh --locked` / plain `./install.sh` with a package index, and the lock may not cover version-specific extra dependencies (for example on Python 3.10). |
| R2 | **Checksums are integrity, not authenticity.** | `SHA256SUMS` / `.sha256` detect corruption or accidental change. They are not a signature and do not show who built the package. No code signing or notarisation is provided. |
| R3 | **Documentation checks are structural.** | `build_release.py verify` confirms that versions agree, links and named files exist and the documented test count equals the collected count. It cannot judge whether the prose is correct. |
| R4 | **The archive is reproducible only for the same tree and the same Python/zlib build.** | Any change to any included file (including documentation) changes the archive hash. The hash is not stored inside the package (it cannot be). |
| R5 | **A package copy has no Git history.** | In a package `verify_m7_5_acceptance.py` reports STA-4 (`git diff --check`) as SKIPPED and cannot run `git check-ignore` in SEC-7 (the `.gitignore` entries are still checked). Run the runner in the development checkout for those. |
| R6 | **Release verification used one machine and one account.** | See [TEST_EVIDENCE.md](TEST_EVIDENCE.md) section 11.8 for what was not tested. |

## 5. Scope that is intentionally not provided

- Writing to Sales Cloud, forecasting, probability modelling, or recommending actions.
- Official sales-credit or compensation calculation.
- Multiple Cadence scopes (only CAN BU / Cybersecurity / NQ…NQ+3 is accepted by the receiver).
- Impersonating, signing in as, or reading another person's account. Employee views are **analytical filters** over opportunities already collected under the user's own access.

## 6. What would close the blockers

See [MANAGER_HANDOVER.md](MANAGER_HANDOVER.md) section 6 for the recommended order and [ACCEPTANCE_CHECKLIST.md](ACCEPTANCE_CHECKLIST.md) section 3 for the evidence required.
