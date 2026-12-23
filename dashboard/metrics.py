"""Financial Calculation Engine and Metrics Module for Sales Dashboard Manager.

Provides deterministic, presentation-independent financial calculations, pipeline
aggregations, quarterly/annual attainment calculations, Security/OEM product splits,
stage normalization, currency conversion tracking, and structured data quality diagnostics.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from enum import Enum
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

from dashboard.association import filter_by_employee, filter_entire_team
from dashboard.models import (
    CadenceCollectionScope,
    Employee,
    EmployeeRole,
    MembershipVerificationStatus,
    Opportunity,
    ProductLine,
    ScopeVerificationStatus,
    TargetConfig,
    TeamTargetMode,
)


class StageCategory(str, Enum):
    """Normalized category for Salesforce opportunity stages."""
    OPEN = "Open"
    CLOSED_WON = "Closed Won"
    CLOSED_LOST = "Closed Lost"
    UNKNOWN = "Unknown"


class AmountBasis(str, Enum):
    """Calculation basis for monetary opportunity metrics."""
    TOTAL = "total"
    SECURITY = "security"


# Explicit stage mapping rules (no broad substring matching)
STAGE_MAPPING: Dict[str, StageCategory] = {
    "prospecting": StageCategory.OPEN,
    "qualify": StageCategory.OPEN,
    "qualification": StageCategory.OPEN,
    "proposal": StageCategory.OPEN,
    "negotiation": StageCategory.OPEN,
    "won": StageCategory.CLOSED_WON,
    "closed won": StageCategory.CLOSED_WON,
    "closed_won": StageCategory.CLOSED_WON,
    "lost": StageCategory.CLOSED_LOST,
    "closed lost": StageCategory.CLOSED_LOST,
    "closed_lost": StageCategory.CLOSED_LOST,
}

# Default stages eligible for Qualified Pipeline
DEFAULT_QUALIFIED_STAGES: Set[str] = {
    "qualify",
    "qualification",
    "proposal",
    "negotiation",
}


def normalize_stage(stage_name: Optional[str]) -> StageCategory:
    """Normalize a raw Salesforce stage string into a standard StageCategory.

    Uses explicit lookup rather than substring matching. Unknown stages remain
    StageCategory.UNKNOWN until explicitly mapped.
    """
    if not stage_name or not isinstance(stage_name, str):
        return StageCategory.UNKNOWN

    key = stage_name.strip().lower()
    return STAGE_MAPPING.get(key, StageCategory.UNKNOWN)


def is_stage_qualified(
    stage_name: Optional[str],
    qualified_stages: Optional[Set[str]] = None,
) -> bool:
    """Check if an opportunity stage is classified as Open and Qualified.

    By default, 'Prospecting' is Open but NOT Qualified; 'Qualification',
    'Qualify', 'Proposal', and 'Negotiation' are Qualified.
    """
    if not stage_name:
        return False

    cat = normalize_stage(stage_name)
    if cat != StageCategory.OPEN:
        return False

    qual_set = {s.lower() for s in qualified_stages} if qualified_stages is not None else DEFAULT_QUALIFIED_STAGES
    return stage_name.strip().lower() in qual_set


def parse_close_date_quarter(close_date: Optional[str]) -> Tuple[Optional[int], Optional[str]]:
    """Parse close date string and return (year, quarter_str).

    Supported formats: YYYY-MM-DD, YYYY/MM/DD, ISO timestamps.
    Returns (None, None) if missing or unparseable.
    """
    if not close_date or not isinstance(close_date, str):
        return None, None
    return _parse_close_date_quarter(close_date)


@lru_cache(maxsize=32768)
def _parse_close_date_quarter(close_date: str) -> Tuple[Optional[int], Optional[str]]:
    """Pure function of the date text (memoised: a dataset repeats the same few hundred dates many times per run)."""
    date_str = close_date.strip().split("T")[0]
    match = re.match(r"^(\d{4})[-/](\d{1,2})[-/](\d{1,2})$", date_str)
    if not match:
        return None, None

    try:
        year = int(match.group(1))
        month = int(match.group(2))
        if month < 1 or month > 12:
            return None, None
        quarter_num = (month - 1) // 3 + 1
        return year, f"Q{quarter_num}"
    except (ValueError, TypeError):
        return None, None


def get_opportunity_cad_amount(
    opp: Opportunity,
    basis: AmountBasis = AmountBasis.TOTAL,
    security_product_names: Optional[Set[str]] = None,
) -> Optional[float]:
    """Get the verified CAD amount for an opportunity based on AmountBasis.

    For TOTAL:
      - If CAD or verified converted CAD is available, returns the float amount.
      - If non-CAD currency and no verified CAD conversion exists, returns None.

    For SECURITY:
      - Returns the sum of verified CAD amounts for classified Security product lines.
      - Returns 0.0 if products were extracted and none are Security, or if products are empty.
      - Returns None if product extraction failed or was not performed and no products exist.
    """
    if basis == AmountBasis.TOTAL:
        if opp.cad_amount is not None:
            return round(float(opp.cad_amount), 2)
        if opp.original_currency and opp.original_currency.upper() == "CAD" and opp.original_amount is not None:
            return round(float(opp.original_amount), 2)
        # Missing amount, or non-CAD / unknown currency with no verified conversion: unavailable, never zero
        return None

    elif basis == AmountBasis.SECURITY:
        if opp.product_extraction_status in ("failed", "pending") and not opp.products:
            return None
        if opp.product_extraction_status == "empty" or not opp.products:
            return 0.0

        sec_names = {p.lower() for p in security_product_names} if security_product_names else set()
        sec_sum = Decimal("0.0")
        has_unavailable_product = False

        for p in opp.products:
            is_sec = False
            if sec_names and p.product_name.strip().lower() in sec_names:
                is_sec = True
            elif p.raw_attributes.get("is_security") is True:
                is_sec = True

            if is_sec:
                line_amount = _product_cad_amount(p)
                if line_amount is None:
                    has_unavailable_product = True
                else:
                    sec_sum += line_amount

        if has_unavailable_product:
            # A Security line without a verified CAD amount makes the Security total unavailable, not a smaller total.
            return None
        return float(sec_sum.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))

    return None


def _product_cad_amount(p: ProductLine) -> Optional[Decimal]:
    """Verified CAD amount of one product line, or None when it is unavailable (missing or unconverted)."""
    if p.cad_amount is not None:
        return Decimal(str(p.cad_amount))
    if p.original_currency and p.original_currency.upper() == "CAD" and p.original_amount is not None:
        return Decimal(str(p.original_amount))
    return None


def calculate_product_totals(
    opp: Opportunity,
    security_product_names: Optional[Set[str]] = None,
    oem_product_names: Optional[Set[str]] = None,
) -> Dict[str, Any]:
    """Calculate Security, OEM, and product reconciliation metrics for an opportunity.

    Security and OEM classifications are independent and may overlap.
    """
    sec_names = {p.lower() for p in security_product_names} if security_product_names else set()
    oem_names = {p.lower() for p in oem_product_names} if oem_product_names else set()

    total_cad = get_opportunity_cad_amount(opp, AmountBasis.TOTAL)
    sec_sum = Decimal("0.0")
    oem_sum = Decimal("0.0")
    all_prod_sum = Decimal("0.0")
    classified_count = 0
    unclassified_count = 0
    unavailable_lines = 0
    sec_unavailable = False
    oem_unavailable = False

    if not opp.products:
        completeness = "empty" if opp.product_extraction_status == "empty" else "unavailable"
        return {
            "opportunity_id": opp.opportunity_id,
            "total_opportunity_amount": total_cad,
            "security_amount": 0.0 if completeness == "empty" else None,
            "oem_amount": 0.0 if completeness == "empty" else None,
            "product_line_count": 0,
            "classified_line_count": 0,
            "unclassified_line_count": 0,
            "reconciliation_difference": 0.0,
            "completeness": completeness,
        }

    for p in opp.products:
        p_amt = _product_cad_amount(p)
        is_sec = (p.product_name.strip().lower() in sec_names) or (p.raw_attributes.get("is_security") is True)
        is_oem = (p.product_name.strip().lower() in oem_names) or (p.raw_attributes.get("is_oem") is True)

        if p_amt is None:
            # Unavailable amount (missing or unconverted currency): never counted as zero.
            unavailable_lines += 1
            sec_unavailable = sec_unavailable or is_sec
            oem_unavailable = oem_unavailable or is_oem
        else:
            all_prod_sum += p_amt
            if is_sec:
                sec_sum += p_amt
            if is_oem:
                oem_sum += p_amt

        if is_sec or is_oem or ("is_security" in p.raw_attributes or "is_oem" in p.raw_attributes):
            classified_count += 1
        else:
            unclassified_count += 1

    reconciliation_diff = 0.0
    if total_cad is not None and unavailable_lines == 0:
        reconciliation_diff = float(abs(Decimal(str(total_cad)) - all_prod_sum).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))

    return {
        "opportunity_id": opp.opportunity_id,
        "total_opportunity_amount": total_cad,
        "security_amount": None if sec_unavailable else float(sec_sum.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)),
        "oem_amount": None if oem_unavailable else float(oem_sum.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)),
        "product_line_count": len(opp.products),
        "classified_line_count": classified_count,
        "unclassified_line_count": unclassified_count,
        "unavailable_line_count": unavailable_lines,
        "reconciliation_difference": reconciliation_diff,
        "completeness": "verified_complete" if unclassified_count == 0 and unavailable_lines == 0 else "partial",
    }


def calculate_open_pipeline(
    opportunities: Iterable[Opportunity],
    basis: AmountBasis = AmountBasis.TOTAL,
    security_product_names: Optional[Set[str]] = None,
) -> float:
    """Calculate the sum of associated opportunities classified as open."""
    total = Decimal("0.0")
    for opp in opportunities:
        if normalize_stage(opp.stage) == StageCategory.OPEN:
            amt = get_opportunity_cad_amount(opp, basis, security_product_names)
            if amt is not None:
                total += Decimal(str(amt))
    return float(total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def calculate_qualified_pipeline(
    opportunities: Iterable[Opportunity],
    basis: AmountBasis = AmountBasis.TOTAL,
    security_product_names: Optional[Set[str]] = None,
    qualified_stages: Optional[Set[str]] = None,
) -> float:
    """Calculate the sum of open opportunities meeting qualified stage criteria."""
    total = Decimal("0.0")
    for opp in opportunities:
        if is_stage_qualified(opp.stage, qualified_stages):
            amt = get_opportunity_cad_amount(opp, basis, security_product_names)
            if amt is not None:
                total += Decimal(str(amt))
    return float(total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def calculate_closed_won(
    opportunities: Iterable[Opportunity],
    basis: AmountBasis = AmountBasis.TOTAL,
    security_product_names: Optional[Set[str]] = None,
) -> float:
    """Calculate associated closed-won opportunity value."""
    total = Decimal("0.0")
    for opp in opportunities:
        if normalize_stage(opp.stage) == StageCategory.CLOSED_WON:
            amt = get_opportunity_cad_amount(opp, basis, security_product_names)
            if amt is not None:
                total += Decimal(str(amt))
    return float(total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def calculate_closed_lost(
    opportunities: Iterable[Opportunity],
    basis: AmountBasis = AmountBasis.TOTAL,
    security_product_names: Optional[Set[str]] = None,
) -> float:
    """Calculate associated closed-lost opportunity value."""
    total = Decimal("0.0")
    for opp in opportunities:
        if normalize_stage(opp.stage) == StageCategory.CLOSED_LOST:
            amt = get_opportunity_cad_amount(opp, basis, security_product_names)
            if amt is not None:
                total += Decimal(str(amt))
    return float(total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def calculate_weighted_pipeline(
    opportunities: Iterable[Opportunity],
    basis: AmountBasis = AmountBasis.TOTAL,
    security_product_names: Optional[Set[str]] = None,
) -> Tuple[float, int, int]:
    """Calculate weighted pipeline for open opportunities with known probabilities.

    Weighted Pipeline = Sum(Amount * Probability).
    Probability is normalized to 0.0 - 1.0 (e.g. 50 -> 0.50).
    Does NOT invent probabilities when missing.

    Returns:
        (weighted_sum, calculable_open_count, missing_prob_open_count)
    """
    total = Decimal("0.0")
    calculable_count = 0
    missing_prob_count = 0

    for opp in opportunities:
        if normalize_stage(opp.stage) == StageCategory.OPEN:
            amt = get_opportunity_cad_amount(opp, basis, security_product_names)
            if amt is not None:
                if opp.probability is not None and opp.probability >= 0:
                    prob_factor = Decimal(str(opp.probability / 100.0 if opp.probability > 1.0 else opp.probability))
                    total += Decimal(str(amt)) * prob_factor
                    calculable_count += 1
                else:
                    missing_prob_count += 1

    return float(total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)), calculable_count, missing_prob_count


def calculate_win_rate(opportunities: Iterable[Opportunity]) -> Optional[float]:
    """Calculate Win Rate percentage: Won / (Won + Lost) * 100.

    Excludes open and unknown stage opportunities. Returns None if denominator is 0.
    """
    won_count = 0
    lost_count = 0

    for opp in opportunities:
        cat = normalize_stage(opp.stage)
        if cat == StageCategory.CLOSED_WON:
            won_count += 1
        elif cat == StageCategory.CLOSED_LOST:
            lost_count += 1

    denominator = won_count + lost_count
    if denominator == 0:
        return None

    rate = (Decimal(str(won_count)) / Decimal(str(denominator))) * Decimal("100.0")
    return float(rate.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def calculate_average_opportunity_value(
    opportunities: Iterable[Opportunity],
    basis: AmountBasis = AmountBasis.TOTAL,
    security_product_names: Optional[Set[str]] = None,
) -> Optional[float]:
    """Calculate average CAD value for opportunities with valid monetary amounts.

    Excludes missing or unconverted monetary values from both numerator and denominator.
    """
    valid_amounts: List[Decimal] = []

    for opp in opportunities:
        amt = get_opportunity_cad_amount(opp, basis, security_product_names)
        if amt is not None:
            valid_amounts.append(Decimal(str(amt)))

    if not valid_amounts:
        return None

    avg = sum(valid_amounts) / Decimal(str(len(valid_amounts)))
    return float(avg.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def calculate_account_count(opportunities: Iterable[Opportunity]) -> int:
    """Count unique verified Salesforce account IDs represented across opportunities."""
    account_ids: Set[str] = set()
    for opp in opportunities:
        if opp.account_id:
            account_ids.add(opp.account_id)
    return len(account_ids)


def calculate_pipeline_attainment(
    open_pipeline: float,
    pipeline_target: Optional[float],
) -> Optional[float]:
    """Calculate Pipeline Target Attainment (%): Open Pipeline / Target * 100.

    Not capped at 100%. Returns None if target is missing or <= 0.
    """
    if pipeline_target is None or pipeline_target <= 0:
        return None
    ratio = (Decimal(str(open_pipeline)) / Decimal(str(pipeline_target))) * Decimal("100.0")
    return float(ratio.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def calculate_pipeline_coverage(
    open_pipeline: float,
    annual_quota: Optional[float],
) -> Optional[float]:
    """Calculate Pipeline Coverage multiplier (x): Open Pipeline / Annual Quota.

    Returns None if quota is missing or <= 0.
    """
    if annual_quota is None or annual_quota <= 0:
        return None
    coverage = Decimal(str(open_pipeline)) / Decimal(str(annual_quota))
    return float(coverage.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def calculate_quota_attainment(
    credited_sales: Optional[float],
    annual_quota: Optional[float],
) -> Optional[float]:
    """Calculate Official Quota Attainment (%): Credited Sales / Sales Quota * 100.

    Requires verified credited sales. Returns None if credited sales is unverified or quota is missing/<=0.
    """
    if credited_sales is None or annual_quota is None or annual_quota <= 0:
        return None
    ratio = (Decimal(str(credited_sales)) / Decimal(str(annual_quota))) * Decimal("100.0")
    return float(ratio.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def calculate_associated_closed_won_proxy(
    closed_won_value: float,
    annual_quota: Optional[float],
) -> Optional[float]:
    """Calculate Associated Closed-Won / Sales Quota percentage (sales proxy, not official quota attainment).

    Returns None if quota is missing or <= 0.
    """
    if annual_quota is None or annual_quota <= 0:
        return None
    ratio = (Decimal(str(closed_won_value)) / Decimal(str(annual_quota))) * Decimal("100.0")
    return float(ratio.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def calculate_target_gap(
    pipeline_target: Optional[float],
    open_pipeline: float,
) -> Optional[float]:
    """Calculate remaining pipeline target gap: Target - Actual Pipeline.

    Positive = gap remaining; Negative = pipeline exceeds target.
    Returns None if target is missing.
    """
    if pipeline_target is None:
        return None
    gap = Decimal(str(pipeline_target)) - Decimal(str(open_pipeline))
    return float(gap.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def resolve_aggregated_team_target(
    employees: List[Employee],
    target_configs: Dict[str, TargetConfig],
    include_manager: bool = False,
    plan_year: int = 2027,
) -> Tuple[TargetConfig, Dict[str, Any]]:
    """Aggregate individual employee targets into an Entire Team target.

    Supports two aggregation scopes:
      * include_manager=False: Direct reports only (standard sales aggregation).
      * include_manager=True: Manager and direct reports combined.

    Missing individual targets are NOT treated as zero. If any applicable employee is missing
    a target, the known subtotal is calculated, is_complete is marked False, and attainment
    must be withheld to avoid misleading unqualified figures.
    """
    if not include_manager:
        applicable = [e for e in employees if e.role != EmployeeRole.MANAGER]
    else:
        applicable = list(employees)

    configured_pipe_emps: List[Employee] = []
    missing_pipe_emps: List[Employee] = []
    sum_pipe = Decimal("0.0")

    configured_quota_emps: List[Employee] = []
    missing_quota_emps: List[Employee] = []
    sum_quota = Decimal("0.0")

    q_pipe_sums: Dict[str, Decimal] = {"Q1": Decimal("0.0"), "Q2": Decimal("0.0"), "Q3": Decimal("0.0"), "Q4": Decimal("0.0")}
    q_pipe_conf: Dict[str, List[Employee]] = {"Q1": [], "Q2": [], "Q3": [], "Q4": []}
    q_pipe_miss: Dict[str, List[Employee]] = {"Q1": [], "Q2": [], "Q3": [], "Q4": []}

    q_quota_sums: Dict[str, Decimal] = {"Q1": Decimal("0.0"), "Q2": Decimal("0.0"), "Q3": Decimal("0.0"), "Q4": Decimal("0.0")}

    for emp in applicable:
        t_cfg = target_configs.get(emp.employee_id)
        if t_cfg and t_cfg.target_year == plan_year:
            # Annual pipeline target
            pipe, _ = resolve_pipeline_target(t_cfg)
            if pipe is not None:
                sum_pipe += Decimal(str(pipe))
                configured_pipe_emps.append(emp)
            else:
                missing_pipe_emps.append(emp)

            # Annual quota
            if t_cfg.annual_quota is not None:
                sum_quota += Decimal(str(t_cfg.annual_quota))
                configured_quota_emps.append(emp)
            else:
                missing_quota_emps.append(emp)

            # Quarters
            for q in ("Q1", "Q2", "Q3", "Q4"):
                qp, _ = resolve_pipeline_target(t_cfg, quarter=q)
                if qp is not None:
                    q_pipe_sums[q] += Decimal(str(qp))
                    q_pipe_conf[q].append(emp)
                else:
                    q_pipe_miss[q].append(emp)

                qq = t_cfg.quarterly_quotas.get(q)
                if qq is not None:
                    q_quota_sums[q] += Decimal(str(qq))
        else:
            missing_pipe_emps.append(emp)
            missing_quota_emps.append(emp)
            for q in ("Q1", "Q2", "Q3", "Q4"):
                q_pipe_miss[q].append(emp)

    is_complete = len(applicable) > 0 and len(missing_pipe_emps) == 0
    is_partial = len(configured_pipe_emps) > 0 and len(missing_pipe_emps) > 0

    known_pipe = float(sum_pipe.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)) if configured_pipe_emps else None
    known_quota = float(sum_quota.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)) if configured_quota_emps else None

    q_targets = {
        q: (float(q_pipe_sums[q].quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)) if q_pipe_conf[q] else None)
        for q in ("Q1", "Q2", "Q3", "Q4")
    }
    q_quotas = {
        q: (float(q_quota_sums[q].quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)) if q_quota_sums[q] > 0 else None)
        for q in ("Q1", "Q2", "Q3", "Q4")
    }

    meta = {
        "mode": "aggregated",
        "include_manager": include_manager,
        "applicable_count": len(applicable),
        "configured_count": len(configured_pipe_emps),
        "missing_count": len(missing_pipe_emps),
        "missing_names": [e.display_name for e in missing_pipe_emps],
        "is_complete": is_complete,
        "is_partial": is_partial,
        "known_subtotal": known_pipe,
        "quarterly_complete": {q: (len(q_pipe_miss[q]) == 0 and len(q_pipe_conf[q]) > 0) for q in ("Q1", "Q2", "Q3", "Q4")},
        "quarterly_missing_names": {q: [e.display_name for e in q_pipe_miss[q]] for q in ("Q1", "Q2", "Q3", "Q4")},
    }

    agg_cfg = TargetConfig(
        entity_id="team_entire",
        target_year=plan_year,
        annual_quota=known_quota,
        annual_pipeline_target=known_pipe,
        quarterly_quotas=q_quotas,
        quarterly_pipeline_targets=q_targets,
        pipeline_coverage_multiplier=4.0,
        calculation_mode="aggregated",
        include_manager=include_manager,
    )

    return agg_cfg, meta


def resolve_pipeline_target(
    target_config: Optional[TargetConfig],
    quarter: Optional[str] = None,
) -> Tuple[Optional[float], str]:
    """Resolve pipeline target from direct configuration, aggregation, or derived via coverage multiplier.

    Returns:
        (target_amount, source_type) where source_type is 'configured', 'aggregated', 'derived', or 'unavailable'.
    """
    if not target_config:
        return None, "unavailable"

    is_agg = target_config.calculation_mode == "aggregated"

    if quarter:
        # Quarterly target lookup
        q_target = target_config.quarterly_pipeline_targets.get(quarter)
        if q_target is not None:
            return q_target, "aggregated" if is_agg else "configured"

        q_quota = target_config.quarterly_quotas.get(quarter)
        if q_quota is not None and target_config.pipeline_coverage_multiplier:
            derived = q_quota * target_config.pipeline_coverage_multiplier
            return derived, "derived"

        return None, "unavailable"

    # Annual target lookup
    if target_config.annual_pipeline_target is not None:
        return target_config.annual_pipeline_target, "aggregated" if is_agg else "configured"

    if target_config.annual_quota is not None and target_config.pipeline_coverage_multiplier:
        derived = target_config.annual_quota * target_config.pipeline_coverage_multiplier
        return derived, "derived"

    return None, "unavailable"


@dataclass
class QuarterlyMetrics:
    """Financial and pipeline metrics for a single calendar quarter."""
    quarter: str
    target_year: int
    opportunity_count: int = 0
    open_pipeline: float = 0.0
    qualified_pipeline: float = 0.0
    closed_won_value: float = 0.0
    closed_lost_value: float = 0.0
    weighted_pipeline: float = 0.0
    security_pipeline: float = 0.0
    oem_amount: float = 0.0
    quarterly_pipeline_target: Optional[float] = None
    pipeline_target_source: str = "unavailable"  # 'configured', 'derived', 'unavailable'
    pipeline_target_attainment: Optional[float] = None
    pipeline_target_gap: Optional[float] = None


@dataclass
class EmployeeMetrics:
    """Structured metric result for an individual employee or Entire Team."""
    entity_id: str
    display_name: str
    target_year: int
    amount_basis: AmountBasis = AmountBasis.TOTAL
    applied_filters: Dict[str, Any] = field(default_factory=dict)

    # Opportunity & Account counts
    opportunity_count: int = 0
    account_count: int = 0

    # Pipeline values (CAD)
    open_pipeline: float = 0.0
    qualified_pipeline: float = 0.0
    closed_won_value: float = 0.0
    closed_lost_value: float = 0.0
    weighted_pipeline: float = 0.0
    weighted_coverage_ratio: float = 1.0  # Fraction of open opps with valid probability

    # Product breakdowns (CAD)
    security_pipeline: float = 0.0
    oem_pipeline: float = 0.0

    # Rate and average metrics
    win_rate: Optional[float] = None
    average_opportunity_value: Optional[float] = None

    # Target & Quota metrics
    annual_quota: Optional[float] = None
    annual_pipeline_target: Optional[float] = None
    pipeline_target_source: str = "unavailable"
    pipeline_coverage: Optional[float] = None
    pipeline_target_attainment: Optional[float] = None
    remaining_pipeline_target_gap: Optional[float] = None

    # Official Quota vs Associated Proxy
    verified_credited_sales: Optional[float] = None
    official_quota_attainment: Optional[float] = None
    official_quota_attainment_reason: str = "Credited sales unverified from Opportunity Team membership alone"
    associated_closed_won_proxy: Optional[float] = None

    # Quarterly performance breakdown (Q1-Q4)
    quarterly: Dict[str, QuarterlyMetrics] = field(default_factory=dict)

    # Diagnostics summary
    data_quality: Dict[str, Any] = field(default_factory=dict)


@dataclass
class TeamComparisonResult:
    """Comparison table results for all configured employees and Entire Team."""
    target_year: int
    amount_basis: AmountBasis
    employee_metrics: List[EmployeeMetrics]
    team_metrics: EmployeeMetrics
    filters_applied: Dict[str, Any] = field(default_factory=dict)


@dataclass
class DataQualityReport:
    """Comprehensive data quality and collection completeness diagnostics."""
    total_discovered_opportunities: int = 0
    verified_relevant_opportunities: int = 0
    verified_unrelated_opportunities: int = 0
    unverified_opportunities: int = 0
    duplicate_opportunities_count: int = 0
    conflicting_duplicate_records: int = 0
    unknown_stage_count: int = 0
    missing_close_dates_count: int = 0
    missing_amounts_count: int = 0
    unconverted_currencies_count: int = 0
    missing_probabilities_count: int = 0
    product_extraction_failures_count: int = 0
    unclassified_product_lines_count: int = 0
    missing_target_configs_count: int = 0
    collection_completeness: str = "complete"  # "complete", "partial", "degraded"
    diagnostics_notes: List[str] = field(default_factory=list)


def calculate_quarterly_metrics(
    opportunities: Iterable[Opportunity],
    target_config: Optional[TargetConfig] = None,
    plan_year: int = 2027,
    basis: AmountBasis = AmountBasis.TOTAL,
    security_product_names: Optional[Set[str]] = None,
    oem_product_names: Optional[Set[str]] = None,
    qualified_stages: Optional[Set[str]] = None,
) -> Dict[str, QuarterlyMetrics]:
    """Calculate quarterly metrics for Q1, Q2, Q3, and Q4 for the selected plan year."""
    opps_by_q: Dict[str, List[Opportunity]] = {"Q1": [], "Q2": [], "Q3": [], "Q4": []}

    for opp in opportunities:
        y, q = parse_close_date_quarter(opp.close_date)
        if y == plan_year and q in opps_by_q:
            opps_by_q[q].append(opp)

    quarterly_results: Dict[str, QuarterlyMetrics] = {}

    for q in ("Q1", "Q2", "Q3", "Q4"):
        q_opps = opps_by_q[q]
        q_target, q_source = resolve_pipeline_target(target_config, quarter=q)

        open_pipe = calculate_open_pipeline(q_opps, basis, security_product_names)
        qual_pipe = calculate_qualified_pipeline(q_opps, basis, security_product_names, qualified_stages)
        won_val = calculate_closed_won(q_opps, basis, security_product_names)
        lost_val = calculate_closed_lost(q_opps, basis, security_product_names)
        weighted_val, _, _ = calculate_weighted_pipeline(q_opps, basis, security_product_names)

        # Product breakdown
        sec_pipe = calculate_open_pipeline(q_opps, AmountBasis.SECURITY, security_product_names)
        oem_total = Decimal("0.0")
        for o in q_opps:
            if normalize_stage(o.stage) == StageCategory.OPEN:
                p_totals = calculate_product_totals(o, security_product_names, oem_product_names)
                if p_totals.get("oem_amount") is not None:
                    oem_total += Decimal(str(p_totals["oem_amount"]))

        attainment = calculate_pipeline_attainment(open_pipe, q_target)
        gap = calculate_target_gap(q_target, open_pipe)

        quarterly_results[q] = QuarterlyMetrics(
            quarter=q,
            target_year=plan_year,
            opportunity_count=len(q_opps),
            open_pipeline=open_pipe,
            qualified_pipeline=qual_pipe,
            closed_won_value=won_val,
            closed_lost_value=lost_val,
            weighted_pipeline=weighted_val,
            security_pipeline=sec_pipe,
            oem_amount=float(oem_total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)),
            quarterly_pipeline_target=q_target,
            pipeline_target_source=q_source,
            pipeline_target_attainment=attainment,
            pipeline_target_gap=gap,
        )

    return quarterly_results


def calculate_scope_metrics(
    entity_id: str,
    display_name: str,
    scope_opps: Iterable[Opportunity],
    target_config: Optional[TargetConfig] = None,
    plan_year: int = 2027,
    quarter: Optional[str] = None,
    basis: AmountBasis = AmountBasis.TOTAL,
    security_product_names: Optional[Set[str]] = None,
    oem_product_names: Optional[Set[str]] = None,
    stage_filter: Optional[str] = None,
    owner_filter: Optional[str] = None,
    account_filter: Optional[str] = None,
    qualified_stages: Optional[Set[str]] = None,
    filtered_opps: Optional[List[Opportunity]] = None,
) -> EmployeeMetrics:
    """Calculate complete metrics for an already-scoped set of opportunities.

    `scope_opps` is the employee (or deduplicated Entire Team) membership scope, before any
    analytical filter. The annual/quarterly breakdown is always computed from `scope_opps`
    for `plan_year` so it is never affected by analytical filters.

    By default the headline figures are computed on `scope_opps` narrowed by `plan_year`,
    `quarter`, `stage_filter`, `owner_filter` and `account_filter`. A caller that needs
    richer (multi-select) filtering can pass its own `filtered_opps`; every figure is still
    produced by the same validated primitives below.
    """
    scope_list = list(scope_opps)
    if filtered_opps is None:
        filtered_opps = _apply_filters(
            scope_list,
            plan_year=plan_year,
            quarter=quarter,
            stage_filter=stage_filter,
            owner_filter=owner_filter,
            account_filter=account_filter,
        )

    open_pipe = calculate_open_pipeline(filtered_opps, basis, security_product_names)
    qual_pipe = calculate_qualified_pipeline(filtered_opps, basis, security_product_names, qualified_stages)
    won_val = calculate_closed_won(filtered_opps, basis, security_product_names)
    lost_val = calculate_closed_lost(filtered_opps, basis, security_product_names)
    weighted_val, calc_prob_cnt, miss_prob_cnt = calculate_weighted_pipeline(filtered_opps, basis, security_product_names)
    total_open_cnt = calc_prob_cnt + miss_prob_cnt
    prob_cov = (calc_prob_cnt / total_open_cnt) if total_open_cnt > 0 else 1.0

    sec_pipe = calculate_open_pipeline(filtered_opps, AmountBasis.SECURITY, security_product_names)
    oem_pipe = Decimal("0.0")
    for o in filtered_opps:
        if normalize_stage(o.stage) == StageCategory.OPEN:
            pt = calculate_product_totals(o, security_product_names, oem_product_names)
            if pt.get("oem_amount") is not None:
                oem_pipe += Decimal(str(pt["oem_amount"]))

    win_rate = calculate_win_rate(filtered_opps)
    avg_val = calculate_average_opportunity_value(filtered_opps, basis, security_product_names)
    acct_cnt = calculate_account_count(filtered_opps)

    # Target resolutions
    pipe_target, target_source = resolve_pipeline_target(target_config, quarter=quarter)
    annual_quota = target_config.annual_quota if target_config else None

    coverage = calculate_pipeline_coverage(open_pipe, annual_quota)
    attainment = calculate_pipeline_attainment(open_pipe, pipe_target)
    gap = calculate_target_gap(pipe_target, open_pipe)

    # Official quota attainment vs Closed-won proxy
    credited_sales = target_config.verified_credited_sales if target_config else None
    if credited_sales is not None:
        official_attainment = calculate_quota_attainment(credited_sales, annual_quota)
        attainment_reason = "Verified credited sales available"
    else:
        official_attainment = None
        attainment_reason = "Opportunity Team membership alone is insufficient to establish official credited sales revenue"

    closed_won_proxy = calculate_associated_closed_won_proxy(won_val, annual_quota)

    # Quarterly breakdown (calculated on the year-scoped membership scope, never on analytical filters)
    quarterly_data = calculate_quarterly_metrics(
        scope_list,
        target_config=target_config,
        plan_year=plan_year,
        basis=basis,
        security_product_names=security_product_names,
        oem_product_names=oem_product_names,
        qualified_stages=qualified_stages,
    )

    applied_filters = {
        "target_year": plan_year,
        "quarter": quarter,
        "basis": basis.value,
        "stage": stage_filter,
        "owner": owner_filter,
        "account": account_filter,
    }

    return EmployeeMetrics(
        entity_id=entity_id,
        display_name=display_name,
        target_year=plan_year,
        amount_basis=basis,
        applied_filters=applied_filters,
        opportunity_count=len(filtered_opps),
        account_count=acct_cnt,
        open_pipeline=open_pipe,
        qualified_pipeline=qual_pipe,
        closed_won_value=won_val,
        closed_lost_value=lost_val,
        weighted_pipeline=weighted_val,
        weighted_coverage_ratio=round(prob_cov, 2),
        security_pipeline=sec_pipe,
        oem_pipeline=float(oem_pipe.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)),
        win_rate=win_rate,
        average_opportunity_value=avg_val,
        annual_quota=annual_quota,
        annual_pipeline_target=pipe_target,
        pipeline_target_source=target_source,
        pipeline_coverage=coverage,
        pipeline_target_attainment=attainment,
        remaining_pipeline_target_gap=gap,
        verified_credited_sales=credited_sales,
        official_quota_attainment=official_attainment,
        official_quota_attainment_reason=attainment_reason,
        associated_closed_won_proxy=closed_won_proxy,
        quarterly=quarterly_data,
        data_quality={"missing_probability_open_count": miss_prob_cnt},
    )


def calculate_employee_metrics(
    employee_id: str,
    display_name: str,
    opportunities: Iterable[Opportunity],
    target_config: Optional[TargetConfig] = None,
    plan_year: int = 2027,
    quarter: Optional[str] = None,
    basis: AmountBasis = AmountBasis.TOTAL,
    security_product_names: Optional[Set[str]] = None,
    oem_product_names: Optional[Set[str]] = None,
    stage_filter: Optional[str] = None,
    owner_filter: Optional[str] = None,
    account_filter: Optional[str] = None,
    qualified_stages: Optional[Set[str]] = None,
) -> EmployeeMetrics:
    """Calculate complete financial and performance metrics for a specific employee."""
    return calculate_scope_metrics(
        entity_id=employee_id,
        display_name=display_name,
        scope_opps=filter_by_employee(opportunities, employee_id),
        target_config=target_config,
        plan_year=plan_year,
        quarter=quarter,
        basis=basis,
        security_product_names=security_product_names,
        oem_product_names=oem_product_names,
        stage_filter=stage_filter,
        owner_filter=owner_filter,
        account_filter=account_filter,
        qualified_stages=qualified_stages,
    )


def calculate_team_metrics(
    opportunities: Iterable[Opportunity],
    target_config: Optional[TargetConfig] = None,
    employee_ids: Optional[List[str]] = None,
    display_name: str = "Entire Team",
    plan_year: int = 2027,
    quarter: Optional[str] = None,
    basis: AmountBasis = AmountBasis.TOTAL,
    security_product_names: Optional[Set[str]] = None,
    oem_product_names: Optional[Set[str]] = None,
    stage_filter: Optional[str] = None,
    owner_filter: Optional[str] = None,
    account_filter: Optional[str] = None,
    qualified_stages: Optional[Set[str]] = None,
    employees: Optional[List[Employee]] = None,
    target_configs: Optional[Dict[str, TargetConfig]] = None,
) -> EmployeeMetrics:
    """Calculate consolidated metrics for the Entire Team view.

    Uses deduplicated union of opportunities so each unique opportunity is counted once.
    Does NOT sum individual employee pipelines. Supports both independently configured
    and aggregated individual target modes.
    """
    team_cfg = target_config
    team_meta: Optional[Dict[str, Any]] = None

    if team_cfg and team_cfg.calculation_mode == "aggregated" and employees and target_configs:
        team_cfg, team_meta = resolve_aggregated_team_target(
            employees=employees,
            target_configs=target_configs,
            include_manager=team_cfg.include_manager,
            plan_year=plan_year,
        )

    m = calculate_scope_metrics(
        entity_id="team_entire",
        display_name=display_name,
        scope_opps=filter_entire_team(opportunities, employee_ids),
        target_config=team_cfg,
        plan_year=plan_year,
        quarter=quarter,
        basis=basis,
        security_product_names=security_product_names,
        oem_product_names=oem_product_names,
        stage_filter=stage_filter,
        owner_filter=owner_filter,
        account_filter=account_filter,
        qualified_stages=qualified_stages,
    )

    if team_meta is not None:
        m.data_quality["team_target_meta"] = team_meta
        if not team_meta.get("is_complete", False):
            # Incomplete aggregated target: withhold unqualified attainment and gap
            m.pipeline_target_source = "aggregated_incomplete"
            m.pipeline_target_attainment = None
            m.remaining_pipeline_target_gap = None
            for q in ("Q1", "Q2", "Q3", "Q4"):
                if q in m.quarterly:
                    q_complete = team_meta.get("quarterly_complete", {}).get(q, False)
                    if not q_complete:
                        m.quarterly[q].pipeline_target_source = "aggregated_incomplete"
                        m.quarterly[q].pipeline_target_attainment = None
                        m.quarterly[q].pipeline_target_gap = None

    return m


def calculate_team_comparison(
    opportunities: Iterable[Opportunity],
    employees: List[Employee],
    target_configs: Dict[str, TargetConfig],
    plan_year: int = 2027,
    quarter: Optional[str] = None,
    basis: AmountBasis = AmountBasis.TOTAL,
    stage_filter: Optional[str] = None,
    owner_filter: Optional[str] = None,
    account_filter: Optional[str] = None,
    security_product_names: Optional[Set[str]] = None,
    oem_product_names: Optional[Set[str]] = None,
    qualified_stages: Optional[Set[str]] = None,
) -> TeamComparisonResult:
    """Calculate comparison metrics for all configured employees and Entire Team."""
    emp_metrics_list: List[EmployeeMetrics] = []
    all_emp_ids = [e.employee_id for e in employees]

    for emp in employees:
        t_cfg = target_configs.get(emp.employee_id)
        m = calculate_employee_metrics(
            employee_id=emp.employee_id,
            display_name=emp.display_name,
            opportunities=opportunities,
            target_config=t_cfg,
            plan_year=plan_year,
            quarter=quarter,
            basis=basis,
            security_product_names=security_product_names,
            oem_product_names=oem_product_names,
            stage_filter=stage_filter,
            owner_filter=owner_filter,
            account_filter=account_filter,
            qualified_stages=qualified_stages,
        )
        emp_metrics_list.append(m)

    team_cfg = target_configs.get("team_entire")
    team_metrics = calculate_team_metrics(
        opportunities=opportunities,
        target_config=team_cfg,
        employee_ids=all_emp_ids,
        display_name="Entire Team",
        plan_year=plan_year,
        quarter=quarter,
        basis=basis,
        security_product_names=security_product_names,
        oem_product_names=oem_product_names,
        stage_filter=stage_filter,
        owner_filter=owner_filter,
        account_filter=account_filter,
        qualified_stages=qualified_stages,
        employees=employees,
        target_configs=target_configs,
    )

    filters_applied = {
        "target_year": plan_year,
        "quarter": quarter,
        "basis": basis.value,
        "stage": stage_filter,
        "owner": owner_filter,
        "account": account_filter,
    }

    return TeamComparisonResult(
        target_year=plan_year,
        amount_basis=basis,
        employee_metrics=emp_metrics_list,
        team_metrics=team_metrics,
        filters_applied=filters_applied,
    )


def calculate_data_quality(
    opportunities: Iterable[Opportunity],
    target_configs: Optional[Dict[str, TargetConfig]] = None,
    employees: Optional[List[Employee]] = None,
    security_product_names: Optional[Set[str]] = None,
    oem_product_names: Optional[Set[str]] = None,
    collection_scope: Optional[CadenceCollectionScope] = None,
) -> DataQualityReport:
    """Compute structured data quality and completeness diagnostics.

    `collection_scope` (Cadence) is optional: when given, an unverified/mismatched filter state or a
    non-complete scope collection prevents the collection from being reported as complete.
    """
    opp_list = list(opportunities)
    sec_names = {p.lower() for p in security_product_names} if security_product_names else set()
    oem_names = {p.lower() for p in oem_product_names} if oem_product_names else set()

    total_discovered = len(opp_list)
    verified_rel = 0
    verified_unrel = 0
    unverified = 0
    unknown_stage = 0
    missing_close_dates = 0
    missing_amounts = 0
    unconverted_currencies = 0
    missing_probs = 0
    prod_failures = 0
    failed_extractions = 0
    unclassified_lines = 0
    conflicts_count = 0
    diagnostics_notes: List[str] = []

    seen_opp_ids: Set[str] = set()
    dup_count = 0

    for opp in opp_list:
        if opp.opportunity_id in seen_opp_ids:
            dup_count += 1
        seen_opp_ids.add(opp.opportunity_id)

        if opp.conflicts:
            conflicts_count += len(opp.conflicts)

        # Verification status classification
        if opp.verification_status == MembershipVerificationStatus.VERIFIED_MATCHED:
            verified_rel += 1
        elif opp.verification_status in (
            MembershipVerificationStatus.VERIFIED_NO_MATCH,
            MembershipVerificationStatus.VERIFIED_EMPTY,
        ):
            verified_unrel += 1
        else:
            unverified += 1

        # Stage quality
        if normalize_stage(opp.stage) == StageCategory.UNKNOWN:
            unknown_stage += 1

        # Close date quality
        y, q = parse_close_date_quarter(opp.close_date)
        if y is None:
            missing_close_dates += 1

        # Monetary quality
        if opp.original_amount is None or (opp.original_amount == 0 and opp.cad_amount is None):
            missing_amounts += 1
        elif opp.original_currency.upper() != "CAD" and opp.cad_amount is None:
            unconverted_currencies += 1

        # Probability quality on open opps
        if normalize_stage(opp.stage) == StageCategory.OPEN and opp.probability is None:
            missing_probs += 1

        # Product extraction quality
        if opp.product_extraction_status in ("failed", "pending") and not opp.products:
            prod_failures += 1
            if opp.product_extraction_status == "failed":
                failed_extractions += 1

        for p in opp.products:
            p_name = p.product_name.strip().lower()
            is_class = (p_name in sec_names) or (p_name in oem_names) or ("is_security" in p.raw_attributes or "is_oem" in p.raw_attributes)
            if not is_class:
                unclassified_lines += 1

    # Missing target configurations
    missing_targets = 0
    if employees and target_configs is not None:
        for e in employees:
            cfg = target_configs.get(e.employee_id)
            if not cfg or (cfg.annual_quota is None and cfg.annual_pipeline_target is None):
                missing_targets += 1

    # Cadence scope assessment (requested filters must have been observed as applied)
    scope_gap = False
    if collection_scope is not None:
        sv = collection_scope.verification_status
        if sv != ScopeVerificationStatus.VERIFIED:
            scope_gap = True
            diagnostics_notes.append(
                f"Cadence scope filters are {sv.value.replace('_', ' ')}"
                + (f" (not observed: {', '.join(collection_scope.unobserved_filters)})" if collection_scope.unobserved_filters else "")
                + "."
            )
        if (collection_scope.completeness_status or "").lower() != "complete":
            scope_gap = True
            diagnostics_notes.append(
                f"Cadence scope collection completeness is {collection_scope.completeness_status or 'unknown'}."
            )

    # Completeness assessment
    if unverified > 0 or conflicts_count > 0 or unconverted_currencies > 0 or failed_extractions > 0 or scope_gap:
        completeness = "partial" if verified_rel > 0 else "degraded"
    else:
        completeness = "complete"

    if failed_extractions > 0:
        diagnostics_notes.append(
            f"{failed_extractions} opportunity(ies) have failed product extraction, so Security-only amounts are incomplete."
        )

    if unconverted_currencies > 0:
        diagnostics_notes.append(f"{unconverted_currencies} opportunity(ies) with non-CAD currencies have no verified CAD conversion.")
    if unverified > 0:
        diagnostics_notes.append(f"{unverified} opportunity(ies) have unverified Opportunity Team membership.")
    if unknown_stage > 0:
        diagnostics_notes.append(f"{unknown_stage} opportunity(ies) have unmapped stage names.")
    if missing_close_dates > 0:
        diagnostics_notes.append(f"{missing_close_dates} opportunity(ies) are missing valid close dates.")

    return DataQualityReport(
        total_discovered_opportunities=total_discovered,
        verified_relevant_opportunities=verified_rel,
        verified_unrelated_opportunities=verified_unrel,
        unverified_opportunities=unverified,
        duplicate_opportunities_count=dup_count,
        conflicting_duplicate_records=conflicts_count,
        unknown_stage_count=unknown_stage,
        missing_close_dates_count=missing_close_dates,
        missing_amounts_count=missing_amounts,
        unconverted_currencies_count=unconverted_currencies,
        missing_probabilities_count=missing_probs,
        product_extraction_failures_count=prod_failures,
        unclassified_product_lines_count=unclassified_lines,
        missing_target_configs_count=missing_targets,
        collection_completeness=completeness,
        diagnostics_notes=diagnostics_notes,
    )


def _apply_filters(
    opportunities: Iterable[Opportunity],
    plan_year: Optional[int] = None,
    quarter: Optional[str] = None,
    stage_filter: Optional[str] = None,
    owner_filter: Optional[str] = None,
    account_filter: Optional[str] = None,
) -> List[Opportunity]:
    """Helper to apply standard analytical filters to a collection of opportunities."""
    filtered: List[Opportunity] = []

    for opp in opportunities:
        # Year & Quarter filtering
        if plan_year is not None or quarter is not None:
            y, q = parse_close_date_quarter(opp.close_date)
            if plan_year is not None and y != plan_year:
                continue
            if quarter is not None and q != quarter:
                continue

        # Stage filtering
        if stage_filter:
            if stage_filter.lower() == "open" and normalize_stage(opp.stage) != StageCategory.OPEN:
                continue
            elif stage_filter.lower() == "closed won" and normalize_stage(opp.stage) != StageCategory.CLOSED_WON:
                continue
            elif stage_filter.lower() == "closed lost" and normalize_stage(opp.stage) != StageCategory.CLOSED_LOST:
                continue
            elif stage_filter.lower() not in ("open", "closed won", "closed lost"):
                if opp.stage.strip().lower() != stage_filter.strip().lower():
                    continue

        # Owner filtering
        if owner_filter:
            if opp.owner.strip().lower() != owner_filter.strip().lower():
                continue

        # Account filtering
        if account_filter:
            if (
                opp.account_id.strip().lower() != account_filter.strip().lower()
                and opp.account_name.strip().lower() != account_filter.strip().lower()
            ):
                continue

        filtered.append(opp)

    return filtered
