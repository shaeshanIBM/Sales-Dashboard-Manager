# Sales Dashboard Manager — Quick Start

**For:** an IBM Consulting Associate Partner (no programming knowledge needed).
**Time:** about 10 minutes the first time, about 30 seconds afterwards.

> **Read this first — what is and is not working today**
>
> - The dashboard, its calculations, the Entire Team view and the report export have been tested on **fictional (synthetic) data only**.
> - The connection to the real IBM Sales Cloud / IBM Consulting Cadence is **not enabled and has never been tested against the live system**. Collection of real opportunities is switched off on purpose until supervised live testing and sign-off are done (see [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md)).
> - So today you can **learn and demonstrate the dashboard with the built-in *Sample data* option**. The *Browser extension* option stays empty ("Waiting for browser extension data").
> - Every name, company and dollar figure in this guide is fictional.

---

## 1. Install (once)

1. Open **Terminal** (Applications → Utilities → Terminal).
2. Go to the project folder and run the installer:

```bash
cd /Users/shaeshanibm/Documents/sales_dashboard_manager
./install.sh
```

The installer needs Python 3.10 or newer and an internet connection to download the Python packages. It does not need administrator rights and refuses to run with `sudo`. More detail: [INSTALLATION_GUIDE.md](INSTALLATION_GUIDE.md).

## 2. Start

Choose one:

| Way | Steps |
|---|---|
| **Double-click (macOS)** | In Finder open the project folder and double-click **`Launch Sales Dashboard.command`**. A Terminal window opens and your browser opens the dashboard. |
| **Terminal** | `cd /Users/shaeshanibm/Documents/sales_dashboard_manager` then `./launch.sh` |

The dashboard address is **http://127.0.0.1:8501**. It only works on your own computer.

If the browser does not open by itself, copy that address into Chrome or Edge.

## 3. Look at the sample data

1. In the left sidebar, under **Data source → Load from**, choose **Sample data**.
2. A yellow **SAMPLE DATA** banner appears. Everything you see is made up.
3. Under **Employee Sales View** pick a person, or **Entire Team**.

What you will see (synthetic example, fiscal year 2027):

```
Sales Cloud Manager Dashboard
SAMPLE DATA — Synthetic dataset ... No real IBM data is shown.

Employee Sales View:  (o) Jordan Miller — My View   ( ) Taylor Vance   ( ) Morgan Reed
                      ( ) Sam Casey   ( ) Riley Harper   ( ) Entire Team

Selected view: Jordan Miller — My View   [Associate Partner (Manager View)]

ASSOCIATED          ASSOCIATED     OPEN            QUALIFIED       ASSOCIATED
OPPORTUNITIES       ACCOUNTS       PIPELINE        PIPELINE        CLOSED-WON VALUE
15                  7              $24,760,720     $18,807,720     $0

PIPELINE TARGET     PIPELINE TARGET ATTAINMENT      PIPELINE TARGET GAP
$10,000,000         247.6%                          $14,760,720 above target

Official quota attainment: Unavailable — verified sales credit not provided.
```

The same sample data, **Entire Team** view: 69 opportunities, 21 accounts, open pipeline **$58,031,600**. The five individuals add up to $84,996,000, but the team figure is lower because deals shared by several people are counted **once** (overlap $26,964,400).

## 4. Four things to remember

1. **Choosing a person is a filter, not a login.** The dashboard shows the locally stored opportunities that list that person on the **Opportunity Team**. It does not sign in as them, see their private data, or change anything in Sales Cloud.
2. **"N/A", "Unavailable" and "Not configured" never mean zero.** A real zero is shown as `$0` and labelled "Verified zero".
3. **Pipeline target attainment is not quota attainment.** Official quota attainment appears only when verified credited sales are provided; the dashboard has no source for them yet, so it shows "Unavailable".
4. **Entire Team is not the sum of the people.** It is the de-duplicated union.

## 5. Make a report

Scroll to **Report export** at the bottom of the page → choose **Selected employee report** or **Entire Team report** → (for the team report, tick the confidentiality confirmation) → **Prepare report** → **Download report (HTML)**. The file opens in any browser without internet. A sample-data report has a file name starting `SAMPLE_`. Details: [USER_GUIDE.md](USER_GUIDE.md#13-report-generation).

## 6. Stop

- Started with the double-click file or plain `./launch.sh`: click the Terminal window and press **Ctrl+C**.
- Started with `./launch.sh --background`: run `./launch.sh --stop` in Terminal.
- Closing the browser tab does **not** stop the dashboard.

Check whether it is running: `./launch.sh --status`.

## 7. If something goes wrong

| Problem | Try |
|---|---|
| Nothing opens | Run `./launch.sh` in Terminal and read the message. |
| "Port 8501 / 8502 is already in use" | Another program is using the port. Close it, or run `./launch.sh --status`. The launcher never closes other programs for you. |
| Page says **Setup required** | The local team file is missing or invalid: run `.venv/bin/python scripts/onboarding.py --validate`. |
| Page says **Waiting for browser extension data** | Expected today (live collection is off). Choose **Sample data**. |

Full list: [TROUBLESHOOTING.md](TROUBLESHOOTING.md).

## 8. Where to go next

| I want to… | Read |
|---|---|
| Understand every screen | [USER_GUIDE.md](USER_GUIDE.md) |
| Set team names and targets | [CONFIGURATION_GUIDE.md](CONFIGURATION_GUIDE.md) |
| Know what is proven and what is not | [TEST_EVIDENCE.md](TEST_EVIDENCE.md), [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md) |
| Sign off or hand over | [ACCEPTANCE_CHECKLIST.md](ACCEPTANCE_CHECKLIST.md), [MANAGER_HANDOVER.md](MANAGER_HANDOVER.md) |
