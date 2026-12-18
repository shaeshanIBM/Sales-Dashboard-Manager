"""Standalone HTML report: export scope enforcement, confidentiality, escaping, metadata, headless render."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from dashboard import viewmodel as vm
from dashboard.datasets import TEAM_ENTITY_ID
from dashboard.metrics import AmountBasis
from dashboard.report import (
    SCOPE_EMPLOYEE,
    SCOPE_TEAM,
    TEAM_EXPORT_WARNING,
    TEMPLATE_PATH,
    build_report_html,
    build_report_payload,
    report_file_name,
    serialize_json_for_script,
)
from minifix import A, B, make_ds, make_opps

TOTAL, SEC = AmountBasis.TOTAL, AmountBasis.SECURITY
NOFILTER = vm.AnalyticalFilters()


def payload_of(html: str) -> dict:
    m = re.search(r"const DATA = (\{.*?\});\n", html, re.S)
    assert m, "embedded data block not found"
    return json.loads(m.group(1))


def make(ds, scope, view, basis=TOTAL, filters=NOFILTER, html=False):
    c = vm.collection_status(ds)
    return build_report_html(ds, scope, view, basis, filters, c) if html else build_report_payload(ds, scope, view, basis, filters, c)


# --------------------------------------------------------------------------- employee export scope
def test_employee_export_contains_only_that_employees_opportunities_and_targets():
    ds = make_ds()
    html = make(ds, SCOPE_EMPLOYEE, B, html=True)
    data_block = re.search(r"const DATA = (\{.*?\});\n", html, re.S).group(1)
    p = json.loads(data_block)
    assert sorted(r["id"] for r in p["rows"]) == ["O1", "O4", "O5", "O6"]
    assert all(r["e"] == [B] for r in p["rows"])                 # the shared opportunity exposes no other member
    assert p["views"] == [{"id": B, "label": "Blair Beta"}]
    assert p["teamId"] is None and set(p["targets"]) == {B}
    # Nothing about other employees, the team, or out-of-scope opportunities in the file itself
    # (a hidden UI element is not a security boundary).
    for forbidden in ("Alex Alpha", A, TEAM_ENTITY_ID, "5000000", "2000000",
                      '"id":"O2"', '"id":"O3"', '"id":"O7"', "Beta Edge", "Acme Renewal", "Beta Old"):
        assert forbidden not in data_block, forbidden
    assert "Alex Alpha" not in html and TEAM_ENTITY_ID not in html.split("</script>")[-2]


def test_employee_export_for_sample_does_not_embed_other_sample_employees(sample_ds):
    html = make(sample_ds, SCOPE_EMPLOYEE, "emp_02", html=True)
    p = payload_of(html)
    scope_ids = {o.opportunity_id for o in vm.scope_for_view(sample_ds, "emp_02")}
    assert {r["id"] for r in p["rows"]} == scope_ids and len(scope_ids) == 23      # all close years; 19 of them in FY2027 (M5.1R baseline)
    # Opportunity Owner is a field of an in-scope opportunity (the original dashboard shows and filters on it), so another
    # employee's name may legitimately appear there. It must not appear anywhere else (membership, views, targets, meta).
    stripped = dict(p, rows=[{k: v for k, v in r.items() if k != "o"} for r in p["rows"]])
    stripped_text = json.dumps(stripped)
    data_block = re.search(r"const DATA = (\{.*?\});\n", html, re.S).group(1)
    for name in ("Jordan Miller", "Morgan Reed", "Sam Casey", "Riley Harper"):
        assert name not in stripped_text, name
    for ident in ("emp_01", "emp_03", "emp_04", "emp_05", "team_entire"):
        assert ident not in data_block, ident
    out_of_scope = {o.opportunity_id for o in sample_ds.opportunities} - scope_ids
    assert not any(f'"id":"{i}"' in data_block for i in out_of_scope)
    assert "Taylor Vance" in data_block


def test_employee_export_requires_an_individual_view():
    ds = make_ds()
    with pytest.raises(ValueError):
        make(ds, SCOPE_EMPLOYEE, TEAM_ENTITY_ID)
    with pytest.raises(ValueError):
        make(ds, SCOPE_EMPLOYEE, "unknown_employee")
    with pytest.raises(ValueError):
        make(ds, "everything", A)


# --------------------------------------------------------------------------- team export scope
def test_team_export_is_deduplicated_and_labelled_confidential():
    ds = make_ds()
    p = make(ds, SCOPE_TEAM, TEAM_ENTITY_ID)
    ids = [r["id"] for r in p["rows"]]
    assert sorted(ids) == ["O1", "O2", "O3", "O4", "O5", "O6", "O7"] and len(ids) == len(set(ids))
    o1 = next(r for r in p["rows"] if r["id"] == "O1")
    assert sorted(o1["e"]) == [A, B]
    assert [v["id"] for v in p["views"]] == [A, B, TEAM_ENTITY_ID]
    assert set(p["targets"]) == {A, B, TEAM_ENTITY_ID} and p["teamId"] == TEAM_ENTITY_ID
    assert p["targets"][TEAM_ENTITY_ID]["annualTarget"] == 5_000_000          # independent team target
    assert p["targets"][B]["annualTarget"] is None                             # not configured stays None, never 0
    assert "CONFIDENTIAL" in p["meta"]["exportScope"] and p["meta"]["scope"] == "team"
    assert "underlying" in TEAM_EXPORT_WARNING.lower() and "confidential" in TEAM_EXPORT_WARNING.lower()


def test_team_export_excludes_unverified_memberships(sample_ds):
    p = make(sample_ds, SCOPE_TEAM, TEAM_ENTITY_ID)
    assert len(p["rows"]) == len(vm.scope_for_view(sample_ds, TEAM_ENTITY_ID)) == 78      # all close years
    assert sum(1 for r in p["rows"] if r["y"] == 2027) == 69
    unverified = {o.opportunity_id for o in sample_ds.opportunities if not o.verification_status.is_verified}
    assert unverified and not ({r["id"] for r in p["rows"]} & unverified)


# --------------------------------------------------------------------------- metadata
def test_metadata_year_basis_filters_sample_flag_and_completeness(sample_ds):
    f = vm.AnalyticalFilters(quarters=("2027 Q1",), owners=("Alex External",))
    p = make(sample_ds, SCOPE_TEAM, "emp_03", basis=SEC, filters=f)
    assert p["meta"]["isSample"] is True and p["meta"]["planYear"] == 2027 and p["meta"]["currency"] == "CAD"
    assert p["meta"]["completeness"]["code"] == "partial"
    assert re.match(r"\d{4}-\d\d-\d\d \d\d:\d\d", p["meta"]["generated"])
    assert p["init"] == {"b": "sec", "q": ["2027 Q1"], "c": [], "s": [], "o": ["Alex External"]}
    assert p["initialView"] == "emp_03"
    assert report_file_name(sample_ds, SCOPE_TEAM, TEAM_ENTITY_ID) == "SAMPLE_sales_report_team_2027.html"
    assert report_file_name(sample_ds, SCOPE_EMPLOYEE, "emp_02") == "SAMPLE_sales_report_taylor_vance_2027.html"


def test_production_report_is_not_flagged_sample():
    ds = make_ds()
    ds.is_sample = False
    assert make(ds, SCOPE_TEAM, TEAM_ENTITY_ID)["meta"]["isSample"] is False
    assert not report_file_name(ds, SCOPE_TEAM, TEAM_ENTITY_ID).startswith("SAMPLE")


def test_unavailable_amounts_are_null_not_zero_in_export():
    p = make(make_ds(), SCOPE_TEAM, TEAM_ENTITY_ID)
    o4 = next(r for r in p["rows"] if r["id"] == "O4")
    o6 = next(r for r in p["rows"] if r["id"] == "O6")
    assert o4["sec"] is None and o4["t"] == 200_000          # failed product extraction
    assert o6["t"] is None and o6["oa"] == 50_000 and o6["cur"] == "USD"   # unconverted currency keeps original amount
    assert next(r for r in p["rows"] if r["id"] == "O5")["sc"] == "lost"
    assert o6["sc"] == "unknown"


# --------------------------------------------------------------------------- safe rendering
EVIL = '</script><img src=x onerror=alert(1)> & <b>"quoted"</b>'


def evil_ds():
    opps = make_opps()
    opps[0].name = EVIL
    opps[0].account_name = EVIL
    opps[0].owner = EVIL
    opps[0].next_step = EVIL
    return make_ds(opps=opps)


def test_serialization_never_emits_raw_markup_characters():
    s = serialize_json_for_script({"x": EVIL})
    assert "<" not in s and ">" not in s and "&" not in s
    assert json.loads(s)["x"] == EVIL


def test_scraped_text_cannot_break_out_of_the_script_block():
    html = make(evil_ds(), SCOPE_TEAM, TEAM_ENTITY_ID, html=True)
    assert html.count("</script>") == 3                   # plotly, shared core, report script only
    assert "<img src=x" not in html
    assert payload_of(html)["rows"][0]["n"] == EVIL        # data round-trips intact


def test_template_has_no_external_references():
    t = TEMPLATE_PATH.read_text()
    assert not re.search(r"https?://|//cdn|@import|<link|src=\"//", t)
    html = make(make_ds(), SCOPE_TEAM, TEAM_ENTITY_ID, html=True)
    assert not re.search(r"<script[^>]+src=", html) and "<link" not in html


def test_report_does_not_include_local_paths_or_secrets():
    html = make(make_ds(), SCOPE_TEAM, TEAM_ENTITY_ID, html=True)
    main_script = html.split("<script>")[-1]
    for token in ("/Users/", "SF_ACCESS_TOKEN", "sessionid"):
        assert token not in main_script


# --------------------------------------------------------------------------- headless browser render
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
CHROME_EXE = CHROME if Path(CHROME).exists() else (shutil.which("google-chrome") or shutil.which("chromium"))


def dump_dom(html: str, tmp_path: Path) -> str:
    f = tmp_path / "report.html"
    f.write_text(html, encoding="utf-8")
    r = subprocess.run([CHROME_EXE, "--headless=new", "--disable-gpu", "--no-sandbox", "--virtual-time-budget=5000",
                        f"--user-data-dir={tmp_path / 'profile'}", "--dump-dom", f"file://{f}"],
                       capture_output=True, text=True, timeout=90)
    return r.stdout


@pytest.mark.skipif(not CHROME_EXE, reason="Chrome/Chromium not available for headless rendering")
def test_headless_render_escapes_hostile_text_and_shows_indicators(tmp_path):
    html = make(evil_ds(), SCOPE_TEAM, TEAM_ENTITY_ID, html=True)
    dom = dump_dom(html, tmp_path)
    assert "SAMPLE DATA" in dom and "Partial collection" in dom
    body = re.sub(r"<script.*?</script>", "", dom, flags=re.S)
    assert "<img" not in body                                 # hostile markup rendered as text, not as an element
    assert "&lt;img src=x" in body
    assert dom.count("<svg") > 5                              # local Plotly charts rendered without network access


@pytest.mark.skipif(not CHROME_EXE, reason="Chrome/Chromium not available for headless rendering")
def test_headless_employee_report_renders_scope_text_without_other_names(tmp_path):
    html = make(make_ds(), SCOPE_EMPLOYEE, B, html=True)
    dom = dump_dom(html, tmp_path)
    assert "Blair Beta" in dom and "Alex Alpha" not in dom
    assert "Export scope" in dom
