"""Configuration loading and payload normalization module.

Handles loading and validation of employee and target configurations, and parses the
current (3.0, opportunity-level membership) payload. Legacy payloads (1.0 and the
account-level 2.0) load as opportunity data only and never grant employee membership.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

from dashboard.association import (
    apply_opportunity_memberships,
    deduplicate_opportunities,
    deduplicate_opportunity_memberships,
)
from dashboard.membership import EmployeeMatcher
from dashboard.models import (
    MEMBERSHIP_SOURCE_OPPORTUNITY_TEAM,
    PAYLOAD_SCHEMA_VERSION,
    CadenceCollectionScope,
    CollectionMetadata,
    Employee,
    EmployeeRole,
    MembershipVerificationStatus,
    Opportunity,
    OpportunityMembership,
    ProductLine,
    TargetConfig,
    normalize_relative_quarter,
)

DEFAULT_CONFIG_DIR = Path(__file__).resolve().parent.parent / "config"
EMPLOYEE_CONFIG_SCHEMA = "1.0"


def employee_configuration_fingerprint(path: Optional[Union[str, Path]] = None) -> str:
    """Fingerprint only validated employee matching fields, never targets or quotas."""
    manager, direct_reports, _matcher = load_employee_config(path)
    employees = [manager] + direct_reports
    package = {
        "schema": EMPLOYEE_CONFIG_SCHEMA,
        "employees": [
            {
                "employee_id": employee.employee_id,
                "display_name": employee.display_name,
                "role": employee.role.value if hasattr(employee.role, "value") else str(employee.role),
                "aliases": list(employee.aliases or []),
                "salesforce_user_id": employee.salesforce_user_id,
            }
            for employee in employees
        ],
    }
    canonical = json.dumps(package, sort_keys=True, ensure_ascii=True, separators=(",", ":")).encode("ascii")
    return hashlib.sha256(canonical).hexdigest()


def extension_employee_config(path: Optional[Union[str, Path]] = None) -> Dict[str, Any]:
    """Return the minimum employee matching package for the trusted extension context."""
    manager, direct_reports, _matcher = load_employee_config(path)
    employees = [manager] + direct_reports
    package = {
        "schema_version": EMPLOYEE_CONFIG_SCHEMA,
        "configuration_fingerprint": employee_configuration_fingerprint(path),
        "employees": [
            {
                "employee_id": employee.employee_id,
                "display_name": employee.display_name,
                "role": employee.role.value if hasattr(employee.role, "value") else str(employee.role),
                "aliases": list(employee.aliases or []),
                "salesforce_user_id": employee.salesforce_user_id,
            }
            for employee in employees
        ],
    }
    return package


def load_employee_config(
    path: Optional[Union[str, Path]] = None,
) -> Tuple[Employee, List[Employee], EmployeeMatcher]:
    """Load and validate employee configuration from JSON file.

    If path is None, tries `config/employees.json`, falling back to `config/employees.example.json`.

    Returns:
        (manager: Employee, direct_reports: list[Employee], matcher: EmployeeMatcher)

    Raises:
        FileNotFoundError: If neither file exists.
        ValueError: If configuration JSON is missing required fields or has duplicate/conflicting employees.
    """
    if path is not None:
        cfg_path = Path(path)
        if not cfg_path.exists():
            raise FileNotFoundError(f"Employee configuration file not found at '{cfg_path}'")
    else:
        primary = DEFAULT_CONFIG_DIR / "employees.json"
        example = DEFAULT_CONFIG_DIR / "employees.example.json"
        if primary.exists():
            cfg_path = primary
        elif example.exists():
            cfg_path = example
        else:
            raise FileNotFoundError(f"No employee configuration found in {DEFAULT_CONFIG_DIR}")

    try:
        content = cfg_path.read_text(encoding="utf-8")
        data = json.loads(content)
    except json.JSONDecodeError as e:
        raise ValueError(f"Invalid JSON in employee configuration '{cfg_path}': {e}") from e

    if not isinstance(data, dict):
        raise ValueError(f"Employee configuration root must be a JSON object, got {type(data).__name__}")

    if "manager" not in data or not isinstance(data["manager"], dict):
        raise ValueError("Employee configuration missing required 'manager' object")

    m_data = data["manager"]
    manager = Employee(
        employee_id=m_data.get("employee_id", ""),
        display_name=m_data.get("display_name", ""),
        role=EmployeeRole.MANAGER,
        aliases=m_data.get("aliases", []),
        salesforce_user_id=m_data.get("salesforce_user_id"),
    )

    dr_list = data.get("direct_reports", [])
    if not isinstance(dr_list, list):
        raise ValueError("Employee configuration 'direct_reports' must be a list")

    direct_reports: List[Employee] = []
    for i, r_data in enumerate(dr_list):
        if not isinstance(r_data, dict):
            raise ValueError(f"direct_reports[{i}] must be a JSON object")
        emp = Employee(
            employee_id=r_data.get("employee_id", ""),
            display_name=r_data.get("display_name", ""),
            role=EmployeeRole.DIRECT_REPORT,
            aliases=r_data.get("aliases", []),
            salesforce_user_id=r_data.get("salesforce_user_id"),
        )
        direct_reports.append(emp)

    all_employees = [manager] + direct_reports
    # EmployeeMatcher performs full name conflict and duplicate ID checks
    matcher = EmployeeMatcher(all_employees)

    return manager, direct_reports, matcher


def load_target_config(
    path: Optional[Union[str, Path]] = None,
    year: Optional[int] = None,
) -> Dict[str, TargetConfig]:
    """Load and validate target configuration from JSON file.

    If path is None, tries `config/targets.json`, falling back to `config/targets.example.json`.

    Two layouts are supported:
      * legacy (Milestone 2): top-level `team_target` / `employee_targets`, one `target_year` each.
      * multi-year (Milestone 4): `{"years": {"2027": {"team_target": ..., "employee_targets": ...}}}`.

    If `year` is given, only targets for that year are returned (so 2027 targets are never
    silently applied to another plan year). If `year` is None the legacy top-level entries
    are returned unchanged.

    Returns:
        Dict mapping entity_id (e.g. 'team_entire', 'emp_...') -> TargetConfig
    """
    if path is not None:
        cfg_path = Path(path)
        if not cfg_path.exists():
            raise FileNotFoundError(f"Target configuration file not found at '{cfg_path}'")
    else:
        primary = DEFAULT_CONFIG_DIR / "targets.json"
        example = DEFAULT_CONFIG_DIR / "targets.example.json"
        if primary.exists():
            cfg_path = primary
        elif example.exists():
            cfg_path = example
        else:
            return {}

    try:
        content = cfg_path.read_text(encoding="utf-8")
        data = json.loads(content)
    except json.JSONDecodeError as e:
        raise ValueError(f"Invalid JSON in target configuration '{cfg_path}': {e}") from e

    if not isinstance(data, dict):
        raise ValueError(f"Target configuration root must be a JSON object, got {type(data).__name__}")

    if year is not None and isinstance(data.get("years"), dict):
        data = data["years"].get(str(year), {})
        if not isinstance(data, dict):
            return {}
        data = {**data, "target_year": year}

    target_year = data.get("target_year", 2027)
    configs: Dict[str, TargetConfig] = {}

    if "team_target" in data and isinstance(data["team_target"], dict):
        tt = data["team_target"]
        team_cfg = TargetConfig(
            entity_id=tt.get("entity_id", "team_entire"),
            target_year=tt.get("target_year", target_year),
            annual_quota=tt.get("annual_quota"),
            annual_pipeline_target=tt.get("annual_pipeline_target"),
            quarterly_quotas=tt.get("quarterly_quotas", {"Q1": None, "Q2": None, "Q3": None, "Q4": None}),
            quarterly_pipeline_targets=tt.get("quarterly_pipeline_targets", {"Q1": None, "Q2": None, "Q3": None, "Q4": None}),
            pipeline_coverage_multiplier=tt.get("pipeline_coverage_multiplier", 4.0),
            calculation_mode=str(tt.get("calculation_mode", "independent")),
            include_manager=bool(tt.get("include_manager", False)),
        )
        configs[team_cfg.entity_id] = team_cfg

    if "employee_targets" in data and isinstance(data["employee_targets"], dict):
        for eid, et in data["employee_targets"].items():
            if not isinstance(et, dict):
                continue
            emp_cfg = TargetConfig(
                entity_id=et.get("entity_id", eid),
                target_year=et.get("target_year", target_year),
                annual_quota=et.get("annual_quota"),
                annual_pipeline_target=et.get("annual_pipeline_target"),
                quarterly_quotas=et.get("quarterly_quotas", {"Q1": None, "Q2": None, "Q3": None, "Q4": None}),
                quarterly_pipeline_targets=et.get("quarterly_pipeline_targets", {"Q1": None, "Q2": None, "Q3": None, "Q4": None}),
                pipeline_coverage_multiplier=et.get("pipeline_coverage_multiplier", 4.0),
                calculation_mode=str(et.get("calculation_mode", "independent")),
                include_manager=bool(et.get("include_manager", False)),
            )
            configs[eid] = emp_cfg

    if year is not None:
        configs = {k: v for k, v in configs.items() if v.target_year == year}

    return configs


def target_config_to_dict(cfg: TargetConfig) -> Dict[str, Any]:
    """Serialize a TargetConfig using exactly the fields `load_target_config` reads.

    `verified_credited_sales` is intentionally not persisted: official credited sales
    must come from a verified source, not from a local editing form.
    """
    return {
        "entity_id": cfg.entity_id,
        "target_year": cfg.target_year,
        "annual_quota": cfg.annual_quota,
        "annual_pipeline_target": cfg.annual_pipeline_target,
        "quarterly_quotas": dict(cfg.quarterly_quotas),
        "quarterly_pipeline_targets": dict(cfg.quarterly_pipeline_targets),
        "pipeline_coverage_multiplier": cfg.pipeline_coverage_multiplier,
        "calculation_mode": cfg.calculation_mode,
        "include_manager": cfg.include_manager,
    }


def save_target_config(
    path: Union[str, Path],
    configs: Dict[str, TargetConfig],
    year: int,
    team_entity_id: str = "team_entire",
) -> None:
    """Persist the targets for one plan year to `path` (multi-year layout).

    Other years already stored in the file are preserved. A legacy top-level layout in the
    existing file is migrated into the `years` mapping under its own `target_year`.
    """
    p = Path(path)
    existing: Dict[str, Any] = {}
    if p.exists():
        try:
            loaded = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                existing = loaded
        except json.JSONDecodeError:
            existing = {}

    years: Dict[str, Any] = dict(existing.get("years") or {})
    if ("team_target" in existing or "employee_targets" in existing):
        legacy_year = str(existing.get("target_year", 2027))
        years.setdefault(legacy_year, {
            k: existing[k] for k in ("team_target", "employee_targets") if k in existing
        })

    block: Dict[str, Any] = {"employee_targets": {}}
    for eid, cfg in configs.items():
        if cfg.target_year != year:
            continue
        if eid == team_entity_id:
            block["team_target"] = target_config_to_dict(cfg)
        else:
            block["employee_targets"][eid] = target_config_to_dict(cfg)
    years[str(year)] = block

    out = {"schema_version": "1.1", "years": dict(sorted(years.items()))}
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(out, indent=2), encoding="utf-8")


def _parse_membership_status(raw: Any) -> Tuple[MembershipVerificationStatus, Optional[str]]:
    """Return (status, diagnostic). A missing or unknown status is UNVERIFIED, never assumed verified."""
    if isinstance(raw, MembershipVerificationStatus):
        return raw, None
    if not raw:
        return MembershipVerificationStatus.UNVERIFIED, "Membership record has no verification status."
    try:
        return MembershipVerificationStatus(str(raw)), None
    except ValueError:
        return MembershipVerificationStatus.UNVERIFIED, f"Unknown verification status '{raw}'."


def _resolve_membership_record(
    rec: Dict[str, Any],
    matcher: Optional[EmployeeMatcher],
) -> Optional[OpportunityMembership]:
    """Build a validated OpportunityMembership from one payload record.

    Local matching is authoritative when the raw Opportunity Team names are present: the configured
    employees are re-derived from those names with `EmployeeMatcher`, so a payload can never grant
    membership by simply listing employee ids. Contradictory claims become PARSING_ERROR.
    A record whose source is not the Opportunity Team never grants or verifies membership.
    """
    oid = rec.get("opportunity_id") or ""
    if not oid or not isinstance(oid, str):
        return None

    notes: List[str] = []
    status, note = _parse_membership_status(rec.get("verification_status"))
    if note:
        notes.append(note)

    source = str(rec.get("source") or "")
    names = [str(n) for n in (rec.get("raw_member_names") or [])]
    ids = [str(i) for i in (rec.get("matched_employee_ids") or [])]

    if source != MEMBERSHIP_SOURCE_OPPORTUNITY_TEAM:
        if status.is_verified:
            notes.append(f"Membership source '{source or 'missing'}' is not the Opportunity Team; not accepted as verified.")
        status, ids = MembershipVerificationStatus.UNVERIFIED, []
    elif status.is_verified:
        if matcher is not None and names:
            ids = matcher.match_employee_ids(names)           # evidence available: derive locally
            derived = MembershipVerificationStatus.VERIFIED_MATCHED if ids else MembershipVerificationStatus.VERIFIED_NO_MATCH
            if derived != status:
                notes.append(f"Verification status re-derived from raw Opportunity Team names: {status.value} -> {derived.value}.")
            status = derived
        else:
            if matcher is not None:
                unknown = [i for i in ids if matcher.get_employee_by_id(i) is None]
                if unknown:
                    notes.append(f"Ignored unconfigured employee id(s): {', '.join(sorted(unknown))}.")
                ids = [i for i in ids if i not in unknown]
            contradiction = (
                (status == MembershipVerificationStatus.VERIFIED_MATCHED and not ids)
                or (status == MembershipVerificationStatus.VERIFIED_NO_MATCH and ids)
                or (status == MembershipVerificationStatus.VERIFIED_EMPTY and (ids or names))
            )
            if contradiction:
                notes.append(f"Contradictory membership claim ({status.value}); treated as a parsing error.")
                status, ids = MembershipVerificationStatus.PARSING_ERROR, []
    else:
        ids = []  # an unverified/error record can never grant membership

    roles_raw = rec.get("member_roles")
    roles = {k: str(v) for k, v in roles_raw.items() if k in ids and v} if isinstance(roles_raw, dict) else {}

    prior = rec.get("diagnostics")
    return OpportunityMembership(
        opportunity_id=oid,
        raw_member_names=names,
        matched_employee_ids=ids,
        verification_status=status,
        extracted_at=rec.get("extracted_at"),
        source=source,
        member_roles=roles,
        account_id=rec.get("account_id"),
        account_name=rec.get("account_name"),
        diagnostics=" ".join(([str(prior)] if prior else []) + notes) or None,
    )


def _number(value: Any) -> Optional[float]:
    """Parse a numeric value. Returns None when absent or unparseable (never silently 0.0)."""
    if value is None or isinstance(value, bool):
        return None
    try:
        text = str(value).replace(",", "").replace("$", "").strip()
        return float(text) if text else None
    except (ValueError, TypeError):
        return None


def _first_present(data: Dict[str, Any], *keys: str) -> Any:
    """First value among `keys` that is present and not None (a genuine 0 is kept)."""
    for key in keys:
        if data.get(key) is not None:
            return data[key]
    return None


def _currency(value: Any) -> str:
    """Normalized currency code; empty string means unknown (never defaulted to CAD)."""
    return str(value).strip().upper() if value is not None else ""


def parse_payload(
    payload: Any,
    matcher: Optional[EmployeeMatcher] = None,
) -> Tuple[List[Opportunity], List[ProductLine], List[OpportunityMembership], CollectionMetadata]:
    """Parse a raw JSON payload into validated domain models.

    Schema 3.0 (current) - opportunity-level membership from the Opportunity Team:
        {"schema_version": "3.0", "opportunities": [...], "products": [...],
         "opportunity_memberships": [{"opportunity_id", "raw_member_names", "matched_employee_ids",
                                      "verification_status", "extracted_at", "source": "opportunity_team",
                                      "member_roles"?}], "metadata": {..., "cadence_scope": {...}}}
        An opportunity is employee-associated only through its own verified membership record.

    Legacy payloads (1.0 plain list/dict, 2.0 account-level, or any unknown version):
        - every opportunity is LEGACY_UNAVAILABLE with no employee association;
        - `account_memberships` and any per-opportunity membership fields are ignored, because Account
          Team membership is not Opportunity Team membership. Fresh opportunity-level verification is required.

    Returns (opportunities, products, deduplicated opportunity memberships, metadata).
    """
    if isinstance(payload, str):
        payload = json.loads(payload)

    mem_raw_list: List[Any] = []
    legacy_account_records = 0
    if isinstance(payload, list):
        schema = "1.0"
        opp_raw_list, prod_raw_list = payload, []
        meta_dict: Dict[str, Any] = {"completion_status": "legacy"}
    elif isinstance(payload, dict):
        opp_raw_list = payload.get("opportunities", [])
        prod_raw_list = payload.get("products", [])
        if "schema_version" in payload:
            schema = str(payload["schema_version"])
            meta_dict = dict(payload.get("metadata") or {})
            if schema == PAYLOAD_SCHEMA_VERSION:
                mem_raw_list = payload.get("opportunity_memberships") or []
            else:
                legacy_account_records = len(payload.get("account_memberships") or [])
        else:
            schema = "1.0"
            meta_dict = {"completion_status": "legacy"}
    else:
        schema, opp_raw_list, prod_raw_list = "unknown", [], []
        meta_dict = {"completion_status": "empty"}

    is_current = schema == PAYLOAD_SCHEMA_VERSION
    diagnostics = dict(meta_dict.get("diagnostics") or {})
    if not is_current:
        diagnostics["legacy_membership_rejected"] = True
        diagnostics["legacy_schema_version"] = schema
        diagnostics["legacy_account_membership_records_ignored"] = legacy_account_records

    cadence_scope: Optional[CadenceCollectionScope] = None
    if is_current and meta_dict.get("cadence_scope") is not None:
        cadence_scope = CadenceCollectionScope.from_dict(meta_dict["cadence_scope"])

    metadata = CollectionMetadata(
        schema_version=schema,
        collected_at=meta_dict.get("collected_at"),
        collection_scope=meta_dict.get("collection_scope", "unspecified"),
        completion_status=meta_dict.get("completion_status", "completed"),
        diagnostics=diagnostics,
        cadence_scope=cadence_scope,
    )

    # Opportunity Team memberships (schema 3.0 only), merged by opportunity record ID
    resolved = [m for m in (_resolve_membership_record(r, matcher) for r in mem_raw_list if isinstance(r, dict)) if m]
    memberships_map, _membership_conflicts = deduplicate_opportunity_memberships(resolved)

    # Products
    products: List[ProductLine] = []
    products_by_opp: Dict[str, List[ProductLine]] = {}
    seen_lines: Dict[Tuple[str, str], Tuple[Any, ...]] = {}
    product_conflicts: Dict[str, List[str]] = {}
    duplicate_lines_ignored = 0
    for p_data in prod_raw_list:
        p_opp_id = p_data.get("opportunity_id") or p_data.get("_oppId") or ""
        p_name = p_data.get("product_name") or p_data.get("Product") or p_data.get("Name") or ""
        p_amt = _number(_first_present(p_data, "original_amount", "Estimated Total", "Amount"))
        p_cur = _currency(p_data.get("original_currency"))
        p_cad = _number(p_data.get("cad_amount"))
        if p_cad is None and p_cur == "CAD":
            p_cad = p_amt
        # A product line is identified by its Salesforce line ID within one opportunity. A repeated line (for
        # example re-emitted by several quarter snapshots) must not be counted twice.
        p_line_id = p_data.get("product_id") or p_data.get("Id")
        if p_opp_id and p_line_id:
            fingerprint = (str(p_name), p_amt, p_cur, p_cad)
            first = seen_lines.setdefault((p_opp_id, str(p_line_id)), fingerprint)
            if first is not fingerprint:
                duplicate_lines_ignored += 1
                if first != fingerprint:
                    product_conflicts.setdefault(p_opp_id, []).append(
                        f"Conflicting duplicate product line '{p_line_id}' for opportunity '{p_opp_id}'; first record kept"
                    )
                continue
        p_obj = ProductLine(
            opportunity_id=p_opp_id,
            product_name=str(p_name),
            original_amount=p_amt,
            original_currency=p_cur,
            cad_amount=p_cad,
            product_id=p_data.get("product_id") or p_data.get("Id"),
            raw_attributes=p_data,
        )
        products.append(p_obj)
        if p_opp_id:
            products_by_opp.setdefault(p_opp_id, []).append(p_obj)
    if duplicate_lines_ignored:
        metadata.diagnostics["duplicate_product_lines_ignored"] = duplicate_lines_ignored

    # Opportunities
    opportunities: List[Opportunity] = []
    for opp_data in opp_raw_list:
        oid = (
            opp_data.get("opportunity_id")
            or opp_data.get("_oppId")
            or opp_data.get("Id")
            or opp_data.get("Opportunity Legacy Id")
            or ""
        )
        oname = opp_data.get("name") or opp_data.get("Opportunity Name") or opp_data.get("Name") or "(unnamed)"
        aid = opp_data.get("account_id") or opp_data.get("AccountId") or opp_data.get("Account.Id") or opp_data.get("Account Name") or ""
        aname = opp_data.get("account_name") or opp_data.get("Account Name") or opp_data.get("Account") or "(unknown)"
        owner = opp_data.get("owner") or opp_data.get("Opportunity Owner") or opp_data.get("Owner Full Name") or ""
        stage = opp_data.get("stage") or opp_data.get("Stage") or ""
        amt = _number(_first_present(opp_data, "original_amount", "Amount"))

        prob_raw = _first_present(opp_data, "probability", "Probability (%)", "Probability")
        prob_val: Optional[float] = None
        if prob_raw is not None:
            try:
                prob_val = float(str(prob_raw).replace("%", "").strip())
            except (ValueError, TypeError):
                prob_val = None

        # Membership is never read from the opportunity record itself: only the Opportunity Team
        # membership list (or the legacy/unverified default) decides it.
        periods = [p for p in (normalize_relative_quarter(x) for x in (opp_data.get("collection_periods") or [])) if p]

        opportunities.append(Opportunity(
            opportunity_id=str(oid),
            name=str(oname),
            account_id=str(aid),
            account_name=str(aname),
            owner=str(owner),
            stage=str(stage),
            original_amount=amt,
            original_currency=_currency(opp_data.get("original_currency")),
            cad_amount=_number(opp_data.get("cad_amount")),
            close_date=opp_data.get("close_date") or opp_data.get("Close Date") or opp_data.get("CloseDate"),
            next_step=opp_data.get("next_step") or opp_data.get("Next Step"),
            legacy_id=opp_data.get("legacy_id") or opp_data.get("Opportunity Legacy Id"),
            probability=prob_val,
            matched_employee_ids=[],
            verification_status=(MembershipVerificationStatus.UNVERIFIED if is_current
                                else MembershipVerificationStatus.LEGACY_UNAVAILABLE),
            product_extraction_status=opp_data.get("product_extraction_status", "pending"),
            products=products_by_opp.get(str(oid), []),
            conflicts=list(product_conflicts.get(str(oid), [])),
            is_sample_data=bool(opp_data.get("is_sample_data", False)),
            raw_attributes=opp_data,
            collection_periods=periods,
        ))

    if is_current:
        opportunities = apply_opportunity_memberships(opportunities, memberships_map)

    deduped_opps, _opp_conflicts = deduplicate_opportunities(opportunities)
    return deduped_opps, products, list(memberships_map.values()), metadata
