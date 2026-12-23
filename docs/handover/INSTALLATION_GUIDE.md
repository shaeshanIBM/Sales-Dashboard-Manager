# Sales Dashboard Manager — Installation Guide

**Audience:** the person installing the dashboard on their own IBM-managed workstation. No programming knowledge is needed; you copy and paste the commands shown.
**Status of what this guide covers:** the installer, the launcher, the verification scripts and the offline (Sample data) dashboard have all been run and checked on **macOS (Apple Silicon), Python 3.14.5** (see [TEST_EVIDENCE.md](TEST_EVIDENCE.md)). Loading the browser extension and pairing it with the dashboard are described here because the installer prints those steps, but **live collection from IBM Sales Cloud is switched off and has not been tested against the live system** (see [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md)).

---

## 1. Prerequisites

| Need | Detail |
|---|---|
| Operating system | **macOS** is the verified platform. On other systems the installer warns that only macOS is verified. |
| Python | **3.10 or newer** (3.14 recommended by the installer). The installer also needs Python's standard `venv` module. |
| Account type | An ordinary user account. **Do not use `sudo`** — `install.sh` and `launch.sh` refuse to run as root. No administrator rights are needed. |
| Internet | Needed once, to download the Python packages (`streamlit`, `pandas`, `plotly`, `numpy` and their dependencies, listed in [`requirements.txt`](../../requirements.txt)) — **unless** you install the release package offline from its `wheelhouse/` (section 2.1). After install, the dashboard itself works offline. |
| Browser | Chrome or Edge (only needed for the optional browser extension). Any modern browser can show the dashboard page. |
| Free ports | **8501** (dashboard page) and **8502** (local receiver). Both listen on `127.0.0.1` only. |
| Disk | Small. The packages go in a `.venv` folder inside the project. |

If Python is missing or too old, the installer says so and stops. Install Python 3.10+ through IBM Self Service, Homebrew or python.org, then run the installer again.

---

## 2. Install

Open **Terminal** and run:

```bash
cd /Users/shaeshanibm/Documents/sales_dashboard_manager
./install.sh
```

What the installer does (in order, from [`install.sh`](../../install.sh)):

1. Refuses to run as root.
2. Reports the operating system (macOS is primary; other systems get a warning).
3. Checks Python is 3.10+ and has `venv`.
4. Creates (or reuses) the virtual environment in `.venv`. A broken `.venv` is deleted and recreated.
5. Installs the runtime packages from `requirements.txt`.
6. With `--dev`, also installs `pytest` from [`requirements-dev.txt`](../../requirements-dev.txt).
7. Creates the `data/`, `config/` and `.streamlit/` folders if missing and sets `data/` and `config/` to owner-only (`chmod 700`).
8. If `config/employees.json` does **not** exist, copies [`config/employees.example.json`](../../config/employees.example.json) to it (fictional names). An existing `config/employees.json` or `config/targets.json` is **never** overwritten.
9. Runs `scripts/verify_install.py` and prints the result.
10. With `--smoke-test`, also runs `scripts/smoke_test.py`.

### Installer options

| Option | Meaning |
|---|---|
| `--dev` | Also install `pytest` (needed to run the test suite). |
| `--locked` | Install the exact verified versions from `requirements.lock.txt` (and `requirements-dev.lock.txt` with `--dev`) instead of the latest compatible ones. Verified for CPython 3.14.5 / macOS arm64. |
| `--wheelhouse DIR` | Offline install: only wheels from `DIR` are used and no package index is contacted (implies `--locked`). |
| `--smoke-test` | Run the offline synthetic smoke test after installing. |
| `--check-only` | Check prerequisites and the existing install without changing anything. |
| `--venv PATH` | Use a different virtual-environment folder (default `.venv`). |
| `--python PATH` | Use a specific Python 3 executable (default `python3`). |
| `--quiet` | Print fewer messages. |
| `-h`, `--help` | Show help. |

Typical choices:

```bash
./install.sh                       # normal user install
./install.sh --dev --smoke-test    # also able to run tests, and prove it works offline
./install.sh --check-only          # look, don't touch
```

### 2.1 Install the release package offline

The release candidate is delivered as `sales-dashboard-manager-1.0.0-rc.2.tar.gz` (plus `.sha256`) containing a `wheelhouse/` folder. The wheels are for **CPython 3.14 on macOS arm64**; `--python python3.14` selects that interpreter even if your default `python3` is another version.

```bash
shasum -a 256 -c sales-dashboard-manager-1.0.0-rc.2.tar.gz.sha256      # must print ": OK"
tar -xzf sales-dashboard-manager-1.0.0-rc.2.tar.gz
cd sales-dashboard-manager-1.0.0-rc.2
shasum -a 256 -c SHA256SUMS                                           # every line must end in ": OK"
./install.sh --python python3.14 --wheelhouse wheelhouse --dev --smoke-test
.venv/bin/python scripts/build_release.py verify . --installed --count-tests
```

Leave out `--dev` if you do not need to run the test suite (`pytest` is then not installed). On another Python version or platform use `./install.sh --locked` or `./install.sh` (needs a package index). The package contains **no** real team file, targets, data, secrets or virtual environment; see [DISTRIBUTION_MANIFEST.md](DISTRIBUTION_MANIFEST.md) and [RELEASE_NOTES.md](RELEASE_NOTES.md).

---

## 3. Check the installation

```bash
.venv/bin/python scripts/verify_install.py
.venv/bin/python scripts/verify_install.py --dev    # also checks pytest
.venv/bin/python scripts/smoke_test.py              # offline synthetic smoke test
./launch.sh --check-only                            # prerequisites and free ports, starts nothing
```

Expected results (last recorded run, M8.6, 2026-12-23): `verify_install.py --dev` **32 passed, 0 failed, 0 warnings**; `smoke_test.py` **6 passed, 0 failed**; `launch.sh --check-only` reports prerequisites OK and ports 8501/8502 free; `build_release.py verify . --installed --count-tests` **22 passed, 0 failed, 0 skipped** in the extracted offline-installed package.

`verify_install.py` also accepts `--json` and `--quiet`; `smoke_test.py` accepts `--quiet` and `--json`.

Optional, for engineers only: the full automated test suite (`.venv/bin/python -m pytest -q -p no:cacheprovider`, after `./install.sh --dev`) additionally uses **Node.js** (extension tests) and **Chrome** (headless fixture and report-render tests) when they are present. Without them those tests are skipped, not failed. End users need neither.

---

## 4. Set up the team file

The dashboard needs a local team file, `config/employees.json`, to know whom to show. It is **not** stored in Git.

```bash
.venv/bin/python scripts/onboarding.py            # status of every setup area
.venv/bin/python scripts/onboarding.py --validate # validate the team file
.venv/bin/python scripts/onboarding.py --guide    # printed step-by-step guide
```

If the installer copied the fictional example file, replace its names with your authorised team. Full instructions, including the template command, are in [CONFIGURATION_GUIDE.md](CONFIGURATION_GUIDE.md).

---

## 5. Start and stop

```bash
./launch.sh                 # start in this Terminal window and open the browser
./launch.sh --background    # start without keeping the window busy
./launch.sh --status        # is it running?
./launch.sh --stop          # stop a dashboard the launcher started
```

macOS shortcut: double-click **`Launch Sales Dashboard.command`** in Finder (it runs the same launcher and keeps the Terminal window open if there is an error).

The dashboard is at **http://127.0.0.1:8501**.

| Launcher option | Meaning |
|---|---|
| `--no-browser` | Do not open a browser tab. |
| `--check-only` | Check prerequisites and ports only. |
| `--stop` / `--status` | Stop / report the launcher's dashboard. |
| `--background`, `-b` | Run detached. |
| `--python PATH`, `--venv PATH` | Choose interpreter / virtual environment. |
| `--port N` | Dashboard port (default 8501). |
| `--timeout SECONDS` | How long to wait for start-up (default 25). |
| `--allowed-origins ORIGINS` | Extension origins the receiver accepts (see section 6). |
| `--quiet`, `-q` | Fewer messages. |

Safety behaviour: the launcher stops only the dashboard process it started (it sends a polite stop, and a forced stop only to that same process). It never stops other programs, and if a port is busy it tells you instead of taking it over.

Running directly (what the installer prints, equivalent to the launcher):

```bash
.venv/bin/streamlit run app.py --server.address 127.0.0.1 --server.port 8501 --server.headless true --browser.gatherUsageStats false
```

---

## 6. Optional: load the browser extension (not for live use yet)

> Live collection is **disabled** in the extension until supervised live testing is approved. These steps are what an authorised engineer would follow during that testing; they are not needed to use Sample data.

1. In Chrome or Edge open the extensions page, switch on **Developer mode**, choose **Load unpacked**, and select the project's `extension/` folder.
2. Copy the extension's origin: `chrome-extension://<the-32-letter-id>`.
3. Start the dashboard with that origin allowed:
   ```bash
   ./launch.sh --allowed-origins chrome-extension://<the-32-letter-id>
   ```
   (or set `SALES_DASHBOARD_ALLOWED_ORIGINS` yourself). Only an exact `chrome-extension://` plus 32 lowercase letters (a–p) is accepted.
4. In the dashboard choose **Browser extension** as the data source, then in the extension popup press **Pair local receiver** and approve the request in the sidebar **Extension pairing** panel.

> **Status of the extension installation (release candidate 1.0.0-rc.2):** loading the `extension/` folder unpacked in developer mode is the **only** installation route provided. It has **not been approved by IBM** for use on a managed workstation — obtain that approval first ([RELEASE_NOTES.md](RELEASE_NOTES.md) section 5, E1). Also, **pairing from a real installed Chrome currently fails** (open finding L9 in [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md): Chrome sends no `Origin` header on the extension's `GET` requests and the receiver rejects them by design), and production collection is disabled. Steps 3–4 therefore describe the intended procedure for an authorised engineer once those items are resolved; they were not demonstrated end to end with a real browser.

The extension asks Chrome for only `activeTab`, `scripting` and `storage`, plus access to `http://127.0.0.1:8502/*`. See [SECURITY_AND_PRIVACY.md](SECURITY_AND_PRIVACY.md).

---

## 7. Uninstall or reset

| Goal | How |
|---|---|
| Remove the software | Delete the project folder (this also removes `.venv`, `data/` and `config/`). Back up first if you want to keep your team file and targets (section 8). |
| Forget stored sales data only | In the dashboard sidebar, **Local production sales data → Clear local sales data**. |
| Invalidate the receiver password | Sidebar → **Revoke receiver secret** (inside the same panel). |
| Remove the extension | Remove it on the browser's extensions page. |

## 8. Backup before changes

```bash
.venv/bin/python scripts/onboarding.py --backup before-change
.venv/bin/python scripts/onboarding.py --list-backups
```

Backups go to `config/backups/` as owner-only files. The folder is git-ignored. See [CONFIGURATION_GUIDE.md](CONFIGURATION_GUIDE.md).

## 9. If the install fails

| Message | Meaning / fix |
|---|---|
| `Installation must NOT be run as root or with sudo.` | Run again without `sudo`. |
| `Python 3 executable ... was not found` | Install Python 3.10+ or pass `--python /path/to/python3`. |
| `Found Python X, but Python 3.10 or newer is required` | Upgrade Python. |
| `Python 'venv' module is missing` | Install a Python that includes `venv`. |
| `Failed to install runtime dependencies` | Check the network or corporate proxy, then run `./install.sh` again. |

More: [TROUBLESHOOTING.md](TROUBLESHOOTING.md).
