"""Data models for Sales Dashboard Manager.

Defines core entities: Employee, AccountMembership, Opportunity, ProductLine,
CollectionMetadata, TargetConfig, and MembershipVerificationStatus.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional, Set


class MembershipVerificationStatus(str, Enum):
    """Status of Account Team membership verification."""
    VERIFIED_MATCHED = "verified_matched"          # Verified with matching configured employees
    VERIFIED_NO_MATCH = "verified_no_match"        # Verified without matching employees
    VERIFIED_EMPTY = "verified_empty"              # Verified empty Account Team
    ACCESS_DENIED = "access_denied"                # Access denied to Account Team
    TIMEOUT = "timeout"                            # Extraction timeout
    PARSING_ERROR = "parsing_error"                # Parsing error during extraction
    UNVERIFIED = "unverified"                      # Unverified / not yet checked
    LEGACY_UNAVAILABLE = "legacy_unavailable"      # Membership unavailable in legacy data

    @property
    def is_verified(self) -> bool:
        """True if Account Team was successfully inspected and verified."""
        return self in (
            MembershipVerificationStatus.VERIFIED_MATCHED,
            MembershipVerificationStatus.VERIFIED_NO_MATCH,
            MembershipVerificationStatus.VERIFIED_EMPTY,
        )

    @property
    def is_unverified_or_error(self) -> bool:
        """True if Account Team could not be verified or encountered an error."""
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
class AccountMembership:
    """Account Team membership extraction record."""
    account_id: str
    account_name: str
    raw_member_names: List[str] = field(default_factory=list)
    matched_employee_ids: List[str] = field(default_factory=list)
    verification_status: MembershipVerificationStatus = MembershipVerificationStatus.UNVERIFIED
    extracted_at: Optional[str] = None
    diagnostics: Optional[str] = None

    def __post_init__(self) -> None:
        if not self.account_id or not isinstance(self.account_id, str):
            raise ValueError("AccountMembership account_id must be a non-empty string")
        if isinstance(self.verification_status, str):
            self.verification_status = MembershipVerificationStatus(self.verification_status)


@dataclass
class ProductLine:
    """Opportunity line item / product split record."""
    opportunity_id: str
    product_name: str
    original_amount: float = 0.0
    original_currency: str = "CAD"
    cad_amount: Optional[float] = None
    product_id: Optional[str] = None
    raw_attributes: Dict[str, Any] = field(default_factory=dict)


@dataclass
class Opportunity:
    """Salesforce Opportunity record with membership and product linkages."""
    opportunity_id: str
    name: str
    account_id: str
    account_name: str
    owner: str = ""
    stage: str = ""
    original_amount: float = 0.0
    original_currency: str = "CAD"
    cad_amount: Optional[float] = None
    close_date: Optional[str] = None
    next_step: Optional[str] = None
    legacy_id: Optional[str] = None
    probability: Optional[float] = None
    matched_employee_ids: List[str] = field(default_factory=list)
    verification_status: MembershipVerificationStatus = MembershipVerificationStatus.UNVERIFIED
    product_extraction_status: str = "pending"  # "extracted", "empty", "pending", "failed"
    products: List[ProductLine] = field(default_factory=list)
    conflicts: List[str] = field(default_factory=list)
    is_sample_data: bool = False
    raw_attributes: Dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.opportunity_id or not isinstance(self.opportunity_id, str):
            raise ValueError("Opportunity opportunity_id must be a non-empty string")
        if isinstance(self.verification_status, str):
            self.verification_status = MembershipVerificationStatus(self.verification_status)
        if self.cad_amount is None:
            if self.original_currency.upper() == "CAD":
                self.cad_amount = float(self.original_amount) if self.original_amount is not None else 0.0
            else:
                # Non-CAD opportunities without an explicit cad_amount remain None (unconverted)
                self.cad_amount = None


@dataclass
class CollectionMetadata:
    """Metadata regarding data extraction and payload structure."""
    schema_version: str = "2.0"
    collected_at: Optional[str] = None
    collection_scope: str = "all_opportunities"
    completion_status: str = "completed"  # "completed", "partial", "stopped", "failed", "legacy"
    diagnostics: Dict[str, Any] = field(default_factory=dict)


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
