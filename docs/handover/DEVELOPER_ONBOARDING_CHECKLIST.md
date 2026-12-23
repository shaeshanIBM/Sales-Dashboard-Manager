# Sales Dashboard Manager — Developer-Assisted Onboarding Checklist

<!-- Printed checklist for the first setup session. Tick only what you observed. -->

**For:** the engineer who sets up the dashboard with the IBM Consulting Associate Partner (the "user").
**Release:** 1.0.0-rc.2 — an **offline release candidate**. It is **not production validated**.
**Companion documents:** [ASSOCIATE_PARTNER_QUICK_START.pdf](ASSOCIATE_PARTNER_QUICK_START.pdf) (hand to the user), [INSTALLATION_GUIDE.md](INSTALLATION_GUIDE.md), [CONFIGURATION_GUIDE.md](CONFIGURATION_GUIDE.md), [RELEASE_NOTES.md](RELEASE_NOTES.md), [ACCEPTANCE_CHECKLIST.md](ACCEPTANCE_CHECKLIST.md), [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md).

> **Production gate — read first.** Live collection from IBM Sales Cloud / IBM Consulting Cadence is **disabled in the extension** (`gateProduction()` in `extension/collector_execution.js` always returns `production_collection_disabled_pending_approved_live_selectors`). **Nothing in this session lifts it**, and no step below may be used to read real IBM data. Live collection stays gated until sections 8–10 are complete, evidenced in writing and signed. Use **Sample data** (fictional) for everything demonstrated today.

| Session record | |
|---|---|
| Date / location | |
| Engineer | |
| User (Associate Partner) | |
| Workstation (model, macOS version, Python version) | |
| Package archive and SHA-256 received | |

---

## 1. Before the session (engineer, own machine)

| ☐ | Step | Expected |
|---|---|---|
| ☐ | Receive `sales-dashboard-manager-1.0.0-rc.2.tar.gz` **and** its `.sha256` through an approved internal channel. Compare the SHA-256 with the value the package owner gave you **separately** (checksums detect corruption, not tampering by whoever sent both files). | Values equal |
| ☐ | Confirm the release owner has reviewed the exact package contents (the change list for rc.2 is in [TEST_EVIDENCE.md](TEST_EVIDENCE.md) section 12). | Reviewed and approved for handover |
| ☐ | Have ready: the user's authorised team list (manager + four direct reports, **including every spelling that appears on opportunity teams**, for aliases) and any targets the user wants to enter. Do **not** put them in e-mail, tickets or the package. | Available verbally or on paper |
| ☐ | Print or open the quick-start PDF; leave the **Support contact** boxes blank to complete in section 7. | |

## 2. Workstation prerequisites (check on the user's computer)

| ☐ | Prerequisite | How to check | Notes |
|---|---|---|---|
| ☐ | **macOS on Apple Silicon (arm64)**, ordinary user account (no administrator rights, no `sudo`) | `uname -sm` → `Darwin arm64` | Only this platform was tested. Intel, Windows and Linux are **not verified** |
| ☐ | **Python 3.14** for the bundled offline wheelhouse (`cp314`, macOS arm64) | `python3.14 --version` | Python 3.10–3.14 works with a package index (`./install.sh --locked` or `./install.sh`). **Python 3.15 is outside the supported range**; if the default `python3` is 3.15 always pass `--python python3.14` |
| ☐ | Python has `venv` | `python3.14 -m venv --help` | |
| ☐ | Ports **8501** (dashboard) and **8502** (receiver) free | `./launch.sh --check-only` (after step 3.2) | The launcher never closes other programs |
| ☐ | Browser: Chrome or Edge | | Needed to view the dashboard; extension only if section 8 applies |
| ☐ | Free disk space for the package (~100 MB archive/wheelhouse; allow ~1 GB with the virtual environment) | `df -h .` | |
| ☐ | Network: **not required** for the wheelhouse install; required once for any install without it | | |
| ☐ | Disk encryption (FileVault) on | System Settings → Privacy & Security | Local files are protected by file permissions only |
| ☐ | Node.js and Chrome are **not** needed by the user | | Only engineers running the full test suite use them |

Record anything that deviates here: ______________________________________________

## 3. Install

Run in Terminal as the user, **not** with `sudo`. Replace nothing — the folder name is the version.

| ☐ | Step | Command | Expected |
|---|---|---|---|
| ☐ | 3.1 Archive integrity | `shasum -a 256 -c sales-dashboard-manager-1.0.0-rc.2.tar.gz.sha256` | `...tar.gz: OK` |
| ☐ | Extract to the user's chosen folder | `tar -xzf sales-dashboard-manager-1.0.0-rc.2.tar.gz && cd sales-dashboard-manager-1.0.0-rc.2` | One folder |
| ☐ | Every file | `shasum -a 256 -c SHA256SUMS` | No line without `: OK` |
| ☐ | Confirm no private files shipped | `ls -a` and `ls config` | **No** `.venv`, `data/`, `config/employees.json`, `config/targets.json`, backups or logs before install |
| ☐ | 3.2 Check only | `./install.sh --check-only --python python3.14` | Prerequisites OK |
| ☐ | Offline install | `./install.sh --python python3.14 --wheelhouse wheelhouse --smoke-test` | Exit 0; "Offline mode"; smoke test passes. Add `--dev` only if the engineer needs the test suite on this machine |
| ☐ | Without a wheelhouse | `./install.sh --python python3.14 --locked --smoke-test` | Needs a package index once |
| ☐ | 3.3 Verify | `.venv/bin/python scripts/verify_install.py` | 0 failed (32 passed with `--dev`) |
| ☐ | | `.venv/bin/python scripts/smoke_test.py` | 6 passed, 0 failed |
| ☐ | | `.venv/bin/python scripts/build_release.py verify . --installed` | 0 failed |
| ☐ | | `./launch.sh --check-only` | Prerequisites OK; 8501/8502 free |

If anything fails: stop, note the exact message, see [INSTALLATION_GUIDE.md](INSTALLATION_GUIDE.md) section 9 and [TROUBLESHOOTING.md](TROUBLESHOOTING.md). Do not work around a failed safety check.

## 4. Local configuration — team file

The team file is local and private (`config/employees.json`, git-ignored, never packaged). The installer copies a **fictional** example if none exists, so replace it.

| ☐ | Step | Command / action | Expected |
|---|---|---|---|
| ☐ | Create the file with the user's authorised names, typed at the keyboard in the session | `.venv/bin/python scripts/onboarding.py --init-template --manager-name "<Manager>" --direct-report "<Report 1>" --direct-report "<Report 2>" --direct-report "<Report 3>" --direct-report "<Report 4>" --force` | File written (`--force` only because the installer already copied the fictional example) |
| ☐ | Add every real alias (nicknames, "Surname, First", initials) by editing `config/employees.json` | Matching is **exact** after ignoring case/accents/spaces; no fuzzy matching | Aliases listed |
| ☐ | Owner-only permissions | `chmod 600 config/employees.json` | |
| ☐ | Validate | `.venv/bin/python scripts/onboarding.py --validate` | **VALID**, 0 errors |
| ☐ | Back up before further changes | `.venv/bin/python scripts/onboarding.py --backup after-team-setup` | Backup in `config/backups/` (private — never copy the folder elsewhere) |

## 5. Local configuration — target configuration

Targets are optional. A blank target means "Not configured", **never** $0; zero and negative values are rejected.

**Known constraint:** with **Browser extension** as the data source and no verified snapshot received (today's state, because live collection is gated), the dashboard stops at "Waiting for browser extension data" **before** the **Target configuration** form is shown (`app.py`). Real targets (`config/targets.json`) therefore **cannot be entered through the dashboard until a verified production snapshot exists**.

| ☐ | Step | Expected |
|---|---|---|
| ☐ | Demonstrate the **Target configuration** form on **Sample data** only (sample edits go to `data/sample_targets.json` and never touch real targets). Use **Reset sample data to baseline** afterwards | Form understood |
| ☐ | Agree and write down the user's real targets (annual pipeline target and/or sales quota × coverage multiplier, per person and for the team; independent team target **or** sum of individual targets). Keep the note on paper, not in the package | Decision recorded: ______________ |
| ☐ | Decide how they will be entered: **(a)** through the form once live collection is authorised (the intended route), or **(b)** an engineer-prepared `config/targets.json` in the saved format of [CONFIGURATION_GUIDE.md](CONFIGURATION_GUIDE.md) section 4, checked with `.venv/bin/python scripts/onboarding.py --validate`. Route (b) was **not** exercised in the clean-install acceptance | Route chosen: ______________ |
| ☐ | If (b): `chmod 600 config/targets.json`, validate, then `.venv/bin/python scripts/onboarding.py --backup after-targets` | VALID |
| ☐ | Explain: pipeline target attainment is an **internal planning indicator**; **official quota attainment stays "Unavailable"** (no source of credited sales) | User understands |

## 6. Plan year and scope (reference, confirm with the user)

| ☐ | Item | Intended value — **unverified against the live system** |
|---|---|---|
| ☐ | Plan year (sidebar) | 2027 default; opportunities are placed by close date, Jan 1 – Dec 31 |
| ☐ | Cadence scope | NQ, NQ+1, NQ+2, NQ+3; IBM Cons Market = CAN BU; Offering Market = Cybersecurity |
| ☐ | Who is "on" an opportunity | The opportunity's own Opportunity Team only |
| ☐ | Currency, stages, qualified definition, probability scale | CAD only; stage vocabulary and "qualified" are **assumptions** (KNOWN_LIMITATIONS D1–D6) |

## 7. First launch, walkthrough, hand-over of the guide

| ☐ | Step | Expected |
|---|---|---|
| ☐ | **Double-click** `Launch Sales Dashboard.command` in Finder (this exact action has **not** been tested before — [TEST_EVIDENCE.md](TEST_EVIDENCE.md) section 11.8). If macOS refuses to open it, record the exact message; as a fallback use right-click → Open, or `./launch.sh` in Terminal. Do not disable macOS security settings without the workstation owner's approval | Terminal window stays open; dashboard opens at `http://127.0.0.1:8501`. Result: ______________ |
| ☐ | Sidebar → **Load from → Sample data** | Yellow **SAMPLE DATA** banner |
| ☐ | Walk through the quick-start with the user: select each employee; **Entire Team** (sample: 69 opportunities, 21 accounts, open pipeline $58,031,600 vs individuals' sum $84,996,000) | Matches |
| ☐ | Show **Financial overview**, **Quarterly performance**, **Team comparison**; show "Official quota attainment: Unavailable" | User can explain "Unavailable ≠ 0" |
| ☐ | Generate an **Entire Team report** (tick the confirmation) and a **Selected employee report**; open the downloaded `SAMPLE_…html` offline | Files open |
| ☐ | Switch **Load from → Browser extension** | "Waiting for browser extension data" (expected: live collection is off) |
| ☐ | **Shut down:** click the Terminal window, Ctrl+C; then `./launch.sh --status` | "Dashboard is STOPPED."; ports 8501/8502 free |
| ☐ | Also demonstrate `./launch.sh --background --no-browser` / `./launch.sh --stop` | Starts and stops cleanly |
| ☐ | **Complete the Support contact boxes** on the quick-start (name, phone/chat) and agree which channel may carry screenshots (never real client data) | Completed |
| ☐ | Tell the user where the folder is and that deleting it removes the team file and targets (back up first) | |

## 8. Approved browser-extension setup — **gated; do not perform without approval**

The extension (`extension/`, Manifest V3) is delivered as source and is loaded **unpacked** in developer mode — the only route provided. **It has not been approved by IBM** (RELEASE_NOTES E1), and **pairing from a real Chrome currently fails** (open finding L9). Production collection is disabled in any case.

| ☐ | Condition / step | Evidence |
|---|---|---|
| ☐ | **Written IBM approval** to run a locally loaded, developer-mode extension on this workstation (E1) | Reference: ______________ |
| ☐ | Security/privacy review of local storage of opportunity data and team-association analysis (E2) | Reference: ______________ |
| ☐ | Owner decision and security review for L9 (E6) — otherwise pairing cannot complete | Reference: ______________ |
| ☐ | Only then, and only for supervised **non-live** testing: Chrome/Edge → `chrome://extensions` → **Developer mode** → **Load unpacked** → this package's `extension/` folder | Loaded |
| ☐ | Confirm the extension asks only for `activeTab`, `scripting`, `storage` and `http://127.0.0.1:8502/*` (`build_release.py verify` check SAF-1) | |
| ☐ | Copy the origin `chrome-extension://<32 letters a–p>`; start with `./launch.sh --allowed-origins chrome-extension://<id>`; choose **Browser extension**; popup → **Pair local receiver**; approve in the sidebar **Extension pairing** panel | Result recorded, including any failure |
| ☐ | Do **not** press **Start collection** on any IBM page. It is blocked, and attempting to bypass the block is out of scope | |

If approval (E1) is not in hand: **skip this section** and record "Not performed — approval outstanding".

## 9. Required approvals and decisions (from RELEASE_NOTES section 5)

Record the owner and written evidence for each. None is satisfied by the offline release.

| ☐ | # | Approval / decision | Owner | Evidence reference | Date |
|---|---|---|---|---|---|
| ☐ | E1 | IBM approval for a locally loaded browser extension | | | |
| ☐ | E2 | IBM security/privacy review of local storage of client opportunity data | | | |
| ☐ | E3 | Authorisation for supervised live selector calibration on IBM Consulting Cadence | | | |
| ☐ | E4 | Limited pilot plan and issue log | | | |
| ☐ | E5 | Production financial validation plan | | | |
| ☐ | E6 | Receiver authentication decision for L9 (with security review) | | | |
| ☐ | E7 | Real stage vocabulary, currencies, period mapping, probability scale confirmed | | | |
| ☐ | E8 | Manager's acceptance (sign-off in section 12 and ACCEPTANCE_CHECKLIST section 6) | | | |
| ☐ | E9 | Named maintainer and named owner for live calibration/pilot | | | |
| ☐ | E10 | Repository sharing decision (real names remain in earlier Git commits) | | | |

## 10. Outstanding authorised live acceptance — **NOT started, NOT part of this session**

Entry condition: E1, E2, E3, E6 and E9 are complete **and** the production gate is lifted only by a separately reviewed code change. Until then **no live ISC collection may be started** — not by script, not by the extension, not manually through the dashboard.

| ☐ | # | Item (ACCEPTANCE_CHECKLIST section 3) | Status |
|---|---|---|---|
| ☐ | P1 | Authorised live selector calibration (filters CAN BU / Cybersecurity / NQ…NQ+3 **read back from the page**, Opportunity Team pages) | ⬜ Outstanding |
| ☐ | P2 | Real stage vocabulary and currencies mapped | ⬜ Outstanding |
| ☐ | P3 | NQ…NQ+3 → calendar-period mapping confirmed | ⬜ Outstanding |
| ☐ | P4 | Limited pilot with real users, issues logged | ⬜ Outstanding |
| ☐ | P5 | Production financial validation (section 11) | ⬜ Outstanding |
| ☐ | P6 | Installed-extension pairing/collection verified in a real browser | ⬜ Outstanding |
| ☐ | P7–P9 | IBM approvals, open owner decisions, manager's acceptance | ⬜ Outstanding |

## 11. Financial reconciliation (after P1–P4 only; none has been done)

No dashboard total has been reconciled to IBM-authoritative figures. Do not tell the user the numbers are accurate.

| ☐ | Step | Record |
|---|---|---|
| ☐ | Agree the reference source (IBM-authoritative report/extract), the plan year, the amount basis (Total or Security-only) and the sample of people and opportunities | |
| ☐ | Freeze both sides at the same timestamp; note the dashboard's **Collected** time and completeness badge (reconcile only a **Complete collection**) | |
| ☐ | Compare per person and Entire Team: associated opportunities, accounts, open pipeline, qualified pipeline, associated closed-won, quarterly (Q1–Q4) figures | Differences: |
| ☐ | Explain each difference (unmapped stage, non-CAD amount, missing close date, unverified Opportunity Team, alias not matched, definition of "qualified") using **Data quality → Diagnostics** | |
| ☐ | Confirm Entire Team = de-duplicated union and the "Overlapping associated pipeline" figure | |
| ☐ | Record outcome: Reconciled / Reconciled with documented differences / Not reconciled. Signed reconciliation workbook stored outside the package | Outcome: |

## 12. User feedback and sign-off

| ☐ | Feedback prompt | Notes |
|---|---|---|
| ☐ | Could you open the application without help? | |
| ☐ | Could you select an employee and Entire Team? | |
| ☐ | Did the quarterly and pipeline views answer your questions? | |
| ☐ | Was "Unavailable / N/A / Not configured" clear? | |
| ☐ | Could you generate and open a report? | |
| ☐ | Could you close the application? | |
| ☐ | Wording, labels or figures that confused you | |
| ☐ | Missing information you need | |

| Role | Name | Decision | Date | Signature |
|---|---|---|---|---|
| User (Associate Partner) | | Setup completed / Not completed | | |
| Engineer | | | | |
| Acceptance owner (the manager) | | Accept offline demo / Accept for pilot / Reject | | |

**Sign-off here means "accepted as an offline demonstration" only.** It does not authorise live collection and does not state that production ISC compatibility or sales accuracy has been validated.

## 13. Close-out

| ☐ | Step |
|---|---|
| ☐ | Dashboard stopped (`./launch.sh --status` → STOPPED); ports 8501/8502 free |
| ☐ | The user's `config/employees.json`, `config/targets.json`, `config/backups/` and `data/` stay on the user's computer; none was e-mailed, committed or copied into a shared folder |
| ☐ | No screenshot or report containing real names or figures left the workstation |
| ☐ | Issues, deviations and unfinished sections recorded and passed to the release owner |
