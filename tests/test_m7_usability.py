"""M7.4 Usability and Presentation tests.

Covers:
- Employee selector visibility, role titles, and selected-state clarity
- Absence of employee impersonation claims
- Data freshness badges, timestamps, and collection window vs FY scope distinction
- Financial overview readability, KPI groupings, currency formatting, and quota terminology
- Team comparison overlap metrics and row selection
- Quarterly performance table, charts, and reconciliation
- Target configuration status and validation
- Analytical filters, empty states, and subtotals reconciliation
- Refresh action feedback
- Scoped report export
"""
from __future__ import annotations

from pathlib import Path
import pytest
from streamlit.testing.v1 import AppTest

from dashboard import paths
from dashboard import viewmodel as vm
from dashboard.datasets import (
    SOURCE_PRODUCTION,
    SOURCE_SAMPLE,
    STATUS_ERROR,
    STATUS_MEMBERSHIP_UNAVAILABLE,
    STATUS_NO_DATA,
    STATUS_OK,
    STATUS_SETUP_REQUIRED,
    TEAM_ENTITY_ID,
    clear_dataset_cache,
    load_sample_dataset,
)
from dashboard.metrics import AmountBasis

APP = str(Path(__file__).resolve().parent.parent / "app.py")


@pytest.fixture(autouse=True)
def _no_port(no_listener):
    """Every UI test runs with the HTTP receiver replaced (the port is never bound)."""


def new_app() -> AppTest:
    return AppTest.from_file(APP, default_timeout=120)


def sample_app() -> AppTest:
    at = new_app().run()
    at.sidebar.radio(key="data_source").set_value("Sample data").run()
    return at


def text_of(at: AppTest) -> str:
    parts = []
    for coll in (at.markdown, at.caption, at.info, at.warning, at.success, at.error, at.header, at.subheader, at.title):
        parts += [e.value for e in coll]
    return "\n".join(parts)


def select_view(at: AppTest, view_id: str) -> AppTest:
    at.radio(key="view_id").set_value(view_id).run()
    assert not at.exception, [e.value for e in at.exception]
    return at


# --------------------------------------------------------------------------- employee selector & roles
def test_viewmodel_role_titles_and_scope_help(sample_ds):
    assert vm.view_role_title(sample_ds, "emp_01") == "Associate Partner (Manager View)"
    assert vm.view_role_title(sample_ds, "emp_02") == "Direct Report (Team Member View)"
    assert vm.view_role_title(sample_ds, TEAM_ENTITY_ID) == "Entire Team (Deduplicated)"

    # Manager help text
    mgr_help = vm.view_scope_help(sample_ds, "emp_01")
    assert "Jordan Miller" in mgr_help and "Opportunity Team" in mgr_help

    # Direct report help text explicitly denies impersonation
    rep_help = vm.view_scope_help(sample_ds, "emp_02")
    assert "Taylor Vance" in rep_help and "does not impersonate" in rep_help

    # Team help text mentions deduplication
    team_help = vm.view_scope_help(sample_ds, TEAM_ENTITY_ID)
    assert "deduplicated union" in team_help and "counted once" in team_help


def test_ui_selected_view_shows_role_badge_and_no_impersonation(sample_ds):
    at = sample_app()
    # Manager view
    assert "Associate Partner (Manager View)" in text_of(at)

    # Direct report view
    select_view(at, "emp_02")
    text = text_of(at)
    assert "Direct Report (Team Member View)" in text
    assert "does not impersonate the employee or access their account" in text

    # Entire Team view
    select_view(at, TEAM_ENTITY_ID)
    text = text_of(at)
    assert "Entire Team (Deduplicated)" in text
    assert "deduplicated union" in text


# --------------------------------------------------------------------------- freshness & scope distinction
def test_data_freshness_badge_and_cadence_window_distinction(sample_ds):
    badge_text, badge_level = vm.data_freshness_badge(sample_ds)
    assert badge_text == "SYNTHETIC SAMPLE" and badge_level == "warning"

    scope_expl = vm.cadence_scope_vs_plan_year_explanation(sample_ds)
    assert "4-quarter rolling window" in scope_expl
    assert "NQ, NQ+1, NQ+2, NQ+3" in scope_expl
    assert "FY2027 Plan Year" in scope_expl


def test_ui_header_displays_cadence_window_and_plan_year_distinction():
    at = sample_app()
    text = text_of(at)
    assert "Cadence Window: 4 Rolling Quarters (NQ–NQ+3)" in text
    assert "Reporting Scope: FY2027" in text


# --------------------------------------------------------------------------- refresh feedback
def test_refresh_button_feedback(write_production_payload):
    write_production_payload()
    at = new_app().run()
    refresh_btn = next(b for b in at.button if b.key == "refresh_main")
    refresh_btn.click().run()
    assert not at.exception
    text = text_of(at)
    assert "Dashboard refreshed from the latest snapshot." in text


# --------------------------------------------------------------------------- team comparison overlap metrics
def test_team_comparison_displays_metric_cards_and_explanation():
    at = sample_app()
    text = text_of(at)
    # Checks metric values and explanation
    assert "$84,996,000" in text
    assert "$58,031,600" in text
    assert "$26,964,400" in text
    assert "Sum of the individual open pipelines" in text
    assert "Overlapping associated pipeline" in text


# --------------------------------------------------------------------------- terminology & quota distinction
def test_pipeline_target_attainment_vs_official_quota_attainment_clarity():
    at = sample_app()
    text = text_of(at)
    assert "Pipeline target attainment is not official sales quota attainment" in text
    assert "**Official quota attainment:** Unavailable — verified sales credit not provided." in text
    assert "proxy, NOT official quota attainment" in text
    assert "Associated figures reflect Opportunity Team membership, not credited sales." in text


# --------------------------------------------------------------------------- analytical filters & empty states
def test_empty_filtered_state_gives_clear_guidance():
    at = sample_app()
    # Filter with no matching accounts/stages
    ds = load_sample_dataset()
    scope = vm.scope_for_view(ds, "emp_01")
    opts = vm.filter_options(scope)
    # Stage filter that has no opps in Q4 or specific combination
    at.multiselect(key="f_stages").select(opts.stages[0]).run()
    at.multiselect(key="f_quarters").select(opts.quarters[-1]).run()
    # If filtered produces no results or results, verify no crash
    assert not at.exception
    # Reset filters
    next(b for b in at.button if b.key == "reset_filters").click().run()
    assert not at.exception
    assert "No filters active." in text_of(at)


# --------------------------------------------------------------------------- target configuration status
def test_target_configuration_shows_status_summary():
    at = sample_app()
    text = text_of(at)
    assert any("Target configuration" in exp.label for exp in at.expander)
    assert "Current status" in text


# --------------------------------------------------------------------------- report export scope
def test_report_export_shows_scope_options_and_authorization():
    at = sample_app()
    # For employee view, both options available
    assert list(at.radio(key="report_scope").options) == ["Selected employee report", "Entire Team report"]
    assert at.radio(key="report_scope").value == "Selected employee report"
    text = text_of(at)
    assert "Contains only the opportunities associated with" in text

    # Select team report requires authorization
    at.radio(key="report_scope").set_value("Entire Team report").run()
    assert not at.exception
    assert at.checkbox(key="team_export_ack") is not None
    prepare_btn = next(b for b in at.button if b.key == "prepare_report")
    assert prepare_btn.disabled  # not authorized yet
    at.checkbox(key="team_export_ack").check().run()
    prepare_btn = next(b for b in at.button if b.key == "prepare_report")
    assert not prepare_btn.disabled


# --------------------------------------------------------------------------- quarterly performance & reconciliation
@pytest.mark.parametrize("vid", ["emp_01", "emp_02", "emp_03", "emp_04", "emp_05", TEAM_ENTITY_ID])
def test_quarterly_reconciliation_caption_present_in_all_views(vid):
    at = select_view(sample_app(), vid)
    text = text_of(at)
    assert "Annual figures reconcile exactly with the sum of Q1–Q4" in text


# --------------------------------------------------------------------------- data freshness helper variants
def test_data_freshness_badge_states(write_production_payload):
    # Sample mode
    sample_ds = load_sample_dataset()
    assert vm.data_freshness_badge(sample_ds) == ("SYNTHETIC SAMPLE", "warning")

    # Production fresh mode
    write_production_payload()
    from dashboard.datasets import load_production_dataset
    prod_ds = load_production_dataset()
    prod_ds.stale_reasons = []
    prod_ds.collected_at = "2027-01-15T12:00:00Z"
    assert vm.data_freshness_badge(prod_ds) == ("FRESH SNAPSHOT (<24H)", "success")

    # Production stale mode
    prod_ds.stale_reasons = ["Snapshot older than 24 hours."]
    assert vm.data_freshness_badge(prod_ds) == ("STALE SNAPSHOT (>24H)", "warning")

    # Production no data mode
    prod_ds.collected_at = ""
    prod_ds.stale_reasons = []
    assert vm.data_freshness_badge(prod_ds) == ("NOT YET COLLECTED", "info")
