"""Validation and construction of target configurations from the editing form.

Uses the Milestone 2 `TargetConfig` model for its own validation (negative / non-numeric),
and adds the stricter form-level rules:

* blank  -> not configured (None)
* zero   -> rejected (a zero target is not meaningful; leave the field blank instead)
* negative / NaN / infinite / non-numeric -> rejected

Nothing here invents values. The Entire Team target is edited independently and is never
the sum of the individual targets.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from dashboard.metrics import resolve_pipeline_target
from dashboard.models import TargetConfig

QUARTERS = ("Q1", "Q2", "Q3", "Q4")


@dataclass
class TargetFormValues:
    annual_quota: Optional[float] = None
    annual_pipeline_target: Optional[float] = None
    quarterly_quotas: Dict[str, Optional[float]] = field(default_factory=lambda: {q: None for q in QUARTERS})
    quarterly_pipeline_targets: Dict[str, Optional[float]] = field(default_factory=lambda: {q: None for q in QUARTERS})
    coverage_multiplier: Optional[float] = None
    equal_quarter_allocation: bool = False
    calculation_mode: str = "independent"  # "independent" | "aggregated"
    include_manager: bool = False


def values_from_config(cfg: Optional[TargetConfig]) -> TargetFormValues:
    if cfg is None:
        return TargetFormValues(coverage_multiplier=None)
    return TargetFormValues(
        annual_quota=cfg.annual_quota,
        annual_pipeline_target=cfg.annual_pipeline_target,
        quarterly_quotas={q: cfg.quarterly_quotas.get(q) for q in QUARTERS},
        quarterly_pipeline_targets={q: cfg.quarterly_pipeline_targets.get(q) for q in QUARTERS},
        coverage_multiplier=cfg.pipeline_coverage_multiplier,
        calculation_mode=cfg.calculation_mode,
        include_manager=cfg.include_manager,
    )


def _check(name: str, value: Optional[float], errors: List[str]) -> Optional[float]:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        errors.append(f"{name}: '{value}' is not a valid number.")
        return None
    if math.isnan(value) or math.isinf(value):
        errors.append(f"{name}: value must be a finite number.")
        return None
    if value < 0:
        errors.append(f"{name}: negative values are not allowed.")
        return None
    if value == 0:
        errors.append(f"{name}: zero is not accepted — leave the field blank to mark it as not configured.")
        return None
    return float(value)


def build_target_config(
    entity_id: str,
    year: int,
    v: TargetFormValues,
) -> Tuple[Optional[TargetConfig], List[str], List[str]]:
    """Validate form values and build a TargetConfig. Returns (config|None, errors, warnings)."""
    errors: List[str] = []
    warnings: List[str] = []

    if not isinstance(year, int) or isinstance(year, bool) or year < 2000 or year > 2100:
        errors.append(f"Target year: {year!r} is not a valid year.")

    quota = _check("Annual sales quota", v.annual_quota, errors)
    pipe = _check("Annual pipeline target", v.annual_pipeline_target, errors)
    mult = _check("Pipeline coverage multiplier", v.coverage_multiplier, errors)
    q_quota = {q: _check(f"{q} sales quota", v.quarterly_quotas.get(q), errors) for q in QUARTERS}
    q_pipe = {q: _check(f"{q} pipeline target", v.quarterly_pipeline_targets.get(q), errors) for q in QUARTERS}

    if v.equal_quarter_allocation:
        if pipe is not None:
            q_pipe = {q: round(pipe / 4, 2) for q in QUARTERS}
        else:
            warnings.append("Equal-quarter allocation was requested but no annual pipeline target is set; quarterly pipeline targets were left unchanged.")
        if quota is not None:
            q_quota = {q: round(quota / 4, 2) for q in QUARTERS}

    if errors:
        return None, errors, warnings

    given_q = [x for x in q_pipe.values() if x is not None]
    if pipe is not None and len(given_q) == 4 and abs(sum(given_q) - pipe) > 0.01:
        warnings.append("Quarterly pipeline targets do not add up to the annual pipeline target. Both are used as entered.")
    given_qq = [x for x in q_quota.values() if x is not None]
    if quota is not None and len(given_qq) == 4 and abs(sum(given_qq) - quota) > 0.01:
        warnings.append("Quarterly sales quotas do not add up to the annual sales quota. Both are used as entered.")
    if pipe is None and quota is not None and mult is None:
        warnings.append("An annual quota is set but there is no pipeline target and no coverage multiplier, so no pipeline target can be derived.")

    try:
        cfg = TargetConfig(
            entity_id=entity_id,
            target_year=year,
            annual_quota=quota,
            annual_pipeline_target=pipe,
            quarterly_quotas=q_quota,
            quarterly_pipeline_targets=q_pipe,
            pipeline_coverage_multiplier=mult,
            calculation_mode=v.calculation_mode,
            include_manager=v.include_manager,
        )
    except ValueError as exc:  # defensive: model-level validation
        return None, [str(exc)], warnings
    return cfg, errors, warnings


def describe_target_methodology(cfg: Optional[TargetConfig]) -> str:
    """Plain-language description of target calculation methodology."""
    if not cfg or cfg.calculation_mode != "aggregated":
        return "Independent"
    return "Sum of team targets (including manager)" if cfg.include_manager else "Sum of direct reports' targets"


def describe_target(cfg: Optional[TargetConfig]) -> Dict[str, str]:
    """Annual and per-quarter provenance: Directly configured / Aggregated / Derived / Unconfigured."""
    label = {
        "configured": "Directly configured",
        "aggregated": "Sum of applicable individual targets",
        "aggregated_incomplete": "Sum of individual targets (incomplete subtotal)",
        "derived": "Derived from quota × multiplier",
        "unavailable": "Unconfigured",
    }
    resolved_annual_src = resolve_pipeline_target(cfg)[1]
    out = {
        "Annual": label.get(resolved_annual_src, "Unconfigured"),
    }
    for q in QUARTERS:
        resolved_q_src = resolve_pipeline_target(cfg, quarter=q)[1]
        out[q] = label.get(resolved_q_src, "Unconfigured")
    return out
