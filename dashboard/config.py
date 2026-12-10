"""Configuration loading and payload normalization module.

Handles loading and validation of employee and target configurations,
and safely parses both legacy (v1) and versioned (v2) payloads.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

from dashboard.association import associate_opportunities, deduplicate_accounts, deduplicate_opportunities
from dashboard.membership import EmployeeMatcher
from dashboard.models import (
    AccountMembership,
    CollectionMetadata,
    Employee,
    EmployeeRole,
    MembershipVerificationStatus,
    Opportunity,
    ProductLine,
    TargetConfig,
)

DEFAULT_CONFIG_DIR = Path(__file__).resolve().parent.parent / "config"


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


def parse_payload(
    payload: Any,
    matcher: Optional[EmployeeMatcher] = None,
) -> Tuple[List[Opportunity], List[ProductLine], List[AccountMembership], CollectionMetadata]:
    """Parse a raw JSON payload (either legacy v1 or versioned v2) into validated domain models.

    Legacy payload:
        {"opportunities": [...], "products": [...]} or [...]
        - Sets verification_status = LEGACY_UNAVAILABLE
        - Does NOT automatically assign opportunities to employees without Account Team info.

    Versioned payload:
        {"schema_version": "2.0", "opportunities": [...], "products": [...], "account_memberships": [...], "metadata": {...}}
        - Performs Account Team membership matching and association.
    """
    if isinstance(payload, str):
        payload = json.loads(payload)

    # Detect legacy payload format
    if isinstance(payload, list):
        opp_raw_list = payload
        prod_raw_list = []
        acct_raw_list = []
        meta_dict = {"schema_version": "1.0", "completion_status": "legacy"}
    elif isinstance(payload, dict):
        if "schema_version" in payload:
            opp_raw_list = payload.get("opportunities", [])
            prod_raw_list = payload.get("products", [])
            acct_raw_list = payload.get("account_memberships", [])
            meta_dict = payload.get("metadata", {})
            meta_dict["schema_version"] = payload["schema_version"]
        else:
            opp_raw_list = payload.get("opportunities", [])
            prod_raw_list = payload.get("products", [])
            acct_raw_list = []
            meta_dict = {"schema_version": "1.0", "completion_status": "legacy"}
    else:
        opp_raw_list = []
        prod_raw_list = []
        acct_raw_list = []
        meta_dict = {"schema_version": "unknown", "completion_status": "empty"}

    metadata = CollectionMetadata(
        schema_version=meta_dict.get("schema_version", "1.0"),
        collected_at=meta_dict.get("collected_at"),
        collection_scope=meta_dict.get("collection_scope", "all_opportunities"),
        completion_status=meta_dict.get("completion_status", "completed"),
        diagnostics=meta_dict.get("diagnostics", {}),
    )

    # Parse Account Memberships
    account_memberships: List[AccountMembership] = []
    for acct_data in acct_raw_list:
        aid = acct_data.get("account_id") or acct_data.get("Id") or ""
        aname = acct_data.get("account_name") or acct_data.get("Name") or "(unknown)"
        raw_members = acct_data.get("raw_member_names") or acct_data.get("members") or []
        matched_ids = acct_data.get("matched_employee_ids") or []

        # If matcher provided and matched_ids empty, match from raw names
        if matcher and raw_members and not matched_ids:
            matched_ids = matcher.match_employee_ids(raw_members)

        v_status = acct_data.get("verification_status")
        if not v_status:
            if matched_ids:
                v_status = MembershipVerificationStatus.VERIFIED_MATCHED
            elif raw_members:
                v_status = MembershipVerificationStatus.VERIFIED_NO_MATCH
            else:
                v_status = MembershipVerificationStatus.VERIFIED_EMPTY

        acct_obj = AccountMembership(
            account_id=aid,
            account_name=aname,
            raw_member_names=raw_members,
            matched_employee_ids=matched_ids,
            verification_status=v_status,
            extracted_at=acct_data.get("extracted_at"),
            diagnostics=acct_data.get("diagnostics"),
        )
        account_memberships.append(acct_obj)

    # Deduplicate accounts by account_id
    deduped_accts_map, acct_conflicts = deduplicate_accounts(account_memberships)

    # Parse Products
    products: List[ProductLine] = []
    products_by_opp: Dict[str, List[ProductLine]] = {}
    for p_data in prod_raw_list:
        p_opp_id = p_data.get("opportunity_id") or p_data.get("_oppId") or ""
        p_name = p_data.get("product_name") or p_data.get("Product") or p_data.get("Name") or ""
        p_amt = p_data.get("original_amount") or p_data.get("Estimated Total") or p_data.get("Amount") or 0.0
        try:
            p_amt = float(str(p_amt).replace(",", "").replace("$", ""))
        except (ValueError, TypeError):
            p_amt = 0.0

        p_obj = ProductLine(
            opportunity_id=p_opp_id,
            product_name=str(p_name),
            original_amount=p_amt,
            original_currency=p_data.get("original_currency", "CAD"),
            cad_amount=p_data.get("cad_amount", p_amt),
            product_id=p_data.get("product_id") or p_data.get("Id"),
            raw_attributes=p_data,
        )
        products.append(p_obj)
        if p_opp_id:
            products_by_opp.setdefault(p_opp_id, []).append(p_obj)

    # Parse Opportunities
    opportunities: List[Opportunity] = []
    is_legacy = (metadata.schema_version == "1.0")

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
        amt = opp_data.get("original_amount") or opp_data.get("Amount") or 0.0
        try:
            amt = float(str(amt).replace(",", "").replace("$", ""))
        except (ValueError, TypeError):
            amt = 0.0

        if is_legacy:
            status = MembershipVerificationStatus.LEGACY_UNAVAILABLE
            matched_emp_ids = []
        else:
            status = opp_data.get("verification_status", MembershipVerificationStatus.UNVERIFIED)
            matched_emp_ids = opp_data.get("matched_employee_ids", [])

        prob_raw = opp_data.get("probability") or opp_data.get("Probability (%)") or opp_data.get("Probability")
        prob_val: Optional[float] = None
        if prob_raw is not None:
            try:
                prob_val = float(str(prob_raw).replace("%", "").strip())
            except (ValueError, TypeError):
                prob_val = None

        opp_obj = Opportunity(
            opportunity_id=str(oid),
            name=str(oname),
            account_id=str(aid),
            account_name=str(aname),
            owner=str(owner),
            stage=str(stage),
            original_amount=amt,
            original_currency=opp_data.get("original_currency", "CAD"),
            cad_amount=opp_data.get("cad_amount"),
            close_date=opp_data.get("close_date") or opp_data.get("Close Date") or opp_data.get("CloseDate"),
            next_step=opp_data.get("next_step") or opp_data.get("Next Step"),
            legacy_id=opp_data.get("legacy_id") or opp_data.get("Opportunity Legacy Id"),
            probability=prob_val,
            matched_employee_ids=matched_emp_ids,
            verification_status=status,
            product_extraction_status=opp_data.get("product_extraction_status", "pending"),
            products=products_by_opp.get(str(oid), []),
            is_sample_data=bool(opp_data.get("is_sample_data", False)),
            raw_attributes=opp_data,
        )
        opportunities.append(opp_obj)

    # Associate with Account Memberships if accounts exist
    if deduped_accts_map:
        opportunities = associate_opportunities(opportunities, deduped_accts_map)

    # Deduplicate opportunities
    deduped_opps, opp_conflicts = deduplicate_opportunities(opportunities)

    return deduped_opps, products, list(deduped_accts_map.values()), metadata
