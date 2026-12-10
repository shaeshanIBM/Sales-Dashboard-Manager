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
