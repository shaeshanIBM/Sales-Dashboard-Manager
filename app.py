"""Sales Cloud Manager Dashboard (Milestone 4).

Data sources (pick in the sidebar) - exactly two:
  1. Browser extension (local listener on 127.0.0.1:8502)
  2. Sample data (deterministic synthetic dataset for testing)

The Salesforce API and CSV/Excel upload options have been removed.

All financial figures come from the validated calculation engine (`dashboard.metrics`)
through the thin adapter in `dashboard.viewmodel`; this file only lays them out.
"""
import html as _html
import json
import threading

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from dashboard import paths
from dashboard.classification import product_summary, save_classification, update_classification
from dashboard.config import save_target_config
from dashboard.receiver import (
    approve_pairing,
    clear_local_sales_data,
    create_receiver_server,
    list_pending_pairings,
    pairing_summary,
    reset_unreadable_pairing_store,
    rotate_pairing_credentials,
    rotate_receiver_secret,
)
from dashboard.datasets import (
    DEFAULT_PLAN_YEAR,
    SOURCE_PRODUCTION,
    SOURCE_SAMPLE,
    STATUS_ERROR,
    STATUS_MEMBERSHIP_UNAVAILABLE,
    STATUS_NO_DATA,
    STATUS_OK,
    STATUS_SETUP_REQUIRED,
    TEAM_ENTITY_ID,
    dataset_signature,
    load_dataset_cached,
    targets_for_year,
)
from dashboard.metrics import AmountBasis, resolve_aggregated_team_target
from dashboard.report import SCOPE_EMPLOYEE, SCOPE_TEAM, TEAM_EXPORT_WARNING, build_report_html, report_file_name
from dashboard.target_editor import TargetFormValues, build_target_config, describe_target, values_from_config
from dashboard import viewmodel as vm

st.set_page_config(page_title="Sales Cloud Manager Dashboard", layout="wide")

SOURCE_LABELS = {"Browser extension": SOURCE_PRODUCTION, "Sample data": SOURCE_SAMPLE}
BASIS_LABELS = {"Total opportunity": AmountBasis.TOTAL, "Security only": AmountBasis.SECURITY}
FILTER_KEYS = {"quarters": "f_quarters", "accounts": "f_accounts", "stages": "f_stages", "owners": "f_owners"}
IBM_BLUE = "#0f62fe"
GREY = "#8d8d8d"


def split_payload(data):
    """Extension payload is {opportunities, products}; an old-style plain list is opportunities only."""
    if isinstance(data, dict):
        return data.get("opportunities", []), data.get("products", [])
    return data, []


@st.cache_resource
def start_receiver():
    """Start the authenticated local listener (127.0.0.1:8502)."""
    server = create_receiver_server()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


# ------------------------------------------------------------------ styling / small renderers
st.markdown(
    f"""<style>
.kpi{{background:#fff;border:1px solid #e0e0e0;border-top:3px solid {IBM_BLUE};padding:12px 14px;margin-bottom:12px;min-height:116px;box-shadow:0 1px 2px rgba(0,0,0,0.04)}}
.kpi.secondary{{border-top-color:{GREY};min-height:100px}}
.kpi-l{{font-size:12px;font-weight:600;color:#525252;letter-spacing:0.3px;text-transform:uppercase}}
.kpi-v{{font-size:clamp(17px, 1.3vw, 22px);font-weight:600;line-height:1.3;color:#161616;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;margin:4px 0 2px 0}}
.kpi-n{{font-size:11px;color:#525252;line-height:1.3}}
.kpi.unavailable .kpi-v,.kpi.not_configured .kpi-v{{color:#6f6f6f;font-size:18px}}
.kpi.partial{{border-top-color:#f1c21b}}
.kpi.partial .kpi-n{{color:#8e6a00}}
.kpi.good .kpi-v{{color:#198038}}
.badge{{display:inline-block;padding:3px 10px;font-size:11px;font-weight:600;margin-right:6px;border:1px solid;border-radius:2px;letter-spacing:0.3px}}
.badge.success{{background:#defbe6;color:#044317;border-color:#24a148}}
.badge.warning{{background:#fff8e1;color:#684e00;border-color:#f1c21b}}
.badge.error{{background:#fff1f1;color:#750e13;border-color:#da1e28}}
.badge.info{{background:#edf5ff;color:#002d9c;border-color:#78a9ff}}
.badge.neutral{{background:#f4f4f4;color:#525252;border-color:#8d8d8d}}
.sel-banner{{background:#edf5ff;border-left:4px solid {IBM_BLUE};padding:10px 16px;margin:6px 0 14px 0;font-size:15px;line-height:1.4}}
.hdr-meta{{color:#525252;font-size:13px;line-height:1.6;margin-bottom:6px}}
.scope-callout{{background:#f4f4f4;border-left:3px solid #8d8d8d;padding:8px 12px;font-size:12px;color:#525252;margin-bottom:12px}}
@media (max-width: 1200px) {{
    .kpi-v {{ font-size: 17px; }}
    .kpi {{ min-height: 124px; padding: 10px 12px; }}
}}
</style>""",
    unsafe_allow_html=True,
)


def esc(v) -> str:
    return _html.escape(str(v), quote=True)


def card_html(k: vm.KPI, secondary: bool = False) -> str:
    cls = ["kpi", k.status]
    if secondary:
        cls.append("secondary")
    if k.tone == "good":
        cls.append("good")
    return (f'<div class="{" ".join(cls)}" title="{esc(k.help)}"><div class="kpi-l">{esc(k.label)}</div>'
            f'<div class="kpi-v">{esc(k.value)}</div><div class="kpi-n">{esc(k.note)}</div></div>')


def render_cards(cards, per_row: int = 4, secondary: bool = False) -> None:
    for i in range(0, len(cards), per_row):
        cols = st.columns(per_row)
        for col, k in zip(cols, cards[i:i + per_row]):
            col.markdown(card_html(k, secondary), unsafe_allow_html=True)


def badge(text: str, level: str) -> str:
    return f'<span class="badge {level}">{esc(text)}</span>'


def bar_fig(title, entries, horizontal=False):
    e = list(reversed(entries)) if horizontal else list(entries)
    x = [a[0] for a in e]
    y = [a[1] for a in e]
    text = [vm.fmt_cad(v) for v in y]
    fig = go.Figure(go.Bar(x=y if horizontal else x, y=x if horizontal else y, text=text,
                           orientation="h" if horizontal else "v", marker_color=IBM_BLUE,
                           hovertemplate="%{y}: %{text}<extra></extra>" if horizontal else "%{x}: %{text}<extra></extra>"))
    axis = {"title": "Amount (CAD)", "tickprefix": "$", "tickformat": ",.0f"}
    fig.update_layout(title=title, margin=dict(t=50, l=70, r=20, b=70), height=360,
                      **({"xaxis": axis} if horizontal else {"yaxis": axis}))
    return fig


# ------------------------------------------------------------------ sidebar: data source
st.sidebar.header("Data source")
source_label = st.sidebar.radio("Load from", list(SOURCE_LABELS), key="data_source")
source = SOURCE_LABELS[source_label]
if source == SOURCE_PRODUCTION:
    try:
        start_receiver()
    except (OSError, RuntimeError, ValueError):
        # Details are withheld: they can contain local paths or configuration values.
        st.sidebar.error("**Local receiver unavailable.** It could not start (for example, port 8502 is already in use or "
                         "its local configuration is invalid). The stored snapshot is still displayed, but no extension "
                         "submission can be received until this is resolved. No sample data is substituted.")
    st.sidebar.caption("Authenticated receiver: 127.0.0.1:8502. Extension submission remains gated pending approved production validation.")
    with st.sidebar.expander("Local production sales data"):
        st.caption("Clear accepted production opportunity data and legacy receiver exports only. Employee settings, targets, product classifications, synthetic data, and the receiver secret are preserved.")
        clear_confirmed = st.checkbox("Confirm clear production sales data", key="confirm_clear_sales_data")
        if st.button("Clear local sales data", key="clear_local_sales_data", disabled=not clear_confirmed):
            try:
                clear_local_sales_data()
            except OSError:
                st.error("Local sales data could not be cleared. Check the data folder permissions and try again.")
            else:
                st.rerun()
        rotate_confirmed = st.checkbox("Confirm revoke receiver secret", key="confirm_rotate_receiver_secret")
        if st.button("Revoke receiver secret", key="rotate_receiver_secret", disabled=not rotate_confirmed):
            try:
                rotate_receiver_secret()
            except OSError:
                st.error("The receiver secret could not be replaced. Check the data folder permissions and try again.")
            else:
                st.rerun()

    with st.sidebar.expander("Extension pairing"):
        st.caption("Only this dashboard can approve a pending extension pairing. The issued credential expires automatically.")
        try:
            pending = list_pending_pairings()
            summary = pairing_summary()
        except OSError:
            # Fail closed: the receiver refuses paired credentials while the store is unreadable.
            st.error("**The pairing store is unreadable.** Paired extension credentials are refused until it is reset. "
                     "Resetting revokes every pairing; the extension must then be paired again.")
            reset_confirmed = st.checkbox("Confirm reset of the pairing store", key="confirm_reset_pairing_store")
            if st.button("Reset pairing store", key="reset_pairing_store", disabled=not reset_confirmed):
                try:
                    reset_unreadable_pairing_store()
                except OSError:
                    st.error("The pairing store could not be reset. Check the data folder permissions and try again.")
                else:
                    st.rerun()
            pending, summary = [], None
        if summary is not None:
            st.caption(f"Credentials — active: {summary['active']}, expired: {summary['expired']}, "
                       f"revoked: {summary['revoked']}; pending requests: {summary['pending']}.")
            if summary["active"] == 0:
                st.caption("No active paired credential. Pair the extension before submitting a collection.")
            if pending:
                pairing_ids = [item["pairing_id"] for item in pending]
                selected_pairing = st.selectbox("Pending pairing", pairing_ids, key="pending_pairing_id")
                pair_confirmed = st.checkbox("Confirm this pairing request", key="confirm_extension_pairing")
                if st.button("Approve pairing", key="approve_extension_pairing", disabled=not pair_confirmed):
                    try:
                        approve_pairing(selected_pairing)
                        st.success("Pairing approved. Return to the extension popup to complete credential pickup.")
                    except ValueError:
                        st.error("The pairing request is missing or has expired. Start pairing again from the extension popup.")
                    except OSError:
                        st.error("The pairing could not be approved because the pairing store is unavailable.")
                    st.rerun()
            else:
                st.caption("No pending pairing request. Start pairing from the extension popup.")
            revoke_confirmed = st.checkbox("Confirm revoke paired extension credentials", key="confirm_revoke_pairings")
            if st.button("Revoke paired credentials", key="revoke_paired_credentials", disabled=not revoke_confirmed):
                try:
                    count = rotate_pairing_credentials()
                    st.warning(f"Revoked {count} paired credential(s).")
                except OSError:
                    st.error("Paired credentials could not be revoked because the pairing store is unavailable.")
                st.rerun()

plan_year = st.session_state.get("plan_year", DEFAULT_PLAN_YEAR)
# An unchanged production snapshot is reused between reruns (employee toggles, filters, sorting); the cache key is a
# digest of the content of every input file, so a new snapshot, targets, classification or configuration reloads.
ds = load_dataset_cached(source, plan_year if isinstance(plan_year, int) else DEFAULT_PLAN_YEAR)
years = ds.known_years()
st.sidebar.selectbox("Plan year", years, index=years.index(ds.plan_year), key="plan_year")
basis_label = st.sidebar.radio("Amount basis", list(BASIS_LABELS), key="basis",
                               help="Total opportunity amount, or only the product lines classified as Security. "
                                    "Unavailable Security data is never replaced by the Total amount.")
basis = BASIS_LABELS[basis_label]

if ds.is_sample:
    st.sidebar.caption("Sample targets and product classifications are stored separately from production files.")
    if st.sidebar.button("Reset sample data to baseline", help="Deletes only the sample-mode target and classification overrides."):
        for p in (paths.sample_targets_file(), paths.sample_classification_file()):
            if p.exists():
                p.unlink()
        for k in list(st.session_state.keys()):
            if k.startswith(("tgt_", "f_", "prod_editor")):
                del st.session_state[k]
        st.rerun()

# ------------------------------------------------------------------ header
collection = vm.collection_status(ds)
view_opts = vm.view_options(ds)
if ds.has_employees:
    cur = vm.valid_view_id(ds, st.session_state.get("view_id"))
    st.session_state["view_id"] = cur
    selected_view = cur
else:
    selected_view = None

st.title("Sales Cloud Manager Dashboard")
if ds.is_sample:
    st.warning("⚠️ **SAMPLE DATA** — Synthetic dataset loaded for development and testing. No real IBM data is shown.")

h1, h2 = st.columns([5, 1])
with h1:
    sel_name = vm.view_label(ds, selected_view) if selected_view else "No employee configuration"
    src_name = "Sample data (synthetic)" if ds.is_sample else "Browser extension (local receiver)"
    collected = ds.collected_at or "Not yet collected"
    collected_label = "Collected" if ds.is_sample else "Last successful collection"
    fresh_badge_text, fresh_badge_level = vm.data_freshness_badge(ds)
    st.markdown(
        f'<div class="hdr-meta"><b>View:</b> {esc(sel_name)} &nbsp;|&nbsp; <b>Plan year:</b> FY{ds.plan_year} &nbsp;|&nbsp; '
        f'<b>Data source:</b> {esc(src_name)} &nbsp;|&nbsp; <b>{collected_label}:</b> {esc(collected)}</div>'
        + badge(collection.label, collection.level)
        + badge(fresh_badge_text, fresh_badge_level)
        + (badge("SAMPLE DATA", "warning") if ds.is_sample else ""),
        unsafe_allow_html=True,
    )
    st.caption("Cadence Window: 4 Rolling Quarters (NQ–NQ+3) · Reporting Scope: FY" + str(ds.plan_year) + " (Close dates Jan 1 – Dec 31)")
    if source == SOURCE_PRODUCTION:
        for level, text in vm.refresh_notices(ds):
            (st.warning if level == "warning" else st.info)(text)
with h2:
    if source == SOURCE_PRODUCTION:
        if st.button("Refresh", key="refresh_main", help="Reload the latest data received from the browser extension."):
            from dashboard.datasets import clear_dataset_cache
            clear_dataset_cache()
            st.session_state["_flash_refresh"] = "Dashboard refreshed from the latest snapshot."
            st.rerun()

flash_refresh = st.session_state.pop("_flash_refresh", None)
if flash_refresh:
    st.success(flash_refresh)

# ------------------------------------------------------------------ employee selector
if ds.has_employees:
    st.subheader("Employee Sales View")
    st.radio("Employee Sales View", [o.view_id for o in view_opts], format_func=lambda v: vm.view_label(ds, v),
             horizontal=True, key="view_id", label_visibility="collapsed")
    selected_view = st.session_state["view_id"]
    role_tag = vm.view_role_title(ds, selected_view)
    scope_note = vm.view_scope_help(ds, selected_view)
    st.markdown(
        f'<div class="sel-banner">Selected view: <b>{esc(vm.view_label(ds, selected_view))}</b> &nbsp; '
        f'{badge(role_tag, "info")}'
        f'<div style="font-size:12px;color:#525252;margin-top:4px;">{esc(scope_note)}</div></div>',
        unsafe_allow_html=True,
    )

# ------------------------------------------------------------------ non-data states
if ds.status != STATUS_OK:
    if ds.status == STATUS_SETUP_REQUIRED:
        st.error(f"**Setup required.** {ds.status_message}")
    elif ds.status == STATUS_NO_DATA:
        st.info("**Waiting for browser extension data.** No production data has been received yet.")
    elif ds.status == STATUS_MEMBERSHIP_UNAVAILABLE:
        st.warning(f"**Employee membership information is unavailable.** {ds.status_message} "
                   f"({ds.legacy_opportunity_count} legacy opportunities received; none are shown in any employee view.)")
    elif ds.status == STATUS_ERROR:
        st.error(ds.status_message)
    if ds.has_employees:
        st.subheader("Financial overview")
        placeholder = [vm.KPI(k, lbl, "Unavailable", "unavailable", "Awaiting verified Opportunity Team data") for k, lbl in [
            ("opps", "Associated opportunities"), ("accounts", "Associated accounts"), ("open", "Open pipeline"),
            ("qualified", "Qualified pipeline"), ("won", "Associated closed-won value"), ("target", "Pipeline target"),
            ("attainment", "Pipeline target attainment"), ("gap", "Pipeline target gap")]]
        render_cards(placeholder)
        st.caption(f"Official quota attainment: {vm.OFFICIAL_QUOTA_UNAVAILABLE}")
    with st.expander("How production data will be collected", expanded=ds.status == STATUS_NO_DATA):
        st.markdown(
            "- The authenticated receiver accepts only complete schema 3.0 payloads at `127.0.0.1:8502/data`; "
            "production extension submission remains gated pending approved validation. Accepted data is stored in `data/opportunities.json`.\n"
            "- **Planned collection (Milestone 5, not yet implemented; Cadence selectors and Opportunity Team page behaviour "
            "await approved live validation):** open IBM Consulting Cadence from the ISC main page, select NQ, NQ+1, NQ+2 and "
            "NQ+3, set IBM Cons Market to CAN BU and Offering Market to Cybersecurity, open each opportunity, inspect its "
            "Opportunity Team, match the members against your local employee configuration, and post the verified payload.\n"
            "- Employee membership comes **only** from each opportunity's own Opportunity Team. Account Team membership, the "
            "opportunity owner and other opportunities on the same account never place an opportunity in an employee view.\n"
            "- Until a verified payload arrives, no employee-specific figure is shown, and synthetic data is **never** "
            "substituted in this mode. Use *Sample data* to explore the dashboard."
        )
    st.stop()

# ------------------------------------------------------------------ scope, filters, metrics
scope = vm.scope_for_view(ds, selected_view)
opts = vm.filter_options(scope)
current = vm.AnalyticalFilters(*(tuple(st.session_state.get(k, ())) for k in FILTER_KEYS.values()))
pruned = vm.prune_filters(current, opts)
for fld, key in FILTER_KEYS.items():  # incompatible selections are removed when the view changes
    st.session_state[key] = list(getattr(pruned, fld))

annual = vm.annual_metrics(ds, selected_view, basis, scope)
view_name = vm.view_display_name(ds, selected_view)

# ------------------------------------------------------------------ financial overview
st.header("Financial overview")
st.caption(f"{vm.view_label(ds, selected_view)} · FY{ds.plan_year} · CAD · {basis_label} amounts · plan-year scope "
           "(not affected by the analytical filters further down).")
if not collection.is_complete:
    st.warning(f"**{collection.label}.** {collection.detail}")
if not scope:
    st.info("No opportunities are associated with this view through verified Opportunity Team membership.")
kpis = vm.build_kpis(ds, selected_view, annual, scope, basis, collection)
render_cards(kpis["primary"][:5], per_row=5)
render_cards(kpis["primary"][5:], per_row=3)
st.markdown(f"**Official quota attainment:** {vm.official_quota_text(annual)}")
st.markdown(f"**Associated closed-won ÷ annual sales quota:** {vm.proxy_text(annual)}")
with st.expander("Additional financial & product metrics", expanded=False):
    render_cards(kpis["secondary"], per_row=3, secondary=True)
st.caption("Associated figures reflect Opportunity Team membership, not credited sales. Pipeline target attainment is not "
           "official sales quota attainment. " + vm.qualified_stage_assumption_text())
st.caption("Collection scope: " + vm.scope_kind_text(ds) + " " + vm.SECURITY_BASIS_NOTE)

# ------------------------------------------------------------------ quarterly performance
st.header("Quarterly performance")
qrows = vm.quarterly_rows(annual)
fig = go.Figure()
fig.add_bar(x=[f"{r.quarter} {ds.plan_year}" for r in qrows], y=[r.open_pipeline for r in qrows], name="Open pipeline (actual)", marker_color=IBM_BLUE)
if any(r.target is not None for r in qrows):
    fig.add_bar(x=[f"{r.quarter} {ds.plan_year}" for r in qrows], y=[r.target for r in qrows], name="Quarterly pipeline target", marker_color=GREY)
fig.update_layout(barmode="group", title=f"Open pipeline vs quarterly target — {view_name} (CAD)", height=380,
                  margin=dict(t=50, l=70, r=20, b=60), yaxis={"title": "CAD", "tickprefix": "$", "tickformat": ",.0f"})
st.plotly_chart(fig, width="stretch", key="chart_quarterly")
if not any(r.target is not None for r in qrows):
    st.info("Quarterly pipeline targets are not configured for this view; no target bars are drawn.")
st.dataframe(vm.quarterly_table(annual, ds.plan_year), hide_index=True, width="stretch")
rec = vm.reconcile_annual_quarterly(annual)
if all(v == 0 for v in rec.values()):
    st.caption("Annual figures reconcile exactly with the sum of Q1–Q4 (same year, basis and eligibility rules).")
else:
    st.error(f"Annual and quarterly figures do not reconcile: {rec}")
with st.expander("Qualified pipeline and closed-won by quarter", expanded=False):
    f2 = go.Figure()
    f2.add_bar(x=[r.quarter for r in qrows], y=[r.qualified_pipeline for r in qrows], name="Qualified pipeline", marker_color=IBM_BLUE)
    f2.add_bar(x=[r.quarter for r in qrows], y=[r.closed_won for r in qrows], name="Associated closed-won", marker_color="#198038")
    f2.update_layout(barmode="group", height=340, margin=dict(t=30, l=70, r=20, b=50), yaxis={"tickprefix": "$", "tickformat": ",.0f"})
    st.plotly_chart(f2, width="stretch", key="chart_quarterly_2")

# ------------------------------------------------------------------ team comparison
st.header("Team comparison")
st.caption(f"All configured employees and the deduplicated Entire Team · FY{ds.plan_year} · {basis_label} · CAD. "
           "Scope: each employee's full plan-year membership scope; the analytical filters below are not applied here "
           "because their choices differ per employee.")
result = vm.comparison(ds, basis)
c_rows = vm.comparison_rows(ds, result, collection, selected_view)
sc1, sc2 = st.columns([2, 1])
sort_key = sc1.selectbox("Sort employees by", list(c_rows[0]["_sort"]), index=0, key="cmp_sort")
desc = sc2.checkbox("Descending", key="cmp_desc")
c_rows = vm.sort_comparison_rows(c_rows, sort_key, desc)
st.session_state["_cmp_order"] = [r["_view_id"] for r in c_rows]


def _navigate_from_table():
    sel = st.session_state.get("comparison_table")
    rows = getattr(getattr(sel, "selection", None), "rows", None) or (sel.get("selection", {}).get("rows") if isinstance(sel, dict) else [])
    order = st.session_state.get("_cmp_order", [])
    if rows and 0 <= rows[0] < len(order):
        st.session_state["view_id"] = order[rows[0]]


indiv_sum = sum(m.open_pipeline for m in result.employee_metrics)
overlap = round(indiv_sum - result.team_metrics.open_pipeline, 2)
tc1, tc2, tc3 = st.columns(3)
tc1.metric("Sum of Individual Open Pipelines", vm.fmt_cad(indiv_sum), help="Total of all individual employee open pipelines. Contains overlap from shared accounts.")
tc2.metric("Entire Team (Deduplicated)", vm.fmt_cad(result.team_metrics.open_pipeline), help="Deduplicated union of team open pipeline. Shared opportunities are counted once.")
tc3.metric("Overlapping Associated Pipeline", vm.fmt_cad(overlap), help="Pipeline value shared between multiple team members on joint opportunities.")

cmp_df = pd.DataFrame([{k: v for k, v in r.items() if not k.startswith("_")} for r in c_rows])


def _style_rows(row):
    if row["Employee"].startswith("Entire Team"):
        return ["font-weight:bold;background-color:#f4f4f4"] * len(row)
    if row["Selected"]:
        return ["background-color:#edf5ff"] * len(row)
    return [""] * len(row)


st.dataframe(cmp_df.style.apply(_style_rows, axis=1), hide_index=True, width="stretch", key="comparison_table",
             on_select=_navigate_from_table, selection_mode="single-row")
st.caption("Select a row to open that employee's view. Individual totals can overlap because accounts are shared by several "
           "employees; the Entire Team row is the deduplicated union, not the sum of the rows above it. "
           "N/A means the value cannot be calculated (for example, no target is configured). Official quota attainment is "
           "unavailable until verified sales credit is provided.")
st.info(f"Sum of the individual open pipelines: {vm.fmt_cad(indiv_sum)} · Entire Team (deduplicated): "
        f"{vm.fmt_cad(result.team_metrics.open_pipeline)} · Overlapping associated pipeline: {vm.fmt_cad(overlap)}.")

# ------------------------------------------------------------------ target configuration
with st.expander("Target configuration", expanded=False):
    flash = st.session_state.pop("_flash_targets", None)
    if flash:
        st.success(flash)
    st.caption("Targets are stored locally in " + ("the sample-mode file (data/sample_targets.json)" if ds.is_sample
                                                    else "config/targets.json (excluded from Git)") +
               ". Entire Team supports independent targets or aggregated sums of individual targets.")
    ids = [o.view_id for o in view_opts]
    if st.session_state.get("tgt_entity") not in ids:
        st.session_state["tgt_entity"] = selected_view
    entity = st.selectbox("Employee or Entire Team", ids, format_func=lambda v: vm.view_label(ds, v), key="tgt_entity")
    t_year = int(st.number_input("Target year", min_value=2000, max_value=2100, value=ds.plan_year, step=1, key=f"tgt_year_{ds.plan_year}"))
    year_cfgs = targets_for_year(ds.is_sample, t_year)
    cfg = year_cfgs.get(entity)
    vals = values_from_config(cfg)
    prov = describe_target(cfg)
    st.caption("Current status — " + " · ".join(f"{k}: {v}" for k, v in prov.items()))
    pre = f"tgt_{ds.source}_{entity}_{t_year}"

    is_team_entity = (entity == TEAM_ENTITY_ID)
    team_mode_choice = "independent"
    include_mgr_choice = False

    if is_team_entity:
        current_mode_idx = 1 if vals.calculation_mode == "aggregated" else 0
        team_mode_label = st.radio(
            "Team target calculation methodology",
            ["Independently configured team target", "Sum of applicable individual targets"],
            index=current_mode_idx,
            key=f"{pre}_team_mode_radio",
        )
        team_mode_choice = "aggregated" if team_mode_label.startswith("Sum") else "independent"

        if team_mode_choice == "aggregated":
            include_mgr_choice = st.checkbox(
                "Include manager's individual target in aggregate sum",
                value=vals.include_manager,
                key=f"{pre}_inc_mgr_check",
            )
            agg_cfg, agg_meta = resolve_aggregated_team_target(
                ds.employees, year_cfgs, include_manager=include_mgr_choice, plan_year=t_year
            )
            scope_desc = "all team members" if include_mgr_choice else "direct reports"
            st.markdown(
                f"**Aggregate pipeline target:** {vm.fmt_cad(agg_meta['known_subtotal'])} "
                f"({agg_meta['configured_count']} of {agg_meta['applicable_count']} {scope_desc} configured)"
            )
            if not agg_meta["is_complete"]:
                missing_str = ", ".join(agg_meta["missing_names"])
                st.warning(
                    f"Incomplete target configuration: {agg_meta['missing_count']} {scope_desc} unconfigured ({missing_str}). "
                    "The known subtotal will be displayed with an incomplete warning, and team attainment percentage will be withheld."
                )
            else:
                st.success(f"All {agg_meta['applicable_count']} {scope_desc} have configured targets.")

    with st.form(f"target_form_{pre}"):
        if not is_team_entity or team_mode_choice == "independent":
            c1, c2, c3 = st.columns(3)
            n = lambda col, label, v, key: col.number_input(label, min_value=0.0, value=v, step=100000.0, format="%.2f", key=f"{pre}_{key}")
            quota = n(c1, "Annual sales quota (CAD)", vals.annual_quota, "quota")
            pipe = n(c2, "Annual pipeline target (CAD)", vals.annual_pipeline_target, "pipe")
            mult = c3.number_input("Pipeline coverage multiplier (x, optional)", min_value=0.0, value=vals.coverage_multiplier, step=0.5,
                                   format="%.2f", key=f"{pre}_mult")
            qq = st.columns(4)
            qp = st.columns(4)
            q_quota = {q: n(qq[i], f"{q} sales quota", vals.quarterly_quotas.get(q), f"qq_{q}") for i, q in enumerate(vm.QUARTERS)}
            q_pipe = {q: n(qp[i], f"{q} pipeline target", vals.quarterly_pipeline_targets.get(q), f"qp_{q}") for i, q in enumerate(vm.QUARTERS)}
            equal = st.checkbox("Allocate annual targets equally across quarters (overwrites the quarterly fields on save)", key=f"{pre}_equal")
            saved = st.form_submit_button("Save targets")
        else:
            st.info("In aggregated mode, annual and quarterly team targets are dynamically computed from individual member targets.")
            saved = st.form_submit_button("Save aggregated team target settings")
            quota = None
            pipe = None
            mult = 4.0
            q_quota = {q: None for q in vm.QUARTERS}
            q_pipe = {q: None for q in vm.QUARTERS}
            equal = False

    if saved:
        form_vals = TargetFormValues(
            annual_quota=quota,
            annual_pipeline_target=pipe,
            quarterly_quotas=q_quota,
            quarterly_pipeline_targets=q_pipe,
            coverage_multiplier=mult,
            equal_quarter_allocation=equal,
            calculation_mode=team_mode_choice if is_team_entity else "independent",
            include_manager=include_mgr_choice if is_team_entity else False,
        )
        new_cfg, errs, warns = build_target_config(entity, t_year, form_vals)
        for w in warns:
            st.warning(w)
        if errs:
            for e in errs:
                st.error(e)
        else:
            year_cfgs[entity] = new_cfg
            save_target_config(ds.targets_path, year_cfgs, t_year)
            st.session_state["_flash_targets"] = f"Targets saved for {vm.view_label(ds, entity)} ({t_year})."
            for k in [k for k in st.session_state.keys() if k.startswith(pre + "_")]:
                del st.session_state[k]
            st.rerun()
    st.caption("Blank = not configured. Zero and negative values are rejected. Official sales quota attainment also needs verified "
               "credited sales, which this form cannot supply.")

# ------------------------------------------------------------------ analytics
st.header("Sales analytics")
st.caption("Membership scope is applied first; the filters below then narrow the opportunities used by the summary, charts and "
           "opportunity table. Opportunity owner is an analytical filter only — it never changes Opportunity Team membership.")
fc = st.columns(4)
sel_q = fc[0].multiselect("Close quarter", opts.quarters, key=FILTER_KEYS["quarters"])
labels = dict(opts.accounts)
sel_a = fc[1].multiselect("Client / account", [k for k, _ in opts.accounts], format_func=lambda k: labels.get(k, k), key=FILTER_KEYS["accounts"])
sel_s = fc[2].multiselect("Opportunity stage", opts.stages, key=FILTER_KEYS["stages"])
sel_o = fc[3].multiselect("Opportunity owner", opts.owners, key=FILTER_KEYS["owners"])
filters = vm.AnalyticalFilters(tuple(sel_q), tuple(sel_a), tuple(sel_s), tuple(sel_o))


def _reset_filters():
    for k in FILTER_KEYS.values():
        st.session_state[k] = []


rf1, rf2 = st.columns([1, 5])
rf1.button("Reset filters", on_click=_reset_filters, key="reset_filters")
active = vm.describe_filters(filters, opts)
rf2.caption("Active filters — " + " | ".join(active) if active else "No filters active.")

fmetrics, filtered = vm.filtered_metrics(ds, selected_view, basis, filters, scope)
st.markdown("**Filtered selection** — a subset, not annual plan performance, and not compared with any target.")
render_cards([
    vm.KPI("f_opps", "Opportunities", f"{fmetrics.opportunity_count:,}", "info", "filtered selection · all close years"),
    vm.KPI("f_open", "Open pipeline", vm.fmt_cad(fmetrics.open_pipeline), "partial" if filters.is_active else "complete",
           f"CAD · {basis_label} · " + ("filtered subset" if filters.is_active else "all years in scope")),
    vm.KPI("f_qual", "Qualified pipeline", vm.fmt_cad(fmetrics.qualified_pipeline), "complete", "CAD · filtered subset"),
    vm.KPI("f_won", "Associated closed-won", vm.fmt_cad(fmetrics.closed_won_value), "complete", "CAD · filtered subset"),
], secondary=True)
missing_amt = vm.sum_amounts(filtered, basis)[1]
if missing_amt:
    why = "no verified CAD conversion" if basis == AmountBasis.TOTAL else "Security product data unavailable"
    st.caption(f"{missing_amt} opportunit{'y' if missing_amt == 1 else 'ies'} in this selection have no available amount ({why}); "
               "they are kept in the table but excluded from totals and charts.")
unmapped = vm.unmapped_stage_names(filtered)
if unmapped:
    st.warning("Unmapped stage name(s) are not treated as open, won or lost: " + ", ".join(unmapped))

if not filtered:
    st.info("No eligible opportunities for the current view and filters, so no charts are drawn.")
else:
    cd = vm.chart_data(filtered, basis)

    def chart(title, key, entries, horizontal=False):
        if entries:
            st.plotly_chart(bar_fig(title, entries, horizontal), width="stretch", key=key)
        else:
            st.info(f"{title}: no eligible amounts for the current selection.")

    chart("Amount by close quarter (CAD)", "chart_by_quarter", cd["quarter"])
    cc1, cc2 = st.columns(2)
    with cc1:
        chart("Amount by stage (CAD)", "chart_by_stage", cd["stage"])
    with cc2:
        chart("Amount by opportunity owner (CAD)", "chart_by_owner", cd["owner"], True)
    if cd["month"]:
        mf = go.Figure(go.Scatter(x=[a[0] for a in cd["month"]], y=[a[1] for a in cd["month"]], mode="lines+markers", line_color=IBM_BLUE))
        mf.update_layout(title="Amount by expected close month (CAD)", height=340, margin=dict(t=50, l=70, r=20, b=50),
                         yaxis={"title": "Amount (CAD)", "tickprefix": "$", "tickformat": ",.0f"})
        st.plotly_chart(mf, width="stretch", key="chart_by_month")
    else:
        st.info("Amount by expected close month: no eligible amounts for the current selection.")
    chart("Top 10 accounts (CAD)", "chart_top_accounts", cd["account"])

# ------------------------------------------------------------------ plan to make plan
st.header(f"{ds.plan_year} Plan to Make Plan")
st.caption(f"{view_name} · {basis_label} amounts · CAD · plan-year scope (analytical filters are not applied).")
plan_cards = [
    vm.KPI("p_pipe", "Full-year open pipeline", vm.fmt_cad(annual.open_pipeline), "partial" if collection.totals_are_partial else "complete", f"CAD · FY{ds.plan_year}"),
    vm.KPI("p_target", "Configured pipeline target", "Not configured" if annual.annual_pipeline_target is None else vm.fmt_cad(annual.annual_pipeline_target),
           "not_configured" if annual.annual_pipeline_target is None else "complete", vm.target_source_label(annual.pipeline_target_source)),
    vm.KPI("p_att", "Target attainment", vm.fmt_pct(annual.pipeline_target_attainment), "info", "Open pipeline ÷ target (not capped)"),
    vm.KPI("p_bw", "Better / (worse) vs target", vm.describe_gap(annual.remaining_pipeline_target_gap), "info", "Pipeline above target = better"),
]
render_cards(plan_cards, secondary=True)
for pq in vm.plan_to_make_plan(scope, annual, ds.plan_year, basis):
    head = f"{pq.quarter} {ds.plan_year}: {vm.fmt_cad(pq.qualified_total)} qualified pipeline ({len(pq.deals)} opportunities)"
    with st.expander(head, expanded=False):
        if pq.deals:
            st.dataframe(pd.DataFrame([{
                "Client name": d.client, "Opportunity description": d.description, "Opportunity number": d.number,
                "Stage": d.stage, "OEM amount (CAD)": d.oem, "Applicable amount (CAD)": d.amount} for d in pq.deals]),
                hide_index=True, width="stretch",
                column_config={"OEM amount (CAD)": st.column_config.NumberColumn(format="dollar"),
                               "Applicable amount (CAD)": st.column_config.NumberColumn(format="dollar")})
        else:
            st.write("No qualified opportunities in this quarter.")
        st.markdown(
            f"**Subtotal:** {vm.fmt_cad(pq.qualified_total)} · **OEM:** {vm.fmt_cad(pq.oem_total)} · "
            f"**Open pipeline (all open stages):** {vm.fmt_cad(pq.open_pipeline)} · "
            f"**Quarter target:** {'Not configured' if pq.target is None else vm.fmt_cad(pq.target)} · "
            f"**Target gap:** {vm.describe_gap(pq.gap)}")
st.caption(vm.qualified_stage_assumption_text() + " The pipeline target is not an official sales quota.")

# ------------------------------------------------------------------ opportunities
st.header("Opportunities")
table = vm.opportunity_table(ds, filtered, basis)
optional = st.multiselect("Additional columns", vm.TABLE_OPTIONAL_COLUMNS, key="table_optional_cols")
show_cols = vm.TABLE_DEFAULT_COLUMNS + [c for c in vm.TABLE_OPTIONAL_COLUMNS if c in optional]
money_cfg = {c: st.column_config.NumberColumn(c, format="dollar") for c in
             ("Amount (selected basis)", "Total (CAD)", "Security (CAD)", "OEM (CAD)", "Original amount")}
st.dataframe(table[show_cols], hide_index=True, width="stretch", column_config={k: v for k, v in money_cfg.items() if k in show_cols})
sub = vm.table_subtotals(filtered, basis)
st.markdown(
    f"**Subtotal ({sub.count} opportunit{'y' if sub.count == 1 else 'ies'}, {basis_label}):** {vm.fmt_cad(sub.selected_total)} · "
    f"Total {vm.fmt_cad(sub.total_amount)} · Security {vm.fmt_cad(sub.security_amount)} · OEM {vm.fmt_cad(sub.oem_amount)}")
st.caption(f"Reconciliation: open {vm.fmt_cad(sub.open_amount)} + closed-won {vm.fmt_cad(sub.won_amount)} + closed-lost "
           f"{vm.fmt_cad(sub.lost_amount)} + unmapped stage {vm.fmt_cad(sub.unknown_stage_amount)} = {vm.fmt_cad(sub.selected_total)}"
           + (" ✓" if sub.reconciles else " ✗") + (f" · {sub.unavailable_count} amount(s) unavailable and excluded." if sub.unavailable_count else ""))

# ---- product classification (existing persistence mechanism, separate files per data source)
summary = product_summary(ds.opportunities, ds.classification)
if summary:
    n_new = sum(1 for r in summary if r["Status"] == "NEW")
    with st.expander(f"Which products are Security / OEM?  ({n_new} new to classify)", expanded=n_new > 0):
        st.caption(("Sample-mode classification (stored separately from production). " if ds.is_sample else "Saved locally in data/security_products.json. ")
                   + "Security and OEM are independent: a product can be both, either or neither.")
        if n_new:
            st.warning(f"{n_new} product(s) have not been classified yet. Tick the Security / OEM boxes that apply and click Save. "
                       "Until then they count as not Security and not OEM, and totals are flagged as partial.")
        editor = pd.DataFrame(summary)[["Security", "OEM", "Product", "Clients", "Opportunities", "Status", "Lines", "Total"]]
        edited = st.data_editor(
            editor, hide_index=True, width="stretch",
            key=f"prod_editor_{ds.source}_{len(ds.classification.security)}_{len(ds.classification.not_security)}_{len(ds.classification.oem)}_{len(ds.classification.not_oem)}_{len(summary)}",
            disabled=["Product", "Clients", "Opportunities", "Status", "Lines", "Total"],
            column_config={"Total": st.column_config.NumberColumn("Total (CAD)", format="dollar", step=1),
                           "Clients": st.column_config.TextColumn("Client name", width="medium"),
                           "Opportunities": st.column_config.TextColumn("Opportunity description", width="large")})
        if st.button("Save classification", key="save_classification"):
            decisions = {r["Product"]: {"security": bool(r["Security"]), "oem": bool(r["OEM"])} for _, r in edited.iterrows()}
            save_classification(ds.classification_path, update_classification(ds.classification, decisions))
            st.rerun()

# ------------------------------------------------------------------ data quality
st.header("Data quality")
cq = vm.collection_quality(ds)
sq = vm.scoped_quality(ds, selected_view, scope)
(st.success if collection.level == "success" else st.warning if collection.level == "warning" else st.error)(f"**{collection.label}.** {collection.detail}")
with st.expander("Data Quality and Collection Diagnostics", expanded=False):
    dc1, dc2 = st.columns(2)
    with dc1:
        st.markdown("**Collection level** (everything received)")
        st.dataframe(pd.DataFrame(vm.quality_rows(cq), columns=["Diagnostic", "Count"]), hide_index=True, width="stretch")
    with dc2:
        st.markdown(f"**Selected view** — {view_name}")
        st.dataframe(pd.DataFrame(vm.quality_rows(sq), columns=["Diagnostic", "Count"]), hide_index=True, width="stretch")
    st.markdown(f"**Current filters** — {len(filtered)} of {len(scope)} opportunities in this view match "
                + ("; ".join(active) if active else "(no filters active)") + ".")
    excluded = cq.unverified_opportunities
    st.caption(f"{excluded} opportunit{'y has' if excluded == 1 else 'ies have'} unverified Opportunity Team membership and cannot be reliably "
               "attributed to any employee, so they appear in no employee view and are excluded from every employee total and the Entire Team total.")
    for note in cq.diagnostics_notes:
        st.caption("• " + note)
    st.markdown("**Collection scope**")
    st.dataframe(pd.DataFrame(vm.scope_rows(ds), columns=["Item", "Value"]), hide_index=True, width="stretch")

# ------------------------------------------------------------------ report export
st.header("Report export")
st.caption("Downloads a self-contained interactive HTML report (charts are bundled locally; no internet access is needed).")
is_team_view = selected_view == TEAM_ENTITY_ID
scope_choices = ["Entire Team report"] if is_team_view else ["Selected employee report", "Entire Team report"]
choice = st.radio("Report scope", scope_choices, key="report_scope", horizontal=True)
report_scope = SCOPE_TEAM if choice == "Entire Team report" else SCOPE_EMPLOYEE
if report_scope == SCOPE_EMPLOYEE:
    st.info(f"Contains only the opportunities associated with **{view_name}**, their own targets, and no team comparison. "
            "All opportunities in that scope are embedded (all close years); the amount basis and filters currently selected "
            "become the report's starting state and can be changed inside the report.")
    authorised = True
else:
    st.warning(TEAM_EXPORT_WARNING)
    st.info("Contains the deduplicated Entire Team dataset with an in-report employee selector. The currently selected amount basis "
            "and filters become the starting state.")
    authorised = st.checkbox("I understand this file contains underlying team data and I am authorised to share it.", key="team_export_ack")
# The signature includes a digest of the data, targets, classification and configuration the report was built from,
# so a prepared report is never offered for a dashboard whose underlying data has since changed.
sig = (dataset_signature(ds), ds.source, ds.plan_year, report_scope, selected_view, basis.value, filters, collection.code)
if st.button("Prepare report", key="prepare_report", disabled=not authorised):
    st.session_state["report"] = {
        "sig": sig,
        "html": build_report_html(ds, report_scope, selected_view, basis, filters, collection),
        "name": report_file_name(ds, report_scope, selected_view),
    }
rep = st.session_state.get("report")
if rep and rep["sig"] == sig:
    st.download_button("Download report (HTML)", data=rep["html"], file_name=rep["name"], mime="text/html", key="download_report",
                       help="Static snapshot. It does not update when the dashboard data changes.")
elif rep:
    st.caption("The selection changed since the last report was prepared. Press Prepare report again.")
