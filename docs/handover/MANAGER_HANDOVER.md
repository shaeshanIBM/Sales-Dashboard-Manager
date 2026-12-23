# Sales Dashboard Manager — Manager Handover

**For:** the manager who will own and operate the dashboard (and any engineer assisting them).
**Date of this handover:** 2026-12-23 (Milestone 8.4; updated for release candidate `1.0.0-rc.2`, Milestones 8.6–8.7).
**Project folder:** `/Users/shaeshanibm/Documents/sales_dashboard_manager`
**Nothing is committed to Git** for the M8 work; the working tree contains uncommitted changes (see section 9).

---

## 1. Handover in one paragraph

You receive a **working, offline-verified** local dashboard that shows opportunities, pipeline, targets and reports for a manager and four direct reports using **Sample data**, plus a **designed but disabled** path to collect real opportunities from IBM Consulting Cadence through a browser extension and an authenticated local receiver. **Nothing has been tested against the live system, and the live path is switched off.** Authorised live selector calibration, a limited pilot, production financial validation and the manager's acceptance are all still to do.

## 2. Status at a glance

| Area | Status |
|---|---|
| Dashboard (selectors, Entire Team, cards, quarterly, targets, breakdowns, report) | ✅ Verified offline on synthetic data |
| Installation, launcher, onboarding, backup/restore | ✅ Verified offline |
| Local receiver and its security controls | ✅ Verified offline with synthetic payloads |
| Browser extension logic | ✅ Verified against **fictional fixtures** only; installed-extension run UNAVAILABLE in the test environment. Real-extension pairing is blocked by open finding L9 (no `Origin` on GET) |
| Offline release candidate `1.0.0-rc.2` (package, lock files, wheelhouse, manifest, offline install) | ✅ Built and verified offline on one machine (macOS arm64, Python 3.14). **Not production validated** |
| Production collection from IBM Sales Cloud | ⛔ **Disabled by design** (`extension/collector_execution.js`) |
| Authorised live selector calibration | ⬜ Outstanding |
| Limited pilot | ⬜ Outstanding |
| Production financial validation | ⬜ Outstanding |
| The manager's acceptance | ⬜ Outstanding |

Latest evidence (2026-12-23, M8.6): 1044 tests collected, 1044 passed in the development checkout (1033 passed + 11 skipped in an unpacked package; the 11 need `.git`); installer verifier 32/32; smoke test 6/6; package verification 22/22; consolidated offline runner 52 passed / 0 failed / 1 skipped / 0 warnings. Details and caveats: [TEST_EVIDENCE.md](TEST_EVIDENCE.md) (section 11). Release commands, approvals and prerequisites: [RELEASE_NOTES.md](RELEASE_NOTES.md).

## 3. The document set

| Document | Use it to… |
|---|---|
| [QUICK_START.md](QUICK_START.md) | Get running in 10 minutes. |
| [USER_GUIDE.md](USER_GUIDE.md) | Understand every screen and number. |
| [INSTALLATION_GUIDE.md](INSTALLATION_GUIDE.md) | Install, start, stop, uninstall. |
| [CONFIGURATION_GUIDE.md](CONFIGURATION_GUIDE.md) | Edit the team file, targets, classification; backup/restore. |
| [TROUBLESHOOTING.md](TROUBLESHOOTING.md) | Fix common problems. |
| [ARCHITECTURE.md](ARCHITECTURE.md) | Understand the code and data rules (engineers). |
| [SECURITY_AND_PRIVACY.md](SECURITY_AND_PRIVACY.md) | Understand protections and gaps. |
| [TEST_EVIDENCE.md](TEST_EVIDENCE.md) | See exactly what was run and what it does not prove. |
| [ACCEPTANCE_CHECKLIST.md](ACCEPTANCE_CHECKLIST.md) | Accept or reject, step by step. |
| [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md) | Know what not to rely on. |
| [RELEASE_NOTES.md](RELEASE_NOTES.md) | Exact receive/install/start/stop/verify commands for 1.0.0-rc.2; approvals and prerequisites. |
| [DISTRIBUTION_MANIFEST.md](DISTRIBUTION_MANIFEST.md) | See what the package contains, what is excluded and how to verify it. |
| [DEVELOPER_GUIDE.md](DEVELOPER_GUIDE.md) | Build, test, change and release the code (engineers). |

Also in the repository root: `README.md`, `PROJECT_PLAN.md` (history and plan), and `MILESTONE_4_HANDOFF.md` … `MILESTONE_8_HANDOFF.md` (per-milestone engineering detail).

## 4. Repository map

```
app.py                      Streamlit page (layout only)
dashboard/                  Python package: metrics, viewmodel, datasets, association, membership,
                            models, config, receiver, report (+ report_core.js), classification,
                            target_editor, onboarding, paths, sample_data
report_template.html        HTML report template (repository root)
extension/                  Chrome/Edge extension (production collection gated off)
config/                     employees.example.json, targets.example.json (committed, fictional)
                            employees.json, targets.json, backups/ (local; see Security note)
data/                       local runtime data (git-ignored)
scripts/                    launcher.py, onboarding.py, verify_install.py, smoke_test.py,
                            verify_metrics.py, verify_dashboard.py, verify_m5_5/6_4/7_5 acceptance,
                            benchmark_m7_3.py, build_release.py (release builder / package verifier)
tests/                      1044 automated tests (11 need .git)
install.sh  launch.sh  "Launch Sales Dashboard.command"
requirements.txt  requirements-dev.txt  .streamlit/config.toml
requirements.lock.txt  requirements-dev.lock.txt  VERSION   exact verified pins and release version
dist/                       build output (git-ignored; archive, .sha256, manifest)
docs/handover/              this documentation set
```

## 5. Operating the dashboard (daily and routine)

| Task | Command or action |
|---|---|
| Start | `./launch.sh` (or double-click `Launch Sales Dashboard.command`), then open http://127.0.0.1:8501 |
| Start without keeping the Terminal busy | `./launch.sh --background` |
| Check | `./launch.sh --status` |
| Stop | Ctrl+C in its Terminal window, or `./launch.sh --stop` |
| Before changing configuration | `.venv/bin/python scripts/onboarding.py --backup before-change` |
| After changing configuration | `.venv/bin/python scripts/onboarding.py --validate` |
| List/restore backups | `.venv/bin/python scripts/onboarding.py --list-backups` / `--restore config/backups/<file>.json` |
| Forget stored sales data | Sidebar → **Local production sales data** → confirm → **Clear local sales data** |
| Revoke receiver access | Sidebar → **Revoke receiver secret**; **Extension pairing** → **Revoke paired credentials** |
| Demonstrate safely | Always select **Sample data**; point out the **SAMPLE DATA** banner |

Rules of use:

1. Never present Sample figures as real.
2. Treat the **Entire Team report** as confidential; share only with authorised people.
3. Employee views are analytical filters, not account impersonation.
4. Do not run two things that use ports 8501/8502 at once (dashboard and test suite, for instance).

## 6. Path to production (recommended order)

Each step needs its own authorisation and written evidence. **Do not skip ahead.**

1. **Decide the open owner items:** real names remaining in earlier Git commits (history was not rewritten); confirm 24-hour staleness, the qualified-stage definition and probability scale ([KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md) D2, D4, D11, S1, S2).
2. **Obtain IBM approvals** for extension use, local storage of client data and team-association analysis ([SECURITY_AND_PRIVACY.md](SECURITY_AND_PRIVACY.md)).
3. **Authorised live selector calibration** (supervised, with the engineer): on the real Cadence pages confirm the CAN BU / Cybersecurity / NQ…NQ+3 read-back, the period labels, the opportunity table and Opportunity Team layouts; capture the real stage names and currencies; update selectors and `STAGE_MAPPING` as required; add tests for each change. Only then lift the production gate in `extension/collector_execution.js` through a reviewed change.
4. **Install and pair the extension for real** (installed-extension verification, which the offline environment could not do): [INSTALLATION_GUIDE.md](INSTALLATION_GUIDE.md) section 6.
5. **Limited pilot:** one manager, a defined small scope, a written plan and issue log.
6. **Production financial validation:** reconcile dashboard totals (open, qualified, won, per person, Entire Team) to IBM-authoritative figures for a sample; explain every difference.
7. **The manager's acceptance:** sign [ACCEPTANCE_CHECKLIST.md](ACCEPTANCE_CHECKLIST.md) section 6.
8. Re-run all regression commands (section 8) and update [TEST_EVIDENCE.md](TEST_EVIDENCE.md) and [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md) with what is now genuinely verified live.

Until step 7 is signed, describe the tool as **"offline-verified, pending live acceptance"**.

## 7. Upgrade and maintenance procedures

### 7.1 Before any change

```bash
./launch.sh --stop
.venv/bin/python scripts/onboarding.py --backup pre-upgrade
git status                    # note what is already modified
```

Never commit `data/`, `config/employees.json`, `config/targets.json` or `config/backups/`.

### 7.2 Upgrade Python packages

```bash
.venv/bin/pip install --upgrade -r requirements.txt     # runtime
.venv/bin/pip install --upgrade -r requirements-dev.txt # pytest (engineers)
.venv/bin/python scripts/verify_install.py --dev
.venv/bin/python -m pytest -q -p no:cacheprovider
```

`requirements.txt` is unpinned, so a package upgrade can change behaviour. If anything fails, recreate the environment with the earlier versions (record `.venv/bin/pip freeze` before upgrading) and re-run the checks.

### 7.3 Upgrade Python itself or rebuild the environment

```bash
rm -rf .venv && ./install.sh --dev      # your config/ and data/ are untouched
```

`install.sh` never overwrites an existing `config/employees.json` or `config/targets.json`.

### 7.4 Receive a new version of the code

1. Stop the dashboard and back up configuration (7.1).
2. Replace or merge the code **without** replacing `config/employees.json`, `config/targets.json`, `config/backups/` or `data/`.
3. `./install.sh --check-only`, then `./install.sh --dev` if dependencies changed.
4. Run the regression commands (section 8).
5. Compare behaviour using **Sample data** (the synthetic figures in [TEST_EVIDENCE.md](TEST_EVIDENCE.md) section 5 should be unchanged unless the change intentionally alters calculations).
6. If a new payload schema version appears, old stored snapshots will show "Membership unavailable" until a new collection is received (the receiver accepts only schema 3.0).

### 7.5 Change the team

Edit `config/employees.json` (see [CONFIGURATION_GUIDE.md](CONFIGURATION_GUIDE.md)), validate, and re-collect when live collection is permitted (the stored snapshot is marked "may not be current" because the team fingerprint changed).

### 7.6 Change a calculation rule

Edit `dashboard/metrics.py` (and `dashboard/viewmodel.py` wording), update `tests/` and `scripts/verify_metrics.py`, run section 8, then update the guides. Stage mapping is the most sensitive (D1/D2).

### 7.7 Rotate secrets or reset

Sidebar **Revoke receiver secret** and **Revoke paired credentials**. If the pairing store is unreadable, **Reset pairing store** (appears only then). Re-pair afterwards.

### 7.8 Routine hygiene

- Weekly while in use: `scripts/onboarding.py --validate`; delete old files in `config/backups/` you no longer need.
- After a crash or forced shutdown: `./launch.sh --status`; stale PID files are handled by the launcher.
- Do not leave reports with real data in shared or synced folders.

## 8. Verification and regression commands

Run from the project folder, **one at a time, with the dashboard stopped**.

| Purpose | Command | Last result (2026-12-23) |
|---|---|---|
| Installation health | `.venv/bin/python scripts/verify_install.py --dev` | 32 passed |
| Offline smoke test | `.venv/bin/python scripts/smoke_test.py` | 6 passed |
| Prerequisites and ports | `./launch.sh --check-only` | OK |
| Configuration | `.venv/bin/python scripts/onboarding.py --validate` | VALID |
| Calculation engine | `.venv/bin/python scripts/verify_metrics.py` | All checks passed |
| Dashboard consistency | `.venv/bin/python scripts/verify_dashboard.py` | 93 checks passed |
| Full test suite (~4 min) | `.venv/bin/python -m pytest -q -p no:cacheprovider` | 1044 passed (checkout); 1033 passed + 11 skipped (package) |
| Package integrity and consistency | `.venv/bin/python scripts/build_release.py verify . --installed --count-tests` | 22/22 |
| Build the release candidate (from a git checkout) | `python3 scripts/build_release.py build --with-wheelhouse` | Archive and manifest written to `dist/` |
| Verify an archive | `python3 scripts/build_release.py verify dist/sales-dashboard-manager-1.0.0-rc.2.tar.gz` | OK |
| M5.5 offline acceptance | `.venv/bin/python scripts/verify_m5_5_acceptance.py` | Passed |
| M6.4 acceptance | `.venv/bin/python scripts/verify_m6_4_acceptance.py` | Direct checks passed; installed extension UNAVAILABLE |
| **Consolidated offline acceptance (~4.5 min)** | `.venv/bin/python scripts/verify_m7_5_acceptance.py` | 52 passed / 0 failed / 1 skipped / 0 warnings |
| Performance benchmark | `.venv/bin/python scripts/benchmark_m7_3.py` | Completed |
| Python compile check | `.venv/bin/python -m compileall -q app.py dashboard scripts tests` | Clean |
| JavaScript syntax check | `for f in extension/*.js dashboard/report_core.js; do node --check "$f"; done` | Clean |

Minimum after **any** change: `verify_install.py --dev`, `pytest`, `verify_metrics.py`, `verify_dashboard.py`. After a change touching the extension, receiver or security: also `verify_m7_5_acceptance.py`.

## 9. Current repository state (important)

- The M8.1–M8.6 work (installer, launcher, onboarding, documentation, release tooling) is **uncommitted** in the working tree. Committing is a decision for the owner. `HEAD` is still `37b4b18`.
- `config/employees.json` currently holds the real local team (git-ignored). `config/targets.json` does not exist yet (no production targets entered).
- The working tree contains fictional names only; real names remain in earlier Git commits (not rewritten); see [SECURITY_AND_PRIVACY.md](SECURITY_AND_PRIVACY.md).
- `config/backups/` is git-ignored (M8.4 cleanup); no sensitive file is tracked.

## 10. Open decisions for the owner

| # | Decision | Default if undecided |
|---|---|---|
| 1 | Whether the repository will ever be shared outside the team (drives whether to rewrite Git history to remove real names from earlier commits) | Keep private |
| 2 | ~~Add `config/backups/` to `.gitignore`~~ | Done in M8.4 cleanup |
| 3 | 24-hour staleness threshold | Keep 24 h |
| 4 | Official "qualified" stage definition and real stage vocabulary | Working assumption in use |
| 5 | Probability scale | Values above 1 treated as percent |
| 6 | Who authorises and supervises live selector calibration and the pilot | **Unassigned** |
| 7 | Who owns maintenance after handover | **Unassigned** |

## 11. Handover checklist

| ☐ | Item |
|---|---|
| ☐ | Manager has run `./install.sh --check-only` and `./launch.sh` successfully |
| ☐ | Manager has viewed Sample data and understood the SAMPLE DATA banner |
| ☐ | Manager has read "What is and is not working today" in [QUICK_START.md](QUICK_START.md) |
| ☐ | Manager has completed the walkthrough in [ACCEPTANCE_CHECKLIST.md](ACCEPTANCE_CHECKLIST.md) section 5 |
| ☐ | Owner decisions in section 10 recorded |
| ☐ | A named maintainer is assigned |
| ☐ | A named person is assigned to arrange live calibration, pilot and validation |
| ☐ | The manager has been given [TEST_EVIDENCE.md](TEST_EVIDENCE.md) and [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md) |
| ☐ | The archive SHA-256 reported with the hand-off was checked against the received `.tar.gz` and `SHA256SUMS` passed ([RELEASE_NOTES.md](RELEASE_NOTES.md) section 3.1) |
| ☐ | Enterprise approvals and prerequisites E1–E10 / T1–T3 in [RELEASE_NOTES.md](RELEASE_NOTES.md) section 5 have an owner and status |
| ☐ | Owner has decided how to resolve L9 (extension `Origin`) before any real pairing attempt |

| Handed over by | Received by | Date |
|---|---|---|
| | | |
