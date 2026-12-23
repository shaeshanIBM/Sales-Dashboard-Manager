# Sales Dashboard Manager — Release Notes: 1.0.0-rc.2 (offline release candidate)

<!-- release-version: 1.0.0-rc.2 -->
<!-- release-test-count: 1044 -->

**Milestone:** M8.6 — final offline release candidate and handover preparation; **1.0.0-rc.2** is the corrected candidate prepared for the assisted handover.
**Status in one sentence:** an **offline-verified release candidate**; it has **not** been production validated, and **production collection from IBM Sales Cloud remains disabled** pending authorised live selector calibration, a limited pilot, production financial validation and the manager's acceptance.

> **Do not describe this release as production-ready, production-validated or live-tested.** Everything verified so far ran on one macOS machine, with fictional/synthetic data and fixtures. Nothing was run against IBM Consulting Cadence or any real opportunity data.

---

## 0. Why 1.0.0-rc.2 exists (correction of 1.0.0-rc.1)

The earlier candidate **1.0.0-rc.1** (Git tag `v1.0.0-rc.1`, commit `5b73ee3`) **does not contain the complete implementation**: that commit has no `VERSION`, `install.sh`, `launch.sh`, `Launch Sales Dashboard.command`, `dashboard/onboarding.py` or lock files, and its application sources predate M8. The M8 files were committed afterwards (`4a7507b`). The tag was **not moved or rewritten**; do not use it for distribution.

| | 1.0.0-rc.1 | 1.0.0-rc.2 |
|---|---|---|
| Version string | tag `v1.0.0-rc.1`; local build named `1.0.0-rc1` | `1.0.0-rc.2` in `VERSION`, release notes, `RELEASE_MANIFEST.json`, package and archive names |
| Source | tag commit `5b73ee3` (incomplete) | commit `4a7507b` plus the release-candidate changes listed in [TEST_EVIDENCE.md](TEST_EVIDENCE.md) section 12 |
| Added in rc.2 | – | Associate Partner quick-start ([ASSOCIATE_PARTNER_QUICK_START.html](ASSOCIATE_PARTNER_QUICK_START.html) / [.pdf](ASSOCIATE_PARTNER_QUICK_START.pdf)), [DEVELOPER_ONBOARDING_CHECKLIST.md](DEVELOPER_ONBOARDING_CHECKLIST.md); builder now requires them and files documents under the `documentation` category. **No application, calculation, receiver or extension code changed.** |

## 1. What is in the package

| Deliverable | Where | Notes |
|---|---|---|
| Application source | `app.py`, `dashboard/`, `report_template.html` | Streamlit dashboard, calculation engine, receiver, reports |
| Runtime dependencies | `requirements.txt` (ranges), `requirements.lock.txt` (exact versions), `wheelhouse/` (wheels, when built with `--with-wheelhouse`) | Locked set verified on CPython 3.14.5, macOS arm64 only |
| Development/test dependencies | `requirements-dev.txt`, `requirements-dev.lock.txt` | `pytest` closure |
| Installer | `install.sh` | Online, `--locked`, or fully offline with `--wheelhouse wheelhouse` |
| Launcher and shutdown | `launch.sh`, `Launch Sales Dashboard.command`, `scripts/launcher.py` | Start, status, background, stop, check-only |
| Browser extension source | `extension/` | Manifest V3, unpacked; production collection **gated off** |
| Fictional example configuration | `config/employees.example.json`, `config/targets.example.json` | Fictional names only |
| Manager onboarding / backup tools | `scripts/onboarding.py` | Validate, backup, restore, create team file |
| Installation verification | `scripts/verify_install.py` (32 checks), `scripts/smoke_test.py` (6 steps), `scripts/build_release.py verify` | |
| Regression tests and acceptance runners | `tests/` (pytest), `scripts/verify_*.py`, `scripts/benchmark_m7_3.py` | `verify_m7_5_acceptance.py` is the consolidated runner |
| User documentation | `docs/handover/ASSOCIATE_PARTNER_QUICK_START.pdf` (one page; `.html` is its print source), `QUICK_START.md`, `USER_GUIDE.md`, `INSTALLATION_GUIDE.md`, `CONFIGURATION_GUIDE.md`, `TROUBLESHOOTING.md` | |
| Setup-session checklist | `docs/handover/DEVELOPER_ONBOARDING_CHECKLIST.md` | Developer-assisted first-time setup; live collection stays gated |
| Developer documentation | `docs/handover/DEVELOPER_GUIDE.md`, `ARCHITECTURE.md`, `SECURITY_AND_PRIVACY.md`, `README.md`, `MILESTONE_*_HANDOFF.md`, `PROJECT_PLAN.md` | |
| Release documents | `docs/handover/RELEASE_NOTES.md` (this file), `DISTRIBUTION_MANIFEST.md`, `TEST_EVIDENCE.md`, `KNOWN_LIMITATIONS.md`, `ACCEPTANCE_CHECKLIST.md`, `MANAGER_HANDOVER.md` | |
| Distribution manifest | `RELEASE_MANIFEST.json`, `SHA256SUMS` (generated at build time) | Path, size, SHA-256, category, mode of every file |

**Excluded on purpose** (enforced by `scripts/build_release.py`, which refuses to build and `verify` which fails if any is found): virtual environments, credentials and receiver/pairing secrets, production opportunity data (`data/`), private browser profiles, confidential logs, real employee/target configuration (`config/employees.json`, `config/targets.json`, `config/backups/`), temporary and cache files, images/spreadsheets/CSV, and build output. See [DISTRIBUTION_MANIFEST.md](DISTRIBUTION_MANIFEST.md).

## 2. What changed since Milestone 7

| Milestone | Delivered |
|---|---|
| M8.1 | `install.sh`, `scripts/verify_install.py` (32 checks), `scripts/smoke_test.py` (6 steps) |
| M8.2 | `launch.sh`, `Launch Sales Dashboard.command`, `scripts/launcher.py` (port safety, PID file, readiness, graceful stop) |
| M8.3 | `scripts/onboarding.py` / `dashboard/onboarding.py` (10-area status, validation, backup/restore); independent vs aggregated team targets |
| M8.4 | User, installation, configuration, troubleshooting, architecture, security, evidence, acceptance, limitation and manager-handover documents; confidentiality clean-up |
| M8.5 | Clean-install acceptance on two isolated installs; defects F1–F4 fixed (detached background start, launcher wording, Ctrl+C hang on Python 3.15, two leaked-name hints) |
| **M8.6** | `requirements*.lock.txt`; `install.sh --locked` / `--wheelhouse`; `scripts/build_release.py` (build, manifest, deterministic archive, verify); `tests/test_release.py`; `verify_m7_5_acceptance.py` now **SKIPS** (instead of failing) the two Git-only checks and scans the package tree when run from a package without `.git`; this documentation set |

No financial calculation, opportunity-association rule, receiver safeguard, authentication policy or extension file was changed in M8.6.

## 3. Exact commands

Replace `<package>` with `sales-dashboard-manager-1.0.0-rc.2`. Commands use the macOS Terminal and an ordinary (non-`sudo`) user. Run them from the package folder unless stated.

### 3.1 Receive and check the package (receiving workstation)

```bash
shasum -a 256 -c <package>.tar.gz.sha256          # archive integrity -> "<package>.tar.gz: OK"
tar -xzf <package>.tar.gz
cd <package>
shasum -a 256 -c SHA256SUMS                       # every file; each line must end in ": OK"
```

### 3.2 Install

Offline (wheelhouse supplied in the package; needs **CPython 3.14 on macOS arm64**, the platform the wheels were built for):

```bash
./install.sh --python python3.14 --wheelhouse wheelhouse --dev --smoke-test
```

`--python python3.14` matters when the default `python3` is a different version (the wheels are `cp314`). Nothing is downloaded: `pip` is run with `--no-index`.

Online (any supported Python 3.10–3.14; needs a package index once):

```bash
./install.sh --dev --smoke-test            # latest compatible versions from requirements.txt
./install.sh --locked --dev --smoke-test   # exact verified versions from requirements.lock.txt
```

Optional: `--python /path/to/python3.14`, `--venv PATH`, `--check-only` (validate without changing anything).

### 3.3 Verify the installation

```bash
.venv/bin/python scripts/verify_install.py --dev        # expect 32 passed, 0 failed
.venv/bin/python scripts/smoke_test.py                  # expect 6 passed, 0 failed
.venv/bin/python scripts/build_release.py verify . --installed --count-tests   # package integrity and consistency
./launch.sh --check-only                                # prerequisites and ports 8501/8502 free
.venv/bin/python scripts/onboarding.py --validate       # team file (after you enter your team)
```

Full regression (about 4–5 minutes each, one at a time, dashboard stopped):

```bash
.venv/bin/python -m pytest tests/ -q -p no:cacheprovider
.venv/bin/python scripts/verify_m7_5_acceptance.py      # consolidated offline acceptance
```

### 3.4 Start

```bash
./launch.sh                    # starts the dashboard and opens http://127.0.0.1:8501
./launch.sh --background       # start detached and return
./launch.sh --no-browser       # start without opening a browser tab
./launch.sh --status           # RUNNING / STOPPED
```

Finder alternative: double-click **`Launch Sales Dashboard.command`**. In the sidebar choose **Load from → Sample data** to see fictional data (yellow **SAMPLE DATA** banner).

### 3.5 Shut down

```bash
./launch.sh --stop             # stops only the dashboard the launcher started
```

or press **Ctrl+C** in the Terminal window that is running it. Then `./launch.sh --status` must report STOPPED.

### 3.6 Set up the real team (local only, never committed or packaged)

```bash
.venv/bin/python scripts/onboarding.py --init-template --manager-name "<Manager Name>" \
  --direct-report "<Report 1>" --direct-report "<Report 2>" --direct-report "<Report 3>" --direct-report "<Report 4>"
.venv/bin/python scripts/onboarding.py --validate
.venv/bin/python scripts/onboarding.py --backup before-change
```

### 3.7 Browser extension (source only; not usable for live data)

1. Chrome/Edge → `chrome://extensions` → **Developer mode** → **Load unpacked** → select the package's `extension/` folder.
2. Copy the origin `chrome-extension://<32-letter-id>`; start with `./launch.sh --allowed-origins chrome-extension://<id>`.
3. Select **Browser extension** in the dashboard; in the popup press **Pair local receiver**; approve in the sidebar **Extension pairing**.

**Status of these steps:** loading the unpacked extension is the only installation route provided, and it has **not been approved by IBM** (section 5). Pairing with a real Chrome **currently fails** (open blocking finding L9 in [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md)), and live collection is disabled in any case. Do not use these steps with IBM Sales Cloud.

## 4. Known limitations (summary — full list in [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md))

- **No live data.** `gateProduction()` in `extension/collector_execution.js` unconditionally returns `production_collection_disabled_pending_approved_live_selectors`. This release does **not** change or weaken it, and `build_release.py verify` fails if it is changed.
- **L9 (open, blocking for real extension use):** a real Chrome sends no `Origin` header on the extension's `GET` requests; the receiver (correctly, by design) answers Origin-less `GET /identity`/`/config` with 403, so pairing from a real installed extension fails. Fixing it means changing the receiver's authentication policy — an owner decision, not made here.
- **Calculation assumptions** (stage vocabulary, "qualified" definition, probability scale, calendar quarters, CAD-only amounts, 24-hour staleness) are unconfirmed against real ISC data.
- **Locked dependencies and the wheelhouse are verified for CPython 3.14.5 / macOS arm64 only.** Other Python versions work with `requirements.txt` in principle (3.10–3.14 supported) but only 3.14.5 was exercised for the locked set; Python 3.15.2 also ran in M8.5 but is outside the documented range.
- **Single machine.** No other operating system, Mac model, browser or Chrome version was tested.
- Installed-extension verification is **UNAVAILABLE/SKIPPED** in the committed verifier scripts (branded Chrome 159 ignores `--load-extension`).
- Git history still contains real organisational names in earlier commits (not rewritten; owner decision). The package itself is clean.

## 5. Deployment prerequisites and enterprise approval dependencies

None of these is satisfied by this release. Each needs a named owner and written evidence before the matching production claim is made.

| # | Prerequisite / dependency | Needed for | Status |
|---|---|---|---|
| E1 | **IBM approval** to run a locally loaded (unpacked, developer-mode) browser extension on an IBM-managed workstation | Any extension use | ⬜ Not obtained; installation route not approved |
| E2 | **IBM security/privacy review** of local storage of client opportunity data and of team-association analysis | Any real data | ⬜ Not done |
| E3 | **Authorisation for live selector calibration** on IBM Consulting Cadence (CAN BU, Cybersecurity, NQ…NQ+3, Opportunity Team pages), under supervision | Lifting the production gate | ⬜ Not authorised; unassigned |
| E4 | **Limited pilot** with a written plan and issue log | Production use | ⬜ Not run |
| E5 | **Production financial validation** against IBM-authoritative figures | Trusting any real number | ⬜ Not done |
| E6 | **Receiver authentication decision for L9** (allow Origin-less read-only `GET /identity`, or move the extension's checks to `POST`) with security review | Real extension pairing | ⬜ Owner decision outstanding |
| E7 | **Real stage vocabulary, currencies, period mapping and probability scale** confirmed | Correct figures | ⬜ Not confirmed |
| E8 | **The manager's acceptance** (sign-off block in [ACCEPTANCE_CHECKLIST.md](ACCEPTANCE_CHECKLIST.md) section 6) | Declaring acceptance | ⬜ Outstanding |
| E9 | **Named maintainer** and **owner for live calibration/pilot** | Operation | ⬜ Unassigned |
| E10 | **Repository sharing decision** (real names remain in earlier Git commits) | Sharing the repository outside the team | ⬜ Owner decision |
| T1 | Workstation: macOS, ordinary user account (no administrator rights), Python 3.10–3.14 with `venv` (3.14 recommended and required for the bundled wheelhouse), free loopback ports 8501 and 8502 | Installing and running | Checked by `install.sh` / `launch.sh --check-only` |
| T2 | Chrome or Edge (extension only); Node.js and Chrome only for the engineers' full test suite | Optional | Not needed by end users |
| T3 | Network access to a package index **only** when installing without the wheelhouse | Online install | Not needed with `--wheelhouse` |

## 6. Verification summary

The release candidate was checked as described in [TEST_EVIDENCE.md](TEST_EVIDENCE.md) section 11, including every command, its result, and what was **skipped** or **not tested**. Read that section before quoting any number. Headline results are recorded there and in [MANAGER_HANDOVER.md](MANAGER_HANDOVER.md) section 2.

## 7. What this release does not claim

- It does **not** claim that data collection works on IBM Sales Cloud or Consulting Cadence.
- It does **not** claim financial accuracy for real opportunities; figures were hand-checked on synthetic fixtures only.
- It does **not** claim IBM, security, privacy or compliance approval.
- It does **not** claim that the browser extension can pair on a real Chrome (it cannot: L9).
- It does **not** claim support for any platform or browser other than the one machine tested.
