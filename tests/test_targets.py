"""Target configuration: validation, derivation, persistence, isolation (Milestones 2-4)."""
from __future__ import annotations

import json

import pytest

from dashboard import paths
from dashboard import viewmodel as vm
from dashboard.config import load_target_config, save_target_config
from dashboard.datasets import TEAM_ENTITY_ID, load_sample_dataset, targets_for_year
from dashboard.metrics import AmountBasis, resolve_pipeline_target
from dashboard.models import TargetConfig
from dashboard.target_editor import (
    TargetFormValues,
    build_target_config,
    describe_target,
    describe_target_methodology,
    values_from_config,
)


def form(**kw):
    return TargetFormValues(**kw)


# --------------------------------------------------------------------------- validation
@pytest.mark.parametrize("field,bad", [
    ("annual_quota", -1.0), ("annual_pipeline_target", -5.0), ("coverage_multiplier", -2.0),
    ("annual_quota", 0.0), ("annual_pipeline_target", 0.0), ("coverage_multiplier", 0.0),
    ("annual_quota", float("nan")), ("annual_pipeline_target", float("inf")), ("annual_quota", "abc"),
])
def test_invalid_values_are_rejected(field, bad):
    cfg, errors, _ = build_target_config("emp_x", 2027, form(**{field: bad}))
    assert cfg is None and errors


def test_invalid_quarterly_values_and_year_are_rejected():
    cfg, errors, _ = build_target_config("e", 2027, form(quarterly_pipeline_targets={"Q1": -1.0, "Q2": None, "Q3": None, "Q4": None}))
    assert cfg is None and any("Q1" in e for e in errors)
    cfg, errors, _ = build_target_config("e", 1900, form(annual_pipeline_target=1.0))
    assert cfg is None and any("year" in e.lower() for e in errors)


def test_blank_means_not_configured_never_zero():
    cfg, errors, _ = build_target_config("emp_x", 2027, form())
    assert errors == [] and cfg is not None
    assert cfg.annual_quota is None and cfg.annual_pipeline_target is None and cfg.pipeline_coverage_multiplier is None
    assert all(v is None for v in cfg.quarterly_pipeline_targets.values())
    assert set(describe_target(cfg).values()) == {"Unconfigured"}


def test_no_default_24m_or_4x_is_injected():
    cfg, _, _ = build_target_config("emp_x", 2027, form(annual_quota=1_000_000))
    assert cfg.annual_pipeline_target is None            # not 4 x quota
    assert cfg.pipeline_coverage_multiplier is None      # not 4.0
    assert resolve_pipeline_target(cfg)[0] is None


def test_directly_configured_vs_derived_vs_unconfigured():
    direct, _, _ = build_target_config("e", 2027, form(annual_pipeline_target=8_000_000))
    derived, _, _ = build_target_config("e", 2027, form(annual_quota=2_000_000, coverage_multiplier=3.0))
    none, _, _ = build_target_config("e", 2027, form())
    assert describe_target(direct)["Annual"] == "Directly configured"
    assert describe_target(derived)["Annual"].startswith("Derived")
    assert describe_target(none)["Annual"] == "Unconfigured"
    assert resolve_pipeline_target(derived)[0] == 6_000_000
    assert describe_target(None)["Annual"] == "Unconfigured"


def test_equal_quarter_allocation_is_explicit_only():
    off, _, _ = build_target_config("e", 2027, form(annual_pipeline_target=8_000_000))
    assert all(v is None for v in off.quarterly_pipeline_targets.values())
    on, _, _ = build_target_config("e", 2027, form(annual_pipeline_target=8_000_000, annual_quota=2_000_000, equal_quarter_allocation=True))
    assert on.quarterly_pipeline_targets == {q: 2_000_000 for q in ("Q1", "Q2", "Q3", "Q4")}
    assert on.quarterly_quotas == {q: 500_000 for q in ("Q1", "Q2", "Q3", "Q4")}
    _, _, warns = build_target_config("e", 2027, form(equal_quarter_allocation=True))
    assert warns


def test_inconsistent_quarters_warn_but_are_kept():
    cfg, errors, warns = build_target_config("e", 2027, form(
        annual_pipeline_target=8_000_000, quarterly_pipeline_targets={"Q1": 1.0, "Q2": 1.0, "Q3": 1.0, "Q4": 1.0}))
    assert cfg is not None and not errors and warns
    assert values_from_config(cfg).annual_pipeline_target == 8_000_000


# --------------------------------------------------------------------------- persistence
def test_save_and_load_round_trip_with_independent_team_target(tmp_path):
    p = tmp_path / "t.json"
    emp = build_target_config("emp_01", 2027, form(annual_pipeline_target=3_000_000, annual_quota=1_000_000))[0]
    emp2 = build_target_config("emp_02", 2027, form(annual_quota=500_000, coverage_multiplier=5.0))[0]
    team = build_target_config(TEAM_ENTITY_ID, 2027, form(annual_pipeline_target=9_999_999))[0]
    save_target_config(p, {"emp_01": emp, "emp_02": emp2, TEAM_ENTITY_ID: team}, 2027)
    back = load_target_config(p, year=2027)
    assert set(back) == {"emp_01", "emp_02", TEAM_ENTITY_ID}
    assert back[TEAM_ENTITY_ID].annual_pipeline_target == 9_999_999     # not the sum of the individual targets
    assert back["emp_01"].pipeline_coverage_multiplier is None           # None is preserved (not reset to 4.0)
    assert back["emp_02"].pipeline_coverage_multiplier == 5.0
    assert back["emp_02"].annual_pipeline_target is None


def test_multi_year_preserved_and_legacy_layout_migrated(tmp_path):
    p = tmp_path / "t.json"
    legacy = {"target_year": 2027, "team_target": {"entity_id": "team_entire", "target_year": 2027, "annual_pipeline_target": 1.0e6},
              "employee_targets": {"emp_01": {"entity_id": "emp_01", "target_year": 2027, "annual_quota": 250000.0}}}
    p.write_text(json.dumps(legacy))
    c2028 = build_target_config("emp_01", 2028, form(annual_pipeline_target=7.0e6))[0]
    save_target_config(p, {"emp_01": c2028}, 2028)
    assert load_target_config(p, year=2028)["emp_01"].annual_pipeline_target == 7.0e6
    y27 = load_target_config(p, year=2027)
    assert y27["team_entire"].annual_pipeline_target == 1.0e6 and y27["emp_01"].annual_quota == 250000.0


def test_credited_sales_is_never_persisted(tmp_path):
    p = tmp_path / "t.json"
    save_target_config(p, {"e": TargetConfig("e", 2027, annual_quota=1.0, verified_credited_sales=5.0)}, 2027)
    assert "credited" not in p.read_text()
    assert load_target_config(p, year=2027)["e"].verified_credited_sales is None


# --------------------------------------------------------------------------- sample/production isolation
def test_sample_target_edit_never_touches_production_file():
    prod = paths.production_targets_file()
    prod.write_text(json.dumps({"schema_version": "1.1", "years": {"2027": {"employee_targets": {
        "real_emp": {"entity_id": "real_emp", "target_year": 2027, "annual_pipeline_target": 123.0}}}}}))
    before = prod.read_text()
    base = targets_for_year(True, 2027)
    base["emp_01"] = build_target_config("emp_01", 2027, form(annual_pipeline_target=1_234_567))[0]
    save_target_config(paths.sample_targets_file(), base, 2027)
    assert prod.read_text() == before
    assert paths.sample_targets_file() != prod
    assert load_sample_dataset().target_configs["emp_01"].annual_pipeline_target == 1_234_567
    assert "real_emp" not in load_sample_dataset().target_configs
    assert targets_for_year(False, 2027)["real_emp"].annual_pipeline_target == 123.0


def test_sample_baseline_restored_when_override_file_removed():
    base = {k: v.annual_pipeline_target for k, v in load_sample_dataset().target_configs.items()}
    save_target_config(paths.sample_targets_file(),
                       {"emp_01": build_target_config("emp_01", 2027, form(annual_pipeline_target=1.0))[0]}, 2027)
    assert load_sample_dataset().target_configs["emp_01"].annual_pipeline_target == 1.0
    paths.sample_targets_file().unlink()
    assert {k: v.annual_pipeline_target for k, v in load_sample_dataset().target_configs.items()} == base


def test_changing_target_changes_attainment_and_not_the_pipeline():
    ds = load_sample_dataset()
    before = vm.annual_metrics(ds, "emp_01", AmountBasis.TOTAL)
    ds.target_configs["emp_01"] = build_target_config("emp_01", 2027, form(annual_pipeline_target=49_521_440))[0]
    after = vm.annual_metrics(ds, "emp_01", AmountBasis.TOTAL)
    assert after.open_pipeline == before.open_pipeline
    assert after.pipeline_target_attainment == 50.0
    assert after.remaining_pipeline_target_gap == 24_760_720


def test_other_years_are_unconfigured_not_zero():
    ds = load_sample_dataset(plan_year=2028)
    assert ds.target_configs == {}
    m = vm.annual_metrics(ds, "emp_01", AmountBasis.TOTAL)
    assert m.annual_pipeline_target is None and m.pipeline_target_attainment is None


# --------------------------------------------------------------------------- M8.3 team target modes & transparency
def test_team_target_independent_mode():
    ds = load_sample_dataset()
    # Baseline sample: team_entire is independent 40M target
    team_m = vm.annual_metrics(ds, TEAM_ENTITY_ID, AmountBasis.TOTAL)
    assert team_m.annual_pipeline_target == 40_000_000.0
    assert team_m.pipeline_target_source == "configured"
    assert round(team_m.pipeline_target_attainment, 1) == 145.1
    assert team_m.open_pipeline == 58_031_600.0


def test_team_target_aggregated_direct_reports_only_complete():
    ds = load_sample_dataset()
    # Configure all 4 direct reports: 8M each = 32M total. Manager has 10M.
    ds.target_configs["emp_05"] = build_target_config("emp_05", 2027, form(annual_pipeline_target=8_000_000.0))[0]
    ds.target_configs[TEAM_ENTITY_ID] = build_target_config(
        TEAM_ENTITY_ID, 2027, form(calculation_mode="aggregated", include_manager=False)
    )[0]

    team_m = vm.annual_metrics(ds, TEAM_ENTITY_ID, AmountBasis.TOTAL)
    assert team_m.annual_pipeline_target == 32_000_000.0  # 4 * 8M (direct reports only, excluding manager's 10M)
    assert team_m.pipeline_target_source == "aggregated"
    assert team_m.pipeline_target_attainment == round((58_031_600.0 / 32_000_000.0) * 100, 2)
    assert team_m.remaining_pipeline_target_gap == round(32_000_000.0 - 58_031_600.0, 2)


def test_team_target_aggregated_including_manager_complete():
    ds = load_sample_dataset()
    # All 4 direct reports: 8M each = 32M. Manager (emp_01): 10M. Total = 42M.
    ds.target_configs["emp_05"] = build_target_config("emp_05", 2027, form(annual_pipeline_target=8_000_000.0))[0]
    ds.target_configs[TEAM_ENTITY_ID] = build_target_config(
        TEAM_ENTITY_ID, 2027, form(calculation_mode="aggregated", include_manager=True)
    )[0]

    team_m = vm.annual_metrics(ds, TEAM_ENTITY_ID, AmountBasis.TOTAL)
    assert team_m.annual_pipeline_target == 42_000_000.0  # 10M manager + 32M direct reports
    assert team_m.pipeline_target_source == "aggregated"
    assert team_m.pipeline_target_attainment == round((58_031_600.0 / 42_000_000.0) * 100, 2)


def test_team_target_aggregated_incomplete_known_subtotal_and_withheld_attainment():
    ds = load_sample_dataset()
    # In baseline sample, emp_05 (Riley Harper) is unconfigured (None).
    # Direct reports: emp_02 (8M) + emp_03 (8M) + emp_04 (8M) = 24M subtotal (1 missing).
    ds.target_configs[TEAM_ENTITY_ID] = build_target_config(
        TEAM_ENTITY_ID, 2027, form(calculation_mode="aggregated", include_manager=False)
    )[0]

    team_m = vm.annual_metrics(ds, TEAM_ENTITY_ID, AmountBasis.TOTAL)
    assert team_m.annual_pipeline_target == 24_000_000.0  # Known subtotal of 3 configured direct reports
    assert team_m.pipeline_target_source == "aggregated_incomplete"
    # Unqualified attainment and gap MUST be withheld (None), not calculated as 58M/24M which would falsely inflate attainment!
    assert team_m.pipeline_target_attainment is None
    assert team_m.remaining_pipeline_target_gap is None

    # Check KPI cards output
    kpis = vm.build_kpis(ds, TEAM_ENTITY_ID, team_m, ds.team_scope(), AmountBasis.TOTAL, vm.collection_status(ds))
    target_kpi = next(k for k in kpis["primary"] if k.key == "target")
    attain_kpi = next(k for k in kpis["primary"] if k.key == "attainment")
    gap_kpi = next(k for k in kpis["primary"] if k.key == "gap")

    assert target_kpi.status == "partial"
    assert "Known subtotal" in target_kpi.note
    assert attain_kpi.value == "N/A"
    assert attain_kpi.status == "partial"
    assert "withheld" in attain_kpi.note.lower()
    assert gap_kpi.value == "N/A"
    assert gap_kpi.status == "partial"


def test_team_target_describe_and_source_labels():
    indep = TargetConfig(entity_id="team_entire", target_year=2027, annual_pipeline_target=40_000_000.0, calculation_mode="independent")
    agg_dr = TargetConfig(entity_id="team_entire", target_year=2027, calculation_mode="aggregated", include_manager=False)
    agg_all = TargetConfig(entity_id="team_entire", target_year=2027, calculation_mode="aggregated", include_manager=True)

    assert describe_target_methodology(indep) == "Independent"
    assert describe_target_methodology(agg_dr) == "Sum of direct reports' targets"
    assert describe_target_methodology(agg_all) == "Sum of team targets (including manager)"

    # Label generation
    lbl_agg = vm.target_source_label("aggregated", {"include_manager": False, "configured_count": 4, "applicable_count": 4})
    assert "4 of 4 configured" in lbl_agg

    lbl_inc = vm.target_source_label("aggregated_incomplete", {"include_manager": False, "configured_count": 3, "applicable_count": 4})
    assert "incomplete" in lbl_inc.lower() and "3 of 4 configured" in lbl_inc
