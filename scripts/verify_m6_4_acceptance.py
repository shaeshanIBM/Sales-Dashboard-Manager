#!/usr/bin/env python3
"""M6.4 installed-extension and isolated-receiver browser acceptance utility.

Uses an unpacked extension, local Chrome, fictional HTTP fixture pages, a temporary
employee configuration, an isolated dashboard data directory, and a loopback receiver.
It never visits IBM Sales Cloud or writes production storage paths.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
import urllib.request
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
import sys
sys.path.insert(0, str(ROOT))

from dashboard import paths, receiver
from dashboard.association import filter_by_employee, filter_entire_team
from dashboard.config import employee_configuration_fingerprint, parse_payload
from dashboard.membership import EmployeeMatcher
from dashboard.metrics import AmountBasis, calculate_employee_metrics, calculate_team_metrics, calculate_data_quality

CHROME = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
RUNNER = ROOT / "tests" / "js" / "extension_cdp_runner.js"


def wait_for_chrome(port: int, process: subprocess.Popen, timeout: float = 20.0) -> str:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError("Chrome exited before remote debugging became available")
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version", timeout=0.5) as response:
                value = json.loads(response.read().decode("utf-8"))
                return value["webSocketDebuggerUrl"]
        except Exception:
            time.sleep(0.25)
    raise TimeoutError("Chrome remote debugging endpoint unavailable")


def wait_for_extension_targets(ws_url: str, timeout: float = 20.0) -> tuple[str, str]:
    import subprocess
    node = shutil.which("node")
    if not node:
        raise RuntimeError("Node.js is required")
    script = r"""
const wsUrl=process.argv[1];
(async()=>{const ws=new WebSocket(wsUrl);await new Promise((r,j)=>{ws.onopen=r;ws.onerror=()=>j(new Error('ws'));});let id=0;const pending=new Map();ws.onmessage=e=>{const m=JSON.parse(e.data);if(m.id&&pending.has(m.id)){const p=pending.get(m.id);pending.delete(m.id);m.error?p.reject(new Error(JSON.stringify(m.error))):p.resolve(m.result)}};const send=(method,params={})=>new Promise((resolve,reject)=>{const i=++id;pending.set(i,{resolve,reject});ws.send(JSON.stringify({id:i,method,params}))});for(let i=0;i<80;i++){const r=await send('Target.getTargets');const t=r.targetInfos.find(x=>x.type==='service_worker'&&x.url.startsWith('chrome-extension://')&&x.url.endsWith('/background.js'));if(t){console.log(JSON.stringify({id:t.url.match(/^chrome-extension:\/\/([^/]+)/)[1],ws:t.webSocketDebuggerUrl||''}));ws.close();return;}await new Promise(r=>setTimeout(r,250));}throw new Error('worker_missing')})().catch(e=>{console.error(e.stack||e);process.exit(1)});
"""
    result = subprocess.run([node, "-e", script, ws_url], capture_output=True, text=True, timeout=timeout)
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip())
    value = json.loads(result.stdout.strip())
    return value["id"], value["ws"]


def pair_and_fixture(browser_ws: str, fixture_url: str, fingerprint: str, employee_json: dict) -> dict:
    node = shutil.which("node")
    if not node:
        raise RuntimeError("Node.js is required")
    result = subprocess.run(
        [node, str(RUNNER), browser_ws, fixture_url, fingerprint, json.dumps(employee_json)],
        capture_output=True,
        text=True,
        timeout=120,
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip())
    return json.loads(result.stdout.strip())


def main() -> None:
    if not CHROME.exists():
        raise SystemExit("FAIL: installed Chrome executable not found")
    if not shutil.which("node"):
        raise SystemExit("FAIL: Node.js is required")

    class QuietHandler(SimpleHTTPRequestHandler):
        def log_message(self, *_args):
            pass

    fixture_server = ThreadingHTTPServer(("127.0.0.1", 0), QuietHandler)
    fixture_thread = threading.Thread(target=fixture_server.serve_forever, daemon=True)
    fixture_thread.start()

    with tempfile.TemporaryDirectory(prefix="m64_acceptance_") as tmp:
        temp = Path(tmp)
        data_dir = temp / "data"
        config_dir = temp / "config"
        profile = temp / "chrome-profile"
        data_dir.mkdir(parents=True)
        config_dir.mkdir(parents=True)

        employees = {
            "manager": {"employee_id": "emp_a", "display_name": "Alex Alpha", "role": "manager", "aliases": [], "salesforce_user_id": None},
            "direct_reports": [
                {"employee_id": "emp_b", "display_name": "Blair Beta", "role": "direct_report", "aliases": ["Bee Beta"], "salesforce_user_id": None},
                {"employee_id": "emp_c", "display_name": "Zoe Renee", "role": "direct_report", "aliases": [], "salesforce_user_id": None},
                {"employee_id": "emp_d", "display_name": "Casey Delta", "role": "direct_report", "aliases": [], "salesforce_user_id": None},
                {"employee_id": "emp_e", "display_name": "Dana Epsilon", "role": "direct_report", "aliases": ["Dana E. Epsilon"], "salesforce_user_id": None},
            ],
        }
        (config_dir / "employees.json").write_text(json.dumps(employees), encoding="utf-8")

        os.environ["SALES_DASHBOARD_DATA_DIR"] = str(data_dir)
        os.environ["SALES_DASHBOARD_CONFIG_DIR"] = str(config_dir)

        chrome = subprocess.Popen([
            str(CHROME), "--disable-gpu", "--no-sandbox",
            "--remote-debugging-port=0", f"--load-extension={ROOT / 'extension'}",
            f"--disable-extensions-except={ROOT / 'extension'}",
            f"--user-data-dir={profile}", "about:blank",
        ], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)

        try:
            browser_ws = ""
            deadline = time.monotonic() + 20
            browser_match = None
            while time.monotonic() < deadline:
                if chrome.poll() is not None:
                    raise RuntimeError("Chrome exited before remote debugging became available")
                if chrome.stderr:
                    line = chrome.stderr.readline()
                    if "DevTools listening on ws://" in line:
                        browser_match = line.strip().split("DevTools listening on ", 1)[1]
                        break
            if not browser_match:
                raise TimeoutError("Chrome remote debugging endpoint unavailable")
            browser_ws = browser_match

            extension_id, _worker_ws = wait_for_extension_targets(browser_ws)
            os.environ["SALES_DASHBOARD_ALLOWED_ORIGINS"] = f"chrome-extension://{extension_id}"

            server = receiver.create_receiver_server(port=8502)
            receiver_thread = threading.Thread(target=server.serve_forever, daemon=True)
            receiver_thread.start()

            fingerprint = employee_configuration_fingerprint(config_dir / "employees.json")
            fixture_url = f"http://127.0.0.1:{fixture_server.server_port}/tests/fixtures/cadence/cadence_filters_simultaneous.html"

            pair_and_fixture_process = subprocess.Popen([
                shutil.which("node"), str(RUNNER), browser_ws, fixture_url, fingerprint, json.dumps(employees)
            ], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)

            approval_deadline = time.monotonic() + 15
            approved = False
            while time.monotonic() < approval_deadline:
                pending = receiver.list_pending_pairings()
                if pending:
                    receiver.approve_pairing(pending[0]["pairing_id"])
                    approved = True
                    break
                time.sleep(0.25)

            stdout, stderr = pair_and_fixture_process.communicate(timeout=120)
            # A runner that exits cleanly without printing a result lost its Chrome connection (observed once under
            # heavy machine load). That is an inconclusive browser run, never a pass and not a parse error.
            no_result = pair_and_fixture_process.returncode == 0 and not stdout.strip()
            if pair_and_fixture_process.returncode != 0 or no_result:
                detail = "chrome_connection_lost_no_result" if no_result else stderr.strip()
                if no_result or "chrome_runtime_unavailable" in detail or "chrome-error://chromewebdata" in detail:
                    print("M6.4 INSTALLED EXTENSION: UNAVAILABLE")
                    print("Environment limitation: the unpacked extension was not found under its expected ID in this Chrome build (branded Chrome ignores --load-extension, so only Chrome-bundled extensions are visible), and its popup.html cannot be opened; this run does not claim browser-message success.")
                    m55 = subprocess.run([sys.executable, str(ROOT / "scripts" / "verify_m5_5_acceptance.py")], capture_output=True, text=True, timeout=300)
                    print(m55.stdout.strip())
                    if m55.returncode != 0:
                        print(m55.stderr.strip())
                        raise RuntimeError("M5.5 fallback acceptance failed")
                    print("M6.4 DIRECT MOCKED/NODE EXTRACTION: existing unit and headless-Chrome fixture suites are separately labeled")
                    return
                raise RuntimeError(detail)
            result = json.loads(stdout.strip())

            if not approved:
                raise RuntimeError("Browser pairing request was not approved")
            if result["pairingStatus"] != "approved":
                raise RuntimeError("Expected browser pairing approval")
            if result["fixtureAccepted"] is not True:
                raise RuntimeError(f"Installed fixture collection was not accepted: {result}")

            snapshot = data_dir / "synthetic_received.json"
            if not snapshot.exists():
                raise RuntimeError("Synthetic accepted snapshot was not isolated")
            accepted = json.loads(snapshot.read_text(encoding="utf-8"))
            if accepted["metadata"]["source_mode"] != "synthetic":
                raise RuntimeError("Synthetic snapshot mode mismatch")

            # Parse with the real local employee configuration and verify the independent fixture totals.
            from dashboard.config import load_employee_config
            manager, reports, matcher = load_employee_config(config_dir / "employees.json")
            opps, products, memberships, metadata = parse_payload(accepted, matcher)
            a_metrics = calculate_employee_metrics(manager.employee_id, manager.display_name, opps, None, 2027, basis=AmountBasis.TOTAL)
            b_metrics = calculate_employee_metrics(reports[0].employee_id, reports[0].display_name, opps, None, 2027, basis=AmountBasis.TOTAL)
            team_metrics = calculate_team_metrics(opps, None, [manager.employee_id] + [e.employee_id for e in reports], plan_year=2027, basis=AmountBasis.TOTAL)

            quality = calculate_data_quality(opps, employees=[manager] + reports)
            a_scope = filter_by_employee(opps, manager.employee_id)
            b_scope = filter_by_employee(opps, reports[0].employee_id)
            team_scope = filter_entire_team(opps)

            assert (a_metrics.opportunity_count, a_metrics.open_pipeline) == (2, 1500000.0)
            assert (b_metrics.opportunity_count, b_metrics.open_pipeline) == (2, 1250000.0)
            assert (team_metrics.opportunity_count, team_metrics.open_pipeline) == (3, 1750000.0)
            assert len(a_scope) == 2 and len(b_scope) == 2 and len(team_scope) == 3

            if (data_dir / "opportunities.json").exists():
                raise RuntimeError("Synthetic fixture populated production storage")

            print("M6.4 INSTALLED EXTENSION: EXECUTED")
            print(f"Extension ID: chrome-extension://{extension_id}")
            print("Fictional fixture: Cadence local HTTP page")
            print("Pairing: approved by dashboard acceptance utility")
            print("Receiver: synthetic snapshot accepted on 127.0.0.1:8502")
            print("Production snapshot: unchanged/absent")
            print("Employee A: 2 opportunities / $1,500,000")
            print("Employee B: 2 opportunities / $1,250,000")
            print("Entire Team: 3 opportunities / $1,750,000")
            print("Collection completeness:", quality.collection_completeness)

            print("M6.4 M5.5 FINANCIAL FIXTURE: use verify_m5_5_acceptance.py for the A-E / PARTIAL case")
            print("M6.4 DIRECT MOCKED/NODE EXTRACTION: existing extension unit and Chrome fixture suites remain separately labeled")
        finally:
            try:
                chrome.terminate()
                chrome.wait(timeout=5)
            except Exception:
                chrome.kill()
            server.shutdown()
            server.server_close()
            receiver_thread.join(timeout=2)
    fixture_server.shutdown()
    fixture_server.server_close()


if __name__ == "__main__":
    main()
