"""Sales Dashboard Manager core package."""
from dashboard.association import (
    associate_opportunities,
    deduplicate_accounts,
    deduplicate_opportunities,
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
    AccountMembership,
    CollectionMetadata,
    Employee,
    EmployeeRole,
    MembershipVerificationStatus,
    Opportunity,
    ProductLine,
    TargetConfig,
)

__all__ = [
    "AccountMembership",
    "CollectionMetadata",
    "Employee",
    "EmployeeMatcher",
    "EmployeeRole",
    "MembershipVerificationStatus",
    "Opportunity",
    "ProductLine",
    "TargetConfig",
    "associate_opportunities",
    "deduplicate_accounts",
    "deduplicate_opportunities",
    "filter_by_employee",
    "filter_entire_team",
    "load_employee_config",
    "load_target_config",
    "normalize_name",
    "parse_payload",
]
