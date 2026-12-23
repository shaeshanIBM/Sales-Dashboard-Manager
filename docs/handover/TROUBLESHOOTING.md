# Sales Dashboard Manager — Troubleshooting

**How to use this page:** find the message or symptom you see, then follow the steps. Commands are run in **Terminal** from the project folder:

```bash
cd /Users/shaeshanibm/Documents/sales_dashboard_manager
```

> **Reminder:** collection of real data from IBM Sales Cloud is switched off, and the live connection has not been tested. Most "no data" situations in production mode today are therefore *expected*. Use **Sample data** to confirm the dashboard itself works. See [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md).

---

## 1. First checks (30 seconds)

```bash
./launch.sh --status                                   # RUNNING / STOPPED / port conflict
./launch.sh --check-only                               # prerequisites and free ports (starts nothing)
.venv/bin/python scripts/verify_install.py             # installation health check
.venv/bin/python scripts/onboarding.py --validate      # team, target, classification and pairing files
```

Last recorded results on the development workstation (2026-12-23): `verify_install.py --dev` 32 passed / 0 failed; `launch.sh --check-only` OK with ports 8501 and 8502 free; `onboarding.py --validate` VALID.

---

## 2. Starting and stopping

| Symptom | Likely cause | What to do |
|---|---|---|
| `Installation must NOT be run as root` / launcher refuses | Run with `sudo` | Run again as your normal user without `sudo`. |
| Double-click file does nothing / "cannot be opened" | macOS blocked a downloaded script | In Terminal use `./launch.sh` instead. If `launch.sh` or the `.command` file is not executable: `chmod +x launch.sh "Launch Sales Dashboard.command"`. |
| `Port 8501 is already in use by another application…` | Another program uses the dashboard port | Close that program, or use `--port N` for a different dashboard port. The launcher never closes other programs. |
| `Receiver port 8502 is currently occupied by an external process…` | Something else holds port 8502 | Free the port; the launcher will not do it for you. |
| `Dashboard is already running at http://127.0.0.1:8501` | You already started it | Just open that address. |
| `Application failed to become ready.` | Start-up took longer than the 25-second default, or Python/packages are broken | Retry with `./launch.sh --timeout 60`. Then run `.venv/bin/python scripts/verify_install.py`. |
| `./launch.sh --status` says `Port conflict … in use by non-responsive process` | A port is held by something that is not a healthy dashboard | Find and close that program yourself (e.g. `lsof -i :8501`). |
| `./launch.sh --stop` says no running instance | The dashboard was started manually (not by the launcher) | Press **Ctrl+C** in the Terminal window where it is running. |
| Closed the browser tab but the dashboard keeps running | Normal | Stop it with Ctrl+C or `./launch.sh --stop`. |
| Page will not load in the browser | Not running, or wrong address | Use exactly **http://127.0.0.1:8501** and check `./launch.sh --status`. |

---

## 3. Installation problems

| Message | What to do |
|---|---|
| `Python 3 executable 'python3' was not found` | Install Python 3.10+ (IBM Self Service, Homebrew or python.org) or pass `--python /path/to/python3`. |
| `Found Python X, but Python 3.10 or newer is required` | Upgrade Python. |
| `Python 'venv' module is missing` | Use a Python build that includes `venv`. |
| `Failed to install runtime dependencies` | Check network or corporate proxy; run `./install.sh` again (it reuses the existing `.venv`). |
| `.venv` seems broken | `./install.sh` recreates a broken `.venv` automatically. |
| `verify_install.py` reports failures | Read the failing lines; they name the file or package. Re-run `./install.sh`. |

---

## 4. What the dashboard is telling you

### Data source and status banners

| You see | Meaning | Action |
|---|---|---|
| **SAMPLE DATA** banner | Fictional data. | Nothing — this is the working demonstration mode. |
| **Waiting for browser extension data** / **NOT YET COLLECTED** | No production snapshot exists yet. **Expected today**, because live collection is disabled. | Use **Sample data**. When live testing is authorised, follow [MANAGER_HANDOVER.md](MANAGER_HANDOVER.md). |
| **Setup required** | `config/employees.json` is missing or invalid. | `.venv/bin/python scripts/onboarding.py --validate`, then fix the file ([CONFIGURATION_GUIDE.md](CONFIGURATION_GUIDE.md)). |
| **STALE SNAPSHOT (>24H)** badge and a **"Stored snapshot may not be current"** warning | Snapshot is older than 24 hours, has no valid timestamp, or the team file changed since it was collected. | Numbers are old. Collect again when permitted. **Refresh** only re-reads the stored file — it does not contact IBM. |
| **Partial collection** | Some opportunities or products could not be read. | Figures are real but incomplete ("Known partial total"). See Data quality section. |
| **Failed or interrupted collection** | Collection stopped or failed. | Treat figures with caution; retry collection when permitted. |
| **Membership unavailable** | Stored data is from an older format that has no per-opportunity Opportunity Team information. | A fresh complete collection is needed; no one is shown as associated until then. |

### Numbers that look wrong

| Question | Answer |
|---|---|
| "Entire Team is lower than the sum of my people." | Correct. A deal on several people's teams is counted **once** in Entire Team. |
| "Someone has zero opportunities." | The person was not found on any collected Opportunity Team — or their name on the team does not exactly match `display_name`/`aliases` (check aliases), or memberships were not verified. |
| "I see `N/A`, `Unavailable` or `Not configured`." | These mean *unknown or not set*, never zero. See [USER_GUIDE.md](USER_GUIDE.md#14-what-unavailable-figures-mean). |
| "Security-only amounts are missing or low." | Products not yet classified are not counted as Security. Classify them under **Which products are Security / OEM?**. |
| "Attainment is blank for the team." | In aggregated mode a team target needs every included person's target ("Incomplete target configuration"). |
| "Official quota attainment is Unavailable." | By design: it needs verified credited sales, which the dashboard has no source for. |
| "An opportunity is not counted as open, won or lost." | Its stage name is not recognised ("Unmapped stage"). Listed in Data quality. |
| "Some amounts are excluded." | The opportunity is in a non-CAD currency with no verified CAD value; it is flagged, not converted by guess. |
| "Quarter figures don't match NQ…NQ+3." | The dashboard's Q1–Q4 are **calendar quarters of the close date**; NQ…NQ+3 is the relative window used when collecting. The actual period behind each NQ label has not been verified against the live system. |

### Target form errors

| Symptom | Fix |
|---|---|
| Form rejects `0` or a negative number | Leave the field blank for "no target". |
| Derived pipeline target not shown | Needs both an annual sales quota and a coverage multiplier, and no annual pipeline target entered. |
| Changed Plan year and targets vanished | Targets are stored per year; select the year you saved them under. |

---

## 5. Reports

| Symptom | Fix |
|---|---|
| **Download report (HTML)** button missing | Press **Prepare report** first. For **Entire Team report**, tick the confidentiality confirmation first. |
| Message says the report is out of date | You changed the view, data, filters, amount basis or targets after preparing it; press **Prepare report** again. |
| Report file name starts with `SAMPLE_` | It was made from Sample data. |
| Worried about who can read the file | The Entire Team report contains all underlying team data, even if you hide a view inside it. Share it only with authorised people. |

---

## 6. Extension and receiver (for the engineer doing authorised live testing)

| Symptom | Cause / fix |
|---|---|
| Popup cannot reach the dashboard | Dashboard not running, or no session using the **Browser extension** source has loaded (the receiver starts then). Open the dashboard and choose **Browser extension**. |
| Receiver rejects the extension | Extension origin not allowed. Start with `./launch.sh --allowed-origins chrome-extension://<id>` (exact 32-letter ID). |
| **Pair local receiver** shows pending forever | Approve it in the sidebar **Extension pairing** panel (tick **Confirm this pairing request**, then **Approve pairing**). Pairing requests expire after 10 minutes; paired credentials after 24 hours. |
| Pairing store unreadable ("The pairing store is unreadable") | Sidebar → **Extension pairing** → tick **Confirm reset of the pairing store** → **Reset pairing store** (this revokes every pairing; pair again). To simply revoke working credentials: **Confirm revoke paired extension credentials** → **Revoke paired credentials**. |
| Start collection does nothing / reports collection disabled | Expected: production collection is gated (`production_collection_disabled_pending_approved_live_selectors` in `extension/collector_execution.js`). It is only to be lifted after authorised live selector calibration. |
| Receiver rejected a submission | `401` wrong or missing token; `403` wrong host or origin; `411`/`415` missing length or not JSON; `413` body over 5 MiB; `422` payload failed validation or was an older/stale collection. See limits in [ARCHITECTURE.md](ARCHITECTURE.md). The sidebar caption shows the receiver state. |
| Need to invalidate the receiver password | Sidebar → **Local production sales data** → **Confirm revoke receiver secret** → **Revoke receiver secret**. |
| Need to forget stored sales data | Same panel → **Confirm clear production sales data** → **Clear local sales data**. |

---

## 7. Configuration backup and recovery

```bash
.venv/bin/python scripts/onboarding.py --list-backups
.venv/bin/python scripts/onboarding.py --backup before-change
.venv/bin/python scripts/onboarding.py --restore config/backups/<file>.json   # writes pre_restore_safety_backup.json first
```

---

## 8. Self-test commands (offline, synthetic)

```bash
.venv/bin/python scripts/smoke_test.py                  # 6 offline checks
.venv/bin/python scripts/verify_metrics.py              # calculation engine checks
.venv/bin/python scripts/verify_dashboard.py            # dashboard consistency checks
.venv/bin/python -m pytest -q -p no:cacheprovider       # full automated test suite
```

Do **not** run `pytest` while the dashboard or another test run is using port 8502 — the receiver tests use that fixed port. Stop the dashboard first (`./launch.sh --stop`).

If something else is wrong, collect the output of the four commands in section 1 and the exact message you see before asking for help. Never include real sales data, credentials or the contents of `data/.receiver_secret`.
