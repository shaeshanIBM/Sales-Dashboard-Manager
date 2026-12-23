"""Data models for Sales Dashboard Manager.

Defines core entities: Employee, OpportunityMembership, AccountRecord, Opportunity, ProductLine,
CollectionMetadata, CadenceCollectionScope, TargetConfig, and MembershipVerificationStatus.

Employee membership is verified per OPPORTUNITY from the Opportunity Team. Accounts are plain
metadata (id + name) and never a membership source.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional, Set

# The only accepted authoritative source of employee membership.
MEMBERSHIP_SOURCE_OPPORTUNITY_TEAM = "opportunity_team"

# Payload schema version. Only 3.0 carries opportunity-level membership; 1.0 and the account-level 2.0 are legacy.
PAYLOAD_SCHEMA_VERSION = "3.0"


class MembershipVerificationStatus(str, Enum):
    """Verification state of an opportunity's Opportunity Team membership."""
    VERIFIED_MATCHED = "verified_matched"          # Opportunity Team verified; includes configured employee(s)
    VERIFIED_NO_MATCH = "verified_no_match"        # Opportunity Team verified; no configured employee
    VERIFIED_EMPTY = "verified_empty"              # Opportunity Team verified; no members at all
    ACCESS_DENIED = "access_denied"                # Access denied to the Opportunity Team
    TIMEOUT = "timeout"                            # Extraction timeout
    PARSING_ERROR = "parsing_error"                # Parsing error (or contradictory payload claim)
    UNVERIFIED = "unverified"                      # Unverified / not yet checked
    LEGACY_UNAVAILABLE = "legacy_unavailable"      # Opportunity-level membership unavailable (legacy payload)

    @property
    def is_verified(self) -> bool:
        """True if the Opportunity Team was successfully inspected and verified."""
        return self in (
            MembershipVerificationStatus.VERIFIED_MATCHED,
            MembershipVerificationStatus.VERIFIED_NO_MATCH,
            MembershipVerificationStatus.VERIFIED_EMPTY,
        )

    @property
    def is_unverified_or_error(self) -> bool:
        """True if the Opportunity Team could not be verified or encountered an error."""
        return not self.is_verified


class EmployeeRole(str, Enum):
    """Role designation for configured employees."""
    MANAGER = "manager"
    DIRECT_REPORT = "direct_report"


@dataclass
class Employee:
    """Configured employee representation."""
    employee_id: str
    display_name: str
    role: EmployeeRole = EmployeeRole.DIRECT_REPORT
    aliases: List[str] = field(default_factory=list)
    salesforce_user_id: Optional[str] = None
    normalized_name: str = ""

    def __post_init__(self) -> None:
        if not self.employee_id or not isinstance(self.employee_id, str):
            raise ValueError("Employee employee_id must be a non-empty string")
        if not self.display_name or not isinstance(self.display_name, str):
            raise ValueError(f"Employee {self.employee_id} display_name must be a non-empty string")
        if isinstance(self.role, str):
            try:
                self.role = EmployeeRole(self.role.lower())
            except ValueError:
                raise ValueError(f"Invalid role '{self.role}' for employee {self.employee_id}. Must be 'manager' or 'direct_report'")
        if not isinstance(self.aliases, list):
            raise ValueError(f"Employee {self.employee_id} aliases must be a list of strings")


@dataclass
class AccountRecord:
    """Account metadata only (record id + display name). Never a source of employee membership."""
    account_id: str
    account_name: str

    def __post_init__(self) -> None:
        if not self.account_id or not isinstance(self.account_id, str):
            raise ValueError("AccountRecord account_id must be a non-empty string")


@dataclass
class OpportunityMembership:
    """Opportunity Team membership extraction record for ONE opportunity (authoritative source).

    `matched_employee_ids` are only honoured when `verification_status.is_verified` and the
    `source` is the Opportunity Team; any other combination grants no employee association.
    `member_roles` (employee id -> team role / credit text) is optional and only holds values
    that were actually displayed; it never implies official sales credit.
    """
    opportunity_id: str
    raw_member_names: List[str] = field(default_factory=list)
    matched_employee_ids: List[str] = field(default_factory=list)
    verification_status: MembershipVerificationStatus = MembershipVerificationStatus.UNVERIFIED
    extracted_at: Optional[str] = None
    source: str = MEMBERSHIP_SOURCE_OPPORTUNITY_TEAM
    member_roles: Dict[str, str] = field(default_factory=dict)
    account_id: Optional[str] = None      # metadata only
    account_name: Optional[str] = None    # metadata only
    diagnostics: Optional[str] = None

    def __post_init__(self) -> None:
        if not self.opportunity_id or not isinstance(self.opportunity_id, str):
            raise ValueError("OpportunityMembership opportunity_id must be a non-empty string")
        if isinstance(self.verification_status, str):
            self.verification_status = MembershipVerificationStatus(self.verification_status)
        self.matched_employee_ids = sorted(set(self.matched_employee_ids))

    @property
    def grants_membership(self) -> bool:
        """True only for a verified Opportunity Team record that matched configured employees."""
        return (
            self.source == MEMBERSHIP_SOURCE_OPPORTUNITY_TEAM
            and self.verification_status == MembershipVerificationStatus.VERIFIED_MATCHED
            and bool(self.matched_employee_ids)
        )


@dataclass
class ProductLine:
    """Opportunity line item / product split record. `original_amount=None` means the amount was not provided."""
    opportunity_id: str
    product_name: str
    original_amount: Optional[float] = 0.0
    original_currency: str = "CAD"
    cad_amount: Optional[float] = None
    product_id: Optional[str] = None
    raw_attributes: Dict[str, Any] = field(default_factory=dict)


@dataclass
class Opportunity:
    """Salesforce Opportunity record with membership and product linkages.

    `original_amount=None` means the amount was not provided (unavailable); it is never treated as zero.
    """
    opportunity_id: str
    name: str
    account_id: str
    account_name: str
    owner: str = ""
    stage: str = ""
    original_amount: Optional[float] = 0.0
    original_currency: str = "CAD"
    cad_amount: Optional[float] = None
    close_date: Optional[str] = None
    next_step: Optional[str] = None
    legacy_id: Optional[str] = None
    probability: Optional[float] = None
    # Opportunity-level membership (from the Opportunity Team only; never inherited from the account)
    matched_employee_ids: List[str] = field(default_factory=list)
    verification_status: MembershipVerificationStatus = MembershipVerificationStatus.UNVERIFIED
    product_extraction_status: str = "pending"  # "extracted", "empty", "pending", "failed"
    products: List[ProductLine] = field(default_factory=list)
    conflicts: List[str] = field(default_factory=list)
    is_sample_data: bool = False
    raw_attributes: Dict[str, Any] = field(default_factory=dict)
    membership_source: Optional[str] = None            # MEMBERSHIP_SOURCE_OPPORTUNITY_TEAM once applied
    membership_extracted_at: Optional[str] = None
    team_roles: Dict[str, str] = field(default_factory=dict)   # optional displayed role/credit text per employee id
    collection_periods: List[str] = field(default_factory=list)  # relative Cadence labels it appeared under (NQ, NQ+1, ...)

    def __post_init__(self) -> None:
        if not self.opportunity_id or not isinstance(self.opportunity_id, str):
            raise ValueError("Opportunity opportunity_id must be a non-empty string")
        if isinstance(self.verification_status, str):
            self.verification_status = MembershipVerificationStatus(self.verification_status)
        if self.cad_amount is None:
            if (self.original_currency or "").upper() == "CAD" and self.original_amount is not None:
                self.cad_amount = float(self.original_amount)
            else:
                # Non-CAD (or unknown-currency) opportunities without an explicit cad_amount remain None (unconverted),
                # and a missing amount stays unavailable rather than becoming zero.
                self.cad_amount = None


# --------------------------------------------------------------------------- Cadence collection scope
SOURCE_CADENCE = "ibm_consulting_cadence"
DEFAULT_CONS_MARKET = "CAN BU"
DEFAULT_OFFERING_MARKET = "Cybersecurity"
REQUESTED_RELATIVE_QUARTERS = ("NQ", "NQ+1", "NQ+2", "NQ+3")

_REL_QUARTER_RE = re.compile(r"^\s*NQ\s*(?:\+\s*(\d+))?\s*$", re.IGNORECASE)


def normalize_relative_quarter(label: Any) -> Optional[str]:
    """Normalise 'nq', 'NQ + 1', 'NQ+3' to 'NQ' / 'NQ+n'. Returns None for anything else (never guesses)."""
    if not isinstance(label, str):
        return None
    m = _REL_QUARTER_RE.match(label)
    if not m:
        return None
    return "NQ" if m.group(1) is None else f"NQ+{int(m.group(1))}"


def relative_quarter_offset(label: Any) -> Optional[int]:
    """Rolling-window offset: NQ -> 0, NQ+1 -> 1 ... None when not a relative quarter label."""
    norm = normalize_relative_quarter(label)
    if norm is None:
        return None
    return 0 if norm == "NQ" else int(norm.split("+")[1])


class ScopeVerificationStatus(str, Enum):
    """How much of the requested Cadence scope was observed as applied in the visible UI."""
    VERIFIED = "verified"                    # every requested filter observed and equal to the request
    PARTIALLY_VERIFIED = "partially_verified"  # some filters observed and equal; others not observed
    UNVERIFIED = "unverified"                # nothing observed
    MISMATCH = "mismatch"                    # an observed filter differs from the request


def _norm_text(v: Any) -> str:
    return re.sub(r"\s+", " ", str(v)).strip().casefold() if v is not None else ""


@dataclass
class QuarterPeriod:
    """One quarter of the rolling Cadence window. Actual period data are kept only when displayed."""
    relative_label: str                     # normalised 'NQ', 'NQ+1', ...
    actual_label: Optional[str] = None      # label exactly as displayed in the UI (not invented)
    start_date: Optional[str] = None        # ISO date, only when displayed/derivable from the UI
    end_date: Optional[str] = None
    mapping_verified: bool = False          # True only when actual_label/dates were observed for this selection

    def __post_init__(self) -> None:
        norm = normalize_relative_quarter(self.relative_label)
        if norm is None:
            raise ValueError(f"Invalid relative quarter label: {self.relative_label!r}")
        self.relative_label = norm
        if not (self.actual_label or self.start_date):
            self.mapping_verified = False  # nothing observed -> cannot be verified


@dataclass
class CadenceCollectionScope:
    """What was requested from IBM Consulting Cadence versus what was observed as applied.

    `requested_*` is the plan. `observed_filters` holds only values read back from the visible UI
    ({'ibm_cons_market': str, 'offering_market': str, 'quarters': [relative labels]}); a missing key
    means "not observed". The verification status is always DERIVED from requested-vs-observed.
    """
    source: str = SOURCE_CADENCE
    requested_cons_market: str = DEFAULT_CONS_MARKET
    requested_offering_market: str = DEFAULT_OFFERING_MARKET
    requested_relative_quarters: List[str] = field(default_factory=lambda: list(REQUESTED_RELATIVE_QUARTERS))
    observed_filters: Dict[str, Any] = field(default_factory=dict)
    periods: List[QuarterPeriod] = field(default_factory=list)
    collected_at: Optional[str] = None
    completeness_status: str = "unverified"  # "complete" | "partial" | "unverified" | "failed"

    def __post_init__(self) -> None:
        normalised = [normalize_relative_quarter(q) for q in self.requested_relative_quarters]
        if any(q is None for q in normalised):
            raise ValueError(f"Invalid requested relative quarters: {self.requested_relative_quarters!r}")
        self.requested_relative_quarters = [q for q in normalised if q is not None]

    # ---- derived state
    @property
    def verification_status(self) -> ScopeVerificationStatus:
        obs = self.observed_filters or {}
        checks: List[Optional[bool]] = []
        for key, requested in (("ibm_cons_market", self.requested_cons_market),
                               ("offering_market", self.requested_offering_market)):
            if obs.get(key) in (None, ""):
                checks.append(None)
            else:
                checks.append(_norm_text(obs[key]) == _norm_text(requested))
        obs_q = obs.get("quarters")
        if not obs_q:
            checks.append(None)
        else:
            norm_obs = [normalize_relative_quarter(q) for q in obs_q]
            checks.append(None not in norm_obs and set(norm_obs) == set(self.requested_relative_quarters)
                          and len(norm_obs) == len(set(norm_obs)))
        if any(c is False for c in checks):
            return ScopeVerificationStatus.MISMATCH
        if all(c is True for c in checks):
            return ScopeVerificationStatus.VERIFIED
        if any(c is True for c in checks):
            return ScopeVerificationStatus.PARTIALLY_VERIFIED
        return ScopeVerificationStatus.UNVERIFIED

    @property
    def unobserved_filters(self) -> List[str]:
        obs = self.observed_filters or {}
        names = {"ibm_cons_market": "IBM Cons Market", "offering_market": "Offering Market", "quarters": "Quarter periods"}
        return [label for key, label in names.items() if not obs.get(key)]

    @property
    def period_mapping_verified(self) -> bool:
        """True only if every requested quarter has an observed actual period."""
        by_rel = {p.relative_label: p for p in self.periods}
        return bool(self.requested_relative_quarters) and all(
            q in by_rel and by_rel[q].mapping_verified for q in self.requested_relative_quarters
        )

    @property
    def calendar_years_spanned(self) -> Optional[List[int]]:
        """Calendar years touched by the window, from displayed period dates only; None if no dates are known."""
        years: Set[int] = set()
        for p in self.periods:
            for d in (p.start_date, p.end_date):
                if d and re.match(r"^\d{4}-\d{2}-\d{2}", d):
                    years.add(int(d[:4]))
        return sorted(years) if years else None

    @property
    def spans_multiple_years(self) -> Optional[bool]:
        ys = self.calendar_years_spanned
        return None if ys is None else len(ys) > 1

    def to_dict(self) -> Dict[str, Any]:
        return {
            "source": self.source,
            "requested": {
                "ibm_cons_market": self.requested_cons_market,
                "offering_market": self.requested_offering_market,
                "relative_quarters": list(self.requested_relative_quarters),
            },
            "observed_filters": dict(self.observed_filters),
            "periods": [
                {"relative_label": p.relative_label, "actual_label": p.actual_label, "start_date": p.start_date,
                 "end_date": p.end_date, "mapping_verified": p.mapping_verified}
                for p in self.periods
            ],
            "collected_at": self.collected_at,
            "completeness_status": self.completeness_status,
            "scope_verification_status": self.verification_status.value,  # informational; re-derived on load
        }

    @classmethod
    def from_dict(cls, data: Any) -> "CadenceCollectionScope":
        """Parse a payload block. Any claimed verification status is ignored and re-derived."""
        if not isinstance(data, dict):
            raise ValueError("cadence_scope must be an object")
        req = data.get("requested") or {}
        periods = []
        for p in data.get("periods") or []:
            if isinstance(p, dict) and normalize_relative_quarter(p.get("relative_label")):
                periods.append(QuarterPeriod(
                    relative_label=p["relative_label"], actual_label=p.get("actual_label"),
                    start_date=p.get("start_date"), end_date=p.get("end_date"),
                    mapping_verified=bool(p.get("mapping_verified", False)),
                ))
        observed = data.get("observed_filters")
        return cls(
            source=str(data.get("source") or SOURCE_CADENCE),
            requested_cons_market=req.get("ibm_cons_market", DEFAULT_CONS_MARKET),
            requested_offering_market=req.get("offering_market", DEFAULT_OFFERING_MARKET),
            requested_relative_quarters=list(req.get("relative_quarters") or REQUESTED_RELATIVE_QUARTERS),
            observed_filters=dict(observed) if isinstance(observed, dict) else {},
            periods=periods,
            collected_at=data.get("collected_at"),
            completeness_status=str(data.get("completeness_status") or "unverified"),
        )


@dataclass
class CollectionMetadata:
    """Metadata regarding data extraction and payload structure."""
    schema_version: str = PAYLOAD_SCHEMA_VERSION
    collected_at: Optional[str] = None
    collection_scope: str = "unspecified"
    completion_status: str = "completed"  # "completed", "partial", "stopped", "failed", "legacy"
    diagnostics: Dict[str, Any] = field(default_factory=dict)
    cadence_scope: Optional[CadenceCollectionScope] = None


class TeamTargetMode(str, Enum):
    """Team target calculation methodology for Entire Team."""
    INDEPENDENT = "independent"  # Independently configured team target
    AGGREGATED = "aggregated"    # Sum of applicable individual targets


@dataclass
class TargetConfig:
    """Annual and quarterly targets and quotas for an employee or team."""
    entity_id: str
    target_year: int = 2027
    annual_quota: Optional[float] = None
    annual_pipeline_target: Optional[float] = None
    quarterly_quotas: Dict[str, Optional[float]] = field(
        default_factory=lambda: {"Q1": None, "Q2": None, "Q3": None, "Q4": None}
    )
    quarterly_pipeline_targets: Dict[str, Optional[float]] = field(
        default_factory=lambda: {"Q1": None, "Q2": None, "Q3": None, "Q4": None}
    )
    pipeline_coverage_multiplier: Optional[float] = 4.0
    verified_credited_sales: Optional[float] = None
    calculation_mode: str = "independent"  # "independent" | "aggregated"
    include_manager: bool = False          # whether manager is included when calculation_mode == "aggregated"

    def __post_init__(self) -> None:
        if not self.entity_id or not isinstance(self.entity_id, str):
            raise ValueError("TargetConfig entity_id must be a non-empty string")
        if not isinstance(self.target_year, int) or self.target_year < 2000 or self.target_year > 2100:
            raise ValueError(f"Invalid target_year: {self.target_year}")

        # Validation: No negative targets allowed
        for name, val in [
            ("annual_quota", self.annual_quota),
            ("annual_pipeline_target", self.annual_pipeline_target),
            ("pipeline_coverage_multiplier", self.pipeline_coverage_multiplier),
            ("verified_credited_sales", self.verified_credited_sales),
        ]:
            if val is not None:
                if not isinstance(val, (int, float)):
                    raise ValueError(f"{name} must be a number or None, got {type(val)}")
                if val < 0:
                    raise ValueError(f"{name} cannot be negative: {val}")

        # Validate quarterly dicts
        for q_name, q_dict in [("quarterly_quotas", self.quarterly_quotas), ("quarterly_pipeline_targets", self.quarterly_pipeline_targets)]:
            for q in ("Q1", "Q2", "Q3", "Q4"):
                if q in q_dict and q_dict[q] is not None:
                    q_val = q_dict[q]
                    if not isinstance(q_val, (int, float)):
                        raise ValueError(f"{q_name}[{q}] must be a number or None, got {type(q_val)}")
                    if q_val < 0:
                        raise ValueError(f"{q_name}[{q}] cannot be negative: {q_val}")

    def safe_coverage_ratio(self, pipeline_amount: float) -> Optional[float]:
        """Safely compute coverage ratio (pipeline / quota) without division-by-zero."""
        if self.annual_quota is None or self.annual_quota <= 0:
            return None
        return pipeline_amount / self.annual_quota

    def safe_attainment_ratio(self, closed_amount: float) -> Optional[float]:
        """Safely compute attainment ratio (closed / quota) without division-by-zero."""
        if self.annual_quota is None or self.annual_quota <= 0:
            return None
        return closed_amount / self.annual_quota
