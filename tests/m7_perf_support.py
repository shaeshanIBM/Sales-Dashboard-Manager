"""Deterministic, locally generated synthetic datasets and timing helpers for M7.3.

Everything here is fictional and generated in-process from a seeded ``random.Random``: invented employees,
accounts, opportunities, product lines and amounts. Nothing reads production storage, the real employee
configuration, or any network resource. ``write_production_files`` writes only to the directories selected by
``SALES_DASHBOARD_DATA_DIR`` / ``SALES_DASHBOARD_CONFIG_DIR`` (the test fixtures and the benchmark script redirect
both to a temporary directory).

The dataset deliberately contains the shapes that make the analytics non-trivial: several employees with
overlapping Opportunity Team membership, accounts shared by many opportunities, product lines, opportunities
re-emitted by several Cadence quarter snapshots (so deduplication has real work), unverified memberships,
unconverted currencies, missing amounts, unknown stages and missing close dates.
"""
from __future__ import annotations

import json
import random
import statistics
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Tuple

from dashboard import paths
from dashboard import viewmodel as vm
from dashboard import datasets
from dashboard.association import deduplicate_opportunities, deduplicate_opportunity_memberships
from dashboard.config import parse_payload, save_target_config
from dashboard.datasets import TEAM_ENTITY_ID, DashboardDataset, load_production_dataset
from dashboard.membership import EmployeeMatcher
from dashboard.metrics import AmountBasis
from dashboard.models import Employee, EmployeeRole, TargetConfig
from dashboard.report import SCOPE_EMPLOYEE, SCOPE_TEAM, build_report_payload, render_report_html

from m7_support import STAMP, opp_row, payload as wrap_payload, product_row, scope_block, team_row

DEFAULT_SIZES = (100, 500, 1_000, 5_000)
PLAN_YEAR = 2027
DEFAULT_SEED = 20_270_115

_NAMES = [
    ("emp_p01", "Morgan Fictional"),   # manager
    ("emp_p02", "Avery Quill"),
    ("emp_p03", "Blake Marlow"),
    ("emp_p04", "Casey Thorne"),
    ("emp_p05", "Devon Hale"),
    ("emp_p06", "Emery Frost"),
]
_OUTSIDERS = ["Gray Ashby", "Harper Lowe", "Indigo Vale", "Jules Reed", "Kai Norland", "Lane Pryor"]
_STAGES = (
    ["Prospecting"] * 14 + ["Qualification"] * 14 + ["Proposal"] * 14 + ["Negotiation"] * 14
    + ["Closed Won"] * 16 + ["Closed Lost"] * 9 + ["Contracting"] * 5      # 'Contracting' is an unmapped stage
)
_PRODUCTS = [
    ("Fictional Identity Suite", True, False), ("Fictional Threat Radar", True, True), ("Fictional Data Vault", True, False),
    ("Fictional Cloud Backup", False, False), ("Fictional Network Fabric", False, True), ("Fictional Analytics Hub", False, False),
    ("Fictional Endpoint Shield", True, True), ("Fictional Service Desk", False, False), ("Fictional Storage Array", False, True),
    ("Fictional Workflow Studio", False, False), ("Fictional Zero Trust Gateway", True, False), ("Fictional Mainframe Care", False, False),
]
_UNDECIDED = {"Fictional Workflow Studio", "Fictional Mainframe Care"}       # stay "NEW" (unclassified)
_PERIODS = ["NQ", "NQ+1", "NQ+2", "NQ+3"]


def employees() -> List[Employee]:
    return [Employee(eid, name, EmployeeRole.MANAGER if i == 0 else EmployeeRole.DIRECT_REPORT, aliases=[])
            for i, (eid, name) in enumerate(_NAMES)]


def employee_matcher() -> EmployeeMatcher:
    return EmployeeMatcher(employees())


@dataclass
class SyntheticDataset:
    """A generated schema 3.0 payload plus the facts the tests need to check the loaded result against."""
    payload: Dict[str, Any]
    unique_opportunities: int
    rows: int
    account_count: int
    product_lines: int
    seed: int
    facts: Dict[str, Any] = field(default_factory=dict)


def generate_payload(n_opps: int, seed: int = DEFAULT_SEED) -> SyntheticDataset:
    """Approximately ``n_opps`` unique opportunities (plus ~20% re-emitted by a second quarter snapshot)."""
    rng = random.Random(seed * 1_000_003 + n_opps)
    emp_names = [name for _, name in _NAMES]
    n_accounts = max(3, n_opps // 5)                      # several opportunities share each account
    opp_rows: List[Dict[str, Any]] = []
    team_rows: List[Dict[str, Any]] = []
    prod_rows: List[Dict[str, Any]] = []
    unique_products = 0
    repeats = 0

    for i in range(n_opps):
        oid = f"PERF{i:05d}"
        acct = rng.randrange(n_accounts)
        stage = rng.choice(_STAGES)
        year_roll = rng.random()
        if year_roll < 0.03:
            close: Optional[str] = None
        else:
            year = PLAN_YEAR if year_roll < 0.78 else (PLAN_YEAR - 1 if year_roll < 0.88 else PLAN_YEAR + 1)
            close = f"{year}-{rng.randint(1, 12):02d}-{rng.randint(1, 28):02d}"
        amount: Optional[float] = round(rng.uniform(20_000, 2_500_000), 2)
        cur_roll = rng.random()
        currency, cad = "CAD", "auto"
        if cur_roll < 0.07:
            currency, cad = "USD", round(amount * 1.35, 2)
        elif cur_roll < 0.10:
            currency, cad = "EUR", None                   # unconverted currency -> unavailable amount
        if rng.random() < 0.01:
            amount, cad = None, None                      # amount not provided -> unavailable, never zero
        prob = rng.choice([10, 25, 50, 75, 90]) if rng.random() < 0.9 else None
        periods = [_PERIODS[rng.randrange(4)]]
        row = opp_row(oid, amount, stage=stage, close=close, account=f"ACC{acct:05d}", account_name=f"Fictional Account {acct:04d}",
                      currency=currency, cad=cad, probability=prob, periods=periods)
        row["owner"] = rng.choice(_OUTSIDERS + emp_names[:2])
        row["name"] = f"Fictional Deal {i:05d}"

        # Product lines (split of the opportunity amount; failed/empty extraction for a few)
        ext = rng.random()
        lines: List[Dict[str, Any]] = []
        if amount is not None and ext < 0.94:
            k = rng.randint(1, 4)
            remaining = amount
            for j in range(k):
                share = remaining if j == k - 1 else round(remaining * rng.uniform(0.2, 0.7), 2)
                remaining = round(remaining - share, 2)
                name = _PRODUCTS[rng.randrange(len(_PRODUCTS))][0]
                lines.append(product_row(oid, name, share, currency=currency,
                                         cad=("auto" if currency == "CAD" else (round(share * 1.35, 2) if cad is not None else None)),
                                         product_id=f"{oid}_L{j}"))
            row["product_extraction_status"] = "extracted"
        elif ext < 0.97:
            row["product_extraction_status"] = "failed"
        else:
            row["product_extraction_status"] = "empty"
        unique_products += len(lines)

        # Opportunity Team membership
        mem_roll = rng.random()
        if mem_roll < 0.70:
            k = rng.choices([1, 2, 3], weights=[5, 3, 2])[0]
            members = rng.sample(emp_names, k)
            names = members + ([rng.choice(_OUTSIDERS)] if rng.random() < 0.4 else [])
            team = team_row(oid, "verified_matched", names=names)
        elif mem_roll < 0.80:
            team = team_row(oid, "verified_no_match", names=rng.sample(_OUTSIDERS, 2))
        elif mem_roll < 0.88:
            team = team_row(oid, "verified_empty")
        else:
            team = team_row(oid, "unverified")

        opp_rows.append(row)
        team_rows.append(team)
        prod_rows.extend(lines)
        if rng.random() < 0.20:                           # re-emitted by another quarter snapshot (identical content)
            repeats += 1
            again = dict(row)
            again["collection_periods"] = [p for p in _PERIODS if p not in periods][:1]
            opp_rows.append(again)
            team_rows.append(dict(team))
            prod_rows.extend(dict(p) for p in lines)

    scope = scope_block()
    body = wrap_payload(opp_rows, team_rows, prod_rows, scope=scope)
    body["metadata"]["collected_at"] = STAMP
    return SyntheticDataset(
        payload=body, unique_opportunities=n_opps, rows=len(opp_rows), account_count=len({r["account_id"] for r in opp_rows}),
        product_lines=unique_products, seed=seed, facts={"re_emitted_rows": repeats},
    )


def _employee_json() -> Dict[str, Any]:
    def one(e: Employee) -> Dict[str, Any]:
        return {"employee_id": e.employee_id, "display_name": e.display_name, "role": e.role.value, "aliases": [],
                "salesforce_user_id": None}
    emps = employees()
    return {"schema_version": "1.0", "manager": one(emps[0]), "direct_reports": [one(e) for e in emps[1:]]}


def write_production_files(synth: SyntheticDataset, *, with_targets: bool = True, with_classification: bool = True) -> None:
    """Write the synthetic payload, employees, classification and targets to the (redirected) production files."""
    paths.production_employees_file().parent.mkdir(parents=True, exist_ok=True)
    paths.production_payload_file().parent.mkdir(parents=True, exist_ok=True)
    paths.production_employees_file().write_text(json.dumps(_employee_json()))
    paths.production_payload_file().write_text(json.dumps(synth.payload))
    if with_classification:
        decided = [(n, s, o) for n, s, o in _PRODUCTS if n not in _UNDECIDED]
        paths.production_classification_file().write_text(json.dumps({
            "security": sorted(n for n, s, _ in decided if s), "not_security": sorted(n for n, s, _ in decided if not s),
            "oem": sorted(n for n, _, o in decided if o), "not_oem": sorted(n for n, _, o in decided if not o),
        }))
    if with_targets:
        cfgs: Dict[str, TargetConfig] = {}
        for i, (eid, _) in enumerate(_NAMES):
            q = 1_000_000.0 * (i + 2)
            cfgs[eid] = TargetConfig(entity_id=eid, target_year=PLAN_YEAR, annual_quota=q * 4, annual_pipeline_target=q * 16,
                                     quarterly_quotas={f"Q{n}": q for n in range(1, 5)},
                                     quarterly_pipeline_targets={f"Q{n}": q * 4 for n in range(1, 5)})
        cfgs[TEAM_ENTITY_ID] = TargetConfig(entity_id=TEAM_ENTITY_ID, target_year=PLAN_YEAR, annual_quota=80_000_000.0,
                                            annual_pipeline_target=320_000_000.0)
        save_target_config(paths.production_targets_file(), cfgs, PLAN_YEAR)


def load_synthetic_production(n_opps: int, seed: int = DEFAULT_SEED) -> Tuple[DashboardDataset, SyntheticDataset]:
    synth = generate_payload(n_opps, seed)
    write_production_files(synth)
    return load_production_dataset(PLAN_YEAR), synth


# --------------------------------------------------------------------------- representative dashboard work
def prepare_view(ds: DashboardDataset, view_id: str, basis: AmountBasis, filters: Optional[vm.AnalyticalFilters] = None,
                 collection: Optional[vm.CollectionStatus] = None) -> Dict[str, Any]:
    """The view-model work one Streamlit run performs for ONE selected view, in app.py's order.

    This mirrors the data preparation in app.py (scope, filter options, annual metrics, KPI cards, quarterly rows,
    filtered metrics, charts, plan-to-make-plan, table, subtotals, data quality) without any Streamlit rendering.
    """
    filters = filters or vm.AnalyticalFilters()
    collection = collection or vm.collection_status(ds)
    scope = vm.scope_for_view(ds, view_id)
    opts = vm.filter_options(scope)
    filters = vm.prune_filters(filters, opts)
    annual = vm.annual_metrics(ds, view_id, basis, scope)
    kpis = vm.build_kpis(ds, view_id, annual, scope, basis, collection)
    qrows = vm.quarterly_rows(annual)
    rec = vm.reconcile_annual_quarterly(annual)
    quarterly_table = vm.quarterly_table(annual, ds.plan_year)
    fmetrics, filtered = vm.filtered_metrics(ds, view_id, basis, filters, scope)
    charts = vm.chart_data(filtered, basis)
    plan = vm.plan_to_make_plan(scope, annual, ds.plan_year, basis)
    table = vm.opportunity_table(ds, filtered, basis)
    sub = vm.table_subtotals(filtered, basis)
    cq = vm.collection_quality(ds)
    sq = vm.scoped_quality(ds, view_id, scope)
    return {"scope": scope, "opts": opts, "annual": annual, "kpis": kpis, "qrows": qrows, "rec": rec,
            "quarterly_table": quarterly_table, "fmetrics": fmetrics, "filtered": filtered, "charts": charts, "plan": plan,
            "table": table, "subtotals": sub, "cq": cq, "sq": sq}


def prepare_comparison(ds: DashboardDataset, basis: AmountBasis, selected: str) -> Dict[str, Any]:
    collection = vm.collection_status(ds)
    result = vm.comparison(ds, basis)
    return {"result": result, "rows": vm.comparison_rows(ds, result, collection, selected)}


# --------------------------------------------------------------------------- timing
@dataclass
class Timing:
    median_ms: float
    min_ms: float
    runs: int

    def as_dict(self) -> Dict[str, float]:
        return {"median_ms": round(self.median_ms, 3), "min_ms": round(self.min_ms, 3), "runs": self.runs}


def time_call(fn: Callable[[], Any], repeats: int = 5, warmup: int = 1) -> Timing:
    """Wall-clock timing with `time.perf_counter`; the median and minimum of `repeats` runs after `warmup` runs."""
    for _ in range(warmup):
        fn()
    samples: List[float] = []
    for _ in range(repeats):
        t0 = time.perf_counter()
        fn()
        samples.append((time.perf_counter() - t0) * 1000.0)
    return Timing(statistics.median(samples), min(samples), repeats)


def measure_dataset(n_opps: int, repeats: int = 5, seed: int = DEFAULT_SEED, include_report: bool = True) -> Dict[str, Any]:
    """Measure every M7.3 stage for one generated dataset. Storage must already be redirected to a temporary directory."""
    synth = generate_payload(n_opps, seed)
    write_production_files(synth)
    payload_path = paths.production_payload_file()
    matcher = employee_matcher()

    results: Dict[str, Any] = {
        "target_opportunities": n_opps, "payload_rows": synth.rows, "unique_opportunities": synth.unique_opportunities,
        "accounts": synth.account_count, "product_lines": synth.product_lines, "payload_bytes": payload_path.stat().st_size,
    }

    # 1. Dataset loading (file read + JSON + parse + membership + dedup + classification + staleness)
    results["load_total"] = time_call(lambda: load_production_dataset(PLAN_YEAR), repeats).as_dict()
    results["load_json"] = time_call(lambda: json.loads(payload_path.read_text(encoding="utf-8")), repeats).as_dict()
    raw = json.loads(payload_path.read_text(encoding="utf-8"))
    results["load_parse_payload"] = time_call(lambda: parse_payload(raw, employee_matcher()), repeats).as_dict()
    ds = load_production_dataset(PLAN_YEAR)
    results["loaded_opportunities"] = len(ds.opportunities)

    # 1b. Cached load (M7.3). Absent from builds that predate the cache, so the same script measures before and after.
    if hasattr(datasets, "load_dataset_cached"):
        def cold():
            datasets.clear_dataset_cache()
            return datasets.load_dataset_cached("production", PLAN_YEAR)

        results["load_cached_miss"] = time_call(cold, repeats).as_dict()
        datasets.load_dataset_cached("production", PLAN_YEAR)
        results["load_cached_hit"] = time_call(lambda: datasets.load_dataset_cached("production", PLAN_YEAR), repeats).as_dict()

    # 2. Deduplication (membership records and opportunity records, on the undeduplicated parse output)
    captured: Dict[str, Any] = {}
    import dashboard.config as cfg_mod
    orig_opp, orig_mem = cfg_mod.deduplicate_opportunities, cfg_mod.deduplicate_opportunity_memberships

    def cap_opp(items):
        items = list(items)
        captured["opps"] = items
        return orig_opp(items)

    def cap_mem(items):
        items = list(items)
        captured["mems"] = items
        return orig_mem(items)

    cfg_mod.deduplicate_opportunities, cfg_mod.deduplicate_opportunity_memberships = cap_opp, cap_mem
    try:
        parse_payload(raw, matcher)
    finally:
        cfg_mod.deduplicate_opportunities, cfg_mod.deduplicate_opportunity_memberships = orig_opp, orig_mem
    results["dedup_opportunities"] = time_call(lambda: deduplicate_opportunities(captured["opps"]), repeats).as_dict()
    results["dedup_memberships"] = time_call(lambda: deduplicate_opportunity_memberships(captured["mems"]), repeats).as_dict()
    results["dedup_input_rows"] = len(captured["opps"])

    # 3. Employee view (every configured employee, one at a time, as a user toggling the selector would)
    emp_ids = [e.employee_id for e in ds.employees]
    results["employee_view_each"] = time_call(lambda: prepare_view(ds, emp_ids[1], AmountBasis.TOTAL), repeats).as_dict()
    results["employee_views_all"] = time_call(
        lambda: [prepare_view(ds, eid, AmountBasis.TOTAL) for eid in emp_ids], max(2, repeats // 2)).as_dict()

    # 4. Entire Team
    results["entire_team_scope"] = time_call(lambda: vm.scope_for_view(ds, TEAM_ENTITY_ID), repeats).as_dict()
    results["entire_team_view"] = time_call(lambda: prepare_view(ds, TEAM_ENTITY_ID, AmountBasis.TOTAL), repeats).as_dict()
    results["team_comparison"] = time_call(lambda: prepare_comparison(ds, AmountBasis.TOTAL, TEAM_ENTITY_ID), repeats).as_dict()

    # 5. Financial aggregation over the whole team scope, both amount bases
    team_scope = vm.scope_for_view(ds, TEAM_ENTITY_ID)

    def aggregate():
        for basis in (AmountBasis.TOTAL, AmountBasis.SECURITY):
            vm.annual_metrics(ds, TEAM_ENTITY_ID, basis, team_scope)
            vm.table_subtotals(team_scope, basis)
            vm.chart_data(team_scope, basis)

    results["financial_aggregation"] = time_call(aggregate, repeats).as_dict()
    results["team_scope_opportunities"] = len(team_scope)

    # 6. Representative whole-dashboard preparation for one full Streamlit run (selected view + comparison)
    results["dashboard_run"] = time_call(
        lambda: (prepare_view(ds, emp_ids[1], AmountBasis.TOTAL), prepare_comparison(ds, AmountBasis.TOTAL, emp_ids[1])), repeats).as_dict()

    if hasattr(datasets, "load_dataset_cached"):
        cds = datasets.load_dataset_cached("production", PLAN_YEAR)
        results["dashboard_run_cached"] = time_call(
            lambda: (prepare_view(cds, emp_ids[1], AmountBasis.TOTAL), prepare_comparison(cds, AmountBasis.TOTAL, emp_ids[1])),
            repeats).as_dict()

    # 7. Report generation (payload build and HTML render, Entire Team and selected employee)
    if include_report:
        collection = vm.collection_status(ds)
        flt = vm.AnalyticalFilters()
        results["report_team_payload"] = time_call(
            lambda: build_report_payload(ds, SCOPE_TEAM, TEAM_ENTITY_ID, AmountBasis.TOTAL, flt, collection), repeats).as_dict()
        team_payload = build_report_payload(ds, SCOPE_TEAM, TEAM_ENTITY_ID, AmountBasis.TOTAL, flt, collection)
        results["report_team_html"] = time_call(lambda: render_report_html(team_payload), repeats).as_dict()
        results["report_team_bytes"] = len(render_report_html(team_payload).encode("utf-8"))
        results["report_employee_payload"] = time_call(
            lambda: build_report_payload(ds, SCOPE_EMPLOYEE, emp_ids[1], AmountBasis.TOTAL, flt, collection), repeats).as_dict()
        emp_payload = build_report_payload(ds, SCOPE_EMPLOYEE, emp_ids[1], AmountBasis.TOTAL, flt, collection)
        results["report_employee_html"] = time_call(lambda: render_report_html(emp_payload), repeats).as_dict()
    return results
