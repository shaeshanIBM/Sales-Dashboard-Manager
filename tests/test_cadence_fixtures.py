"""M5.3R: fictional local Cadence fixture coverage."""
from __future__ import annotations

import re

from cadence_fixture_builder import ORIGIN, OUT, catalogue
from extension_harness import NODE, CHROME_EXE, run_cadence_fixture

import pytest

needs_chrome = pytest.mark.skipif(not NODE or not CHROME_EXE, reason="node or Chrome/Chromium is unavailable")


REQUIRED = {
    "ISC homepage navigation": "cadence_isc_home",
    "simultaneous quarters": "cadence_filters_simultaneous",
    "multiple quarters with refreshed results": "cadence_multi_quarter_refresh",
    "exclusive quarters": "cadence_filters_exclusive",
    "incorrect filters": "cadence_filters_wrong",
    "unverified filters": "cadence_filters_unverified",
    "stale table": "cadence_stale_table",
    "grouping and duplicates": "cadence_grouping_and_duplicates",
    "different teams": "cadence_different_teams",
    "unrelated and unverified": "cadence_unrelated_unverified",
    "product failure": "cadence_product_failure",
    "partial quarter": "cadence_partial_quarter",
    "cancellation": "cadence_cancelled",
}


def test_generated_cadence_fixtures_are_current():
    built = catalogue()
    on_disk = {p.stem: p.read_text(encoding="utf-8") for p in OUT.glob("*.html")}
    assert set(on_disk) == set(built)
    for name, content in built.items():
        assert on_disk[name] == content, f"{name}.html is stale"


def test_all_cadence_scenarios_have_fixtures():
    names = set(catalogue())
    assert set(REQUIRED.values()) <= names


def test_cadence_fixtures_are_fictional_and_self_contained():
    for name, content in catalogue().items():
        hosts = set(re.findall(r"https?://([A-Za-z0-9.-]+)", content))
        assert hosts <= {"fictional-org.lightning.force.com"}
        assert "ibm.com" not in content.lower()
        assert not re.search(r"<script[^>]+src=", content)
        assert "<link" not in content
        assert ORIGIN in content


@needs_chrome
def test_fixture_finds_cadence_navigation_and_verified_filters(tmp_path):
    result = run_cadence_fixture("cadence_filters_simultaneous", tmp_path)
    assert result["link"]["ok"] is True
    assert result["verification"]["status"] == "verified"
    assert result["observed"]["quarters"] == ["NQ", "NQ+1", "NQ+2", "NQ+3"]


@needs_chrome
def test_multiple_quarter_fixture_refreshes_results_after_apply(tmp_path):
    result = run_cadence_fixture("cadence_multi_quarter_refresh", tmp_path, apply_filters=True)
    assert result["verification"]["status"] == "verified"
    assert result["observed"]["quarters"] == ["NQ", "NQ+1", "NQ+2", "NQ+3"]
    assert result["refreshCheck"] == {"refreshed": True, "stale": False, "reason": "table_signature_changed_or_initial_read"}


@needs_chrome
def test_fixture_rejects_wrong_filters(tmp_path):
    result = run_cadence_fixture("cadence_filters_wrong", tmp_path)
    assert result["verification"]["status"] == "mismatch"


@needs_chrome
def test_fixture_detects_unobserved_filters(tmp_path):
    result = run_cadence_fixture("cadence_filters_unverified", tmp_path)
    assert result["verification"]["status"] == "unverified"


@needs_chrome
def test_fixture_detects_stale_loading_table(tmp_path):
    result = run_cadence_fixture("cadence_stale_table", tmp_path)
    assert result["refreshed"]["reason"] == "table_still_loading"
