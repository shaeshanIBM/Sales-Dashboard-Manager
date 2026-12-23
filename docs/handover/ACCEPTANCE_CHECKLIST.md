# Sales Dashboard Manager — Acceptance Checklist

**Owner of acceptance:** the sales manager.
**How to read this checklist:** every line is in exactly one of three states.

| State | Meaning |
|---|---|
| ✅ **Verified offline** | Demonstrated by automated tests or scripts on **synthetic data / fixtures** (evidence in [TEST_EVIDENCE.md](TEST_EVIDENCE.md)). It does **not** prove the same behaviour against the live system. |
| ⬜ **Outstanding** | Not done. Must be completed and signed before the matching production claim can be made. |
| ➖ **Not applicable / by design** | Deliberately not provided. |

> **The dashboard is accepted for offline demonstration and review only. It is not accepted for production use, and no live functionality is claimed to be verified.**

---

## 1. Intended production scope (the requirement)

| Requirement | Intended behaviour | Where it is defined in the product |
|---|---|---|
| Data source | IBM Consulting Cadence in IBM Sales Cloud, read through the user's own signed-in browser session | `extension/` |
| Time window | **NQ, NQ+1, NQ+2, NQ+3** (next quarter and the three after it) | `REQUESTED_RELATIVE_QUARTERS` in `dashboard/models.py`; `extension/cadence_collect.js` |
| IBM Cons Market | **CAN BU** | `DEFAULT_CONS_MARKET`; extension popup "Required: CAN BU" |
| Offering Market | **Cybersecurity** | `DEFAULT_OFFERING_MARKET`; extension popup "Required: Cybersecurity" |
| Who is associated with an opportunity | **Opportunity Team membership** of that opportunity (not owner, not account) | `dashboard/association.py` |
| Views | Manager, each direct report (analytical filters), Entire Team (de-duplicated) | `app.py`, `dashboard/viewmodel.py` |
| Outputs | Financial summary cards, quarterly performance, pipeline targets, opportunity and product breakdowns, offline HTML report | `app.py`, `dashboard/report.py` |

## 2. Verified offline (synthetic data only)

### 2.1 Product behaviour

| # | Criterion | Evidence | State |
|---|---|---|---|
| A1 | Manager and four direct-report selectors plus **Entire Team** work | `tests/test_app_ui.py`, `tests/test_viewmodel.py`, `scripts/verify_dashboard.py` | ✅ |
| A2 | Association uses Opportunity Team membership only; owner/account/sibling never grant inclusion | `tests/test_m7_employee_association.py`, `tests/test_association.py` | ✅ |
| A3 | Opportunities de-duplicated by opportunity ID; Entire Team counts a shared deal once | `tests/test_association.py`; synthetic example: A 2 / B 2 / Team 3 (`verify_m5_5_acceptance.py`) | ✅ |
| A4 | Financial aggregation: open, qualified, won, lost, weighted, win rate, coverage; unavailable ≠ zero | `tests/test_metrics.py`, `tests/test_m7_financial_edge_cases.py`, `verify_metrics.py` | ✅ |
| A5 | Quarterly (Q1–Q4) figures reconcile to annual | `verify_dashboard.py` (93 checks) | ✅ |
| A6 | Pipeline targets: independent and aggregated team targets; zero/negative rejected; incomplete aggregation withholds attainment | `tests/test_targets.py` | ✅ |
| A7 | Official quota attainment is **Unavailable** without verified credited sales (never inferred from pipeline) | `tests/test_viewmodel.py`, `tests/test_metrics.py`, `tests/test_m7_usability.py` | ✅ |
| A8 | Amount basis Total vs Security-only; product classification | `tests/test_metrics.py`, `tests/test_sample_data.py`, `dashboard/classification.py` | ✅ |
| A9 | Data source indicators, freshness (24 h) and completeness labels display correctly | `tests/test_viewmodel.py`, `tests/test_datasets.py`, `tests/test_app_ui.py` | ✅ |
| A10 | Sample data clearly bannered; sample and production files never mixed | `tests/test_app_ui.py`, `tests/test_datasets.py`, smoke step SMK-6 | ✅ |
| A11 | Report export (selected employee, Entire Team, confidentiality tick, offline single file, `SAMPLE_` prefix) | `tests/test_report.py`, smoke step SMK-4 | ✅ |
| A12 | Employee views are described as analytical filters, not impersonation | `dashboard/viewmodel.py` help text; `tests/test_m7_usability.py` (asserts "does not impersonate the employee or access their account") | ✅ |

### 2.2 Local receiver, security and operations

| # | Criterion | Evidence | State |
|---|---|---|---|
| B1 | Receiver binds to `127.0.0.1` only; host and origin checks; token or paired credential required | `tests/test_receiver.py`, smoke step SMK-5 | ✅ |
| B2 | Pairing requires dashboard-side approval; credentials expire and are revocable | `tests/test_receiver.py`, `tests/test_m7_failure_recovery.py` | ✅ |
| B3 | Payload validation rejects partial/unverified/stale/duplicate-conflict/oversized submissions without damaging the previous snapshot | `tests/test_m7_failure_recovery.py`, `tests/test_receiver.py` | ✅ |
| B4 | Production collection is gated off in the extension | `scripts/verify_m7_5_acceptance.py` check SEC-10; `tests/test_cadence_collection.py` (asserts `gateProduction` returns `production_collection_disabled_pending_approved_live_selectors`) | ✅ |
| B5 | Installer, verifier (32 checks), smoke test (6 steps), launcher (start/stop/status, port safety) | `tests/test_installation.py`, `tests/test_launcher.py`, run results in TEST_EVIDENCE | ✅ |
| B6 | Team and target validation, backup and restore | `tests/test_onboarding.py`, `scripts/onboarding.py --validate` | ✅ |
| B7 | Consolidated offline acceptance run | `scripts/verify_m7_5_acceptance.py` → 52 passed, 0 failed, 1 skipped, 0 warnings | ✅ (with the skip listed in section 4) |
| B8 | Full automated suite | 1044 passed, 0 failed, 0 skipped in the development checkout (2026-12-23); 1033 passed + 11 skipped (need `.git`) in an unpacked package | ✅ |
| B9 | Release candidate `1.0.0-rc.2`: archive and `SHA256SUMS` verify, offline install from the wheelhouse, `verify . --installed` 22/22, launcher start/stop | [TEST_EVIDENCE.md](TEST_EVIDENCE.md) section 12 (rc.1 evidence: section 11) | ✅ (offline, one machine) |

### 2.3 Documentation

| # | Criterion | State |
|---|---|---|
| C1 | End-user quick start and user guide for a non-developer | ✅ [QUICK_START.md](QUICK_START.md), [USER_GUIDE.md](USER_GUIDE.md) |
| C2 | Installation, configuration, troubleshooting | ✅ [INSTALLATION_GUIDE.md](INSTALLATION_GUIDE.md), [CONFIGURATION_GUIDE.md](CONFIGURATION_GUIDE.md), [TROUBLESHOOTING.md](TROUBLESHOOTING.md) |
| C3 | Architecture, security and privacy, evidence, limitations, manager handover | ✅ [ARCHITECTURE.md](ARCHITECTURE.md), [SECURITY_AND_PRIVACY.md](SECURITY_AND_PRIVACY.md), [TEST_EVIDENCE.md](TEST_EVIDENCE.md), [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md), [MANAGER_HANDOVER.md](MANAGER_HANDOVER.md) |
| C4 | Release notes, distribution manifest, developer guide | ✅ [RELEASE_NOTES.md](RELEASE_NOTES.md), [DISTRIBUTION_MANIFEST.md](DISTRIBUTION_MANIFEST.md), [DEVELOPER_GUIDE.md](DEVELOPER_GUIDE.md) |

## 3. Outstanding — required before any production claim

These are **not done**. Do not tick them on the strength of any offline result.

| # | Outstanding item | What "done" would mean | Evidence to attach | State |
|---|---|---|---|---|
| P1 | **Authorised live selector calibration** | With IBM authorisation, the extension's selectors are calibrated on the real Cadence and Opportunity Team pages; the filter read-back (CAN BU, Cybersecurity, NQ…NQ+3) and period labels are observed, not assumed; the production gate in `extension/collector_execution.js` is lifted by an approved change. | Calibration record, dated, with who authorised it | ⬜ |
| P2 | **Real stage vocabulary and currencies** | Actual ISC stage names mapped (replacing the working `STAGE_MAPPING`/qualified-stage assumption); currency handling confirmed | Stage list, mapping decision | ⬜ |
| P3 | **NQ…NQ+3 → calendar-period mapping** | Each relative quarter's real period confirmed and shown; plan-year/quarter treatment agreed | Observed period labels | ⬜ |
| P4 | **Limited pilot** | A small, authorised pilot with real users and real data runs end to end (collect → store → view → report) with issues logged and resolved | Pilot plan, participants, log | ⬜ |
| P5 | **Production financial validation** | For a defined sample, dashboard totals (open, qualified, won, per-person, Entire Team) are reconciled to IBM-authoritative figures and differences explained | Reconciliation workbook, signed | ⬜ |
| P6 | **Installed-extension verification** | Pairing and collection exercised in a real installed extension (the offline runner reports this as UNAVAILABLE/SKIPPED) | Run record | ⬜ |
| P7 | **IBM policy and security approvals** | Any IBM-required approvals for browser-extension use, local storage of client data and analysing team associations are obtained (see E1, E2, E6 and E10 in [RELEASE_NOTES.md](RELEASE_NOTES.md) section 5) | Approval references | ⬜ |
| P8 | **Open owner decisions** | (a) real names remaining in earlier Git commits (working tree is fictional-only; history not rewritten); (b) ~~add `config/backups/` to `.gitignore`~~ done; (c) confirm staleness threshold (24 h), probability scale, qualified-stage definition | Decision log | ⬜ |
| P9 | **The manager's acceptance** | The manager reviews the evidence and signs below | Signature | ⬜ |

## 4. Known exceptions in the offline evidence

- `verify_m6_4_acceptance.py` and VER-4 in `verify_m7_5_acceptance.py`: installed-extension execution is **UNAVAILABLE** in the test environment because branded Chrome 159 ignores `--load-extension` (not a pass; see [TEST_EVIDENCE.md](TEST_EVIDENCE.md) section 4.2).
- SEC-11: PASS for the working tree after the M8.4 cleanup (verified 2026-12-23); real names remain only in earlier Git commits (owner decision, P8).
- The sample dataset deliberately shows **Partial collection** to exercise warning paths.

## 5. Acceptance walkthrough (about 15 minutes, offline)

Use only **Sample data**. Tick when the screen matches.

| Step | Do | Expect | Tick |
|---|---|---|---|
| 1 | `./launch.sh`, open http://127.0.0.1:8501 | Page loads | ☐ |
| 2 | Sidebar → Load from → **Sample data** | Yellow **SAMPLE DATA** banner | ☐ |
| 3 | Employee Sales View → each person | Banner "Selected view: …"; figures change per person | ☐ |
| 4 | Select **Entire Team** | 69 opportunities, 21 accounts, open pipeline $58,031,600 | ☐ |
| 5 | Compare with the sum of individual open pipelines ($84,996,000) | Team figure is lower; the **Team comparison** section shows "Sum of Individual Open Pipelines", "Entire Team (Deduplicated)" and "Overlapping Associated Pipeline" ($26,964,400) | ☐ |
| 6 | Look for "Official quota attainment" | Shows **Unavailable**, not a number | ☐ |
| 7 | Open **Target configuration**, enter `0` in a field and press **Save targets** | Rejected with a message (leave a field blank to mean "no target") | ☐ |
| 8 | Switch **Load from** to **Browser extension** | "Waiting for browser extension data" (expected: live collection is off) | ☐ |
| 9 | Return to Sample data → **Report export** → Entire Team → tick confirmation → Prepare → Download | `SAMPLE_sales_report_team_2027.html` opens offline | ☐ |
| 10 | Stop with Ctrl+C; `./launch.sh --status` | "Dashboard is STOPPED." | ☐ |

## 5.1 Release-candidate acceptance (1.0.0-rc.2, about 20 minutes, offline)

Run in the unpacked package folder with the dashboard stopped. Commands are in [RELEASE_NOTES.md](RELEASE_NOTES.md) section 3. Tick only what you observed.

| Step | Do | Expect | Tick |
|---|---|---|---|
| R1 | `shasum -a 256 -c <package>.tar.gz.sha256`, then compare the printed SHA-256 with the value given with the hand-off message | `OK`; value matches | ☐ |
| R2 | Extract, `cd` into the folder, `shasum -a 256 -c SHA256SUMS` | Every line ends in `: OK` | ☐ |
| R3 | Confirm none of these exist in the package: `.venv`, `data/`, `config/employees.json`, `config/targets.json`, `*.log` | None present before install | ☐ |
| R4 | `./install.sh --python python3.14 --wheelhouse wheelhouse --dev --smoke-test` | Completes without network access; smoke test passes | ☐ |
| R5 | `.venv/bin/python scripts/verify_install.py --dev` and `scripts/smoke_test.py` | 32 passed; 6 passed | ☐ |
| R6 | `.venv/bin/python scripts/build_release.py verify . --installed --count-tests` | 22/22 pass | ☐ |
| R7 | `./launch.sh --background --no-browser`, `./launch.sh --status`, open http://127.0.0.1:8501 | RUNNING; page loads; choose **Sample data** and see the SAMPLE DATA banner | ☐ |
| R8 | `./launch.sh --stop`, then `./launch.sh --status` | "Dashboard is STOPPED."; ports 8501/8502 free | ☐ |
| R9 | Work through the walkthrough in section 5 (Sample data only) | All steps match | ☐ |
| R10 | Opening the extension popup is **not** required. Confirm in [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md) that production collection is gated and that L9 (real pairing blocked) is open | Understood; no live collection attempted | ☐ |
| R11 | Read [RELEASE_NOTES.md](RELEASE_NOTES.md) section 5: each of E1–E10 has an owner and a status | Recorded | ☐ |

Acceptance of the release candidate means **"accepted as an offline demonstration package"** only. It is not production acceptance (P1–P9 stay open).

## 6. Sign-off

| Role | Name | Decision (Accept offline demo / Accept for pilot / Reject) | Date | Signature |
|---|---|---|---|---|
| Acceptance owner | Sales manager | | | |
| Engineer who ran the verification | | | | |
| Security / compliance reviewer (if required, P7) | | | | |

**Conditions attached to acceptance, if any:**

&nbsp;

&nbsp;
