# Sales Dashboard Manager — User Guide

**For:** an IBM Consulting Associate Partner who uses the dashboard but does not develop software.
**Companion documents:** [QUICK_START.md](QUICK_START.md) (one page), [CONFIGURATION_GUIDE.md](CONFIGURATION_GUIDE.md) (team and targets), [TROUBLESHOOTING.md](TROUBLESHOOTING.md).

All names, accounts and amounts below are **fictional examples taken from the built-in sample data**. They are not IBM data and not your team's data.

---

## 1. What this dashboard is, and what is proven today

The Sales Dashboard Manager is a private dashboard that runs only on your own computer (address `http://127.0.0.1:8501`). It shows the pipeline of you and your four direct reports, and a de-duplicated **Entire Team** view, for the IBM Consulting Cadence scope:

- Cadence quarters **NQ, NQ+1, NQ+2 and NQ+3** (a rolling four-quarter window starting at the next quarter),
- **IBM Cons Market = CAN BU**,
- **Offering Market = Cybersecurity**,
- an opportunity belongs to a person's view only if that person is on **that opportunity's Opportunity Team**.

| | Status |
|---|---|
| Layout, selectors, calculations, de-duplication, targets, report export | **Verified offline** on fictional data (see [TEST_EVIDENCE.md](TEST_EVIDENCE.md)). |
| Reading real opportunities from IBM Sales Cloud / Cadence | **Intended, not enabled, not verified.** The browser extension's "Start collection" is deliberately blocked. |
| Accuracy of figures against real IBM records | **Not verified.** Needs supervised live testing and reconciliation. |
| Acceptance by the manager | **Outstanding.** |

Practical consequence: **today the *Browser extension* data source is empty and the *Sample data* source is the only one that shows figures.** Never present sample figures as real results.

## 2. Installation prerequisites

You need:

| Item | Requirement |
|---|---|
| Computer | A Mac (macOS) is the verified platform. Linux may run the dashboard but is untested for the browser extension. |
| Python | Version 3.10 or newer (3.14.5 was used for all testing). |
| Browser | Google Chrome or Microsoft Edge (also needed later for the extension). |
| Network | Internet access once, for `./install.sh` to download the Python packages. After that the dashboard needs no internet. |
| Ports | 8501 (dashboard) and 8502 (receiver) free on your computer. |
| Rights | A normal user. **Do not** use `sudo`; the scripts refuse to run as an administrator. |
| Not needed | Node.js is only for developers running the test suite. |

Step-by-step installation is in [INSTALLATION_GUIDE.md](INSTALLATION_GUIDE.md).

## 3. Starting and stopping

**Start**

- *Finder:* double-click `Launch Sales Dashboard.command` in the project folder (`/Users/shaeshanibm/Documents/sales_dashboard_manager`).
- *Terminal:* `cd /Users/shaeshanibm/Documents/sales_dashboard_manager` then `./launch.sh`.

The launcher checks prerequisites, makes sure ports 8501 and 8502 are free, starts the dashboard, waits until it answers, and opens your browser. If a dashboard of yours is already running it says so and does not start a second one. If a *different* program is using a port it tells you and stops without touching that program.

Useful options (Terminal): `./launch.sh --no-browser`, `./launch.sh --background`, `./launch.sh --status`, `./launch.sh --check-only`, `./launch.sh --help`.

**Stop**

| How you started it | How to stop it |
|---|---|
| Double-click file, or `./launch.sh` | Click the Terminal window and press **Ctrl+C**. |
| `./launch.sh --background` | Run `./launch.sh --stop`. |

Closing the browser tab leaves the dashboard running. Stopping the dashboard also stops the local receiver (port 8502).

## 4. Screen map

Top to bottom on the main page (the sidebar is on the left):

| # | Section | Purpose |
|---|---|---|
| – | **Sidebar**: *Data source*, *Plan year*, *Amount basis* | Choose sample or real data source, fiscal year, and Total vs Security-only amounts. |
| 1 | **Header** | Title, SAMPLE DATA banner, view name, data source, collection time, status badges, **Refresh**. |
| 2 | **Employee Sales View** | Pick yourself, a direct report, or Entire Team. |
| 3 | **Financial overview** | The summary cards. |
| 4 | **Quarterly performance** | Q1–Q4 chart and table. |
| 5 | **Team comparison** | One row per person plus Entire Team. |
| 6 | **Target configuration** (collapsed) | Enter targets. |
| 7 | **Sales analytics** | Filters and charts. |
| 8 | **{year} Plan to Make Plan** | Qualified opportunities by quarter. |
| 9 | **Opportunities** | Opportunity table with subtotals; product classification editor. |
| 10 | **Data quality** | Completeness banner, diagnostics, collection scope. |
| 11 | **Report export** | Download an HTML report. |

## 5. Data source

Sidebar → **Data source → Load from**:

- **Browser extension** (the default). Shows data that the browser extension delivered to the local receiver. Until the extension is permitted to collect (not yet), the page shows **"Waiting for browser extension data. No production data has been received yet."** Nothing fictional is ever substituted here.
- **Sample data**. A fixed fictional data set (always the same). It shows a yellow **SAMPLE DATA** banner and a **SYNTHETIC SAMPLE** badge. Targets and product classifications you edit in sample mode are saved in separate files and never touch real ones. The sidebar button **Reset sample data to baseline** removes only those sample edits.

If the local team file is missing or invalid, the Browser extension source shows **"Setup required"** with what to fix (see [CONFIGURATION_GUIDE.md](CONFIGURATION_GUIDE.md)). In that case no fictional data appears either.

## 6. Manager and direct-report selectors

**Employee Sales View** is a row of options:

```
(o) Jordan Miller — My View   ( ) Taylor Vance   ( ) Morgan Reed   ( ) Sam Casey   ( ) Riley Harper   ( ) Entire Team
```

- The **first** person in your local team file is treated as the manager; the label ends with **— My View** and the role tag reads **Associate Partner (Manager View)**. This view is the default when the page opens.
- The next four are the direct reports (tag: **Direct Report (Team Member View)**).
- Below the options a blue box repeats the selection and explains its scope, for example *"Viewing opportunities where Taylor Vance is listed on the Opportunity Team. Filters local opportunity records; does not impersonate the employee or access their account."*
- Your choice is remembered while you change filters, the amount basis or the plan year. Switching views never contacts Sales Cloud or the network.
- You can also change view by clicking a row of the **Team comparison** table.

> **Employee views are analytical filters, not account impersonation.** Selecting "Taylor Vance" does not log in as Taylor, does not read Taylor's Sales Cloud account or credentials, and does not change anything anywhere. It only narrows the locally stored opportunities to those whose own Opportunity Team lists Taylor.

**Who is in a person's view?** An opportunity appears for a person only when that opportunity's **own Opportunity Team** was read and lists that person (name matched exactly, ignoring capitals, accents and extra spaces, or by a configured alias). These do **not** put an opportunity in a view: being the opportunity owner, owning the account, being on the Account Team, or being on a *different* opportunity of the same account. Opportunities whose team could not be read are left out of every person's view and counted in **Data quality** as "Unverified memberships".

## 7. Entire Team view

Select **Entire Team** to see all configured people together.

- It is the **de-duplicated union**: an opportunity on several people's teams is counted **once**. It is **not** the sum of the individual views.
- The **Team comparison** section shows the effect (synthetic example):

| Measure | Value |
|---|---|
| Sum of Individual Open Pipelines | $84,996,000 |
| Entire Team (Deduplicated) | $58,031,600 |
| Overlapping Associated Pipeline | $26,964,400 |

- The team target is either an independently entered team target or the **sum of individual targets** (see section 10). If some individual targets are missing, the card shows the known subtotal, marks it incomplete and **withholds** the attainment percentage.
- Entire Team shows the **team row** in the comparison table in bold, always last.

## 8. Financial summary cards

Under **Financial overview** the caption states the view, fiscal year (`FY2027`), currency (CAD) and amount basis. The cards count only opportunities whose **close date falls in the selected plan year** (January 1 – December 31). The analytical filters further down do **not** change these cards.

Primary cards (first row of five, second row of three):

| Card | Meaning |
|---|---|
| **Associated opportunities** | Number of opportunities in this view with a close date in the plan year. |
| **Associated accounts** | Number of different client accounts those opportunities belong to (counted by account record, so two different clients with the same name count twice). |
| **Open pipeline** | Total amount of opportunities whose stage is open (Prospecting, Qualify, Qualification, Proposal, Negotiation). |
| **Qualified pipeline** | The part of open pipeline in Qualify, Qualification, Proposal or Negotiation. Prospecting is open but not qualified. |
| **Associated closed-won value** | Total amount of closed-won opportunities in the view. It is **association**, not sales credit. |
| **Pipeline target** | The target you entered (or derived — see section 10); "Not configured" if none. |
| **Pipeline target attainment** | Open pipeline ÷ pipeline target. Can exceed 100%. |
| **Pipeline target gap** | "$X remaining to target" or "$X above target". |

Below the cards:

- **Official quota attainment** — shows "Unavailable — verified sales credit not provided." because the dashboard has no source of credited sales. Opportunity Team membership is not sales credit.
- **Associated closed-won ÷ annual sales quota** — a rough *proxy*, always labelled "(proxy, NOT official quota attainment)". "N/A" if no quota is configured.

Expander **Additional financial & product metrics**:

| Card | Meaning |
|---|---|
| **Weighted pipeline** | Open amount × win probability, for open opportunities that have a probability. The note says what share of open opportunities had one. |
| **Pipeline coverage** | Open pipeline ÷ annual sales quota (needs a quota). |
| **Security pipeline (open)** | Open pipeline for product lines you classified as Security. |
| **OEM amount (open)** | Open amount for product lines classified as OEM. Security and OEM can overlap; do not add them. |
| **Win rate** | Closed-won count ÷ (closed-won + closed-lost count). "N/A — no closed opportunities" if none. |

Each card has a small note line, for example `CAD · FY2027 · Total opportunity · Complete total`. The wording tells you how complete the number is (section 12 and 14). The words "qualified stage" are a working assumption; IBM's official stage definitions have not been confirmed.

## 9. Quarterly performance

- A bar chart **"Open pipeline vs quarterly target — {name} (CAD)"** shows open pipeline for Q1–Q4 of the plan year, with target bars only when quarterly targets exist.
- A table lists Q1–Q4 and the full year (FY): opportunities, open pipeline, qualified pipeline, associated closed-won, pipeline target, attainment, target gap.

Synthetic example (Jordan Miller — My View, FY2027, Total basis):

| Period | Opps | Open pipeline | Qualified | Closed-won | Target | Attainment | Target gap |
|---|---:|---:|---:|---:|---:|---:|---|
| Q1 2027 | 1 | $2,054,000 | $2,054,000 | $0 | $2,500,000 | 82.2% | $446,000 remaining to target |
| Q2 2027 | 7 | $13,869,720 | $11,612,720 | $0 | $2,500,000 | 554.8% | $11,369,720 above target |
| Q3 2027 | 4 | $5,772,000 | $2,076,000 | $0 | $2,500,000 | 230.9% | $3,272,000 above target |
| Q4 2027 | 3 | $3,065,000 | $3,065,000 | $0 | $2,500,000 | 122.6% | $565,000 above target |
| FY2027 | 15 | $24,760,720 | $18,807,720 | $0 | $10,000,000 | 247.6% | $14,760,720 above target |

- **Q1–Q4 are calendar quarters of each opportunity's close date** (Q1 = January–March). They are **not** the Cadence quarters NQ…NQ+3. The Cadence window decides *which opportunities were collected*; the dashboard then reports them by close date. The actual dates behind NQ…NQ+3 have not been verified against IBM's calendar.
- A line under the table confirms "Annual figures reconcile exactly with the sum of Q1–Q4". If they ever do not, a red error appears.
- Expander **Qualified pipeline and closed-won by quarter** adds a second chart.

## 10. Pipeline targets

Targets are optional. Enter them in **Target configuration** (collapsed section below Team comparison):

1. Choose **Employee or Entire Team** and the **Target year**.
2. Fill in any of: **Annual sales quota (CAD)**, **Annual pipeline target (CAD)**, **Pipeline coverage multiplier**, and the quarterly quota / pipeline target fields. Leave blank for "not configured".
3. Optionally tick *Allocate annual targets equally across quarters*.
4. Press **Save targets**. Nothing is saved until you press it. Negative values and zero are rejected (leave a field blank instead of typing 0); the form shows a red message for each problem. If quarterly figures do not add up to the annual figure you get a warning, and both are used as entered.

Rules:

- A blank target is "Not configured / N/A", **never** $0.
- If no pipeline target is entered but a sales quota **and** a coverage multiplier are, the pipeline target is **derived = quota × coverage multiplier**, and the card says "Derived from quota × coverage multiplier". With a quota but no multiplier and no pipeline target, no target can be derived and the form warns you.
- **Entire Team** has two methods (radio **Team target calculation methodology**):
  - *Independently configured team target* — you type the team's own figures.
  - *Sum of applicable individual targets* (saved with the button **Save aggregated team target settings**; no team figures are typed) — the dashboard adds the direct reports' targets (tick *Include manager's individual target in aggregate sum* to include yours). If some are missing you see "Incomplete target configuration: …", the card shows the known subtotal, and **attainment and gap show N/A** instead of a misleading percentage.
- Where targets are saved: sample mode → `data/sample_targets.json`; real data → `config/targets.json`. Neither is shared via Git.

## 11. Opportunity and product breakdowns

**Amount basis** (sidebar): *Total opportunity* (full opportunity amount) or *Security only* (only product lines classified as Security). If Security product data is unavailable for an opportunity, it shows as unavailable; it is never replaced by the total.

> The Cadence *Offering Market = Cybersecurity* filter chooses **which opportunities are collected**. It does not by itself make an opportunity's whole amount "Security". Security-only amounts come from the product classification below.

**Sales analytics** — four filters (Close quarter, Client / account, Opportunity stage, Opportunity owner), a **Reset filters** button, and an "Active filters" line. Filters narrow the *analytics cards, charts and the opportunity table only*; they never change the annual cards, the team comparison, Plan to Make Plan or membership. *Opportunity owner is only a filter; it never puts an opportunity in or out of anyone's view.* Charts: amount by close quarter, by stage, by owner, by expected close month, and top 10 accounts.

**{year} Plan to Make Plan** — a card row (full-year open pipeline, configured pipeline target, target attainment, better/(worse) vs target) and one collapsible list per quarter of the **qualified** opportunities: client, description, opportunity number, stage, OEM amount, applicable amount, with subtotals.

**Opportunities** — one row per opportunity: Opportunity, Account, Stage, Owner, Close date, Close quarter, Amount (selected basis), Amount status. **Additional columns** adds IDs, associated employees, original currency/amount, Total/Security/OEM (CAD), next step, membership status and product extraction. Under the table: a subtotal and a reconciliation line (open + closed-won + closed-lost + unmapped stage = total, with a ✓). Blank amounts with an "Unavailable — …" status are excluded from totals, not treated as zero.

**Which products are Security / OEM?** — a table (expander) where you tick **Security** and/or **OEM** per product and press **Save classification**. Products not yet classified count as neither and make Security/OEM totals "known partial". Saved in `data/security_products.json` (sample mode uses a separate file).

## 12. Data source indicators, freshness and completeness

The header shows these in one place:

```
View: Jordan Miller — My View | Plan year: FY2027 | Data source: Sample data (synthetic) | Collected: 2027-01-15T12:00:00Z
[Partial collection] [SYNTHETIC SAMPLE] [SAMPLE DATA]
Cadence Window: 4 Rolling Quarters (NQ–NQ+3) · Reporting Scope: FY2027 (Close dates Jan 1 – Dec 31)
```

| Indicator | Values | Meaning |
|---|---|---|
| **Data source** | *Sample data (synthetic)* / *Browser extension (local receiver)* | Where the figures come from. |
| **Collected / Last successful collection** | timestamp, or "Not yet collected" | When the stored snapshot was taken. |
| **Freshness badge** | `FRESH SNAPSHOT (<24H)`, `STALE SNAPSHOT (>24H)`, `NOT YET COLLECTED`, `SYNTHETIC SAMPLE` | Stale if older than 24 hours, has no usable timestamp, or the team file changed after collection. A stale snapshot is still shown — it is the last good data — with the note "Stored snapshot may not be current." |
| **Completeness badge** | `Complete collection`, `Partial collection`, `Failed or interrupted collection`, `No production data received`, `Setup required`, `Membership unavailable` | Whether everything requested was collected. |
| **Refresh** button (real source only) | – | Re-reads the **locally stored** snapshot. It does **not** contact IBM Sales Cloud and does not collect anything. |
| **Latest refresh failed** warning | – | A newer submission was rejected; the dashboard keeps showing the previous good snapshot. |

**Completeness in practice.** Totals on a *partial* collection are "known partial totals": real numbers for what was received, but possibly incomplete. Cards say so, e.g. `Known partial total (collection is partial)`. The sample data deliberately contains missing products, unconverted currencies, unreadable teams and unrecognised stages, so it always shows **Partial collection**; that is a demonstration, not a fault.

**Data quality section** (bottom): a banner with the completeness statement, an expander **Data Quality and Collection Diagnostics** (counts for everything received and for the selected view: unverified memberships, conflicting duplicates, unknown stages, missing close dates, missing amounts, unconverted currencies, missing probabilities, product extraction failures, unclassified product lines, missing targets) and a **Collection scope** table showing what was **requested** (CAN BU, Cybersecurity, NQ…NQ+3) next to what was **observed** on screen, a scope-verification result, and the actual period behind each relative quarter (shown as "mapping unverified" when not confirmed).

## 13. Report generation

Section **Report export** (bottom of the page):

1. Choose **Report scope**:
   - **Selected employee report** — only that person's opportunities and targets; no team comparison and no other employees' names.
   - **Entire Team report** — the de-duplicated team data with every person's associations and all targets, and an in-report person selector. A red confidentiality warning appears and you must tick *"I understand this file contains underlying team data and I am authorised to share it."*
2. Press **Prepare report**.
3. Press **Download report (HTML)**.

Facts about the file:

- It is one self-contained HTML file with charts built in; it opens offline in any browser and makes no internet calls.
- It is a **static snapshot**; it does not update. If you change the data, view, filters, amount basis or targets afterwards, the page tells you to press *Prepare report* again.
- The amount basis and filters you had selected become the report's starting state, and can be changed inside the report.
- File name: `sales_report_<name>_<year>.html` or `sales_report_team_<year>.html`; sample data adds the prefix `SAMPLE_`.
- **Hiding a view inside the Entire Team report is not security.** Anyone with the file can read all of its data. Share only with people authorised to see the whole team.

## 14. What unavailable figures mean

| You see | Meaning | Is it zero? |
|---|---|---|
| **N/A** | Cannot be calculated (e.g. no target configured, no closed deals for a win rate). | **No** |
| **Not configured** | A target or quota has not been entered. | **No** |
| **Unavailable** | The data needed was not provided or not verified (e.g. no CAD conversion, product data missing, no credited sales). | **No** |
| **Known partial total** | A real number built from only part of the data. | No — likely higher or lower once complete |
| **Verified zero** / `$0` | Data was complete and the answer really is zero. | **Yes** |
| **Attainment withheld / Incomplete target configuration** | A team target is missing some individual targets. | No |
| **Unmapped stage** | A stage name the dashboard does not recognise; those opportunities are not counted as open, won or lost. | n/a |

Typical causes of "Unavailable" amounts: an amount not provided; an opportunity in a currency without a verified Canadian-dollar value (it is excluded and flagged, not converted by guess); missing product details for a Security-only view.

## 15. Common troubleshooting

| Symptom | What to do |
|---|---|
| Browser shows nothing / cannot connect | The dashboard is not running. Start it (section 3). Check `./launch.sh --status`. |
| "Port … is already in use" at start | Another program uses 8501 or 8502. Close it and retry; the launcher will not close it for you. |
| **Setup required** | `.venv/bin/python scripts/onboarding.py --validate`, fix `config/employees.json`, see [CONFIGURATION_GUIDE.md](CONFIGURATION_GUIDE.md). |
| **Waiting for browser extension data** | Normal today; live collection is off. Use **Sample data**. |
| **Membership unavailable** (old data format received) | The stored data lacks per-opportunity Opportunity Team information, so nobody has opportunities; a fresh complete collection is needed. |
| **Stored snapshot may not be current** | Older than 24 hours or team file changed. Collect again when live collection is permitted. |
| Numbers look odd | Check the amount basis (Total vs Security only), the plan year, and the completeness badge. |
| Amounts missing | See section 14 and the Data quality diagnostics. |

More cases and commands: [TROUBLESHOOTING.md](TROUBLESHOOTING.md).

## 16. Glossary

| Term | Meaning |
|---|---|
| **Cadence / IBM Consulting Cadence** | The IBM Sales Cloud area the opportunities are meant to be read from. |
| **NQ, NQ+1, NQ+2, NQ+3** | Next quarter and the three after it (a rolling window; not a fixed calendar quarter). |
| **IBM Cons Market / Offering Market** | Two Cadence filters; intended values CAN BU and Cybersecurity. |
| **Opportunity Team** | The people listed on a single opportunity; the only source of "who is on this deal" in this dashboard. |
| **Associated** | Linked to a person through the Opportunity Team — not credited sales. |
| **Pipeline target** | An internal target for open pipeline; not a sales quota. |
| **Sales quota** | The annual sales goal; official attainment against it needs verified credited sales. |
| **Plan year** | Fiscal year selected in the sidebar; opportunities are placed in it by close date (Jan 1 – Dec 31). |
| **Snapshot** | The last complete set of data received and stored locally. |
