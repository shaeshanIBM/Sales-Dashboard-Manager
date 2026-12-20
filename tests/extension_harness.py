"""Headless-Chrome harness for the extension's opportunity extractor.

Loads a fictional fixture from tests/fixtures/opportunity_tables, injects the *real* extension scripts
(collection_scope.js, opportunity_extract.js) and runs SFOppExtract.extractOpportunityTable against the fixture DOM.
Nothing here touches a network or a real Salesforce page: fixtures are local files and `<base href>` makes their
relative links resolve to a fictional origin that is never contacted.
"""
from __future__ import annotations

import base64
import json
import shutil
import subprocess
from pathlib import Path
from typing import Any, Dict, Optional

ROOT = Path(__file__).resolve().parent.parent
EXT = ROOT / "extension"
FIXTURES = Path(__file__).resolve().parent / "fixtures" / "opportunity_tables"
CDP_RUNNER = Path(__file__).resolve().parent / "js" / "cdp_runner.js"

ORIGIN = "https://fictional-org.lightning.force.com"
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
CHROME_EXE = CHROME if Path(CHROME).exists() else (shutil.which("google-chrome") or shutil.which("chromium"))
NODE = shutil.which("node") or ("/opt/homebrew/bin/node" if Path("/opt/homebrew/bin/node").exists() else None)

FAST_TIMING = {"settleMs": 60, "loadWaitMs": 3000, "tableWaitMs": 4000}


def make_scope(**overrides: Any) -> Dict[str, Any]:
    scope = {
        "approvedOrigin": ORIGIN,
        "listName": "All Opportunities",
        "purpose": "Fictional fixture test",
        "confirmedByUser": True,
        "maxOpportunities": 200,
        "maxAccounts": 100,
        "maxPages": 10,
        "maxMinutes": 5,
    }
    scope.update(overrides)
    return scope


def canonical_id(raw: str) -> str:
    """Independent Python implementation of the Salesforce 15 -> 18 character id checksum."""
    if len(raw) == 18:
        return raw
    assert len(raw) == 15
    table = "ABCDEFGHIJKLMNOPQRSTUVWXYZ012345"
    suffix = ""
    for chunk in range(3):
        bits = sum((1 << i) for i, ch in enumerate(raw[chunk * 5: chunk * 5 + 5]) if "A" <= ch <= "Z")
        suffix += table[bits]
    return raw + suffix


def run_fixture(name: str, tmp_path: Path, scope: Optional[Dict[str, Any]] = None, opts: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    html = (FIXTURES / name).read_text(encoding="utf-8")
    options = {"pageOrigin": ORIGIN, "timing": FAST_TIMING}
    options.update(opts or {})
    scope_json = json.dumps(scope if scope is not None else make_scope()).replace("</", "<\\/")
    opts_json = json.dumps(options).replace("</", "<\\/")
    injected = (
        "<script>" + (EXT / "collection_scope.js").read_text(encoding="utf-8") + "</script>\n"
        "<script>" + (EXT / "opportunity_extract.js").read_text(encoding="utf-8") + "</script>\n"
        "<script>(async () => { let out; try { out = await SFOppExtract.extractOpportunityTable(" + scope_json + ", " + opts_json + "); }"
        " catch (e) { out = { harness_error: String((e && e.stack) || e) }; }"
        " document.body.setAttribute('data-sf-result', btoa(unescape(encodeURIComponent(JSON.stringify(out))))); })();</script>\n"
    )
    idx = html.rindex("</body>")
    page = tmp_path / ("run_" + name)
    page.write_text(html[:idx] + injected + html[idx:], encoding="utf-8")
    proc = subprocess.run(
        [NODE, str(CDP_RUNNER), CHROME_EXE, str(page), str(tmp_path / ("profile_" + name)), "90000"],
        capture_output=True, text=True, timeout=120,
    )
    assert proc.returncode == 0 and proc.stdout, f"extractor produced no result for {name}: {proc.stderr[-400:]}"
    result = json.loads(base64.b64decode(proc.stdout.strip()).decode("utf-8"))
    assert "harness_error" not in result, result["harness_error"]
    return result


# ----------------------------------------------------------------------------------------------- M5.2R Opportunity Team
TEAM_FIXTURES = Path(__file__).resolve().parent / "fixtures" / "opportunity_teams"
TEAM_TIMING = {"settleMs": 60, "loadWaitMs": 3000, "tableWaitMs": 2500}

# Fictional configured employees used by the Opportunity Team tests (names only; no real people).
TEAM_EMPLOYEES = [
    {"employee_id": "emp_a", "display_name": "Alex Alpha", "aliases": [], "salesforce_user_id": None},
    {"employee_id": "emp_b", "display_name": "Blair Beta", "aliases": ["Bee Beta"], "salesforce_user_id": None},
    {"employee_id": "emp_c", "display_name": "Zoe Renee", "aliases": [], "salesforce_user_id": None},
    {"employee_id": "emp_d", "display_name": "Casey Delta", "aliases": [], "salesforce_user_id": None},
    {"employee_id": "emp_e", "display_name": "Dana Epsilon", "aliases": ["Dana E. Epsilon"], "salesforce_user_id": None},
]


def team_request(opp15: str, name: Optional[str] = None, url_id: Optional[str] = None) -> Dict[str, Any]:
    """Request as produced for one row of the opportunity table: verified record id + hyperlink."""
    oid = canonical_id(opp15)
    link_id = canonical_id(url_id) if url_id else oid
    req = {"opportunity_id": oid, "opportunity_url": f"{ORIGIN}/lightning/r/Opportunity/{link_id}/view"}
    if name:
        req["expected_name"] = name
    return req


def run_team_fixture(name: str, tmp_path: Path, request: Dict[str, Any], *, employees=None, config: Optional[Dict[str, Any]] = None,
                     scope: Optional[Dict[str, Any]] = None, opts: Optional[Dict[str, Any]] = None, collect: Optional[Dict[str, Any]] = None,
                     page_url: Optional[str] = None) -> Dict[str, Any]:
    """Run SFOppTeamExtract against a fixture in headless Chrome.

    collect=None  -> extractOpportunityTeamOnPage (the opportunity page is already displayed; `page_url` is its URL)
    collect={...} -> collectOpportunityTeam with a fixture navigation adapter ({"fail": "timeout"|"error"} optional);
                     the result gains `_navigations`, the urls the adapter was asked to open.
    """
    html = (TEAM_FIXTURES / f"{name}.html").read_text(encoding="utf-8")
    cfg = dict(config or {})
    cfg["employees"] = TEAM_EMPLOYEES if employees is None else employees
    options = {"pageOrigin": ORIGIN, "timing": TEAM_TIMING, "currentUrl": page_url or request.get("opportunity_url")}
    options.update(opts or {})
    args = {"request": request, "scope": scope if scope is not None else make_scope(), "config": cfg, "opts": options, "collect": collect}
    args_json = json.dumps(args).replace("</", "<\\/")
    runner = (
        "(async () => { let out; try { const A = " + args_json + ";"
        " if (!A.collect) { out = await SFOppTeamExtract.extractOpportunityTeamOnPage(A.request, A.scope, A.config, A.opts); }"
        " else { const tpl = {}; document.querySelectorAll('template[data-fixture-url]').forEach((t) => { tpl[t.getAttribute('data-fixture-url')] = t.innerHTML; });"
        "   const calls = []; let cur = null;"
        "   const adapter = { navigate: async (u) => { calls.push(u); if (A.collect.fail === 'timeout') { const e = new Error('slow'); e.name = 'TimeoutError'; throw e; }"
        "       if (A.collect.fail === 'error') throw new Error('boom'); cur = u; if (tpl[u]) document.body.innerHTML = tpl[u]; },"
        "     document: () => document, currentUrl: () => cur };"
        "   const o = { ...A.opts }; delete o.currentUrl;"
        "   out = await SFOppTeamExtract.collectOpportunityTeam(A.request, A.scope, A.config, A.collect.noAdapter ? null : adapter, o); out._navigations = calls; }"
        " out._record = SFOppTeamExtract.toMembershipRecord(out); }"
        " catch (e) { out = { harness_error: String((e && e.stack) || e) }; }"
        " document.body.setAttribute('data-sf-result', btoa(unescape(encodeURIComponent(JSON.stringify(out))))); })();"
    )
    injected = "".join("<script>" + (EXT / f).read_text(encoding="utf-8") + "</script>\n"
                       for f in ("collection_scope.js", "opportunity_extract.js", "employee_match.js", "opportunity_team_extract.js"))
    injected += "<script>" + runner + "</script>\n"
    idx = html.rindex("</body>")
    page = tmp_path / ("run_" + name + ".html")
    page.write_text(html[:idx] + injected + html[idx:], encoding="utf-8")
    proc = subprocess.run(
        [NODE, str(CDP_RUNNER), CHROME_EXE, str(page), str(tmp_path / ("profile_" + name)), "90000"],
        capture_output=True, text=True, timeout=120,
    )
    assert proc.returncode == 0 and proc.stdout, f"team extractor produced no result for {name}: {proc.stderr[-400:]}"
    result = json.loads(base64.b64decode(proc.stdout.strip()).decode("utf-8"))
    assert "harness_error" not in result, result["harness_error"]
    return result


# ----------------------------------------------------------------------------------------------- M5.3R Cadence
CADENCE_FIXTURES = Path(__file__).resolve().parent / "fixtures" / "cadence"


def run_cadence_fixture(name: str, tmp_path: Path, scope: Optional[Dict[str, Any]] = None, *, apply_filters: bool = False) -> Dict[str, Any]:
    html = (CADENCE_FIXTURES / f"{name}.html").read_text(encoding="utf-8")
    args = {"scope": scope if scope is not None else {"approvedOrigin": ORIGIN}, "config": {}, "apply_filters": apply_filters}
    args_json = json.dumps(args).replace("</", "<\\/")
    runner = (
        "(async () => { let out; try { const A = " + args_json + ";"
        " const link = SFCadenceCollect.locateCadenceLink(document, A.scope, A.config);"
        " const observed = SFCadenceCollect.observeCadenceFilters(document, A.config);"
        " const requested = {ibm_cons_market:'CAN BU',offering_market:'Cybersecurity',relative_quarters:['NQ','NQ+1','NQ+2','NQ+3']};"
        " const verification = SFCadenceCollect.verifyRequestedFilters(requested, observed);"
        " let refreshCheck = null; if (A.apply_filters) { const before = SFCadenceCollect.tableSignature(document);"
        "   const button = document.querySelector('[data-fixture-apply]'); if (!button) throw new Error('fixture_apply_button_missing'); button.click();"
        "   const until = Date.now() + 3000; while (Date.now() < until && document.querySelector('[data-fixture-refresh-status]').textContent !== 'Refreshed') await new Promise(r=>setTimeout(r,20));"
        "   refreshCheck = SFCadenceCollect.verifyTableRefreshed(document, before, SFCadenceCollect.tableSignature(document)); }"
        " const refreshed = SFCadenceCollect.verifyTableRefreshed(document, null, null);"
        " out = {link:{ok:link.ok,reason:link.reason || null,label:link.label || null},observed,verification,refreshed,refreshCheck}; }"
        " catch (e) { out = {harness_error:String((e && e.stack) || e)}; }"
        " document.body.setAttribute('data-sf-result', btoa(unescape(encodeURIComponent(JSON.stringify(out))))); })();"
    )
    injected = "<script>" + (EXT / "cadence_collect.js").read_text(encoding="utf-8") + "</script>\n"
    injected += "<script>" + runner + "</script>\n"
    idx = html.rindex("</body>")
    page = tmp_path / ("cadence_" + name + ".html")
    page.write_text(html[:idx] + injected + html[idx:], encoding="utf-8")
    proc = subprocess.run(
        [NODE, str(CDP_RUNNER), CHROME_EXE, str(page), str(tmp_path / ("cadence_profile_" + name)), "90000"],
        capture_output=True, text=True, timeout=120,
    )
    assert proc.returncode == 0 and proc.stdout, f"Cadence fixture produced no result: {proc.stderr[-400:]}"
    result = json.loads(base64.b64decode(proc.stdout.strip()).decode("utf-8"))
    assert "harness_error" not in result, result["harness_error"]
    return result
