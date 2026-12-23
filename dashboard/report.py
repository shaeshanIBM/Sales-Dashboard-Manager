"""Standalone HTML report generation with scope enforced *before* serialisation.

Two export scopes exist and are deliberately different:

* ``employee`` - only opportunities associated with ONE selected employee, that
  employee's own targets, and no team comparison. Other employees' IDs, names (as team
  members) and targets are never put in the file.
* ``team``      - the deduplicated Entire Team dataset with every configured employee's
  membership and targets, so the recipient can toggle between views offline.

Hiding things with CSS/JavaScript is not a security boundary, so data that is out of scope
is simply never serialised. The embedded JSON is escaped so scraped text can never break
out of the <script> block, and the page renders all text through `SalesCore.esc`.
"""
from __future__ import annotations

import json
import re
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional

from dashboard.datasets import TEAM_ENTITY_ID, DashboardDataset
from dashboard.metrics import (
    AmountBasis,
    StageCategory,
    calculate_product_totals,
    get_opportunity_cad_amount,
    is_stage_qualified,
    normalize_stage,
    parse_close_date_quarter,
    resolve_aggregated_team_target,
    resolve_pipeline_target,
)
from dashboard.datasets import TEAM_ENTITY_ID
from dashboard.models import Opportunity
from dashboard.viewmodel import (
    NO_CLOSE_DATE,
    QUARTERS,
    AnalyticalFilters,
    CollectionStatus,
    account_key,
    month_label,
    qualified_stage_assumption_text,
    quarter_label,
    scope_for_view,
    scope_summary_text,
    target_for_view,
    target_source_label,
    view_display_name,
    view_options,
)

REPORT_CONTRACT = "sales-dashboard-report/1"
SCOPE_EMPLOYEE = "employee"
SCOPE_TEAM = "team"

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE_PATH = ROOT / "report_template.html"
CORE_JS_PATH = Path(__file__).resolve().parent / "report_core.js"

TEAM_EXPORT_WARNING = (
    "Confidentiality warning: the Entire Team report embeds the underlying deduplicated team "
    "opportunity dataset, every configured employee's Opportunity Team associations and all "
    "configured targets. Hiding a view in the report is not a security boundary — anyone who "
    "has the HTML file can read all of the embedded data. Share it only with people who are "
    "authorised to see the whole team's information."
)

_STAGE_CODE = {
    StageCategory.OPEN: "open",
    StageCategory.CLOSED_WON: "won",
    StageCategory.CLOSED_LOST: "lost",
    StageCategory.UNKNOWN: "unknown",
}


@lru_cache(maxsize=1)
def _plotly_js() -> str:
    from plotly.offline import get_plotlyjs

    return get_plotlyjs()


def serialize_json_for_script(obj: Any) -> str:
    """JSON that is safe inside an inline <script>: no raw '<', '>' or '&' can occur."""
    s = json.dumps(obj, ensure_ascii=True, separators=(",", ":"))
    return s.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")


def row_for(o: Opportunity, member_ids: List[str]) -> Dict[str, Any]:
    """Normalised report row (the shared data contract consumed by report_core.js)."""
    y, qn = parse_close_date_quarter(o.close_date)
    return {
        "id": o.opportunity_id,
        "lid": o.legacy_id or "",
        "n": o.name,
        "a": o.account_name,
        "ai": account_key(o),
        "s": o.stage,
        "sc": _STAGE_CODE[normalize_stage(o.stage)],
        "ql": bool(is_stage_qualified(o.stage)),
        "o": o.owner,
        "d": o.close_date or "",
        "m": month_label(o) or "",
        "q": quarter_label(o),
        "y": y,
        "qn": qn,
        "cur": o.original_currency,
        "oa": o.original_amount,
        "t": get_opportunity_cad_amount(o, AmountBasis.TOTAL),
        "sec": get_opportunity_cad_amount(o, AmountBasis.SECURITY),
        "oem": calculate_product_totals(o)["oem_amount"],
        "ms": o.verification_status.value,
        "ps": o.product_extraction_status,
        "x": o.next_step or "",
        "e": list(member_ids),
    }


def _target_block(ds: DashboardDataset, view_id: str) -> Dict[str, Any]:
    cfg = target_for_view(ds, view_id)
    annual, source = resolve_pipeline_target(cfg)
    meta = None
    if view_id == TEAM_ENTITY_ID and cfg and cfg.calculation_mode == "aggregated":
        _, meta = resolve_aggregated_team_target(
            ds.employees, ds.target_configs, include_manager=cfg.include_manager, plan_year=ds.plan_year
        )
    source_label = target_source_label(source, meta) if annual is not None else "Not configured"
    is_incomplete = source == "aggregated_incomplete" or (meta is not None and not meta.get("is_complete", True))
    return {
        "annualTarget": annual,
        "annualTargetSource": source_label,
        "annualQuota": cfg.annual_quota if cfg else None,
        "quarterly": {q: resolve_pipeline_target(cfg, quarter=q)[0] for q in QUARTERS},
        "calculationMode": cfg.calculation_mode if cfg else "independent",
        "isIncomplete": is_incomplete,
    }


def build_report_payload(
    ds: DashboardDataset,
    scope: str,
    view_id: str,
    basis: AmountBasis,
    filters: AnalyticalFilters,
    collection: CollectionStatus,
    generated: Optional[str] = None,
) -> Dict[str, Any]:
    """Build the (already scope-limited) report data. Raises ValueError for invalid scope/view."""
    generated = generated or datetime.now().strftime("%Y-%m-%d %H:%M")
    team_ids = set(ds.employee_ids)

    if scope == SCOPE_EMPLOYEE:
        if view_id not in team_ids:
            raise ValueError("A selected-employee report requires an individual employee view.")
        opps = scope_for_view(ds, view_id)
        rows = [row_for(o, [view_id]) for o in opps]  # no other employee's membership is exposed
        name = view_display_name(ds, view_id)
        views = [{"id": view_id, "label": name}]
        targets = {view_id: _target_block(ds, view_id)}
        team_id = None
        scope_label = f"Selected employee report — {name}"
        export_scope = (
            f"Export scope: all opportunities associated with {name} through verified Opportunity Team membership "
            f"({len(rows)} opportunities, all close years), and {name}'s own targets only. The filters and amount "
            "basis that were active when this report was exported are its starting state; they can be changed "
            "inside this scope. No other employee's opportunities, targets or the team comparison are included. "
            "This is a static snapshot and does not update."
        )
        initial_view = view_id
    elif scope == SCOPE_TEAM:
        opps = scope_for_view(ds, TEAM_ENTITY_ID)
        rows = [row_for(o, [i for i in o.matched_employee_ids if i in team_ids]) for o in opps]
        views = [{"id": o.view_id, "label": o.label} for o in view_options(ds)]
        targets = {o.view_id: _target_block(ds, o.view_id) for o in view_options(ds)}
        team_id = TEAM_ENTITY_ID
        scope_label = "Entire Team report"
        export_scope = (
            f"Export scope: the deduplicated Entire Team dataset ({len(rows)} unique opportunities, all close years), "
            "every configured employee's Opportunity Team associations and all employee and team targets. The filters and "
            "amount basis that were active when this report was exported are its starting state. "
            "CONFIDENTIAL: anyone with this file can read all embedded team data. This is a static snapshot."
        )
        initial_view = view_id if view_id in team_ids or view_id == TEAM_ENTITY_ID else TEAM_ENTITY_ID
    else:
        raise ValueError(f"Unknown report scope: {scope!r}")

    return {
        "contract": REPORT_CONTRACT,
        "meta": {
            "generated": generated,
            "planYear": ds.plan_year,
            "isSample": bool(ds.is_sample),
            "scope": scope,
            "scopeLabel": scope_label,
            "exportScope": export_scope,
            "completeness": {"code": collection.code, "label": collection.label},
            "collectionScope": scope_summary_text(ds),
            "qualifiedNote": qualified_stage_assumption_text(),
            "currency": "CAD",
            "noCloseDate": NO_CLOSE_DATE,
        },
        "views": views,
        "initialView": initial_view,
        "teamId": team_id,
        "targets": targets,
        "rows": rows,
        "init": {
            "b": "sec" if basis == AmountBasis.SECURITY else "tot",
            "q": list(filters.quarters),
            "c": list(filters.accounts),
            "s": list(filters.stages),
            "o": list(filters.owners),
        },
    }


def render_report_html(payload: Dict[str, Any]) -> str:
    """Compose the self-contained HTML (local Plotly + shared JS core + escaped data)."""
    template = TEMPLATE_PATH.read_text(encoding="utf-8")
    mapping = {
        "PLOTLY": _plotly_js(),
        "CORE": CORE_JS_PATH.read_text(encoding="utf-8"),
        "DATA": serialize_json_for_script(payload),
    }
    # Single pass so that text inside Plotly/data can never be re-expanded as a placeholder.
    return re.sub(r"__(PLOTLY|CORE|DATA)__", lambda m: mapping[m.group(1)], template)


def build_report_html(
    ds: DashboardDataset,
    scope: str,
    view_id: str,
    basis: AmountBasis,
    filters: AnalyticalFilters,
    collection: CollectionStatus,
    generated: Optional[str] = None,
) -> str:
    return render_report_html(build_report_payload(ds, scope, view_id, basis, filters, collection, generated))


def report_file_name(ds: DashboardDataset, scope: str, view_id: str) -> str:
    base = "team" if scope == SCOPE_TEAM else re.sub(r"[^a-z0-9]+", "_", view_display_name(ds, view_id).lower()).strip("_")
    prefix = "SAMPLE_" if ds.is_sample else ""
    return f"{prefix}sales_report_{base}_{ds.plan_year}.html"
