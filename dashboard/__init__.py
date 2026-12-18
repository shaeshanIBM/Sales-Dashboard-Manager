"""Sales Dashboard Manager core package."""
from dashboard.association import (
    accounts_from_opportunities,
    apply_opportunity_memberships,
    deduplicate_accounts,
    deduplicate_opportunities,
    deduplicate_opportunity_memberships,
    filter_by_employee,
    filter_entire_team,
)
from dashboard.config import (
    load_employee_config,
    load_target_config,
    parse_payload,
)
from dashboard.membership import EmployeeMatcher, normalize_name
from dashboard.models import (
    AccountRecord,
    CadenceCollectionScope,
    CollectionMetadata,
    Employee,
    EmployeeRole,
    MembershipVerificationStatus,
    Opportunity,
    OpportunityMembership,
    ProductLine,
    QuarterPeriod,
    ScopeVerificationStatus,
    TargetConfig,
)

__all__ = [
    "AccountRecord",
    "CadenceCollectionScope",
    "CollectionMetadata",
    "Employee",
    "EmployeeMatcher",
    "EmployeeRole",
    "MembershipVerificationStatus",
    "Opportunity",
    "OpportunityMembership",
    "ProductLine",
    "QuarterPeriod",
    "ScopeVerificationStatus",
    "TargetConfig",
    "accounts_from_opportunities",
    "apply_opportunity_memberships",
    "deduplicate_accounts",
    "deduplicate_opportunities",
    "deduplicate_opportunity_memberships",
    "filter_by_employee",
    "filter_entire_team",
    "load_employee_config",
    "load_target_config",
    "normalize_name",
    "parse_payload",
]
