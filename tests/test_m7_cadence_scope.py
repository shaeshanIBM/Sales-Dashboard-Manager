"""M7.1 regression and edge cases: Cadence scope, quarter coverage and fiscal-year boundaries.

Deterministic, fictional data only. The requested scope is IBM Cons Market = CAN BU, Offering Market =
Cybersecurity and the relative quarters NQ, NQ+1, NQ+2, NQ+3. A relative quarter is never mapped to a
calendar quarter unless the UI displayed the actual period.
"""
from __future__ import annotations

import copy
import uuid

import pytest

from m7_support import A, B, C, EMPLOYEES, QUARTERS, STAMP, by_id, matcher, opp_row, parse, payload, scope_block, team_row
from test_receiver import make_payload
from dashboard import paths, receiver
from dashboard import viewmodel as vm
from dashboard.association import filter_entire_team
from dashboard.config import load_employee_config, parse_payload
from dashboard.datasets import (
    DashboardDataset,
    STATUS_ERROR,
    STATUS_OK,
    TEAM_ENTITY_ID,
    load_production_dataset,
)
from dashboard.metrics import AmountBasis, calculate_data_quality, calculate_team_metrics
from dashboard.models import (
    CadenceCollectionScope,
    MembershipVerificationStatus as MV,
    QuarterPeriod,
    ScopeVerificationStatus as SV,
    normalize_relative_quarter,
    relative_quarter_offset,
)

TOTAL = AmountBasis.TOTAL
IDS = [e.employee_id for e in EMPLOYEES]


def _dataset(opps, meta, *, plan_year=2027):
    return DashboardDataset(source="production", status=STATUS_OK, employees=[A, B, C], opportunities=opps,
                            metadata=meta, plan_year=plan_year)


def _scope(**kw) -> CadenceCollectionScope:
    return CadenceCollectionScope.from_dict(scope_block(**kw))


def _team_open(opps, year=2027):
    return calculate_team_metrics(opps, None, IDS, plan_year=year, basis=TOTAL).open_pipeline


def _member(oid):
    return team_row(oid, names=["Alex Alpha"])


# --------------------------------------------------------------------------- the four relative quarters
def test_relative_quarter_labels_normalise_and_unrecognised_labels_are_never_guessed():
    assert [normalize_relative_quarter(x) for x in ("NQ", "nq", " NQ + 1 ", "NQ+2", "nq+03")] == ["NQ", "NQ", "NQ+1", "NQ+2", "NQ+3"]
    for bad in ("Q1", "FY27 Q1", "NQ-1", "NQ+", "NQ++1", "", None, 3, "next quarter"):
        assert normalize_relative_quarter(bad) is None
    assert [relative_quarter_offset(q) for q in QUARTERS] == [0, 1, 2, 3] and relative_quarter_offset("Q4") is None


def test_all_four_quarters_observed_verify_the_requested_scope():
    sc = _scope()
    assert sc.verification_status == SV.VERIFIED and sc.unobserved_filters == []
    assert sc.requested_relative_quarters == QUARTERS


def test_observed_quarter_order_and_spelling_do_not_matter_but_the_set_does():
    assert _scope(quarters=["nq+3", "NQ", "NQ + 2", "NQ+1"]).verification_status == SV.VERIFIED
    assert _scope(quarters=["NQ", "NQ+1", "NQ+2"]).verification_status == SV.MISMATCH                      # one missing
    assert _scope(quarters=["NQ", "NQ+1", "NQ+2", "NQ+3", "NQ+4"]).verification_status == SV.MISMATCH      # one extra
    assert _scope(quarters=["NQ", "NQ+1", "NQ+2", "NQ+2"]).verification_status == SV.MISMATCH              # duplicate, one missing
    assert _scope(quarters=["NQ", "NQ+1", "NQ+2", "NQ+3", "NQ+3"]).verification_status == SV.MISMATCH      # duplicate selection
    assert _scope(quarters=["NQ", "NQ+1", "NQ+2", "Q4 FY27"]).verification_status == SV.MISMATCH          # unrecognised label


def test_each_quarter_contributes_its_opportunities_and_the_window_is_not_a_calendar_quarter():
    rows = [opp_row(f"O{i}", 100_000.0 * (i + 1), periods=[q], close="2027-03-01") for i, q in enumerate(QUARTERS)]
    opps, *_, meta = parse(rows, [_member(f"O{i}") for i in range(4)], scope=scope_block())
    assert {o.opportunity_id: o.collection_periods for o in opps} == {f"O{i}": [q] for i, q in enumerate(QUARTERS)}
    # All four close in calendar Q1 2027: the relative window label has no bearing on the close-date bucket.
    assert _team_open(opps) == 1_000_000.0
    m = calculate_team_metrics(opps, None, IDS, plan_year=2027, basis=TOTAL)
    assert m.quarterly["Q1"].open_pipeline == 1_000_000.0 and m.quarterly["Q2"].open_pipeline == 0.0
    assert meta.cadence_scope.verification_status == SV.VERIFIED


def test_requested_quarters_must_be_valid_relative_labels():
    with pytest.raises(ValueError, match="Invalid requested relative quarters"):
        CadenceCollectionScope(requested_relative_quarters=["NQ", "Q2"])
    with pytest.raises(ValueError, match="Invalid relative quarter label"):
        QuarterPeriod("Q2")


# --------------------------------------------------------------------------- duplicates across quarter snapshots
def test_opportunity_repeated_in_every_quarter_snapshot_counts_once_with_all_periods():
    rows = [opp_row("O1", 250_000.0, periods=[q]) for q in QUARTERS]
    opps, *_ = parse(rows, [_member("O1")], scope=scope_block())
    assert len(opps) == 1 and opps[0].collection_periods == QUARTERS and not opps[0].conflicts
    assert _team_open(opps) == 250_000.0 and len(filter_entire_team(opps, IDS)) == 1


def test_collection_period_order_is_normalised_deterministically():
    rows = [opp_row("O1", periods=["NQ+3"]), opp_row("O1", periods=["NQ"]), opp_row("O1", periods=["NQ+2", "NQ+1"])]
    opps, *_ = parse(rows, [_member("O1")])
    assert opps[0].collection_periods == ["NQ", "NQ+1", "NQ+2", "NQ+3"]


def test_a_snapshot_repeating_the_same_period_does_not_duplicate_the_period_or_the_amount():
    opps, *_ = parse([opp_row("O1", 90_000.0), opp_row("O1", 90_000.0)], [_member("O1")])
    assert len(opps) == 1 and opps[0].collection_periods == ["NQ"] and _team_open(opps) == 90_000.0


def test_duplicate_snapshots_with_a_conflicting_amount_are_flagged_and_never_summed():
    opps, *_ = parse([opp_row("O1", 100_000.0, periods=["NQ"]), opp_row("O1", 175_000.0, periods=["NQ+1"])], [_member("O1")])
    o = opps[0]
    assert len(opps) == 1 and o.conflicts and "amount" in o.conflicts[0].lower()
    assert _team_open(opps) == 100_000.0                    # first record is kept; 275,000 is never produced
    dq = calculate_data_quality(opps, employees=EMPLOYEES)
    assert dq.conflicting_duplicate_records == 1 and dq.collection_completeness == "partial"


def test_duplicate_snapshots_with_a_conflicting_account_are_flagged():
    opps, *_ = parse([opp_row("O1", account="001_A", periods=["NQ"]), opp_row("O1", account="001_B", periods=["NQ+1"])], [_member("O1")])
    assert opps[0].conflicts and "account" in opps[0].conflicts[0].lower()
    assert calculate_data_quality(opps, employees=EMPLOYEES).conflicting_duplicate_records == 1


def test_duplicate_snapshots_do_not_double_product_lines():
    from m7_support import product_row
    rows = [opp_row("O1", periods=["NQ"], product_extraction_status="extracted"),
            opp_row("O1", periods=["NQ+1"], product_extraction_status="extracted")]
    opps, products, *_ = parse(rows, [_member("O1")], [product_row("O1", "Fictional Product", 100_000.0)])
    assert len(opps) == 1 and len(opps[0].products) == 1 and len(products) == 1


# --------------------------------------------------------------------------- missing / contradictory scope metadata
def test_payload_without_scope_metadata_is_never_reported_as_a_complete_collection():
    opps, *_, meta = parse([opp_row("O1")], [_member("O1")])         # no cadence_scope block at all
    assert meta.cadence_scope is None
    ds = _dataset(opps, meta)
    status = vm.collection_status(ds)
    assert status.code == "partial" and status.totals_are_partial and not status.is_complete
    assert "scope" in status.detail.lower()
    assert "must not be treated as a complete annual dataset" in vm.scope_kind_text(ds)
    assert vm.scope_rows(ds) == [("Dataset type", vm.scope_kind_text(ds)), ("Source", "Not reported")]


def test_empty_observed_filters_are_unverified_and_prevent_a_complete_collection():
    opps, *_, meta = parse([opp_row("O1")], [_member("O1")], scope=scope_block(market=None, offering=None, quarters="omit"))
    sc = meta.cadence_scope
    assert sc.verification_status == SV.UNVERIFIED
    assert sc.unobserved_filters == ["IBM Cons Market", "Offering Market", "Quarter periods"]
    status = vm.collection_status(_dataset(opps, meta))
    assert status.code == "partial" and "unverified" in status.detail


@pytest.mark.parametrize("kwargs, expected, missing", [
    ({"market": None}, SV.PARTIALLY_VERIFIED, ["IBM Cons Market"]),
    ({"offering": None}, SV.PARTIALLY_VERIFIED, ["Offering Market"]),
    ({"quarters": "omit"}, SV.PARTIALLY_VERIFIED, ["Quarter periods"]),
    ({"market": "", "offering": ""}, SV.PARTIALLY_VERIFIED, ["IBM Cons Market", "Offering Market"]),
    ({"quarters": []}, SV.PARTIALLY_VERIFIED, ["Quarter periods"]),
])
def test_a_filter_that_was_not_observed_is_not_assumed_applied(kwargs, expected, missing):
    sc = _scope(**kwargs)
    assert sc.verification_status == expected and sc.unobserved_filters == missing
    opps, *_, meta = parse([opp_row("O1")], [_member("O1")], scope=scope_block(**kwargs))
    assert vm.collection_status(_dataset(opps, meta)).code == "partial"


def test_a_claimed_scope_verification_status_in_the_payload_is_ignored_and_rederived():
    block = scope_block(market="US BU", scope_verification_status="verified")
    sc = CadenceCollectionScope.from_dict(block)
    assert sc.verification_status == SV.MISMATCH
    assert sc.to_dict()["scope_verification_status"] == "mismatch"


def test_claimed_complete_collection_cannot_override_unverified_filters():
    opps, *_, meta = parse([opp_row("O1")], [_member("O1")], scope=scope_block(completeness="complete", quarters=["NQ"]))
    assert meta.cadence_scope.completeness_status == "complete" and meta.cadence_scope.verification_status == SV.MISMATCH
    status = vm.collection_status(_dataset(opps, meta))
    assert status.code == "partial" and "mismatch" in status.detail


@pytest.mark.parametrize("completeness, expected_code", [("partial", "partial"), ("unverified", "partial"), ("failed", "partial"), ("", "partial")])
def test_verified_filters_with_an_incomplete_collection_remain_partial(completeness, expected_code):
    opps, *_, meta = parse([opp_row("O1")], [_member("O1")], scope=scope_block(completeness=completeness))
    assert meta.cadence_scope.verification_status == SV.VERIFIED
    status = vm.collection_status(_dataset(opps, meta))
    assert status.code == expected_code and "completeness" in status.detail


def test_completed_payload_with_a_verified_complete_scope_is_a_complete_collection():
    opps, *_, meta = parse([opp_row("O1")], [_member("O1")], scope=scope_block())
    assert vm.collection_status(_dataset(opps, meta)).code == "complete"


@pytest.mark.parametrize("completion, code", [("partial", "partial"), ("stopped", "failed"), ("failed", "failed")])
def test_metadata_completion_status_overrides_an_otherwise_clean_scope(completion, code):
    opps, *_, meta = parse([opp_row("O1")], [_member("O1")], scope=scope_block(), completion=completion)
    status = vm.collection_status(_dataset(opps, meta))
    assert status.code == code and status.totals_are_partial


def test_malformed_scope_blocks_are_rejected_not_silently_accepted():
    for bad in ("CAN BU", ["NQ"], 7):
        with pytest.raises(ValueError, match="cadence_scope must be an object"):
            CadenceCollectionScope.from_dict(bad)
    with pytest.raises(ValueError, match="Invalid requested relative quarters"):
        CadenceCollectionScope.from_dict(scope_block(requested={"relative_quarters": ["NQ", "Q2"]}))
    # a malformed block makes the whole production payload unreadable rather than "assumed fine"
    with pytest.raises(ValueError):
        parse([opp_row("O1")], [_member("O1")], scope="not-an-object")


def test_unreadable_scope_in_a_stored_payload_yields_a_failed_dataset_not_a_complete_one(write_production_employees):
    write_production_employees()
    bad = payload([opp_row("O1")], [_member("O1")], scope=scope_block())
    bad["metadata"]["cadence_scope"] = "garbage"
    paths.production_payload_file().write_text(__import__("json").dumps(bad))
    ds = load_production_dataset(2027)
    assert ds.status == STATUS_ERROR and vm.collection_status(ds).code == "failed" and not ds.opportunities


def test_period_mapping_is_unverified_unless_an_actual_period_was_observed():
    for periods in ("auto", [], None):
        sc = _scope(periods=periods)
        assert sc.period_mapping_verified is False
    claimed = _scope(periods=[{"relative_label": q, "actual_label": None, "mapping_verified": True} for q in QUARTERS])
    assert claimed.period_mapping_verified is False          # claiming verification without an observed label is ignored
    observed = _scope(periods=[{"relative_label": q, "actual_label": f"Fictional {i}", "mapping_verified": True}
                               for i, q in enumerate(QUARTERS)])
    assert observed.period_mapping_verified is True
    partial = _scope(periods=[{"relative_label": q, "actual_label": f"Fictional {i}", "mapping_verified": True}
                              for i, q in enumerate(QUARTERS[:3])])
    assert partial.period_mapping_verified is False          # every requested quarter must have an observed period


def test_scope_rows_keep_requested_and_observed_filters_separate_and_flag_unknown_periods():
    opps, *_, meta = parse([opp_row("O1")], [_member("O1")], scope=scope_block(market="US BU", quarters=["NQ", "NQ+1"]))
    rows = dict(vm.scope_rows(_dataset(opps, meta)))
    assert rows["Requested IBM Cons Market"] == "CAN BU" and rows["Observed IBM Cons Market"] == "US BU"
    assert rows["Requested quarters (relative)"] == "NQ, NQ+1, NQ+2, NQ+3" and rows["Observed quarters"] == "NQ, NQ+1"
    assert rows["Scope verification"] == "mismatch"
    assert all("mapping unverified" in rows[f"Period {q}"] for q in QUARTERS)


# --------------------------------------------------------------------------- incorrect market / offering
@pytest.mark.parametrize("kwargs", [
    {"market": "US BU"}, {"market": "CAN"}, {"market": "CAN BU East"}, {"market": "can_bu"},
    {"offering": "Software"}, {"offering": "Cyber Security"}, {"offering": "Cybersecurity Services"},
    {"market": "US BU", "offering": "Software"},
])
def test_wrong_market_or_offering_is_a_scope_mismatch_and_marks_the_collection_partial(kwargs):
    sc = _scope(**kwargs)
    assert sc.verification_status == SV.MISMATCH
    opps, *_, meta = parse([opp_row("O1")], [_member("O1")], scope=scope_block(**kwargs))
    status = vm.collection_status(_dataset(opps, meta))
    assert status.code == "partial" and "mismatch" in status.detail
    assert "Cadence scope filters are mismatch" in " ".join(calculate_data_quality(opps, collection_scope=sc).diagnostics_notes)


@pytest.mark.parametrize("market, offering", [("can bu", "cybersecurity"), ("  CAN   BU ", "CYBERSECURITY"), ("CAN\u00a0BU", "Cybersecurity")])
def test_case_and_whitespace_variations_of_the_correct_filters_still_verify(market, offering):
    assert _scope(market=market, offering=offering).verification_status == SV.VERIFIED


def test_a_collection_requested_for_a_different_scope_is_still_a_different_scope():
    sc = _scope(requested={"ibm_cons_market": "US BU", "offering_market": "Cybersecurity", "relative_quarters": QUARTERS})
    assert sc.requested_cons_market == "US BU" and sc.verification_status == SV.MISMATCH   # observed CAN BU != requested US BU


# --------------------------------------------------------------------------- receiver gate (no live ISC, loopback only)
@pytest.fixture
def receiver_context(write_production_employees):
    base = write_production_employees()
    _manager, _reports, mt = load_employee_config(paths.production_employees_file())
    return base.employees[0], mt


def _gate(employee_matcher, p):
    return receiver.validate_payload(p, employee_matcher)


@pytest.mark.parametrize("mutate, message", [
    (lambda p: p["metadata"]["cadence_scope"]["observed_filters"].update(ibm_cons_market="US BU"), "do not verify"),
    (lambda p: p["metadata"]["cadence_scope"]["observed_filters"].update(offering_market="Software"), "do not verify"),
    (lambda p: p["metadata"]["cadence_scope"]["observed_filters"].update(quarters=["NQ", "NQ+1", "NQ+2"]), "do not verify"),
    (lambda p: p["metadata"]["cadence_scope"]["observed_filters"].pop("quarters"), "do not verify"),
    (lambda p: p["metadata"]["cadence_scope"]["requested"].update(ibm_cons_market="US BU"), "approved scope"),
    (lambda p: p["metadata"]["cadence_scope"]["requested"].update(offering_market="Software"), "approved scope"),
    (lambda p: p["metadata"]["cadence_scope"]["requested"].update(relative_quarters=["NQ", "NQ+1"]), "approved scope"),
    (lambda p: p["metadata"]["cadence_scope"].update(completeness_status="partial"), "incomplete"),
    (lambda p: p["metadata"]["cadence_scope"].update(periods=p["metadata"]["cadence_scope"]["periods"][:3]), "four requested"),
    (lambda p: p["metadata"]["cadence_scope"].update(periods=[]), "four requested"),
    (lambda p: p["metadata"]["cadence_scope"].update(source="manual_export"), "Unsupported collection source"),
    (lambda p: p["metadata"].pop("cadence_scope"), "scope is invalid"),
    (lambda p: p["opportunities"][0].update(collection_periods=["NQ+4"]), "invalid collection periods"),
    (lambda p: p["opportunities"][0].update(collection_periods=[]), "invalid collection periods"),
    (lambda p: p["opportunities"][0].update(collection_periods=["NQ", "NQ"]), "invalid collection periods"),
    (lambda p: p["opportunities"][0].update(collection_periods=["Q1"]), "invalid collection periods"),
    (lambda p: p["opportunities"][0].pop("collection_periods"), "collection_periods"),
    (lambda p: p["metadata"].update(completion_status="partial"), "Partial or failed"),
    (lambda p: p["metadata"].update(collection_scope="Account Team"), "Unsupported collection identity"),
])
def test_receiver_gate_rejects_incorrect_incomplete_or_contradictory_scope(receiver_context, mutate, message):
    employee, mt = receiver_context
    p = make_payload(employee)
    mutate(p)
    with pytest.raises(receiver.ReceiverValidationError, match=message):
        _gate(mt, p)


def test_receiver_gate_accepts_a_verified_four_quarter_collection_and_merges_repeated_quarters(receiver_context):
    employee, mt = receiver_context
    p = make_payload(employee)
    repeats = [dict(p["opportunities"][0], collection_periods=[q]) for q in QUARTERS[1:]]
    p["opportunities"].extend(repeats)
    clean, mode = _gate(mt, p)
    assert mode == "production" and len(clean["opportunities"]) == 4
    opps, *_ = parse_payload(clean, mt)
    assert len(opps) == 1 and opps[0].collection_periods == QUARTERS


def test_receiver_gate_accepts_a_verified_empty_collection(receiver_context):
    employee, mt = receiver_context
    p = make_payload(employee)
    p["opportunities"], p["opportunity_memberships"], p["products"] = [], [], []
    clean, _mode = _gate(mt, p)
    assert clean["opportunities"] == [] and clean["metadata"]["completion_status"] == "completed"


# --------------------------------------------------------------------------- fiscal-year boundary
FY_PERIODS = [
    {"relative_label": "NQ", "actual_label": "Fictional Q4 FY2027", "start_date": "2027-10-01", "end_date": "2027-12-31", "mapping_verified": True},
    {"relative_label": "NQ+1", "actual_label": "Fictional Q1 FY2028", "start_date": "2028-01-01", "end_date": "2028-03-31", "mapping_verified": True},
    {"relative_label": "NQ+2", "actual_label": "Fictional Q2 FY2028", "start_date": "2028-04-01", "end_date": "2028-06-30", "mapping_verified": True},
    {"relative_label": "NQ+3", "actual_label": "Fictional Q3 FY2028", "start_date": "2028-07-01", "end_date": "2028-09-30", "mapping_verified": True},
]


def _fy_dataset():
    rows = [
        opp_row("O1", 100_000.0, close="2027-12-31", periods=["NQ"]),
        opp_row("O2", 200_000.0, close="2028-01-01", periods=["NQ+1"]),
        opp_row("O3", 400_000.0, close="2028-02-15", periods=["NQ+1", "NQ+2"]),
        opp_row("O4", 800_000.0, close="2027-11-30", periods=["NQ"]),
    ]
    opps, *_, meta = parse(rows, [_member(f"O{i}") for i in range(1, 5)], scope=scope_block(periods=FY_PERIODS))
    return opps, meta


def test_a_window_that_crosses_a_year_boundary_is_reported_as_spanning_multiple_years():
    _opps, meta = _fy_dataset()
    sc = meta.cadence_scope
    assert sc.calendar_years_spanned == [2027, 2028] and sc.spans_multiple_years is True
    assert sc.period_mapping_verified is True
    rows = dict(vm.scope_rows(_dataset(_opps, meta)))
    assert rows["Calendar years spanned"] == "2027, 2028"
    assert "Fictional Q4 FY2027 (2027-10-01 to 2027-12-31)" in rows["Period NQ"]


def test_year_spanning_is_unknown_not_false_when_no_period_dates_were_displayed():
    sc = _scope()
    assert sc.calendar_years_spanned is None and sc.spans_multiple_years is None
    assert "Calendar years spanned" not in dict(vm.scope_rows(_dataset([], parse([], [], scope=scope_block())[3])))


def test_annual_figures_are_bucketed_by_close_date_year_across_the_boundary():
    opps, meta = _fy_dataset()
    fy27 = calculate_team_metrics(opps, None, IDS, plan_year=2027, basis=TOTAL)
    fy28 = calculate_team_metrics(opps, None, IDS, plan_year=2028, basis=TOTAL)
    assert (fy27.opportunity_count, fy27.open_pipeline) == (2, 900_000.0)        # O1 + O4
    assert (fy28.opportunity_count, fy28.open_pipeline) == (2, 600_000.0)        # O2 + O3
    assert fy27.open_pipeline + fy28.open_pipeline == _open_all(opps)           # nothing lost or double counted
    assert fy27.quarterly["Q4"].open_pipeline == 900_000.0 and fy27.quarterly["Q1"].open_pipeline == 0.0
    assert fy28.quarterly["Q1"].open_pipeline == 600_000.0 and fy28.quarterly["Q4"].open_pipeline == 0.0


def _open_all(opps):
    return sum(o.original_amount for o in opps)


def test_year_boundary_close_dates_land_in_the_correct_year_and_quarter():
    opps, _meta = _fy_dataset()
    o = by_id(opps)
    assert [vm.quarter_label(o[i]) for i in ("O1", "O2", "O3", "O4")] == ["2027 Q4", "2028 Q1", "2028 Q1", "2027 Q4"]
    assert vm.month_label(o["O1"]) == "2027-12" and vm.month_label(o["O2"]) == "2028-01"


def test_dashboard_for_each_plan_year_reconciles_annual_to_quarters_across_the_boundary():
    opps, meta = _fy_dataset()
    for year in (2027, 2028):
        ds = _dataset(opps, meta, plan_year=year)
        m = vm.annual_metrics(ds, TEAM_ENTITY_ID, TOTAL)
        assert all(v == 0 for v in vm.reconcile_annual_quarterly(m).values())


def test_known_years_include_both_sides_of_the_boundary():
    opps, meta = _fy_dataset()
    assert _dataset(opps, meta).known_years() == [2027, 2028]


def test_an_opportunity_spanning_both_fiscal_years_by_period_is_still_counted_by_its_close_date_only():
    opps, _meta = _fy_dataset()
    o3 = by_id(opps)["O3"]
    assert o3.collection_periods == ["NQ+1", "NQ+2"]
    assert calculate_team_metrics([o3], None, IDS, plan_year=2027, basis=TOTAL).opportunity_count == 0
    assert calculate_team_metrics([o3], None, IDS, plan_year=2028, basis=TOTAL).opportunity_count == 1


def test_period_dates_outside_the_window_do_not_change_the_year_set():
    sc = _scope(periods=[{"relative_label": "NQ", "actual_label": "x", "start_date": "bad-date", "end_date": None, "mapping_verified": True}])
    assert sc.calendar_years_spanned is None


def test_out_of_window_and_undated_opportunities_are_excluded_from_every_plan_year_but_not_lost():
    rows = [opp_row("O1", 100_000.0, close="2029-06-01"), opp_row("O2", 200_000.0, close=None), opp_row("O3", 400_000.0, close="not-a-date")]
    opps, *_ = parse(rows, [_member(f"O{i}") for i in (1, 2, 3)], scope=scope_block())
    assert len(opps) == 3
    for year in (2027, 2028):
        assert calculate_team_metrics(opps, None, IDS, plan_year=year, basis=TOTAL).opportunity_count == 0
    assert calculate_team_metrics(opps, None, IDS, plan_year=2029, basis=TOTAL).open_pipeline == 100_000.0
    assert calculate_data_quality(opps, employees=EMPLOYEES).missing_close_dates_count == 2
