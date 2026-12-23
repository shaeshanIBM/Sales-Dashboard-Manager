"""Presentation-layer view model for the manager dashboard (Milestone 4).

Everything here is a thin adapter around the validated Milestone 2/3 modules:

* membership scope  -> `association.filter_by_employee` / `filter_entire_team` (verified Opportunity Team
                       membership, per opportunity)
* every financial figure -> `metrics.calculate_*` (via `calculate_scope_metrics`)

No financial formula is re-implemented in this module. It only (a) chooses the scope,
(b) applies the multi-select analytical filters, (c) formats figures and labels their
completeness, and (d) shapes tables/charts for Streamlit.

Streamlit is intentionally not imported so that all behaviour is unit-testable.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field, replace
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import pandas as pd

from dashboard.association import filter_by_employee, filter_entire_team
from dashboard.classification import count_unclassified_lines
from dashboard.datasets import (
    STATUS_ERROR,
    STATUS_MEMBERSHIP_UNAVAILABLE,
    STATUS_NO_DATA,
    STATUS_OK,
    STATUS_SETUP_REQUIRED,
    TEAM_ENTITY_ID,
    DashboardDataset,
)
from dashboard.metrics import (
    AmountBasis,
    DEFAULT_QUALIFIED_STAGES,
    DataQualityReport,
    EmployeeMetrics,
    StageCategory,
    TeamComparisonResult,
    calculate_closed_lost,
    calculate_closed_won,
    calculate_data_quality,
    calculate_open_pipeline,
    calculate_product_totals,
    calculate_scope_metrics,
    calculate_team_comparison,
    calculate_team_metrics,
    get_opportunity_cad_amount,
    resolve_aggregated_team_target,
    is_stage_qualified,
    normalize_stage,
    parse_close_date_quarter,
)
from dashboard.models import CadenceCollectionScope, Opportunity, ScopeVerificationStatus, TargetConfig

NO_CLOSE_DATE = "No close date"
QUARTERS = ("Q1", "Q2", "Q3", "Q4")

OFFICIAL_QUOTA_UNAVAILABLE = "Unavailable — verified sales credit not provided."


# --------------------------------------------------------------------------- formatting
def fmt_cad(value: Optional[float], decimals: int = 0) -> str:
    """Consistent CAD formatting. Never renders a missing value as zero."""
    if value is None:
        return "N/A"
    sign = "-" if value < 0 else ""
    return f"{sign}${abs(value):,.{decimals}f}"


def fmt_pct(value: Optional[float]) -> str:
    return "N/A" if value is None else f"{value:,.1f}%"


def fmt_multiple(value: Optional[float]) -> str:
    return "N/A" if value is None else f"{value:,.2f}x"


def describe_gap(gap: Optional[float]) -> str:
    """Pipeline target gap in plain words (gap = target - pipeline)."""
    if gap is None:
        return "N/A — no target configured"
    if gap > 0:
        return f"{fmt_cad(gap)} remaining to target"
    if gap < 0:
        return f"{fmt_cad(-gap)} above target"
    return "At target"


def target_source_label(source: str, meta: Optional[Dict[str, Any]] = None) -> str:
    if source == "configured":
        return "Directly configured"
    if source == "derived":
        return "Derived from quota × coverage multiplier"
    if source == "aggregated":
        if meta:
            scope_desc = "all team members" if meta.get("include_manager") else "direct reports"
            count = meta.get("configured_count", 0)
            total = meta.get("applicable_count", 0)
            return f"Sum of {scope_desc}' targets ({count} of {total} configured)"
        return "Sum of applicable individual targets"
    if source == "aggregated_incomplete":
        if meta:
            scope_desc = "all team members" if meta.get("include_manager") else "direct reports"
            count = meta.get("configured_count", 0)
            total = meta.get("applicable_count", 0)
            return f"Sum of {scope_desc}' targets — incomplete ({count} of {total} configured)"
        return "Sum of individual targets (incomplete subtotal)"
    return "Not configured"


def official_quota_text(m: EmployeeMetrics) -> str:
    if m.official_quota_attainment is not None:
        return f"{m.official_quota_attainment:,.1f}% (verified credited sales ÷ annual sales quota)"
    if m.verified_credited_sales is not None:
        return "Unavailable — annual sales quota not configured."
    return OFFICIAL_QUOTA_UNAVAILABLE


def proxy_text(m: EmployeeMetrics) -> str:
    if m.associated_closed_won_proxy is None:
        return "N/A — no annual sales quota configured"
    return (f"{m.associated_closed_won_proxy:,.1f}% — associated closed-won ÷ annual sales quota "
            "(proxy, NOT official quota attainment)")


# --------------------------------------------------------------------------- views
@dataclass(frozen=True)
class ViewOption:
    view_id: str
    label: str
    is_team: bool = False


def view_options(ds: DashboardDataset) -> List[ViewOption]:
    """Six views for the production/sample configuration: manager, direct reports, Entire Team."""
    opts: List[ViewOption] = []
    for i, e in enumerate(ds.employees):
        opts.append(ViewOption(e.employee_id, f"{e.display_name} — My View" if i == 0 else e.display_name))
    if ds.employees:
        opts.append(ViewOption(TEAM_ENTITY_ID, "Entire Team", is_team=True))
    return opts


def default_view_id(ds: DashboardDataset) -> Optional[str]:
    return ds.employees[0].employee_id if ds.employees else None


def valid_view_id(ds: DashboardDataset, view_id: Optional[str]) -> Optional[str]:
    ids = {o.view_id for o in view_options(ds)}
    return view_id if view_id in ids else default_view_id(ds)


def view_label(ds: DashboardDataset, view_id: str) -> str:
    for o in view_options(ds):
        if o.view_id == view_id:
            return o.label
    return view_id


def view_display_name(ds: DashboardDataset, view_id: str) -> str:
    if view_id == TEAM_ENTITY_ID:
        return "Entire Team"
    for e in ds.employees:
        if e.employee_id == view_id:
            return e.display_name
    return view_id


def scope_for_view(ds: DashboardDataset, view_id: str) -> List[Opportunity]:
    """Membership scope (before any analytical filter) using the validated association filters.

    For a dataset from `load_dataset_cached` the list is computed once and shared: callers must not modify it.
    """
    def compute() -> List[Opportunity]:
        if view_id == TEAM_ENTITY_ID:
            return filter_entire_team(ds.opportunities, ds.employee_ids)
        return filter_by_employee(ds.opportunities, view_id)

    return ds.derive(("scope", view_id), compute)


def target_for_view(ds: DashboardDataset, view_id: str) -> Optional[TargetConfig]:
    if view_id == TEAM_ENTITY_ID:
        raw_cfg = ds.target_configs.get(TEAM_ENTITY_ID)
        if raw_cfg is not None and raw_cfg.calculation_mode == "aggregated":
            agg_cfg, meta = resolve_aggregated_team_target(
                employees=ds.employees,
                target_configs=ds.target_configs,
                include_manager=raw_cfg.include_manager,
                plan_year=ds.plan_year,
            )
            agg_cfg.verified_credited_sales = raw_cfg.verified_credited_sales
            return agg_cfg
        return raw_cfg if raw_cfg is not None and raw_cfg.target_year == ds.plan_year else None

    cfg = ds.target_configs.get(view_id)
    return cfg if cfg is not None and cfg.target_year == ds.plan_year else None


def employee_names(ds: DashboardDataset, ids: Iterable[str]) -> List[str]:
    by_id = {e.employee_id: e.display_name for e in ds.employees}
    return [by_id[i] for i in ids if i in by_id]


def view_role_title(ds: DashboardDataset, view_id: str) -> str:
    """Plain-language role title for the selected view."""
    if view_id == TEAM_ENTITY_ID:
        return "Entire Team (Deduplicated)"
    if ds.employees and view_id == ds.employees[0].employee_id:
        return "Associate Partner (Manager View)"
    return "Direct Report (Team Member View)"


def view_scope_help(ds: DashboardDataset, view_id: str) -> str:
    """Concise plain-language explanation of what is in the selected view."""
    if view_id == TEAM_ENTITY_ID:
        return "Viewing the deduplicated union of opportunities across all team members. Shared opportunities on multi-member accounts are counted once."
    if ds.employees and view_id == ds.employees[0].employee_id:
        return (f"Viewing opportunities where {ds.employees[0].display_name} is listed on the Opportunity Team. "
                "Opportunity Team membership is the sole criterion for association.")
    name = view_display_name(ds, view_id)
    return (f"Viewing opportunities where {name} is listed on the Opportunity Team. "
            "Filters local opportunity records; does not impersonate the employee or access their account.")


def data_freshness_badge(ds: DashboardDataset) -> Tuple[str, str]:
    """Return (badge_text, level) for dataset freshness."""
    if ds.is_sample:
        return "SYNTHETIC SAMPLE", "warning"
    if not ds.collected_at:
        return "NOT YET COLLECTED", "info"
    if ds.stale_reasons:
        return "STALE SNAPSHOT (>24H)", "warning"
    return "FRESH SNAPSHOT (<24H)", "success"


def cadence_scope_vs_plan_year_explanation(ds: DashboardDataset) -> str:
    """Explain the difference between the 4-quarter rolling Cadence collection window and the FY reporting scope."""
    return (f"Cadence collection captures a 4-quarter rolling window (NQ, NQ+1, NQ+2, NQ+3) of forward-looking pipeline. "
            f"The dashboard financial overview and KPI cards report on the FY{ds.plan_year} Plan Year (close dates Jan 1 – Dec 31). "
            "Opportunities with close dates in other calendar years are included in the opportunity table and filtered analytics.")


# --------------------------------------------------------------------------- filters
def quarter_label(opp: Opportunity) -> str:
    y, q = parse_close_date_quarter(opp.close_date)
    return f"{y} {q}" if y and q else NO_CLOSE_DATE


def month_label(opp: Opportunity) -> Optional[str]:
    y, _ = parse_close_date_quarter(opp.close_date)
    if not y:
        return None
    s = (opp.close_date or "").strip().split("T")[0].replace("/", "-")
    parts = s.split("-")
    return f"{int(parts[0]):04d}-{int(parts[1]):02d}"


def account_key(opp: Opportunity) -> str:
    return opp.account_id or opp.account_name


@dataclass(frozen=True)
class AnalyticalFilters:
    """Christian's original multi-select filters. Empty tuple = no restriction."""
    quarters: Tuple[str, ...] = ()
    accounts: Tuple[str, ...] = ()   # account keys (Salesforce account id)
    stages: Tuple[str, ...] = ()
    owners: Tuple[str, ...] = ()

    @property
    def is_active(self) -> bool:
        return bool(self.quarters or self.accounts or self.stages or self.owners)


@dataclass
class FilterOptions:
    quarters: List[str]
    accounts: List[Tuple[str, str]]  # (key, label)
    stages: List[str]
    owners: List[str]


def filter_options(scope_opps: Sequence[Opportunity]) -> FilterOptions:
    """Choices available within the membership scope (so they change with the employee view)."""
    quarters = sorted({quarter_label(o) for o in scope_opps}, key=lambda s: (s == NO_CLOSE_DATE, s))
    names: Dict[str, str] = {}
    for o in scope_opps:
        names[account_key(o)] = o.account_name
    name_counts = Counter(names.values())
    dup = {n for n, c in name_counts.items() if c > 1}
    accounts = sorted(
        ((k, f"{n} ({k})" if n in dup else n) for k, n in names.items()),
        key=lambda t: t[1].lower(),
    )
    stages = sorted({o.stage for o in scope_opps if o.stage})
    owners = sorted({o.owner for o in scope_opps if o.owner})
    return FilterOptions(quarters, accounts, stages, owners)


def prune_filters(f: AnalyticalFilters, opts: FilterOptions) -> AnalyticalFilters:
    """Drop selections that are not available in the current employee scope."""
    keys = {k for k, _ in opts.accounts}
    return AnalyticalFilters(
        quarters=tuple(v for v in f.quarters if v in opts.quarters),
        accounts=tuple(v for v in f.accounts if v in keys),
        stages=tuple(v for v in f.stages if v in opts.stages),
        owners=tuple(v for v in f.owners if v in opts.owners),
    )


def apply_filters(scope_opps: Iterable[Opportunity], f: AnalyticalFilters) -> List[Opportunity]:
    """Apply analytical filters AFTER membership scoping. Owner is purely analytical."""
    out: List[Opportunity] = []
    for o in scope_opps:
        if f.quarters and quarter_label(o) not in f.quarters:
            continue
        if f.accounts and account_key(o) not in f.accounts:
            continue
        if f.stages and o.stage not in f.stages:
            continue
        if f.owners and o.owner not in f.owners:
            continue
        out.append(o)
    return out


def describe_filters(f: AnalyticalFilters, opts: FilterOptions) -> List[str]:
    labels = dict(opts.accounts)
    parts: List[str] = []
    if f.quarters:
        parts.append("Close quarter: " + ", ".join(f.quarters))
    if f.accounts:
        parts.append("Client: " + ", ".join(labels.get(a, a) for a in f.accounts))
    if f.stages:
        parts.append("Stage: " + ", ".join(f.stages))
    if f.owners:
        parts.append("Owner: " + ", ".join(f.owners))
    return parts


# --------------------------------------------------------------------------- metrics adapters
def annual_metrics(
    ds: DashboardDataset,
    view_id: str,
    basis: AmountBasis,
    scope: Optional[List[Opportunity]] = None,
) -> EmployeeMetrics:
    """Plan-year performance of the selected view: membership scope + plan year only."""
    def compute(scope_opps: List[Opportunity]) -> EmployeeMetrics:
        if view_id == TEAM_ENTITY_ID:
            raw_cfg = ds.target_configs.get(TEAM_ENTITY_ID)
            active_team_cfg = raw_cfg if (raw_cfg is not None and raw_cfg.target_year == ds.plan_year) else None
            return calculate_team_metrics(
                opportunities=scope_opps,
                target_config=active_team_cfg,
                employee_ids=ds.employee_ids,
                display_name=view_display_name(ds, view_id),
                plan_year=ds.plan_year,
                basis=basis,
                employees=ds.employees,
                target_configs=ds.target_configs,
            )
        return calculate_scope_metrics(
            entity_id=view_id,
            display_name=view_display_name(ds, view_id),
            scope_opps=scope_opps,
            target_config=target_for_view(ds, view_id),
            plan_year=ds.plan_year,
            basis=basis,
        )

    own_scope = scope_for_view(ds, view_id) if scope is None or ds.is_cached else None
    if own_scope is not None and (scope is None or scope is own_scope):
        return ds.derive(("annual", view_id, basis), lambda: compute(own_scope))   # the dataset's own scope: reusable
    return compute(scope_for_view(ds, view_id) if scope is None else scope)


def filtered_metrics(
    ds: DashboardDataset,
    view_id: str,
    basis: AmountBasis,
    filters: AnalyticalFilters,
    scope: Optional[List[Opportunity]] = None,
) -> Tuple[EmployeeMetrics, List[Opportunity]]:
    """Metrics for the filtered subset (all years). Targets are deliberately NOT applied:
    a filtered subset is not annual plan performance."""
    scope = scope_for_view(ds, view_id) if scope is None else scope
    filtered = apply_filters(scope, filters)
    m = calculate_scope_metrics(
        entity_id=view_id,
        display_name=view_display_name(ds, view_id),
        scope_opps=scope,
        target_config=None,
        plan_year=ds.plan_year,
        basis=basis,
        filtered_opps=filtered,
    )
    return m, filtered


def comparison(ds: DashboardDataset, basis: AmountBasis) -> TeamComparisonResult:
    """All employees + deduplicated Entire Team, plan-year scope, no analytical filters."""
    return ds.derive(("comparison", basis), lambda: calculate_team_comparison(
        opportunities=ds.opportunities,
        employees=ds.employees,
        target_configs=ds.target_configs,
        plan_year=ds.plan_year,
        basis=basis,
    ))


# --------------------------------------------------------------------------- data quality
@dataclass
class CollectionStatus:
    code: str      # complete | partial | no_data | setup_required | membership_unavailable | failed
    label: str
    level: str     # success | warning | error | info
    detail: str

    @property
    def is_complete(self) -> bool:
        return self.code == "complete"

    @property
    def totals_are_partial(self) -> bool:
        return self.code in ("partial", "failed")


def collection_quality(ds: DashboardDataset) -> DataQualityReport:
    """Collection-level diagnostics over everything received (not employee specific)."""
    def compute() -> DataQualityReport:
        rep = calculate_data_quality(
            ds.opportunities,
            target_configs=ds.target_configs,
            employees=ds.employees,
            collection_scope=ds.metadata.cadence_scope,
        )
        return replace(rep, unclassified_product_lines_count=count_unclassified_lines(ds.opportunities, ds.classification))

    return ds.derive(("collection_quality",), compute)


def scoped_quality(ds: DashboardDataset, view_id: str, scope: Sequence[Opportunity]) -> DataQualityReport:
    """Diagnostics for the selected employee/team scope only."""
    def compute() -> DataQualityReport:
        emps = ds.employees if view_id == TEAM_ENTITY_ID else [e for e in ds.employees if e.employee_id == view_id]
        targets = {k: v for k, v in ds.target_configs.items() if k in {e.employee_id for e in emps}}
        rep = calculate_data_quality(scope, target_configs=targets, employees=emps)
        return replace(rep, unclassified_product_lines_count=count_unclassified_lines(scope, ds.classification))

    if ds.is_cached and scope is scope_for_view(ds, view_id):      # only the dataset's own, unfiltered scope is reusable
        return ds.derive(("scoped_quality", view_id), compute)
    return compute()


def collection_status(ds: DashboardDataset, quality: Optional[DataQualityReport] = None) -> CollectionStatus:
    if ds.status == STATUS_SETUP_REQUIRED:
        return CollectionStatus("setup_required", "Setup required", "error", ds.status_message)
    if ds.status == STATUS_NO_DATA:
        return CollectionStatus("no_data", "No production data received", "info",
                                "The dashboard is awaiting browser extension data.")
    if ds.status == STATUS_ERROR:
        return CollectionStatus("failed", "Failed collection", "error", ds.status_message)
    if ds.status == STATUS_MEMBERSHIP_UNAVAILABLE:
        return CollectionStatus("membership_unavailable", "Membership unavailable", "warning", ds.status_message)

    quality = quality or collection_quality(ds)
    cstate = (ds.metadata.completion_status or "").lower()
    if cstate in ("failed", "stopped"):
        return CollectionStatus("failed", "Failed or interrupted collection", "error",
                                f"Collection status reported by the extension: {cstate}. Totals are known partial totals.")
    scope_missing = ds.metadata.cadence_scope is None
    if quality.collection_completeness != "complete" or cstate == "partial" or scope_missing:
        notes = " ".join(quality.diagnostics_notes)
        if scope_missing:
            notes = ("Cadence scope metadata was not reported, so the market, offering and quarter filters are unverified. "
                     + notes).strip()
        notes = notes or "Some records are incomplete."
        return CollectionStatus("partial", "Partial collection", "warning",
                                f"Financial totals are known partial totals. {notes}")
    return CollectionStatus("complete", "Complete collection", "success", "No collection-level gaps were detected.")


def refresh_notices(ds: DashboardDataset) -> List[Tuple[str, str]]:
    """(level, text) notices separating the last successful snapshot from a failed refresh and from staleness.

    The stored snapshot is always the last *successful* collection; a failed refresh never replaces it, and the
    notices contain only sanitized receiver reasons (never submitted content, secrets, or file paths).
    """
    notices: List[Tuple[str, str]] = []
    has_snapshot = ds.status in (STATUS_OK, STATUS_MEMBERSHIP_UNAVAILABLE) and bool(ds.collected_at)
    failure = ds.last_refresh_failure
    if failure and not ds.is_sample:
        when = failure.get("at") or "an unknown time"
        reason = failure.get("reason") or "the submission was not accepted"
        if has_snapshot:
            tail = f"The dashboard is still showing the last successful snapshot, collected at {ds.collected_at}."
        elif ds.status == STATUS_ERROR:
            tail = "The stored snapshot is unreadable and nothing was overwritten."
        else:
            tail = "No valid snapshot has been stored yet."
        notices.append(("warning", f"**Latest refresh failed** at {when}: {reason}. {tail}"))
    if has_snapshot and ds.stale_reasons and not ds.is_sample:
        notices.append(("warning", "**Stored snapshot may not be current.** " + " ".join(ds.stale_reasons)
                        + " Run a new complete collection to refresh it."))
    return notices


# --------------------------------------------------------------------------- collection scope
SECURITY_BASIS_NOTE = (
    "Cybersecurity is the Cadence offering-market filter that selects which opportunities are collected. "
    "Security-only amounts are determined separately by product classification; an opportunity in the "
    "Cybersecurity offering scope is not automatically counted as Security revenue."
)
ROLLING_SNAPSHOT_NOTICE = (
    "Cadence rolling-quarter pipeline snapshot — a forward-looking window of opportunities, not a complete "
    "annual performance dataset. Annual and calendar-quarter figures cover only the opportunities collected."
)


def cadence_scope_of(ds: DashboardDataset) -> Optional[CadenceCollectionScope]:
    return ds.metadata.cadence_scope


def scope_kind_text(ds: DashboardDataset) -> str:
    """One-line description of what kind of dataset this is."""
    if ds.is_sample:
        return ("Synthetic sample (fictional). It contains a rolling Cadence window plus out-of-window records "
                "so annual views can be demonstrated.")
    if cadence_scope_of(ds) is not None:
        return ROLLING_SNAPSHOT_NOTICE
    return "Collection scope not reported by this payload; it must not be treated as a complete annual dataset."


def scope_rows(ds: DashboardDataset) -> List[Tuple[str, str]]:
    """Collection-scope description rows. Requested filters and OBSERVED filters are always shown separately."""
    sc = cadence_scope_of(ds)
    rows: List[Tuple[str, str]] = [("Dataset type", scope_kind_text(ds))]
    if sc is None:
        rows.append(("Source", "Not reported"))
        return rows
    obs = sc.observed_filters or {}

    def seen(key: str) -> str:
        v = obs.get(key)
        return ", ".join(v) if isinstance(v, (list, tuple)) and v else (str(v) if v else "Not observed")

    rows += [
        ("Source", "IBM Consulting Cadence" if sc.source == "ibm_consulting_cadence" else sc.source),
        ("Requested IBM Cons Market", sc.requested_cons_market),
        ("Requested Offering Market", sc.requested_offering_market),
        ("Requested quarters (relative)", ", ".join(sc.requested_relative_quarters)),
        ("Observed IBM Cons Market", seen("ibm_cons_market")),
        ("Observed Offering Market", seen("offering_market")),
        ("Observed quarters", seen("quarters")),
        ("Scope verification", sc.verification_status.value.replace("_", " ")),
    ]
    by_rel = {p.relative_label: p for p in sc.periods}
    for rel in sc.requested_relative_quarters:
        p = by_rel.get(rel)
        if p is None or not (p.actual_label or p.start_date):
            text = "Actual period unavailable — mapping unverified"
        else:
            span = f" ({p.start_date} to {p.end_date})" if p.start_date and p.end_date else ""
            text = f"{p.actual_label or 'period dates only'}{span}" + ("" if p.mapping_verified else " — mapping unverified")
        rows.append((f"Period {rel}", text))
    if sc.spans_multiple_years:
        rows.append(("Calendar years spanned", ", ".join(str(y) for y in sc.calendar_years_spanned or [])))
    rows += [
        ("Scope collection completeness", sc.completeness_status),
        ("Scope collected at", sc.collected_at or "Not recorded"),
        ("Offering scope vs Security amounts", SECURITY_BASIS_NOTE),
    ]
    return rows


def scope_summary_text(ds: DashboardDataset) -> str:
    """Compact single-paragraph scope description (report metadata, captions)."""
    sc = cadence_scope_of(ds)
    if sc is None:
        return scope_kind_text(ds)
    state = sc.verification_status
    filt = (f"IBM Cons Market {sc.requested_cons_market}, Offering Market {sc.requested_offering_market}, "
            f"quarters {', '.join(sc.requested_relative_quarters)}")
    return (f"{'Synthetic sample of an ' if ds.is_sample else ''}IBM Consulting Cadence collection requested for {filt}; "
            f"filters {'observed as applied' if state == ScopeVerificationStatus.VERIFIED else state.value.replace('_', ' ')}; "
            f"actual period mapping {'verified' if sc.period_mapping_verified else 'unverified'}. "
            + ("This is a rolling-quarter pipeline snapshot, not a complete annual performance dataset. "
               if not ds.is_sample else "") + SECURITY_BASIS_NOTE).strip()


# --------------------------------------------------------------------------- amount helpers
def _dec(v: float) -> Decimal:
    return Decimal(str(v))


def sum_amounts(opps: Iterable[Opportunity], basis: AmountBasis) -> Tuple[float, int]:
    """(sum of known amounts, number of opportunities whose amount is unavailable)."""
    total = Decimal("0")
    missing = 0
    for o in opps:
        a = get_opportunity_cad_amount(o, basis)
        if a is None:
            missing += 1
        else:
            total += _dec(a)
    return float(total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)), missing


def _opps_in(opps: Iterable[Opportunity], cat: StageCategory) -> List[Opportunity]:
    return [o for o in opps if normalize_stage(o.stage) == cat]


# --------------------------------------------------------------------------- KPI cards
@dataclass
class KPI:
    key: str
    label: str
    value: str
    status: str           # complete | partial | verified_zero | unavailable | not_configured | info
    note: str = ""        # currency / period / completeness line
    help: str = ""
    tone: str = "neutral"  # neutral | good | warn | bad  (only used where meaningful)
    raw: Optional[float] = None


def _status_for_amount(value: float, missing: int, total_count: int, collection: CollectionStatus) -> Tuple[str, str]:
    """Return (status, completeness text) for a monetary total."""
    if total_count > 0 and missing >= total_count:
        return "unavailable", "Unavailable"
    partial = missing > 0 or collection.totals_are_partial
    if partial:
        why = []
        if missing:
            why.append(f"{missing} opportunity amount(s) unavailable")
        if collection.totals_are_partial:
            why.append("collection is partial")
        return "partial", "Known partial total (" + "; ".join(why) + ")"
    if value == 0:
        return "verified_zero", "Verified zero"
    return "complete", "Complete total"


def build_kpis(
    ds: DashboardDataset,
    view_id: str,
    m: EmployeeMetrics,
    scope: Sequence[Opportunity],
    basis: AmountBasis,
    collection: CollectionStatus,
) -> Dict[str, List[KPI]]:
    """Primary and secondary KPI cards for the plan year (annual, unfiltered)."""
    year = ds.plan_year
    period = f"CAD · FY{year}"
    year_opps = [o for o in scope if parse_close_date_quarter(o.close_date)[0] == year]
    basis_name = "Security-only" if basis == AmountBasis.SECURITY else "Total opportunity"

    def money(key, label, value, cats: Sequence[StageCategory], qualified_only=False, help_=""):
        base = [o for o in year_opps if normalize_stage(o.stage) in cats]
        if qualified_only:
            base = [o for o in base if is_stage_qualified(o.stage)]
        _, missing = sum_amounts(base, basis)
        status, text = _status_for_amount(value, missing, len(base), collection)
        shown = "Unavailable" if status == "unavailable" else fmt_cad(value)
        return KPI(key, label, shown, status, f"{period} · {basis_name} · {text}", help_, raw=None if status == "unavailable" else value)

    has_scope = bool(scope)
    primary: List[KPI] = [
        KPI("opps", "Associated opportunities", f"{m.opportunity_count:,}", "info",
            f"FY{year} close dates · count", "Opportunities whose own Opportunity Team verifiably includes this view's employee(s)."),
        KPI("accounts", "Associated accounts", f"{m.account_count:,}", "info", f"FY{year} · unique Salesforce accounts"),
        money("open", "Open pipeline", m.open_pipeline, [StageCategory.OPEN]),
        money("qualified", "Qualified pipeline", m.qualified_pipeline, [StageCategory.OPEN], qualified_only=True,
              help_="Open opportunities in a configured qualified stage: " + ", ".join(sorted(DEFAULT_QUALIFIED_STAGES))),
        money("won", "Associated closed-won value", m.closed_won_value, [StageCategory.CLOSED_WON],
              help_="Value of closed-won opportunities on associated accounts. Not credited sales."),
    ]

    # Target cards
    meta = (m.data_quality or {}).get("team_target_meta")
    is_incomplete = m.pipeline_target_source == "aggregated_incomplete"

    if m.annual_pipeline_target is None:
        primary.append(KPI("target", "Pipeline target", "Not configured", "not_configured",
                           f"{period} · set it under Target configuration", tone="neutral"))
        primary.append(KPI("attainment", "Pipeline target attainment", "N/A", "not_configured",
                           "Requires a configured pipeline target"))
        primary.append(KPI("gap", "Pipeline target gap", "N/A", "not_configured", "Requires a configured pipeline target"))
    elif is_incomplete:
        source_lbl = target_source_label(m.pipeline_target_source, meta)
        missing_names = meta.get("missing_names", []) if meta else []
        missing_text = f" (unconfigured: {', '.join(missing_names)})" if missing_names else ""
        primary.append(KPI("target", "Pipeline target", fmt_cad(m.annual_pipeline_target), "partial",
                           f"{period} · Known subtotal · {source_lbl}",
                           f"Known subtotal of configured individual targets{missing_text}. Complete team target cannot be calculated until all applicable members have configured targets.",
                           raw=m.annual_pipeline_target))
        primary.append(KPI("attainment", "Pipeline target attainment", "N/A", "partial",
                           "Incomplete target configuration — attainment withheld",
                           "Team target attainment is withheld because one or more applicable team members have unconfigured targets. Attainment based on a partial target would be unqualified and misleading.",
                           tone="neutral"))
        primary.append(KPI("gap", "Pipeline target gap", "N/A", "partial",
                           "Incomplete target configuration",
                           "Target gap cannot be calculated while target configuration is incomplete."))
    else:
        att = m.pipeline_target_attainment
        gap = m.remaining_pipeline_target_gap
        source_lbl = target_source_label(m.pipeline_target_source, meta)
        primary.append(KPI("target", "Pipeline target", fmt_cad(m.annual_pipeline_target), "complete",
                           f"{period} · {source_lbl}", raw=m.annual_pipeline_target))
        tone = "neutral" if att is None else ("good" if att >= 100 and not collection.totals_are_partial else "neutral")
        primary.append(KPI("attainment", "Pipeline target attainment", fmt_pct(att), "partial" if collection.totals_are_partial else "complete",
                           f"Open pipeline ÷ pipeline target · FY{year}" + (" · known partial pipeline" if collection.totals_are_partial else "") + " · not capped at 100%",
                           "This is pipeline attainment, not official sales quota attainment.", tone=tone, raw=att))
        primary.append(KPI("gap", "Pipeline target gap", describe_gap(gap), "partial" if collection.totals_are_partial else "complete",
                           f"{period} · target − open pipeline", raw=gap))

    secondary: List[KPI] = []
    wp_note = f"{period} · open opps with a probability" + ("" if m.weighted_coverage_ratio >= 1 else f" · {m.weighted_coverage_ratio:.0%} of open opps have a probability")
    secondary.append(KPI("weighted", "Weighted pipeline", fmt_cad(m.weighted_pipeline), "partial" if m.weighted_coverage_ratio < 1 else "complete", wp_note, raw=m.weighted_pipeline))
    secondary.append(KPI("coverage", "Pipeline coverage", fmt_multiple(m.pipeline_coverage),
                         "complete" if m.pipeline_coverage is not None else "not_configured",
                         "Open pipeline ÷ annual sales quota" if m.pipeline_coverage is not None else "Requires a configured annual sales quota", raw=m.pipeline_coverage))

    # Security pipeline (open) - explicit availability so a missing extraction is never shown as $0.
    open_year = _opps_in(year_opps, StageCategory.OPEN)
    sec_missing = sum(1 for o in open_year if get_opportunity_cad_amount(o, AmountBasis.SECURITY) is None)
    st_sec, txt_sec = _status_for_amount(m.security_pipeline, sec_missing, len(open_year), collection)
    # Unclassified product lines are not silently Security: the Security/OEM totals are then known partial totals.
    incomplete_products = sum(
        1 for o in open_year if o.products and calculate_product_totals(o)["completeness"] == "partial"
    )
    if incomplete_products and st_sec in ("complete", "verified_zero"):
        st_sec, txt_sec = "partial", f"Known partial total ({incomplete_products} opportunity(ies) with unclassified or unavailable product lines)"
    secondary.append(KPI("security", "Security pipeline (open)", "Unavailable" if st_sec == "unavailable" else fmt_cad(m.security_pipeline),
                         st_sec, f"{period} · {txt_sec}", raw=None if st_sec == "unavailable" else m.security_pipeline))
    oem_missing = sum(1 for o in open_year if calculate_product_totals(o)["oem_amount"] is None)
    st_oem, txt_oem = _status_for_amount(m.oem_pipeline, oem_missing, len(open_year), collection)
    if incomplete_products and st_oem in ("complete", "verified_zero"):
        st_oem, txt_oem = "partial", f"Known partial total ({incomplete_products} opportunity(ies) with unclassified or unavailable product lines)"
    secondary.append(KPI("oem", "OEM amount (open)", "Unavailable" if st_oem == "unavailable" else fmt_cad(m.oem_pipeline),
                         st_oem, f"{period} · {txt_oem}", "OEM may overlap Security; the two are not additive.", raw=None if st_oem == "unavailable" else m.oem_pipeline))
    secondary.append(KPI("winrate", "Win rate", fmt_pct(m.win_rate), "complete" if m.win_rate is not None else "unavailable",
                         "Won ÷ (won + lost) by count" if m.win_rate is not None else "N/A — no closed opportunities", raw=m.win_rate))
    return {"primary": primary, "secondary": secondary}


# --------------------------------------------------------------------------- quarterly
@dataclass
class QuarterRow:
    quarter: str
    opportunities: int
    open_pipeline: float
    qualified_pipeline: float
    closed_won: float
    target: Optional[float]
    target_source: str
    attainment: Optional[float]
    gap: Optional[float]

    @property
    def target_text(self) -> str:
        return "Not configured" if self.target is None else fmt_cad(self.target)

    @property
    def gap_text(self) -> str:
        return describe_gap(self.gap)


def quarterly_rows(m: EmployeeMetrics) -> List[QuarterRow]:
    rows = []
    for q in QUARTERS:
        qm = m.quarterly[q]
        rows.append(QuarterRow(
            q, qm.opportunity_count, qm.open_pipeline, qm.qualified_pipeline, qm.closed_won_value,
            qm.quarterly_pipeline_target, qm.pipeline_target_source, qm.pipeline_target_attainment, qm.pipeline_target_gap,
        ))
    return rows


def reconcile_annual_quarterly(m: EmployeeMetrics) -> Dict[str, float]:
    """Annual minus sum(Q1..Q4). All zero when annual and quarterly figures reconcile."""
    q = m.quarterly.values()
    return {
        "opportunities": m.opportunity_count - sum(x.opportunity_count for x in q),
        "open_pipeline": round(m.open_pipeline - sum(x.open_pipeline for x in q), 2),
        "qualified_pipeline": round(m.qualified_pipeline - sum(x.qualified_pipeline for x in q), 2),
        "closed_won": round(m.closed_won_value - sum(x.closed_won_value for x in q), 2),
    }


# --------------------------------------------------------------------------- comparison table
def comparison_rows(
    ds: DashboardDataset,
    result: TeamComparisonResult,
    collection: CollectionStatus,
    selected_view_id: str,
) -> List[Dict[str, Any]]:
    """Display rows (strings) plus `_sort` numerics for the comparison table."""
    rows: List[Dict[str, Any]] = []
    for m in list(result.employee_metrics) + [result.team_metrics]:
        is_team = m.entity_id == TEAM_ENTITY_ID
        has_target = m.annual_pipeline_target is not None
        status = target_source_label(m.pipeline_target_source) if has_target else "Target not configured"
        completeness = "Partial collection" if collection.totals_are_partial else ("Complete" if collection.is_complete else collection.label)
        rows.append({
            "_view_id": m.entity_id,
            "_sort": {
                "Employee": m.display_name.lower(),
                "Opportunities": m.opportunity_count,
                "Accounts": m.account_count,
                "Open pipeline": m.open_pipeline,
                "Qualified pipeline": m.qualified_pipeline,
                "Associated closed-won": m.closed_won_value,
                "Pipeline target": m.annual_pipeline_target if m.annual_pipeline_target is not None else -1,
                "Pipeline attainment": m.pipeline_target_attainment if m.pipeline_target_attainment is not None else -1,
                "Coverage": m.pipeline_coverage if m.pipeline_coverage is not None else -1,
            },
            "Selected": "◀ Selected" if m.entity_id == selected_view_id else "",
            "Employee": ("Entire Team (deduplicated)" if is_team else m.display_name),
            "Opportunities": m.opportunity_count,
            "Accounts": m.account_count,
            "Open pipeline": fmt_cad(m.open_pipeline),
            "Qualified pipeline": fmt_cad(m.qualified_pipeline),
            "Associated closed-won": fmt_cad(m.closed_won_value),
            "Pipeline target": fmt_cad(m.annual_pipeline_target) if has_target else "N/A",
            "Pipeline attainment": fmt_pct(m.pipeline_target_attainment),
            "Coverage": fmt_multiple(m.pipeline_coverage),
            "Official quota attainment": fmt_pct(m.official_quota_attainment) if m.official_quota_attainment is not None else "Unavailable",
            "Target status": status,
            "Data": completeness,
        })
    return rows


def sort_comparison_rows(rows: List[Dict[str, Any]], key: str, descending: bool) -> List[Dict[str, Any]]:
    """Sort employee rows; the Entire Team row always stays last."""
    team = [r for r in rows if r["_view_id"] == TEAM_ENTITY_ID]
    emps = [r for r in rows if r["_view_id"] != TEAM_ENTITY_ID]
    if emps and key in emps[0]["_sort"]:
        emps.sort(key=lambda r: r["_sort"][key], reverse=descending)
    return emps + team


def view_id_from_selection(selected_rows: Sequence[int], table_rows: Sequence[Dict[str, Any]]) -> Optional[str]:
    if not selected_rows:
        return None
    i = selected_rows[0]
    if 0 <= i < len(table_rows):
        return table_rows[i]["_view_id"]
    return None


# --------------------------------------------------------------------------- opportunity table
TABLE_DEFAULT_COLUMNS = [
    "Opportunity", "Account", "Stage", "Owner", "Close date", "Close quarter", "Amount (selected basis)", "Amount status",
]
TABLE_OPTIONAL_COLUMNS = [
    "Opportunity Legacy ID", "Opportunity ID", "Associated employees", "Stage category", "Original currency", "Original amount",
    "Total (CAD)", "Security (CAD)", "OEM (CAD)", "Next step", "Membership status", "Product extraction",
]


def _amount_status(o: Opportunity, basis: AmountBasis, amt: Optional[float]) -> str:
    if amt is not None:
        return ""
    if basis == AmountBasis.TOTAL:
        if o.original_amount is None:
            return "Unavailable — amount not provided"
        return f"Unavailable — no verified CAD conversion ({o.original_currency})"
    return f"Unavailable — product extraction {o.product_extraction_status}"


def opportunity_table(ds: DashboardDataset, opps: Sequence[Opportunity], basis: AmountBasis) -> pd.DataFrame:
    """One row per opportunity. Unavailable amounts stay blank (never zero)."""
    rows = []
    for o in opps:
        total = get_opportunity_cad_amount(o, AmountBasis.TOTAL)
        sec = get_opportunity_cad_amount(o, AmountBasis.SECURITY)
        oem = calculate_product_totals(o)["oem_amount"]
        sel = total if basis == AmountBasis.TOTAL else sec
        rows.append({
            "Opportunity": o.name,
            "Opportunity Legacy ID": o.legacy_id or "",
            "Opportunity ID": o.opportunity_id,
            "Account": o.account_name,
            "Stage": o.stage,
            "Stage category": normalize_stage(o.stage).value,
            "Owner": o.owner,
            "Associated employees": ", ".join(employee_names(ds, o.matched_employee_ids)),
            "Close date": o.close_date or "",
            "Close quarter": quarter_label(o),
            "Original currency": o.original_currency,
            "Original amount": o.original_amount,
            "Total (CAD)": total,
            "Security (CAD)": sec,
            "OEM (CAD)": oem,
            "Amount (selected basis)": sel,
            "Amount status": _amount_status(o, basis, sel),
            "Next step": o.next_step or "",
            "Membership status": o.verification_status.value,
            "Product extraction": o.product_extraction_status,
        })
    cols = ["Opportunity", "Opportunity Legacy ID", "Opportunity ID", "Account", "Stage", "Stage category", "Owner",
            "Associated employees", "Close date", "Close quarter", "Original currency", "Original amount", "Total (CAD)",
            "Security (CAD)", "OEM (CAD)", "Amount (selected basis)", "Amount status", "Next step", "Membership status",
            "Product extraction"]
    return pd.DataFrame(rows, columns=cols)


@dataclass
class Subtotals:
    count: int
    selected_total: float
    total_amount: float
    security_amount: float
    oem_amount: float
    open_amount: float
    won_amount: float
    lost_amount: float
    unknown_stage_amount: float
    unavailable_count: int
    reconciles: bool


def table_subtotals(opps: Sequence[Opportunity], basis: AmountBasis) -> Subtotals:
    """Subtotals of the (filtered) table, reconciled against the engine's stage-level sums."""
    sel, missing = sum_amounts(opps, basis)
    tot, _ = sum_amounts(opps, AmountBasis.TOTAL)
    sec, _ = sum_amounts(opps, AmountBasis.SECURITY)
    oem = Decimal("0")
    for o in opps:
        v = calculate_product_totals(o)["oem_amount"]
        if v is not None:
            oem += _dec(v)
    open_a = calculate_open_pipeline(opps, basis)
    won_a = calculate_closed_won(opps, basis)
    lost_a = calculate_closed_lost(opps, basis)
    unk, _ = sum_amounts(_opps_in(opps, StageCategory.UNKNOWN), basis)
    reconciles = abs(open_a + won_a + lost_a + unk - sel) < 0.005
    return Subtotals(len(opps), sel, tot, sec, float(oem.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)),
                     open_a, won_a, lost_a, unk, missing, reconciles)


# --------------------------------------------------------------------------- charts
def _group_sum(opps: Iterable[Opportunity], key_fn, basis: AmountBasis) -> Dict[str, float]:
    acc: Dict[str, Decimal] = {}
    for o in opps:
        k = key_fn(o)
        if k is None:
            continue
        a = get_opportunity_cad_amount(o, basis)
        if a is None:
            continue
        acc[k] = acc.get(k, Decimal("0")) + _dec(a)
    return {k: float(v.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)) for k, v in acc.items()}


def chart_data(opps: Sequence[Opportunity], basis: AmountBasis) -> Dict[str, List[Tuple[str, float]]]:
    """The five original analytics series. Zero-amount groups are dropped (nothing to plot)."""
    def clean(d: Dict[str, float]) -> Dict[str, float]:
        return {k: v for k, v in d.items() if v != 0}

    by_q = clean(_group_sum(opps, quarter_label, basis))
    by_stage = clean(_group_sum(opps, lambda o: o.stage or "(no stage)", basis))
    by_owner = clean(_group_sum(opps, lambda o: o.owner or "(no owner)", basis))
    by_month = clean(_group_sum(opps, month_label, basis))
    by_acct = clean(_group_sum(opps, lambda o: o.account_name, basis))
    return {
        "quarter": sorted(by_q.items(), key=lambda kv: (kv[0] == NO_CLOSE_DATE, kv[0])),
        "stage": sorted(by_stage.items(), key=lambda kv: -kv[1]),
        "owner": sorted(by_owner.items(), key=lambda kv: -kv[1]),
        "month": sorted(by_month.items()),
        "account": sorted(by_acct.items(), key=lambda kv: -kv[1])[:10],
    }


def unmapped_stage_names(opps: Iterable[Opportunity]) -> List[str]:
    return sorted({o.stage for o in opps if normalize_stage(o.stage) == StageCategory.UNKNOWN})


# --------------------------------------------------------------------------- plan to make plan
@dataclass
class PlanDealRow:
    client: str
    description: str
    number: str
    stage: str
    oem: float
    amount: float


@dataclass
class PlanQuarter:
    quarter: str
    deals: List[PlanDealRow]
    qualified_total: float
    oem_total: float
    open_pipeline: float
    target: Optional[float]
    target_source: str
    gap: Optional[float]


def plan_to_make_plan(
    scope: Sequence[Opportunity],
    m: EmployeeMetrics,
    plan_year: int,
    basis: AmountBasis,
) -> List[PlanQuarter]:
    """Quarterly Target Deals: only open opportunities in a configured qualified stage.

    (The original report also listed closed deals here; that is intentionally not reproduced.)
    Subtotals equal the engine's `quarterly[q].qualified_pipeline`.
    """
    out: List[PlanQuarter] = []
    for q in QUARTERS:
        deals: List[PlanDealRow] = []
        qual_total = Decimal("0")
        oem_total = Decimal("0")
        for o in scope:
            y, oq = parse_close_date_quarter(o.close_date)
            if y != plan_year or oq != q or not is_stage_qualified(o.stage):
                continue
            amt = get_opportunity_cad_amount(o, basis)
            if amt is None or amt == 0:
                continue
            oem = calculate_product_totals(o)["oem_amount"] or 0.0
            deals.append(PlanDealRow(o.account_name, o.name, o.legacy_id or o.opportunity_id, o.stage, oem, amt))
            qual_total += _dec(amt)
            oem_total += _dec(oem)
        deals.sort(key=lambda d: -d.amount)
        qm = m.quarterly[q]
        out.append(PlanQuarter(
            q, deals, float(qual_total.quantize(Decimal("0.01"))), float(oem_total.quantize(Decimal("0.01"))),
            qm.open_pipeline, qm.quarterly_pipeline_target, qm.pipeline_target_source, qm.pipeline_target_gap,
        ))
    return out


def qualified_stage_assumption_text() -> str:
    return ("Qualified pipeline = open opportunities in these configured stages: "
            + ", ".join(s.title() for s in sorted(DEFAULT_QUALIFIED_STAGES))
            + ". Prospecting is open but not qualified. These are working assumptions; "
              "IBM's official pipeline-stage definitions have not been confirmed.")


# --------------------------------------------------------------------------- tables for display
def quarterly_table(m: EmployeeMetrics, year: int) -> pd.DataFrame:
    """Q1-Q4 plus the FY row, all from the engine's results."""
    rows = []
    for r in quarterly_rows(m):
        rows.append({
            "Period": f"{r.quarter} {year}",
            "Opportunities": r.opportunities,
            "Open pipeline": fmt_cad(r.open_pipeline),
            "Qualified pipeline": fmt_cad(r.qualified_pipeline),
            "Associated closed-won": fmt_cad(r.closed_won),
            "Pipeline target": r.target_text,
            "Attainment": fmt_pct(r.attainment),
            "Target gap": r.gap_text,
        })
    rows.append({
        "Period": f"FY{year}",
        "Opportunities": m.opportunity_count,
        "Open pipeline": fmt_cad(m.open_pipeline),
        "Qualified pipeline": fmt_cad(m.qualified_pipeline),
        "Associated closed-won": fmt_cad(m.closed_won_value),
        "Pipeline target": "Not configured" if m.annual_pipeline_target is None else fmt_cad(m.annual_pipeline_target),
        "Attainment": fmt_pct(m.pipeline_target_attainment),
        "Target gap": describe_gap(m.remaining_pipeline_target_gap),
    })
    return pd.DataFrame(rows)


def quality_rows(rep: DataQualityReport) -> List[Tuple[str, int]]:
    """The diagnostics requested for the Data Quality section, as (label, count)."""
    return [
        ("Total discovered opportunities", rep.total_discovered_opportunities),
        ("Verified relevant opportunities", rep.verified_relevant_opportunities),
        ("Verified unrelated opportunities", rep.verified_unrelated_opportunities),
        ("Unverified memberships (opportunities)", rep.unverified_opportunities),
        ("Conflicting duplicate records", rep.conflicting_duplicate_records),
        ("Unknown stages", rep.unknown_stage_count),
        ("Missing close dates", rep.missing_close_dates_count),
        ("Missing monetary amounts", rep.missing_amounts_count),
        ("Unconverted currencies", rep.unconverted_currencies_count),
        ("Missing probabilities (open)", rep.missing_probabilities_count),
        ("Product extraction failures", rep.product_extraction_failures_count),
        ("Unclassified product lines", rep.unclassified_product_lines_count),
        ("Missing target configurations", rep.missing_target_configs_count),
    ]
