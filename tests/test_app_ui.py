"""Streamlit AppTest coverage of the manager dashboard.

AppTest drives the Streamlit script only. The standalone report's embedded JavaScript is NOT exercised here; it is
covered by tests/test_js_parity.py (node) and the headless-Chrome render tests in tests/test_report.py.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from dashboard import paths
from dashboard import viewmodel as vm
from dashboard.config import load_target_config
from dashboard.datasets import TEAM_ENTITY_ID, load_sample_dataset
from dashboard.metrics import AmountBasis

APP = str(Path(__file__).resolve().parent.parent / "app.py")
SIX = ["Jordan Miller — My View", "Taylor Vance", "Morgan Reed", "Sam Casey", "Riley Harper", "Entire Team"]
LABEL = {"emp_01": SIX[0], "emp_02": SIX[1], "emp_03": SIX[2], "emp_04": SIX[3], "emp_05": SIX[4], TEAM_ENTITY_ID: SIX[5]}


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


def kpi_html(at: AppTest) -> str:
    return "\n".join(m.value for m in at.markdown if "kpi" in m.value)


# --------------------------------------------------------------------------- sources, labels, defaults
def test_exactly_two_data_sources_and_default_is_production():
    at = new_app().run()
    radio = at.sidebar.radio(key="data_source")
    assert list(radio.options) == ["Browser extension", "Sample data"]
    assert radio.value == "Browser extension"


def test_sample_mode_has_persistent_sample_indicator_and_six_views():
    at = sample_app()
    assert not at.exception and at.title[0].value == "Sales Cloud Manager Dashboard"
    assert any("SAMPLE DATA" in w.value for w in at.warning)
    assert "SAMPLE DATA" in "\n".join(m.value for m in at.markdown)       # header badge
    sel = at.radio(key="view_id")
    assert list(sel.options) == SIX and len(sel.options) == 6
    assert sel.value == "emp_01"                                           # manager default
    for vid in LABEL:
        select_view(at, vid)
        assert any("SAMPLE DATA" in w.value for w in at.warning), vid     # indicator persists in every view


def test_selected_view_is_stated_in_header_and_banner():
    at = select_view(sample_app(), "emp_04")
    text = text_of(at)
    assert "Selected view: <b>Sam Casey</b>" in text
    assert "<b>View:</b> Sam Casey" in text and "FY2027" in text and "Sample data (synthetic)" in text
    assert "Partial collection" in text


# --------------------------------------------------------------------------- selection persistence
def test_selection_persists_across_reruns_and_other_widget_changes():
    at = select_view(sample_app(), "emp_03")
    at.run()
    assert at.radio(key="view_id").value == "emp_03"
    at.sidebar.radio(key="basis").set_value("Security only").run()
    assert at.radio(key="view_id").value == "emp_03"
    at.sidebar.radio(key="basis").set_value("Total opportunity").run()
    at.checkbox(key="cmp_desc").check().run()
    assert at.radio(key="view_id").value == "emp_03" and not at.exception


def test_switching_view_makes_no_extraction_or_network_call(monkeypatch):
    import socket
    calls = []
    real = socket.socket.connect
    monkeypatch.setattr(socket.socket, "connect", lambda s, *a, **k: calls.append(a) or real(s, *a, **k))
    at = sample_app()
    for vid in LABEL:
        select_view(at, vid)
    assert calls == []


# --------------------------------------------------------------------------- KPIs update per view
@pytest.mark.parametrize("vid,expected", [
    ("emp_01", ["$24,760,720", "$18,807,720", "$0", "$10,000,000", "247.6%"]),
    ("emp_02", ["$15,365,280", "$13,091,280", "$3,604,150", "$8,000,000"]),
    ("emp_03", ["$20,524,000", "$10,717,000", "$10,054,450"]),
    ("emp_04", ["$13,284,000", "$9,029,000", "$3,981,150"]),
    ("emp_05", ["$11,062,000", "$7,903,000", "$4,994,150", "Not configured"]),
    (TEAM_ENTITY_ID, ["$58,031,600", "$43,693,600", "$18,613,600", "$40,000,000", "145.1%"]),
])
def test_kpi_cards_show_selected_views_validated_figures(vid, expected):
    at = select_view(sample_app(), vid)
    html = kpi_html(at)
    for token in expected:
        assert token in html, (vid, token)
    assert "CAD" in html and "FY2027" in html


def test_kpi_values_differ_between_views():
    at = sample_app()
    seen = set()
    for vid in LABEL:
        select_view(at, vid)
        seen.add(kpi_html(at))
    assert len(seen) == 6


def test_security_basis_changes_amounts_consistently():
    at = sample_app()
    at.sidebar.radio(key="basis").set_value("Security only").run()
    assert not at.exception
    ds = load_sample_dataset()
    m = vm.annual_metrics(ds, "emp_01", AmountBasis.SECURITY)
    assert vm.fmt_cad(m.open_pipeline) in kpi_html(at)
    assert vm.fmt_cad(m.open_pipeline) != vm.fmt_cad(vm.annual_metrics(ds, "emp_01", AmountBasis.TOTAL).open_pipeline)
    assert "Security-only" in kpi_html(at)


def test_official_quota_unavailable_and_proxy_labelled_in_ui():
    at = sample_app()
    text = text_of(at)
    assert "Unavailable — verified sales credit not provided." in text
    assert "NOT official quota attainment" in text
    assert "Pipeline target attainment is not official sales quota attainment" in text


def test_entire_team_shows_deduplication_explanation():
    at = select_view(sample_app(), TEAM_ENTITY_ID)
    text = text_of(at)
    assert "$84,996,000" in text and "$58,031,600" in text and "$26,964,400" in text
    assert "deduplicated union" in text


def test_quarterly_table_matches_engine_for_team():
    at = select_view(sample_app(), TEAM_ENTITY_ID)
    frames = {d.value.iloc[-1]["Period"] if "Period" in d.value else None: d.value for d in at.dataframe}
    q = frames["FY2027"]
    assert list(q["Period"]) == ["Q1 2027", "Q2 2027", "Q3 2027", "Q4 2027", "FY2027"]
    assert list(q["Open pipeline"][:4]) == ["$15,173,000", "$20,723,600", "$14,332,000", "$7,803,000"]
    assert q["Open pipeline"].iloc[4] == "$58,031,600"


def test_comparison_table_has_six_rows_with_na_for_missing_target():
    at = sample_app()
    cmp = next(d.value for d in at.dataframe if "Official quota attainment" in d.value.columns)
    assert len(cmp) == 6
    assert cmp["Employee"].iloc[-1].startswith("Entire Team")
    riley = cmp[cmp["Employee"] == "Riley Harper"].iloc[0]
    assert riley["Pipeline target"] == "N/A" and riley["Pipeline attainment"] == "N/A"
    assert set(cmp["Official quota attainment"]) == {"Unavailable"}


# --------------------------------------------------------------------------- filters
def test_filter_options_follow_the_selected_employee():
    at = sample_app()
    owners_manager = list(at.multiselect(key="f_owners").options)
    select_view(at, "emp_05")
    accounts_riley = list(at.multiselect(key="f_accounts").options)
    ds = load_sample_dataset()
    assert accounts_riley == [label for _, label in vm.filter_options(vm.scope_for_view(ds, "emp_05")).accounts]
    select_view(at, "emp_01")
    assert list(at.multiselect(key="f_owners").options) == owners_manager


def test_filter_applies_to_table_and_reset_restores_everything():
    at = sample_app()
    ds = load_sample_dataset()
    scope = vm.scope_for_view(ds, "emp_01")
    opts = vm.filter_options(scope)
    at.multiselect(key="f_stages").select("Proposal").run()
    expected = vm.apply_filters(scope, vm.AnalyticalFilters(stages=("Proposal",)))
    assert 0 < len(expected) < len(scope)
    assert any(f"Subtotal ({len(expected)} opportunit" in m.value for m in at.markdown)
    assert "Stage: Proposal" in text_of(at)
    at.multiselect(key="f_owners").select(opts.owners[0]).run()
    assert "Owner: " + opts.owners[0] in text_of(at)
    # Annual KPI cards are plan-year performance and must not change with analytical filters.
    assert "$24,760,720" in kpi_html(at)
    next(b for b in at.button if b.key == "reset_filters").click().run()
    assert not at.exception
    assert list(at.multiselect(key="f_stages").value) == [] and list(at.multiselect(key="f_owners").value) == []
    assert any(f"Subtotal ({len(scope)} opportunit" in m.value for m in at.markdown)
    assert "No filters active." in text_of(at)


def test_incompatible_selection_is_removed_when_switching_view():
    at = sample_app()
    ds = load_sample_dataset()
    only_in_manager = [k for k, _ in vm.filter_options(vm.scope_for_view(ds, "emp_01")).accounts
                       if k not in {k2 for k2, _ in vm.filter_options(vm.scope_for_view(ds, "emp_05")).accounts}]
    assert only_in_manager
    at.multiselect(key="f_accounts").select(only_in_manager[0]).run()
    select_view(at, "emp_05")
    assert only_in_manager[0] not in at.multiselect(key="f_accounts").value


def test_owner_filter_does_not_change_membership():
    """Owner is an analytical filter inside the employee's Opportunity Team scope; it never widens it."""
    at = select_view(sample_app(), "emp_02")
    ds = load_sample_dataset()
    scope = vm.scope_for_view(ds, "emp_02")
    owners = vm.filter_options(scope).owners
    assert list(at.multiselect(key="f_owners").options) == owners
    all_owners = {o.owner for o in ds.opportunities}
    assert len(all_owners) >= len(owners)
    at.multiselect(key="f_owners").select(owners[0]).run()
    expected = vm.apply_filters(scope, vm.AnalyticalFilters(owners=(owners[0],)))
    assert any(f"Subtotal ({len(expected)} opportunit" in m.value for m in at.markdown)
    assert all(o in scope for o in expected)


# --------------------------------------------------------------------------- empty and unavailable states
def test_production_without_employee_config_shows_setup_message_not_crash():
    at = new_app().run()
    assert not at.exception
    text = text_of(at)
    assert "Setup required" in text and "employees.example.json" in text
    assert not any("SAMPLE DATA" in w.value for w in at.warning)
    assert len(at.radio) == 2                                                # data source + amount basis only; no employee selector
    assert "$" not in kpi_html(at)


def test_clear_local_sales_data_requires_confirmation_and_preserves_configuration(write_production_employees):
    write_production_employees()
    paths.production_payload_file().write_text(json.dumps({"schema_version": "1.0", "opportunities": []}))
    paths.production_payload_file().with_suffix(".csv").write_text("legacy export")
    paths.production_targets_file().write_text(json.dumps({"years": {}}))
    paths.production_classification_file().write_text(json.dumps({}))
    employee_config = paths.production_employees_file().read_bytes()
    at = new_app().run()
    clear_button = next(button for button in at.sidebar.button if button.key == "clear_local_sales_data")
    assert clear_button.disabled
    at.sidebar.checkbox(key="confirm_clear_sales_data").check().run()
    next(button for button in at.sidebar.button if button.key == "clear_local_sales_data").click().run()
    assert not paths.production_payload_file().exists()
    assert not paths.production_payload_file().with_suffix(".csv").exists()
    assert paths.production_employees_file().read_bytes() == employee_config
    assert paths.production_targets_file().exists()
    assert paths.production_classification_file().exists()


def test_production_empty_state_shows_selector_waiting_message_and_no_values(write_production_employees):
    write_production_employees()
    at = new_app().run()
    assert not at.exception
    assert list(at.radio(key="view_id").options) == SIX         # configured selector, names from local config
    text = text_of(at)
    assert "Waiting for browser extension data" in text and "No production data received" in text
    assert "Milestone 5" in text
    html = kpi_html(at)
    assert "Unavailable" in html and "$" not in html                     # no fictional or zero values
    assert not any("SAMPLE DATA" in w.value for w in at.warning)
    assert "Official quota attainment" in text and "Unavailable — verified sales credit not provided." in text


def test_production_mode_never_substitutes_sample_data(write_production_employees):
    write_production_employees()
    at = new_app().run()
    assert "58,031,600" not in text_of(at) + kpi_html(at)
    assert not paths.production_payload_file().exists()


def test_legacy_payload_shows_membership_unavailable(write_production_employees):
    base = write_production_employees()
    legacy = {"opportunities": [{"Opportunity Legacy Id": "006_L1", "Opportunity Name": "Legacy Deal", "Account Name": "Acme",
                                 "Amount": "100000", "Opportunity Owner": base.employees[1].display_name}],
              "products": []}
    paths.production_payload_file().write_text(json.dumps(legacy))
    at = new_app().run()
    assert not at.exception
    text = text_of(at)
    assert "membership information is unavailable" in text.lower()
    assert "none are shown in any employee view" in text
    assert "Legacy Deal" not in text and "$100,000" not in kpi_html(at)


def test_production_payload_renders_with_isolated_targets(write_production_payload):
    write_production_payload()
    at = new_app().run()
    assert not at.exception
    assert not any("SAMPLE DATA" in w.value for w in at.warning)
    select_view(at, TEAM_ENTITY_ID)
    html = kpi_html(at)
    assert "$58,031,600" in html and "Not configured" in html          # production has no targets until configured
    assert "$40,000,000" not in html                                  # the sample team target never leaks into production


# --------------------------------------------------------------------------- target configuration
def test_target_save_requires_explicit_action_and_isolated_to_sample_file(tmp_path):
    prod_before = paths.production_targets_file().exists()
    at = sample_app()
    at.selectbox(key="tgt_entity").set_value("emp_01").run()
    at.number_input(key="tgt_sample_emp_01_2027_pipe").set_value(20_000_000.0)   # form fields commit only on submit
    assert not paths.sample_targets_file().exists()                    # editing a field alone saves nothing
    next(b for b in at.button if b.label == "Save targets").click().run()
    assert not at.exception
    assert any("Targets saved for Jordan Miller" in s.value for s in at.success)
    saved = load_target_config(paths.sample_targets_file(), year=2027)
    assert saved["emp_01"].annual_pipeline_target == 20_000_000
    assert saved[TEAM_ENTITY_ID].annual_pipeline_target == 40_000_000   # independent team target preserved, not re-summed
    assert saved["emp_02"].annual_pipeline_target == 8_000_000          # other employees untouched
    assert paths.production_targets_file().exists() == prod_before      # real targets file never created/modified
    assert "123.8%" in kpi_html(at)                                      # 24,760,720 / 20,000,000


def test_target_validation_errors_block_saving():
    at = sample_app()
    at.selectbox(key="tgt_entity").set_value("emp_05").run()
    at.number_input(key="tgt_sample_emp_05_2027_pipe").set_value(0.0)
    next(b for b in at.button if b.label == "Save targets").click().run()
    assert any("zero is not accepted" in e.value for e in at.error)
    assert not paths.sample_targets_file().exists()


def test_reset_sample_restores_baseline():
    at = sample_app()
    at.selectbox(key="tgt_entity").set_value("emp_01").run()
    at.number_input(key="tgt_sample_emp_01_2027_pipe").set_value(20_000_000.0)
    next(b for b in at.button if b.label == "Save targets").click().run()
    assert paths.sample_targets_file().exists()
    next(b for b in at.sidebar.button if "Reset sample data" in b.label).click().run()
    assert not paths.sample_targets_file().exists()
    assert "$10,000,000" in kpi_html(at)


def test_changing_sample_classification_updates_security_metrics():
    at = sample_app()
    at.sidebar.radio(key="basis").set_value("Security only").run()
    before = kpi_html(at)
    from dashboard.classification import Classification, save_classification
    save_classification(paths.sample_classification_file(), Classification())      # nothing classified => Security is $0 / flagged
    at.run()
    assert not at.exception
    assert kpi_html(at) != before
    assert paths.production_classification_file().exists() is False


# --------------------------------------------------------------------------- report export in the UI
def test_employee_report_flow_prepares_scoped_html():
    at = select_view(sample_app(), "emp_02")
    assert at.radio(key="report_scope").value == "Selected employee report"
    next(b for b in at.button if b.key == "prepare_report").click().run()
    rep = at.session_state["report"]
    assert rep["name"] == "SAMPLE_sales_report_taylor_vance_2027.html"
    assert "Taylor Vance" in rep["html"] and "Jordan Miller\"" not in rep["html"].split("const DATA")[1].split(";\n")[0].replace('"o":"Jordan Miller"', "")
    assert "team_entire" not in rep["html"].split("const DATA")[1].split(";\n")[0]


def test_team_report_requires_confirmation_and_shows_warning():
    at = select_view(sample_app(), "emp_02")
    at.radio(key="report_scope").set_value("Entire Team report").run()
    assert any("Confidentiality warning" in w.value for w in at.warning)
    prepare = next(b for b in at.button if b.key == "prepare_report")
    assert prepare.disabled
    at.checkbox(key="team_export_ack").check().run()
    prepare = next(b for b in at.button if b.key == "prepare_report")
    assert not prepare.disabled
    prepare.click().run()
    rep = at.session_state["report"]
    assert rep["name"] == "SAMPLE_sales_report_team_2027.html" and "CONFIDENTIAL" in rep["html"]


def test_stale_report_is_not_offered_after_selection_changes():
    at = select_view(sample_app(), "emp_02")
    next(b for b in at.button if b.key == "prepare_report").click().run()
    select_view(at, "emp_03")
    assert "The selection changed since the last report was prepared" in text_of(at)


# --------------------------------------------------------------------------- data quality and empty views
def test_data_quality_section_lists_required_diagnostics():
    at = sample_app()
    frames = [d.value for d in at.dataframe if "Diagnostic" in d.value.columns]
    assert len(frames) == 2                                             # collection level + selected view
    labels = list(frames[0]["Diagnostic"])
    for needed in ("Unverified memberships (opportunities)", "Unknown stages", "Unconverted currencies",
                   "Product extraction failures", "Missing target configurations"):
        assert needed in labels
    counts = dict(zip(frames[0]["Diagnostic"], frames[0]["Count"]))
    assert counts["Unknown stages"] == 5 and counts["Unconverted currencies"] == 7 and counts["Missing target configurations"] == 1


def test_export_and_page_do_not_expose_secrets():
    at = sample_app()
    assert "SF_ACCESS_TOKEN" not in text_of(at)
