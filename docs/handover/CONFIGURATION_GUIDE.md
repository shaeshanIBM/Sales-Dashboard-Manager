# Sales Dashboard Manager — Configuration Guide

**Audience:** the manager (or whoever maintains the dashboard for them). Examples use the **fictional** team in [`config/employees.example.json`](../../config/employees.example.json) (Alex Chen and four direct reports). Replace them with your authorised team.

> Configuration tells the dashboard **whose Opportunity Team membership to look for** and **which internal targets to compare against**. It never gives the dashboard access to anyone's account. See [SECURITY_AND_PRIVACY.md](SECURITY_AND_PRIVACY.md).

---

## 1. Where everything lives

| What | File | In Git? | Notes |
|---|---|---|---|
| Team (manager + direct reports) | `config/employees.json` | **No** (ignored) | Required for the *Browser extension* source. Template: `config/employees.example.json` (committed, fictional). |
| Production targets | `config/targets.json` | **No** (ignored) | Created by the dashboard's target form. Example: `config/targets.example.json`. Optional. |
| Configuration backups | `config/backups/config_backup_<UTC time>.json` | **No** (ignored since the M8.4 cleanup) | Contains copies of the team file, targets and product classification. Do not commit. |
| Product Security/OEM classification (production) | `data/security_products.json` | No (`data/` ignored) | Edited in the dashboard. |
| Sample-only targets | `data/sample_targets.json` | No | Used only with **Sample data**. |
| Sample-only classification | `data/sample_security_products.json` | No | Used only with **Sample data**. |
| Latest production snapshot | `data/opportunities.json` | No | Written by the local receiver; do not edit by hand. |
| Receiver password | `data/.receiver_secret` | No | Owner-only file. |
| Pairing records | `data/.receiver_pairings.json` | No | Owner-only file. |
| Receiver status | `data/receiver_status.json` | No | Written by the receiver. |
| Process ID of a launcher-started dashboard | `data/.dashboard.pid` | No | Used by `./launch.sh --stop` and `--status`. |
| Streamlit settings | `.streamlit/config.toml` | Yes | Binds to `127.0.0.1:8501`, headless, usage statistics off, minimal toolbar (no Deploy button), IBM-style colours. |
| Python packages | `requirements.txt`, `requirements-dev.txt` | Yes | `streamlit`, `pandas`, `plotly`, `numpy`; dev adds `pytest`. |

**Sample and production are kept separate on purpose.** Sample mode reads and writes only `data/sample_*.json` and in-memory sample data; production mode reads and writes only `config/targets.json`, `data/security_products.json` and `data/opportunities.json`. Editing targets while looking at Sample data cannot touch your real targets.

---

## 2. Check the current state at any time

```bash
.venv/bin/python scripts/onboarding.py              # status of each setup area
.venv/bin/python scripts/onboarding.py --validate   # detailed validation of team, targets, classification, pairing
.venv/bin/python scripts/onboarding.py --validate --json
.venv/bin/python scripts/onboarding.py --guide      # printed guide
```

Last recorded result (2026-12-23, local installation): status reports 10 of 10 areas configured; `--validate` reports **VALID** (2 passed, 2 informational, 0 warnings, 0 errors).

---

## 3. The team file — `config/employees.json`

Structure (fictional example):

```json
{
  "schema_version": "1.0",
  "manager": {
    "employee_id": "emp_fictional_manager",
    "display_name": "Alex Chen",
    "role": "manager",
    "aliases": ["Alexander Chen", "A. Chen"],
    "salesforce_user_id": null
  },
  "direct_reports": [
    {
      "employee_id": "emp_fictional_rep_1",
      "display_name": "Jordan Taylor",
      "role": "direct_report",
      "aliases": ["J. Taylor"],
      "salesforce_user_id": null
    }
  ]
}
```

Rules enforced by the loader and validator (`dashboard/config.py`, `dashboard/onboarding.py`, `dashboard/membership.py`):

- The file must be a JSON object with a `manager` object and a `direct_reports` list.
- Every person needs a non-empty `employee_id` and `display_name`. Role is `manager` or `direct_report`; `aliases` must be a list.
- IDs must be unique, and names/aliases must not collide between people (an ambiguous name would otherwise attach the same deal to the wrong person).
- `schema_version` should be `"1.0"` (any other value is a warning).
- `salesforce_user_id` is optional and may be `null`.
- The file should be readable and writable only by you (`chmod 600 config/employees.json`); the validator warns if it is world-writable.
- **Aliases matter.** The dashboard recognises a person on an Opportunity Team by an **exact** match of the displayed name against `display_name` or `aliases`, after ignoring capitalisation, accents and extra spaces (so "José" matches "Jose", but "J. Taylor" does **not** match "Jordan Taylor" unless it is listed as an alias). There is no fuzzy matching. Add every spelling that actually appears (nicknames, "Surname, First", initials).

### Create or replace the file

| Situation | Command |
|---|---|
| First install | `./install.sh` copies the fictional example if `config/employees.json` is absent. Then edit the names. |
| Create the team file with your own names | `.venv/bin/python scripts/onboarding.py --init-template --manager-name "<Manager Name>" --direct-report "<Report 1>" --direct-report "<Report 2>" --direct-report "<Report 3>" --direct-report "<Report 4>"`. Names are typed locally and stored only in the git-ignored `config/employees.json`; no source edit is needed. Without these options the file is created from fictional placeholders (Alex Chen and four others) that you must replace. An existing file is never overwritten unless `--force`. |
| Edit by hand | Open `config/employees.json` in a text editor, then `.venv/bin/python scripts/onboarding.py --validate`. |

Expected team size is 5 (one manager and four direct reports).

### What happens if it is wrong

With **Browser extension** as the source, a missing, unreadable or invalid file shows **"Setup required"** and explains what to fix. The dashboard never silently falls back to the fictional example for production. With **Sample data** the team file is not used (sample data has its own fictional people).

### Changing the team after data was collected

The dashboard remembers a fingerprint of the team file (IDs, names, roles, aliases — **not** targets). If you change it, the stored snapshot is marked **"Stored snapshot may not be current"** because it was matched against the old list. Re-collect when live collection is permitted.

---

## 4. Targets — `config/targets.json`

Set targets inside the dashboard rather than editing JSON: open **Target configuration** (an expander on the main page), choose **Employee or Entire Team** and the **Target year**, fill in the form and press **Save targets**.

Fields per person (and for the team):

| Field on screen | Meaning |
|---|---|
| Annual sales quota (CAD) | The annual sales goal. Informational for now: attainment against it needs verified credited sales, which the dashboard does not have. |
| Q1–Q4 sales quota | As above, per calendar quarter. |
| Annual pipeline target (CAD) | Internal target for open pipeline. If left blank and a quota plus multiplier exist, it is **derived** (quota × multiplier). |
| Q1–Q4 pipeline target | Per calendar quarter. |
| Pipeline coverage multiplier (x, optional) | Default **4.0**. |
| Allocate annual targets equally across quarters | Tick to overwrite the quarterly fields with the annual figure ÷ 4 on save. |
| Team target calculation methodology (Entire Team only) | **Independently configured team target** or **Sum of applicable individual targets**. |
| Include manager's individual target in aggregate sum | Aggregated mode only. By default the sum covers the direct reports only. |

Rules:

- Leave a field **blank** for "not configured". **Zero and negative values are rejected** by the form — blank is the way to say "no target".
- Targets are stored per plan year; saving one year keeps the others. Targets for 2027 are never applied to another year.
- In aggregated mode, if any included person lacks a target, the team attainment and gap are **withheld** ("Incomplete target configuration") instead of showing a misleading total.
- Verified credited sales are **not** stored by the form on purpose.
- Saved format: `{"schema_version": "1.1", "years": {"2027": {"team_target": {...}, "employee_targets": {...}}}}`. The older single-year layout in `config/targets.example.json` is still read and is migrated when you save.

Verify after saving: `.venv/bin/python scripts/onboarding.py --validate`.

---

## 5. Product classification

Under **Opportunities → "Which products are Security / OEM?"** you mark each product name as Security or not, and OEM or not. A product is **NEW** until both decisions exist. The decisions are stored in `data/security_products.json` (production) or `data/sample_security_products.json` (sample) as `{"security": [...], "not_security": [...], "oem": [...], "not_oem": [...]}`.

This only matters when **Amount basis** is **Security only** (see [USER_GUIDE.md](USER_GUIDE.md)). Unclassified products are counted in the Data quality section and are not silently treated as non-security.

---

## 6. Environment variables

| Variable | Effect |
|---|---|
| `SALES_DASHBOARD_ALLOWED_ORIGINS` | Comma-separated exact `chrome-extension://<32 letters a–p>` origins the local receiver will accept. Without it, no extension can post data. `./launch.sh --allowed-origins …` sets it. |
| `SALES_DASHBOARD_DATA_DIR` | Use another folder instead of `data/` (the automated tests use this). |
| `SALES_DASHBOARD_CONFIG_DIR` | Use another folder instead of `config/`. |

---

## 7. Backup and restore

```bash
.venv/bin/python scripts/onboarding.py --backup before-change   # name is optional
.venv/bin/python scripts/onboarding.py --list-backups
.venv/bin/python scripts/onboarding.py --restore config/backups/<file>.json
```

- A backup holds the team file, the targets and the product classification; files are created owner-only (folder `0700`, file `0600`).
- A restore first writes `config/backups/pre_restore_safety_backup.json` so you can undo it (a later restore overwrites that file, since its name is fixed).
- Backups contain your real team names and targets. `config/backups/` is git-ignored; also keep it out of shared folders and hand-made copies of the project.

---

## 8. Changing plan year and view defaults

**Plan year** and **Amount basis** are sidebar controls, not files. The default plan year in onboarding checks is 2027 (`DEFAULT_PLAN_YEAR` in `dashboard/onboarding.py`). Opportunities are placed in a plan year by their close date (1 January – 31 December).

## 9. Intended Cadence scope (reference)

The extension is designed to request the following scope. These values are recorded in every collected payload as the **requested** scope and are only reported as **verified** if the same values are read back from the page. Nothing has been read back from the live system.

| Setting | Intended value |
|---|---|
| Relative quarters | NQ, NQ+1, NQ+2, NQ+3 |
| IBM Cons Market | CAN BU |
| Offering Market | Cybersecurity |
| Who is "on" an opportunity | The Opportunity Team of that opportunity |

Defaults live in `dashboard/models.py` (`DEFAULT_CONS_MARKET`, `DEFAULT_OFFERING_MARKET`, `REQUESTED_RELATIVE_QUARTERS`) and, on the extension side, in `extension/cadence_collect.js` and `extension/popup_state.js`.
