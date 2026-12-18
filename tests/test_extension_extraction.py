"""Milestone 5.1: opportunity/account extraction logic of the browser extension.

Layers
  * node unit tests of the pure helpers (ids, origins, scope preflight, parsing, completeness, record building);
  * headless-Chrome runs of the real extension scripts against fictional local HTML fixtures
    (tests/fixtures/opportunity_tables) - no Salesforce, no network, no real records;
  * compatibility of the extractor's v2 payload with the existing Python models (dashboard.config.parse_payload).
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from dashboard.association import filter_by_employee
from dashboard.config import parse_payload
from dashboard.metrics import AmountBasis, get_opportunity_cad_amount
from dashboard.models import MembershipVerificationStatus
from extension_harness import CHROME_EXE, NODE, ORIGIN, canonical_id, make_scope, run_fixture

REPO = Path(__file__).parent.parent
UNIT_RUNNER = Path(__file__).parent / "js" / "extract_unit_runner.js"
needs_node = pytest.mark.skipif(NODE is None, reason="node is not installed; extension unit tests cannot run")
needs_chrome = pytest.mark.skipif(NODE is None or not CHROME_EXE, reason="node or Chrome/Chromium not available for fixture runs")


def run_calls(*items):
    """Raw results ({value} or {error}) for (module, fn, *args) tuples."""
    payload = {"calls": [{"module": m, "fn": f, "args": list(a)} for m, f, *a in items]}
    r = subprocess.run([NODE, str(UNIT_RUNNER)], input=json.dumps(payload), capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)["results"]


def calls(*items):
    out = run_calls(*items)
    for o in out:
        assert "error" not in o, o
    return [o["value"] for o in out]


def call(module, fn, *args):
    return calls((module, fn, *args))[0]


def opp_url(raw_id, kind="Opportunity", origin=ORIGIN):
    return f"{origin}/lightning/r/{kind}/{raw_id}/view"


# ============================================================================ node unit tests: ids, origins, navigation
@needs_node
def test_id_checksum_matches_independent_python_implementation():
    raw = ["006FICT00000001", "001FICT00000004", "001000000000001", "0065000000AbCdE", "006abcdefghijkl"]
    got = calls(*[("scope", "checkSalesforceId", r) for r in raw])
    assert [g["id"] for g in got] == [canonical_id(r) for r in raw]
    assert canonical_id("001000000000001") == "001000000000001AAA"  # documented Salesforce example


@needs_node
def test_id_validation_rejects_bad_checksum_and_malformed_ids():
    r = calls(
        ("scope", "checkSalesforceId", "006FICT00000001ZZZ"),   # wrong case checksum
        ("scope", "checkSalesforceId", "006FICT0000000"),        # 14 chars
        ("scope", "checkSalesforceId", "006FICT0000000!"),       # symbol
        ("scope", "checkSalesforceId", ""),
        ("scope", "checkSalesforceId", None),
        ("scope", "checkSalesforceId", "006FICT00000001YDA"),    # valid 18-char form is kept as-is
    )
    assert [x["id"] for x in r] == [None, None, None, None, None, "006FICT00000001YDA"]
    assert r[0]["reason"] == "id_checksum_mismatch" and r[1]["reason"] == "malformed_id"


@needs_node
@pytest.mark.parametrize("origin,expected", [
    ("https://acme-demo.lightning.force.com", True),
    ("https://acme-demo.my.salesforce.com", True),
    ("http://acme-demo.lightning.force.com", False),           # not https
    ("https://force.com.evil.example", False),                 # suffix trick
    ("https://evil.example/.force.com", False),
    ("https://notforce.com", False),
    ("https://force.com", False),                              # no org label
    ("https://acme-demo.lightning.force.com:8443", False),     # port
    ("https://acme-demo.lightning.force.com/path", False),     # not a bare origin
    ("https://user:pw@acme-demo.lightning.force.com", False),  # credentials
    ("", False),
    (None, False),
])
def test_origin_allow_list(origin, expected):
    assert call("scope", "isApprovedOrigin", origin) is expected


URL_CASES = [
    (opp_url("006FICT00000001"), "Opportunity", True, None),
    (opp_url("006FICT00000001YDA") + "/?tab=1#x", "Opportunity", True, None),
    (opp_url("001FICT00000001", "Account"), "Account", True, None),
    (opp_url("006FICT00000001", origin="https://other-org.lightning.force.com"), "Opportunity", False, "origin_not_approved"),
    (opp_url("006FICT00000001", origin="https://evil.example.com"), "Opportunity", False, "origin_not_approved"),
    (opp_url("006FICT00000001", origin=ORIGIN.replace("https", "http")), "Opportunity", False, "scheme_not_allowed"),
    ("javascript:void(0)", "Opportunity", False, "scheme_not_allowed"),
    ("https://u:p@fictional-org.lightning.force.com/lightning/r/Opportunity/006FICT00000001/view", "Opportunity", False, "credentials_in_url"),
    (opp_url("001FICT00000001", "Account"), "Opportunity", False, "record_type_mismatch"),
    (ORIGIN + "/lightning/o/Opportunity/list?filterName=Recent", "Opportunity", False, "path_not_a_record_view"),
    (ORIGIN + "/lightning/r/Opportunity/006FICT00000001/view/../../../setup/home", "Opportunity", False, "path_not_a_record_view"),
    (ORIGIN + "/lightning/r/Opportunity/006FICT00000001/related/OpportunityLineItems/view", "Opportunity", False, "path_not_a_record_view"),
    (opp_url("001FICT00000001", "Opportunity"), "Opportunity", False, "id_prefix_mismatch"),
    (opp_url("006FICT00000001ZZZ"), "Opportunity", False, "id_checksum_mismatch"),
    ("/lightning/r/Opportunity/006FICT00000001/view", "Opportunity", False, "unparseable_url"),  # must be absolute
    ("", "Opportunity", False, "empty_href"),
]


@needs_node
@pytest.mark.parametrize("href,kind,ok,reason", URL_CASES)
def test_record_url_validation(href, kind, ok, reason):
    r = call("scope", "parseRecordUrl", href, ORIGIN, kind)
    assert r["ok"] is ok
    if ok:
        assert r["url"].startswith(ORIGIN + "/lightning/r/") and "?" not in r["url"] and "#" not in r["url"]
        assert r["id"] == canonical_id(r["id"][:15])
    else:
        assert r["reason"] == reason


@needs_node
def test_record_url_requires_a_valid_approved_origin():
    r = call("scope", "parseRecordUrl", opp_url("006FICT00000001", origin="https://evil.example.com"), "https://evil.example.com", "Opportunity")
    assert r["reason"] == "approved_origin_invalid"


@needs_node
def test_assert_navigable_blocks_unapproved_destinations():
    ok, off_origin, wrong_type = run_calls(
        ("scope", "assertNavigable", opp_url("001FICT00000001", "Account"), ORIGIN, "Account"),
        ("scope", "assertNavigable", "https://evil.example.com/lightning/r/Account/001FICT00000001/view", ORIGIN, "Account"),
        ("scope", "assertNavigable", opp_url("006FICT00000001"), ORIGIN, "Account"),
    )
    assert ok["value"] == ORIGIN + "/lightning/r/Account/001FICT00000001/view"
    assert off_origin["error"] == "Navigation blocked: origin_not_approved"
    assert wrong_type["error"] == "Navigation blocked: record_type_mismatch"


# ============================================================================ node unit tests: scope preflight
GOOD_SCOPE = make_scope()


@needs_node
@pytest.mark.parametrize("override,fragment", [
    ({"confirmedByUser": False}, "confirm"),
    ({"confirmedByUser": "yes"}, "confirm"),
    ({"listName": ""}, "listName"),
    ({"listName": "*"}, "listName"),
    ({"listName": "   "}, "listName"),
    ({"purpose": ""}, "purpose"),
    ({"organizationWide": True}, "organisation-wide"),
    ({"approvedOrigin": "https://evil.example.com"}, "approvedOrigin"),
    ({"maxOpportunities": 0}, "maxOpportunities"),
    ({"maxOpportunities": -5}, "maxOpportunities"),
    ({"maxOpportunities": 12.5}, "maxOpportunities"),
    ({"maxOpportunities": "50"}, "maxOpportunities"),
    ({"maxOpportunities": None}, "maxOpportunities"),
    ({"maxOpportunities": 10_000_000}, "maxOpportunities"),
    ({"maxAccounts": 0}, "maxAccounts"),
    ({"maxPages": 1000}, "maxPages"),
    ({"maxMinutes": 0}, "maxMinutes"),
])
def test_scope_preflight_rejects_unbounded_or_unapproved_scopes(override, fragment):
    r = call("scope", "validateScope", {**GOOD_SCOPE, **override})
    assert r["ok"] is False and r["scope"] is None
    assert any(fragment in e for e in r["errors"]), r["errors"]


@needs_node
def test_scope_preflight_has_no_defaults_and_accepts_an_explicit_bounded_scope():
    empty = call("scope", "validateScope", {})
    assert empty["ok"] is False and len(empty["errors"]) >= 7
    assert call("scope", "validateScope", None)["ok"] is False
    good = call("scope", "validateScope", {**GOOD_SCOPE, "listName": "  All Opportunities  "})
    assert good["ok"] is True and good["scope"]["listName"] == "All Opportunities"
    assert good["scope"]["maxOpportunities"] == 200


@needs_node
def test_extractor_refuses_to_run_without_a_valid_scope_or_on_the_wrong_origin():
    bad, wrong_origin = calls(
        ("extract", "extractOpportunityTable", {**GOOD_SCOPE, "confirmedByUser": False}, {}),
        ("extract", "extractOpportunityTable", GOOD_SCOPE, {"pageOrigin": "https://other-org.lightning.force.com"}),
    )
    assert bad["status"] == "scope_rejected" and bad["rows"] == [] and not bad["complete"]
    assert wrong_origin["status"] == "wrong_page_origin" and wrong_origin["rows"] == [] and not wrong_origin["complete"]


# ============================================================================ node unit tests: parsing
@needs_node
@pytest.mark.parametrize("text,amount,currency,issue", [
    ("CAD 1,234.50", 1234.5, "CAD", None),
    ("USD 90,000.00", 90000, "USD", None),
    ("EUR 1.234,56", 1234.56, "EUR", None),
    ("CA$2,000", 2000, "CAD", None),
    ("US$75", 75, "USD", None),
    ("€ 50,000", 50000, "EUR", None),
    ("$50,000.00", 50000, None, None),                 # a bare dollar sign is NOT assumed to be CAD
    ("¥ 1,000", 1000, None, None),
    ("CAD -500.00", -500, "CAD", None),
    ("(1,500.00)", -1500, None, None),
    ("CAD 0.00", 0, "CAD", None),
    ("1.2M", None, None, "abbreviated_amount"),
    ("n/a", None, None, "no_number"),
    ("", None, None, None),
])
def test_amount_parsing_never_guesses_currency(text, amount, currency, issue):
    r = call("extract", "parseAmount", text)
    assert (r["amount"], r["currency"], r["issue"]) == (amount, currency, issue)


@needs_node
@pytest.mark.parametrize("text,iso,ambiguous", [
    ("2027-03-31", "2027-03-31", False),
    ("3/31/2027", "2027-03-31", False),
    ("31/03/2027", "2027-03-31", False),
    ("5/5/2027", "2027-05-05", False),
    ("3/4/2027", None, True),                          # could be 3 April or 4 March: never guessed
    ("Feb 15, 2027", "2027-02-15", False),
    ("15 Feb 2027", "2027-02-15", False),
    ("2/30/2027", None, False),
    ("not a date", None, False),
    ("", None, False),
])
def test_date_parsing_does_not_guess_ambiguous_numeric_dates(text, iso, ambiguous):
    assert call("extract", "parseDisplayedDate", text) == {"iso": iso, "ambiguous": ambiguous}


@needs_node
def test_probability_and_count_and_page_parsing():
    assert [call("extract", "parseProbability", t) for t in ("60%", "60", "12.5 %", "0%", "150%", "abc", "")] == [60, 60, 12.5, 0, None, None, None]
    assert call("extract", "parseExpectedCount", "125 items") == {"count": 125, "lowerBound": False}
    assert call("extract", "parseExpectedCount", "50+ items • Sorted by Close Date") == {"count": 50, "lowerBound": True}
    assert call("extract", "parseExpectedCount", "1,250 items") == {"count": 1250, "lowerBound": False}
    assert call("extract", "parseExpectedCount", "Showing 26-50 of 125") == {"count": 125, "lowerBound": False}
    assert call("extract", "parseExpectedCount", "Page 2 of 5") is None          # a page count is not an item count
    assert call("extract", "parseExpectedCount", "") is None
    assert call("extract", "parsePageInfo", "Page 2 of 5") == {"current": 2, "total": 5}
    assert call("extract", "parsePageInfo", "125 items") is None


@needs_node
def test_header_mapping_handles_reordering_sort_text_and_duplicates():
    labels = ["Select all", "Sort by: Opportunity Name: Ascending", "Account", "Amount (converted)", "Opportunity Legacy Id", "Territory", "Account Name", "Stage"]
    r = call("extract", "mapHeaders", labels)
    assert r["columns"] == {"opportunity_name": 1, "account_name": 2, "amount_converted": 3, "legacy_id": 4, "stage": 7}
    assert r["duplicates"] == ["account_name"]
    assert call("extract", "normalizeHeader", "Sort by: Stage: Ascending") == "stage"


@needs_node
def test_list_name_matching_is_exact_per_label_token():
    assert call("extract", "matchesListName", "All Opportunities", "All Opportunities")
    assert call("extract", "matchesListName", "all  opportunities", "All Opportunities")
    assert call("extract", "matchesListName", "Opportunities | All Opportunities", "All Opportunities")
    assert not call("extract", "matchesListName", "All Opportunities (Archived)", "All Opportunities")
    assert not call("extract", "matchesListName", "Recently Viewed", "All Opportunities")
    assert not call("extract", "matchesListName", "", "All Opportunities")


# ============================================================================ node unit tests: records and completeness
CTX_COLUMNS = {"opportunity_name": 0, "account_name": 1, "legacy_id": 2, "stage": 3, "amount": 4}


def cell(text="", links=(), label="", truncated=False):
    return {"text": text, "label": label, "truncated": truncated, "links": [{"href": h, "recordId": rid} for h, rid in links]}


def build(cells, header_count=5):
    return call("extract", "buildRecord", {"cells": cells}, {"columns": CTX_COLUMNS, "headerCount": header_count, "approvedOrigin": ORIGIN})


@needs_node
def test_legacy_id_is_never_used_as_the_salesforce_record_id():
    rec = build([cell("Orphan Deal"), cell("Some Account", [(opp_url("001FICT00000001", "Account"), "")]),
                 cell("006FICT00000001"), cell("Qualify"), cell("CAD 10.00")])
    assert rec["opportunity_id"] is None and rec["legacy_id"] == "006FICT00000001"
    assert "no_opportunity_id" in rec["warnings"] and "missing_opportunity_link" in rec["warnings"]
    assert rec["account_id"] == canonical_id("001FICT00000001")


@needs_node
def test_legacy_id_that_differs_from_record_id_is_flagged_not_trusted():
    rec = build([cell("Deal", [(opp_url("006FICT00000001"), "")]), cell("Acct", [(opp_url("001FICT00000001", "Account"), "")]),
                 cell("006FICT00000002"), cell("Qualify"), cell("CAD 10.00")])
    assert rec["opportunity_id"] == canonical_id("006FICT00000001")
    assert rec["legacy_id"] == "006FICT00000002" and "legacy_id_differs_from_record_id" in rec["warnings"]


@needs_node
def test_row_with_unexpected_cell_count_is_not_guessed():
    rec = build([cell("Deal", [(opp_url("006FICT00000001"), "")]), cell("Acct")])      # 2 cells but 5 headers
    assert rec["opportunity_id"] is None and rec["name"] is None and "column_misalignment" in rec["warnings"]


@needs_node
def test_data_label_takes_precedence_over_column_position():
    rec = build([cell("Qualify", label="Stage"), cell("Deal", [(opp_url("006FICT00000001"), "")], label="Opportunity Name"),
                 cell("CAD 5.00", label="Amount"), cell("Acct", [(opp_url("001FICT00000001", "Account"), "")], label="Account Name")])
    assert (rec["name"], rec["stage"], rec["original_amount"], rec["account_name"]) == ("Deal", "Qualify", 5, "Acct")
    assert rec["opportunity_id"] == canonical_id("006FICT00000001")


@needs_node
def test_record_id_attribute_must_agree_with_the_href():
    rec = build([cell("Deal", [(opp_url("006FICT00000001"), "006FICT00000002")]), cell("Acct"), cell(), cell(), cell()])
    assert rec["opportunity_id"] is None
    assert rec["rejected_links"] == [{"field": "opportunity", "reason": "record_id_attribute_mismatch"}]


@needs_node
def test_collector_keeps_first_observation_counts_duplicates_and_reports_conflicts():
    base = {"opportunity_id": "A", "name": "n", "account_id": "x", "stage": "Qualify", "original_amount": 1,
            "original_currency": "CAD", "cad_amount": 1, "close_date": None, "owner": None}
    script = (
        "const E=require('./extension/opportunity_extract.js');const c=E.createCollector(2);"
        f"const a={json.dumps(base)};const b={json.dumps({**base, 'stage': 'Proposal'})};"
        "const r=[c.add(a,'a'),c.add(a,'a'),c.add(b,'b'),c.add({...a,opportunity_id:'B'},'x'),c.add({...a,opportunity_id:'C'},'y')];"
        "console.log(JSON.stringify({r,size:c.size,stats:c.stats}));"
    )
    res = json.loads(subprocess.run([NODE, "-e", script], capture_output=True, text=True, cwd=REPO, timeout=30).stdout)
    assert res["r"] == [True, False, False, True, False]            # new, duplicate, conflicting duplicate, new, over the 2-row cap
    assert res["size"] == 2 and res["stats"]["duplicates"] == 2 and res["stats"]["capped"] is True
    assert res["stats"]["conflicts"] == [{"opportunity_id": "A", "fields": ["stage"]}]


@needs_node
def test_accounts_are_grouped_by_record_id_not_by_display_name():
    recs = [
        {"opportunity_id": "o1", "account_id": "a1", "account_name": "Acme Sample Corp", "account_url": "u1"},
        {"opportunity_id": "o2", "account_id": "a2", "account_name": "Acme Sample Corp", "account_url": "u2"},
        {"opportunity_id": "o3", "account_id": "a1", "account_name": "Acme Sample Corp", "account_url": "u1"},
        {"opportunity_id": "o4", "account_id": None, "account_name": "Acme Sample Corp", "account_url": None},
    ]
    g = call("extract", "groupAccounts", recs)
    assert [a["account_id"] for a in g["accounts"]] == ["a1", "a2"]
    assert g["accounts"][0]["opportunity_ids"] == ["o1", "o3"] and g["rowsWithoutAccountId"] == 1


COMPLETENESS = [
    # description, input, status, complete, reason
    ("rows stopped growing, no evidence", {"uniqueRows": 50}, "unverified", False, "no_completeness_evidence"),
    ("initial 50 rows of '50+ items'", {"uniqueRows": 50, "expected": {"count": 50, "lowerBound": True}}, "partial", False, "count_is_lower_bound"),
    ("exact count reached", {"uniqueRows": 60, "expected": {"count": 60, "lowerBound": False}}, "complete_verified", True, "count_matches_displayed_total"),
    ("fewer than displayed total", {"uniqueRows": 59, "expected": {"count": 60, "lowerBound": False}}, "partial", False, "fewer_rows_than_expected"),
    ("more than displayed total", {"uniqueRows": 61, "expected": {"count": 60, "lowerBound": False}}, "unverified", False, "more_rows_than_expected"),
    ("scope limit overrides a matching count", {"uniqueRows": 60, "limitHit": "scope_limit_reached", "expected": {"count": 60, "lowerBound": False}}, "partial", False, "scope_limit_reached"),
    ("next page available", {"uniqueRows": 4, "pagination": {"present": True, "hasNext": True}}, "partial", False, "more_pages_available"),
    ("next control missing", {"uniqueRows": 4, "pagination": {"present": True, "hasNext": True, "nextControlMissing": True}}, "partial", False, "next_control_not_found"),
    ("next page beats a matching count", {"uniqueRows": 4, "expected": {"count": 4, "lowerBound": False}, "pagination": {"present": True, "hasNext": True}}, "partial", False, "more_pages_available"),
    ("last page reached", {"uniqueRows": 12, "pagination": {"present": True, "hasNext": False}}, "complete_verified", True, "last_page_reached"),
    ("still loading", {"uniqueRows": 4, "loading": True, "expected": {"count": 4, "lowerBound": False}}, "unverified", False, "still_loading"),
]


@needs_node
@pytest.mark.parametrize("desc,inp,status,complete,reason", COMPLETENESS, ids=[c[0] for c in COMPLETENESS])
def test_completeness_requires_positive_evidence(desc, inp, status, complete, reason):
    r = call("extract", "assessCompleteness", inp)
    assert (r["status"], r["complete"]) == (status, complete)
    assert reason in r["reasons"]


# ============================================================================ headless Chrome: fictional fixtures
_cache = {}


@pytest.fixture(scope="module")
def extract(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("extract")

    def run(name, scope=None, opts=None):
        key = (name, json.dumps(scope, sort_keys=True), json.dumps(opts, sort_keys=True))
        if key not in _cache:
            _cache[key] = run_fixture(name, tmp, scope, opts)
        return _cache[key]

    return run


def by_name(result):
    return {r["name"]: r for r in result["rows"]}


@needs_chrome
def test_basic_extraction_returns_opportunity_and_account_links_with_matching_ids(extract):
    r = extract("basic_all_opportunities.html")
    assert r["status"] == "complete_verified" and r["complete"] is True
    assert r["expected_count"] == {"count": 6, "lowerBound": False}
    rows = by_name(r)
    assert len(r["rows"]) == 6 and "Hidden Deal One" not in rows
    expected = {
        "Northwind Cloud Renewal": ("006FICT00000001", "001FICT00000001"),
        "Northwind Security Expansion": ("006FICT00000002", "001FICT00000001"),
        "Acme Platform Deal": ("006FICT00000003", "001FICT00000002"),
        "Acme Analytics Pilot": ("006FICT00000004", "001FICT00000003"),
        "Contoso Data Services": ("006FICT00000005", "001FICT00000004"),
        "Globex Edge Rollout": ("006FICT00000006", "001FICT00000005"),
    }
    for name, (oid, aid) in expected.items():
        row = rows[name]
        assert row["opportunity_id"] == canonical_id(oid) and row["account_id"] == canonical_id(aid), name
        assert row["opportunity_url"].startswith(f"{ORIGIN}/lightning/r/Opportunity/{oid}") and row["opportunity_url"].endswith("/view")
        assert row["account_url"].startswith(f"{ORIGIN}/lightning/r/Account/{aid}") and row["account_url"].endswith("/view")
    assert "User/005" not in json.dumps(r["rows"])                      # owner links are never recorded as record links


@needs_chrome
def test_basic_extraction_reads_displayed_fields_without_inventing_values(extract):
    rows = by_name(extract("basic_all_opportunities.html"))
    a = rows["Northwind Cloud Renewal"]
    assert (a["stage"], a["original_amount"], a["original_currency"], a["cad_amount"]) == ("Proposal", 250000, "CAD", 250000)
    assert (a["close_date"], a["owner"], a["next_step"], a["probability"]) == ("2027-03-31", "Avery Fictional", "Send quote", 60)
    assert a["legacy_id"] == "006FICT00000001" and a["warnings"] == []
    assert rows["Northwind Security Expansion"]["next_step"] is None                 # blank cell stays missing
    assert rows["Northwind Security Expansion"]["legacy_id"] == "LEG-0002"
    assert rows["Acme Platform Deal"]["close_date"] == "2027-09-30"
    assert "legacy_id_differs_from_record_id" in rows["Acme Platform Deal"]["warnings"]
    globex = rows["Globex Edge Rollout"]
    assert globex["close_date"] is None and "close_date_ambiguous" in globex["warnings"]  # 2/10/2027 is not guessed
    assert globex["original_amount"] == 0 and globex["probability"] == 0                  # displayed zero is kept, not treated as missing


@needs_chrome
def test_eighteen_character_hrefs_equal_their_fifteen_character_form(extract):
    rows = by_name(extract("basic_all_opportunities.html"))
    assert rows["Contoso Data Services"]["opportunity_id"] == "006FICT00000005YDA" == canonical_id("006FICT00000005")


@needs_chrome
def test_duplicate_rows_collapse_by_record_id_and_duplicate_account_names_stay_separate(extract):
    r = extract("basic_all_opportunities.html")
    ids = [x["opportunity_id"] for x in r["rows"]]
    assert len(ids) == len(set(ids)) == 6
    assert r["diagnostics"]["duplicates"] > 0 and r["diagnostics"]["conflicts"] == []
    acme = [a for a in r["accounts"] if a["account_names"] == ["Acme Sample Corp"]]
    assert sorted(a["account_id"] for a in acme) == sorted([canonical_id("001FICT00000002"), canonical_id("001FICT00000003")])
    assert len(r["accounts"]) == 5
    northwind = next(a for a in r["accounts"] if a["account_names"] == ["Northwind Demo Ltd"])
    assert len(northwind["opportunity_ids"]) == 2                                      # repeated account, one entry


@needs_chrome
def test_reordered_columns_keep_each_value_with_its_own_row_and_link(extract):
    r = extract("reordered_columns.html")
    assert r["table"]["column_map"] == {"close_date": 0, "account_name": 1, "stage": 2, "owner": 3, "amount": 5, "opportunity_name": 6, "next_step": 7}
    rows = by_name(r)
    f = rows["Fabrikam Network Refresh"]
    # The account hyperlink is the FIRST link in this row; the opportunity id must still come from the Opportunity Name cell.
    assert f["opportunity_id"] == canonical_id("006FICT00000011") and f["account_id"] == canonical_id("001FICT00000011")
    assert (f["close_date"], f["stage"], f["original_amount"], f["original_currency"], f["next_step"]) == ("2027-02-15", "Qualify", 90000, "USD", "Demo")
    assert "probability" not in r["table"]["column_map"] and all(x["probability"] is None for x in r["rows"])
    assert rows["Umbrella Storage Tier"]["close_date"] is None and "close_date_ambiguous" in rows["Umbrella Storage Tier"]["warnings"]
    assert rows["Umbrella Storage Tier"]["next_step"] is None


@needs_chrome
def test_missing_hyperlinks_and_truncated_values_are_flagged_not_invented(extract):
    r = extract("reordered_columns.html")
    rows = by_name(r)
    no_account_link = rows["Wayne Sensor Pilot"]
    assert no_account_link["opportunity_id"] == canonical_id("006FICT00000014")
    assert no_account_link["account_id"] is None and no_account_link["account_name"] == "Wayne Sample Industries"
    assert "missing_account_link" in no_account_link["warnings"]
    no_opp_link = rows["Stark Unlinked Opportunity"]
    assert no_opp_link["opportunity_id"] is None and "missing_opportunity_link" in no_opp_link["warnings"]
    assert no_opp_link["account_id"] == canonical_id("001FICT00000015")
    assert no_opp_link["original_amount"] is None and no_opp_link["original_currency"] is None
    # Account name truncated by the UI is restored from its title attribute; the opportunity name has none and is flagged.
    assert rows["Very long opportunity name that was cut off by the column wi…"]["warnings"] == ["truncated_opportunity_name"]
    assert any(x["account_name"] == "Initech Mock Systems International" for x in r["rows"])
    assert "rows_without_record_id" in r["reasons"] and r["diagnostics"]["unresolved_rows"] == 1


@needs_chrome
def test_multiple_currencies_use_only_explicit_displayed_values(extract):
    rows = by_name(extract("multi_currency.html"))
    assert (rows["Plain CAD Deal"]["original_currency"], rows["Plain CAD Deal"]["cad_amount"]) == ("CAD", 100000)
    usd = rows["USD Deal With Explicit CAD"]
    assert (usd["original_amount"], usd["original_currency"], usd["cad_amount"]) == (90000, "USD", 121500)
    eur = rows["EUR Deal Without Conversion"]
    assert (eur["original_amount"], eur["original_currency"], eur["cad_amount"]) == (50000, "EUR", None)
    bare = rows["Bare Dollar Sign Deal"]
    assert (bare["original_amount"], bare["original_currency"], bare["cad_amount"]) == (50000, None, None) and "currency_unknown" in bare["warnings"]
    gbp = rows["GBP Deal Converted To USD"]
    assert gbp["cad_amount"] is None and "converted_currency_not_cad" in gbp["warnings"]       # a non-CAD "converted" value is not a CAD equivalent


@needs_chrome
def test_data_label_cells_are_supported(extract):
    r = extract("multi_currency.html")
    assert len(r["rows"]) == 5 and all(x["opportunity_id"] and x["account_id"] for x in r["rows"])


@needs_chrome
def test_unapproved_and_malformed_links_are_rejected_and_never_recorded(extract):
    r = extract("unsafe_links.html")
    assert [x["opportunity_id"] for x in r["rows"] if x["opportunity_id"]] == [canonical_id("006FICT00000031")]
    reasons = {x["reason"] for x in r["diagnostics"]["rejected_links"]}
    assert {"origin_not_approved", "scheme_not_allowed", "record_type_mismatch", "path_not_a_record_view", "record_id_attribute_mismatch"} <= reasons
    dump = json.dumps(r)
    assert "evil.example.com" not in dump and "other-org" not in dump and "javascript:" not in dump
    assert all(x["opportunity_url"] is None for x in r["rows"] if not x["opportunity_id"])
    ambiguous = next(x for x in r["rows"] if x["name"] == "First Second")
    assert "ambiguous_opportunity_links" in ambiguous["warnings"] and ambiguous["opportunity_id"] is None
    assert r["diagnostics"]["unresolved_rows"] == 6 and "rows_without_record_id" in r["reasons"]


@needs_chrome
def test_hidden_previously_visited_tables_and_decoys_are_ignored(extract):
    r = extract("hidden_tables_trap.html")
    assert r["status"] == "complete_verified"
    assert sorted(x["name"] for x in r["rows"]) == ["Visible Deal A", "Visible Deal B", "Visible Deal C"]
    assert r["table"]["hidden_tables_ignored"] == 4          # display:none, aria-hidden, visibility:hidden, off-screen
    assert not any("Decoy" in x["name"] for x in r["rows"])


@needs_chrome
def test_table_is_selected_by_visible_list_name_not_by_size(extract):
    r = extract("hidden_tables_trap.html", scope=make_scope(listName="Pipeline Review"))
    assert r["status"] == "list_name_mismatch" and r["rows"] == [] and r["complete"] is False
    assert "All Opportunities" in r["table"]["seen_labels"]
    ambiguous = extract("ambiguous_tables.html")
    assert ambiguous["status"] == "ambiguous_table" and ambiguous["rows"] == [] and ambiguous["complete"] is False
    none = extract("no_table.html")
    assert none["status"] == "no_table" and none["rows"] == [] and none["complete"] is False


@needs_chrome
def test_empty_results_are_only_verified_with_an_explicit_empty_message(extract):
    with_table = extract("empty_list.html")
    assert (with_table["status"], with_table["complete"], with_table["rows"]) == ("empty_verified", True, [])
    without_table = extract("empty_no_table.html")
    assert (without_table["status"], without_table["complete"], without_table["rows"]) == ("empty_verified", True, [])
    unproven = extract("empty_unproven.html")
    assert (unproven["status"], unproven["complete"], unproven["rows"]) == ("unverified", False, [])


@needs_chrome
def test_stopping_discovery_of_new_rows_is_not_completeness(extract):
    r = extract("no_evidence.html")
    assert len(r["rows"]) == 5 and r["status"] == "unverified" and r["complete"] is False
    assert r["reasons"] == ["no_completeness_evidence"]


@needs_chrome
def test_first_fifty_rows_are_not_assumed_to_be_the_whole_list(extract):
    r = extract("first_fifty_only.html")
    assert len(r["rows"]) == 50 and r["status"] == "partial" and r["complete"] is False
    assert r["reasons"] == ["count_is_lower_bound"] and r["expected_count"] == {"count": 50, "lowerBound": True}


@needs_chrome
def test_fewer_rows_than_the_displayed_total_is_partial(extract):
    r = extract("short_count.html")
    assert len(r["rows"]) == 9 and r["status"] == "partial" and r["reasons"] == ["fewer_rows_than_expected"]


@needs_chrome
def test_virtual_scrolling_reads_every_row_even_though_only_a_window_is_rendered(extract):
    r = extract("virtual_scroll.html")
    names = sorted(x["name"] for x in r["rows"])
    assert names == [f"Virtual Opp {300 + i:08d}" for i in range(60)]
    assert r["status"] == "complete_verified" and r["expected_count"]["count"] == 60
    assert r["diagnostics"]["duplicates"] > 0 and len({x["opportunity_id"] for x in r["rows"]}) == 60


@needs_chrome
def test_lazy_loading_waits_for_more_rows_and_verifies_the_final_exact_count(extract):
    r = extract("lazy_loading.html")
    assert len(r["rows"]) == 80 and r["status"] == "complete_verified"
    assert r["expected_count"] == {"count": 80, "lowerBound": False}


@needs_chrome
def test_pagination_is_followed_page_by_page_until_the_last_page(extract):
    r = extract("pagination.html")
    assert len(r["rows"]) == 12 and r["pages"] == {"visited": 3, "has_next": False, "followed": True}
    assert r["status"] == "complete_verified" and r["reasons"] == ["last_page_reached"]
    assert r["rows"][0]["name"] == "Paged Opp 00000900" and r["rows"][-1]["name"] == "Paged Opp 00000911"


@needs_chrome
def test_incomplete_pagination_is_reported_as_partial(extract):
    not_followed = extract("pagination.html", opts={"followPagination": False})
    assert len(not_followed["rows"]) == 4 and not_followed["status"] == "partial" and "more_pages_available" in not_followed["reasons"]
    page_limit = extract("pagination.html", scope=make_scope(maxPages=2))
    assert len(page_limit["rows"]) == 8 and page_limit["status"] == "partial" and "page_limit_reached" in page_limit["reasons"]
    stalled = extract("pagination_stalled.html")
    assert len(stalled["rows"]) == 2 and stalled["status"] == "partial" and "pagination_stalled" in stalled["reasons"] and stalled["complete"] is False


@needs_chrome
def test_delayed_rendering_is_awaited_and_a_too_short_wait_fails_closed(extract):
    ok = extract("delayed_render.html")
    assert len(ok["rows"]) == 4 and ok["status"] == "complete_verified"
    short = extract("delayed_render.html", opts={"timing": {"settleMs": 60, "loadWaitMs": 300, "tableWaitMs": 300}})
    assert short["status"] in ("no_table", "timeout") and short["rows"] == [] and short["complete"] is False


@needs_chrome
def test_scope_bounds_are_enforced_during_extraction(extract):
    capped = extract("basic_all_opportunities.html", scope=make_scope(maxOpportunities=3))
    assert len(capped["rows"]) == 3 and capped["status"] == "partial" and "scope_limit_reached" in capped["reasons"]
    few_accounts = extract("basic_all_opportunities.html", scope=make_scope(maxAccounts=2))
    assert "account_limit_exceeded" in few_accounts["reasons"] and few_accounts["diagnostics"]["accounts_within_scope"] is False
    rejected = extract("basic_all_opportunities.html", scope=make_scope(confirmedByUser=False))
    assert rejected["status"] == "scope_rejected" and rejected["rows"] == []
    wrong_page = extract("basic_all_opportunities.html", opts={"pageOrigin": "https://other-org.lightning.force.com"})
    assert wrong_page["status"] == "wrong_page_origin" and wrong_page["rows"] == []


# ============================================================================ compatibility with existing Python models
def payload_for(extraction):
    return call("extract", "toPayload", extraction)


@needs_chrome
def test_payload_parses_with_the_existing_opportunity_models(extract):
    payload = payload_for(extract("basic_all_opportunities.html"))
    assert payload["schema_version"] == "3.0" and payload["opportunity_memberships"] == [] and "account_memberships" not in payload and payload["metadata"]["completion_status"] == "completed"
    opps, products, memberships, meta = parse_payload(payload)
    assert len(opps) == 6 and products == [] and memberships == [] and meta.completion_status == "completed"
    o = next(x for x in opps if x.name == "Acme Platform Deal")
    assert o.opportunity_id == canonical_id("006FICT00000003") and o.account_id == canonical_id("001FICT00000002")
    assert (o.stage, o.original_amount, o.original_currency, o.cad_amount) == ("Negotiation", 1200000.0, "CAD", 1200000.0)
    assert (o.close_date, o.owner, o.next_step, o.probability, o.legacy_id) == ("2027-09-30", "Avery Fictional", "Legal review", 75.0, "006FICT000000AA")
    assert o.raw_attributes["opportunity_url"].startswith(ORIGIN)


@needs_chrome
def test_extracted_opportunities_get_no_employee_association_until_opportunity_team_is_verified(extract):
    opps, *_ = parse_payload(payload_for(extract("basic_all_opportunities.html")))
    assert all(o.verification_status == MembershipVerificationStatus.UNVERIFIED and o.matched_employee_ids == [] for o in opps)
    assert filter_by_employee(opps, "emp_01") == []                  # owner / list membership never implies inclusion


@needs_chrome
def test_duplicate_payload_rows_are_deduplicated_by_existing_model_logic(extract):
    payload = payload_for(extract("basic_all_opportunities.html"))
    payload["opportunities"] = payload["opportunities"] + payload["opportunities"][:2]
    opps, *_ = parse_payload(payload)
    assert len(opps) == 6


@needs_chrome
def test_rows_without_a_record_id_are_not_sent_and_mark_the_payload_partial(extract):
    ex = extract("reordered_columns.html")
    payload = payload_for(ex)
    assert ex["complete"] is True                                    # table-level evidence is positive ...
    assert payload["metadata"]["completion_status"] == "partial"      # ... but one row cannot be identified
    diag = payload["metadata"]["diagnostics"]
    assert (diag["rows_read"], diag["rows_sent"], diag["rows_without_record_id"]) == (6, 5, 1)
    opps, *_ = parse_payload(payload)
    assert len(opps) == 5 and all(o.opportunity_id.startswith("006") for o in opps)
    assert not any(o.name == "Stark Unlinked Opportunity" for o in opps)


@needs_chrome
def test_incomplete_extractions_are_labelled_partial_in_the_payload(extract):
    for name, expected_reason in (("first_fifty_only.html", "count_is_lower_bound"), ("no_evidence.html", "no_completeness_evidence")):
        payload = payload_for(extract(name))
        assert payload["metadata"]["completion_status"] == "partial"
        assert expected_reason in payload["metadata"]["diagnostics"]["reasons"]
        _, _, _, meta = parse_payload(payload)
        assert meta.completion_status == "partial"


@needs_chrome
def test_unknown_or_unconverted_currencies_stay_excluded_in_the_existing_engine(extract):
    opps, *_ = parse_payload(payload_for(extract("multi_currency.html")))
    cad = {o.name: get_opportunity_cad_amount(o, AmountBasis.TOTAL) for o in opps}
    assert cad["Plain CAD Deal"] == 100000.0
    assert cad["USD Deal With Explicit CAD"] == 121500.0
    assert cad["EUR Deal Without Conversion"] is None
    assert cad["Bare Dollar Sign Deal"] is None                       # no currency shown -> never assumed CAD
    assert cad["GBP Deal Converted To USD"] is None
