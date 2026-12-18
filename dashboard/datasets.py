"""Dashboard data sources.

Exactly two operational data sources exist:

* ``sample``      - the deterministic Milestone 3 synthetic dataset (always labelled SAMPLE DATA).
* ``production``  - the payload posted by the browser extension to the local receiver,
                    plus the local (gitignored) employee and target configuration.

The two are completely isolated: different classification files, different target files,
and production mode never falls back to synthetic data.

Production payload handling is intentionally conservative. Employee membership is only ever taken
from verified OPPORTUNITY TEAM records (payload schema 3.0). A legacy payload (v1, or the account-level
v2) carries no verified Opportunity Team membership, so none of its opportunities are assigned to any
employee until fresh opportunity-level verification arrives.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from functools import lru_cache
from typing import Dict, List, Optional

from dashboard import paths
from dashboard.association import accounts_from_opportunities, filter_entire_team
from dashboard.classification import (
    Classification,
    apply_classification,
    classification_from_catalog,
    load_classification,
)
from dashboard.config import load_employee_config, load_target_config, parse_payload
from dashboard.membership import EmployeeMatcher
from dashboard.metrics import parse_close_date_quarter
from dashboard.models import (
    PAYLOAD_SCHEMA_VERSION,
    AccountRecord,
    CollectionMetadata,
    Employee,
    MembershipVerificationStatus,
    Opportunity,
    OpportunityMembership,
    TargetConfig,
)
from dashboard.sample_data import SYNTHETIC_PRODUCT_CATALOG, SampleDataset, generate_sample_data

DEFAULT_PLAN_YEAR = 2027
TEAM_ENTITY_ID = "team_entire"

SOURCE_SAMPLE = "sample"
SOURCE_PRODUCTION = "production"

# Dataset status codes
STATUS_OK = "ok"
STATUS_NO_DATA = "no_data"                          # production: nothing received yet
STATUS_SETUP_REQUIRED = "setup_required"            # production: local employee config missing/invalid
STATUS_MEMBERSHIP_UNAVAILABLE = "membership_unavailable"  # production: legacy payload, no Opportunity Team data
STATUS_ERROR = "error"                              # production: payload unreadable


@dataclass
class DashboardDataset:
    source: str
    status: str
    status_message: str = ""
    is_sample: bool = False
    employees: List[Employee] = field(default_factory=list)  # manager first
    opportunities: List[Opportunity] = field(default_factory=list)  # classification applied, deduplicated
    opportunity_memberships: List[OpportunityMembership] = field(default_factory=list)
    metadata: CollectionMetadata = field(default_factory=CollectionMetadata)
    classification: Classification = field(default_factory=Classification)
    target_configs: Dict[str, TargetConfig] = field(default_factory=dict)  # for `plan_year` only
    plan_year: int = DEFAULT_PLAN_YEAR
    legacy_opportunity_count: int = 0
    collected_at: Optional[str] = None

    @property
    def manager(self) -> Optional[Employee]:
        return self.employees[0] if self.employees else None

    @property
    def employee_ids(self) -> List[str]:
        return [e.employee_id for e in self.employees]

    @property
    def classification_path(self):
        return paths.sample_classification_file() if self.is_sample else paths.production_classification_file()

    @property
    def targets_path(self):
        return paths.sample_targets_file() if self.is_sample else paths.production_targets_file()

    @property
    def has_employees(self) -> bool:
        return bool(self.employees)

    @property
    def has_opportunity_data(self) -> bool:
        return self.status in (STATUS_OK, STATUS_MEMBERSHIP_UNAVAILABLE) and bool(self.opportunities)

    def known_years(self) -> List[int]:
        years = {DEFAULT_PLAN_YEAR, self.plan_year}
        for o in self.opportunities:
            y, _ = parse_close_date_quarter(o.close_date)
            if y:
                years.add(y)
        return sorted(years)

    @property
    def accounts(self) -> List[AccountRecord]:
        """Distinct account metadata (id + name). Used for filtering and counts, never for membership."""
        return accounts_from_opportunities(self.opportunities)

    def team_scope(self) -> List[Opportunity]:
        return filter_entire_team(self.opportunities, self.employee_ids)


@lru_cache(maxsize=1)
def _baseline_sample() -> SampleDataset:
    # Seed and plan year are fixed so sample mode always restores the same baseline.
    return generate_sample_data(seed=42, plan_year=DEFAULT_PLAN_YEAR)


def sample_baseline_classification() -> Classification:
    return classification_from_catalog(SYNTHETIC_PRODUCT_CATALOG)


def _load_year_targets(path, year: int) -> Dict[str, TargetConfig]:
    if not path.exists():
        return {}
    try:
        return load_target_config(path, year=year)
    except (ValueError, OSError):
        return {}


def targets_for_year(is_sample: bool, year: int) -> Dict[str, TargetConfig]:
    """Effective targets for one year. Sample and production use different files."""
    if is_sample:
        saved = _load_year_targets(paths.sample_targets_file(), year)
        if saved:
            return saved
        if year == DEFAULT_PLAN_YEAR and not paths.sample_targets_file().exists():
            return {k: v for k, v in _baseline_sample().target_configs.items() if v.target_year == year}
        return {}
    return _load_year_targets(paths.production_targets_file(), year)


def load_sample_dataset(plan_year: int = DEFAULT_PLAN_YEAR) -> DashboardDataset:
    base = _baseline_sample()

    cls_path = paths.sample_classification_file()
    cls = load_classification(cls_path) if cls_path.exists() else sample_baseline_classification()

    targets = targets_for_year(True, plan_year)

    return DashboardDataset(
        source=SOURCE_SAMPLE,
        status=STATUS_OK,
        is_sample=True,
        employees=list(base.employees),
        opportunities=apply_classification(base.opportunities, cls),
        opportunity_memberships=list(base.opportunity_memberships),
        metadata=base.metadata,
        classification=cls,
        target_configs=targets,
        plan_year=plan_year,
        collected_at=base.metadata.collected_at,
    )


def load_production_dataset(plan_year: int = DEFAULT_PLAN_YEAR) -> DashboardDataset:
    ds = DashboardDataset(source=SOURCE_PRODUCTION, status=STATUS_NO_DATA, plan_year=plan_year)

    # 1. Local employee configuration (never falls back to the committed fictional example).
    emp_path = paths.production_employees_file()
    matcher: Optional[EmployeeMatcher] = None
    if not emp_path.exists():
        ds.status = STATUS_SETUP_REQUIRED
        ds.status_message = (
            "Local employee configuration not found. Copy config/employees.example.json to "
            "config/employees.json and enter your manager and direct-report names."
        )
        return ds
    try:
        manager, direct_reports, matcher = load_employee_config(emp_path)
    except (ValueError, OSError) as exc:
        ds.status = STATUS_SETUP_REQUIRED
        ds.status_message = f"Local employee configuration is invalid: {exc}"
        return ds
    ds.employees = [manager] + list(direct_reports)

    # 2. Local targets and classification (production files only).
    ds.target_configs = targets_for_year(False, plan_year)
    ds.classification = load_classification(paths.production_classification_file())

    # 3. Received payload.
    payload_path = paths.production_payload_file()
    if not payload_path.exists():
        ds.status = STATUS_NO_DATA
        ds.status_message = "Waiting for browser extension data."
        return ds
    try:
        payload = json.loads(payload_path.read_text())
        opps, _products, memberships, metadata = parse_payload(payload, matcher)
    except (ValueError, OSError, AttributeError, TypeError) as exc:
        ds.status = STATUS_ERROR
        ds.status_message = f"The received payload could not be read: {exc}"
        return ds

    ds.metadata = metadata
    ds.opportunity_memberships = memberships
    ds.opportunities = apply_classification(opps, ds.classification)
    ds.collected_at = metadata.collected_at or datetime.fromtimestamp(payload_path.stat().st_mtime).strftime("%Y-%m-%d %H:%M")

    legacy = [o for o in opps if o.verification_status == MembershipVerificationStatus.LEGACY_UNAVAILABLE]
    ds.legacy_opportunity_count = len(legacy)
    if metadata.schema_version != PAYLOAD_SCHEMA_VERSION or (opps and len(legacy) == len(opps)):
        ds.status = STATUS_MEMBERSHIP_UNAVAILABLE
        ds.status_message = (
            f"The received data is a legacy payload (schema {metadata.schema_version}) without verified "
            "Opportunity Team membership. Account-level membership is not accepted as opportunity-level "
            "membership, so no opportunities have been assigned to any employee. A fresh collection that "
            "verifies each opportunity's Opportunity Team is required."
        )
    else:
        ds.status = STATUS_OK
    return ds


def load_dataset(source: str, plan_year: int = DEFAULT_PLAN_YEAR) -> DashboardDataset:
    if source == SOURCE_SAMPLE:
        return load_sample_dataset(plan_year)
    if source == SOURCE_PRODUCTION:
        return load_production_dataset(plan_year)
    raise ValueError(f"Unsupported data source: {source!r}")
