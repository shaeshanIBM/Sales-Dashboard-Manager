# Sales Dashboard Manager – Project Plan

Enhanced IBM Sales Cloud manager dashboard for Dhruva Suthar. Work is done in incremental milestones inside this workspace only.

## Constraints (apply to every milestone)

- No Salesforce APIs, credentials, tokens or session IDs.
- No external hosting; everything binds to `127.0.0.1`.
- No unauthorized data collection; development and tests use synthetic data only.
- No persistent startup agents (the original `com.salesdashboard.plist` is kept as an **unused, uninstalled** template).

## Milestone 1 – Establish the baseline application (COMPLETED)

Completed work:

- Extracted the original source from `sales_dashboard_share_prompt.md` verbatim into the workspace (`app.py`, `report_template.html`, `requirements.txt`, `extension/*`, `com.salesdashboard.plist`).
- Python 3.14.5 (`/opt/homebrew/bin/python3`) venv at `.venv`. The `.venv` that existed beforehand had broken console scripts (shebangs pointing to an old project path), so it was recreated.
- Installed approved dependencies: `streamlit`, `pandas`, `plotly`, `numpy`, `openpyxl` (`requirements.txt`) and `pytest` (`requirements-dev.txt`).
- Disabled the Salesforce API functionality in `app.py`: removed the "Salesforce API" source option, login/token/password inputs, `SOQL`, `load_salesforce()`, the `os` import, and the `simple-salesforce` requirement.
- `.streamlit/config.toml`: `127.0.0.1:8501`, headless, usage stats off.
- Tests in `tests/test_baseline.py` (synthetic sample data only).

Intentionally untouched in Milestone 1:

- `extension/` (browser extension) and the receiver on `127.0.0.1:8502` in `app.py` – kept as-is, reviewed in Milestone 4.
- Default data source in the sidebar is still "Browser extension"; selecting it starts the local receiver on 8502.

## Milestone 2 – Synthetic multi-employee dataset

- Synthetic data generator for Dhruva Suthar, Christian Couture, Steve Drennan, Serge Mélone, Himanshu Sawhney.
- Overlapping opportunities across employees (to exercise deduplication), synthetic Account Team membership, products, stages and close dates.
- Fixtures and unit tests for the generator.

## Milestone 3 – Employee views and Entire Team view

- Individual toggles for the five employees.
- "Entire Team" view with opportunity deduplication (by opportunity ID).
- Tests for filtering and deduplication correctness.

## Milestone 4 – Account Team extraction via the visible browser UI

- Update the extension to read Account Team membership from the visible IBM Sales Cloud pages the user is already signed in to (no API, no credentials).
- Explicit user-initiated action only; data sent only to `127.0.0.1`.
- Harden the local receiver (payload validation, restrict CORS/origin).
- Validated against synthetic/mock HTML pages, not real data.

## Milestone 5 – Employee-specific pipeline metrics and quotas

- Per-employee pipeline metrics and configurable quotas (stored locally).
- Quota vs pipeline views per employee and for the team.
- Generalize the current single "Pipe Target 4x" / `PLAN_YEAR` settings.

## Milestone 6 – Polish and documentation

- Reports/export per view, README, run instructions, final regression test pass.

## How to run

```bash
cd /Users/shaeshanibm/Documents/sales_dashboard_manager
.venv/bin/streamlit run app.py          # http://127.0.0.1:8501
.venv/bin/python -m pytest -q           # tests
```

In the sidebar choose **Load from → Sample data** to see the dashboard with synthetic data.
