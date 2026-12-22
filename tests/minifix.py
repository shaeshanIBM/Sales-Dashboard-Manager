"""Small, hand-calculated dashboard fixture (fictional names, round numbers).

Employees: emp_a (manager) and emp_b.  Plan year 2027, CAD unless stated.

| id | account | stage          | amount     | close      | members | notes                                   |
|----|---------|----------------|-----------:|------------|---------|-----------------------------------------|
| O1 | Acme    | Proposal       |  1,000,000 | 2027-02-10 | A, B    | 600k Security + 400k other (shared)     |
| O2 | Beta    | Negotiation    |    500,000 | 2027-05-20 | A       | one OEM (not security) product           |
| O3 | Acme    | Closed Won     |    300,000 | 2027-03-15 | A       | Security product                         |
| O4 | Gamma   | Prospecting    |    200,000 | 2027-08-01 | B       | product extraction failed                |
| O5 | Delta   | Closed Lost    |    100,000 | 2027-11-01 | B       |                                          |
| O6 | Eps     | "Weird Stage"  | USD 50,000 | 2027-09-01 | B       | unknown stage, no CAD conversion         |
| O7 | Beta    | Proposal       |    700,000 | 2026-12-01 | A       | outside plan year 2027                   |

Targets: A pipeline 2,000,000 / quota 500,000 (no multiplier); B none; Team pipeline 5,000,000 / quota 1,000,000.
"""
from __future__ import annotations

from dashboard.datasets import DEFAULT_PLAN_YEAR, SOURCE_SAMPLE, STATUS_OK, DashboardDataset
from dashboard.models import (
    CadenceCollectionScope,
    CollectionMetadata,
    Employee,
    EmployeeRole,
    MembershipVerificationStatus as MV,
    Opportunity,
    ProductLine,
    TargetConfig,
)

A, B = "emp_a", "emp_b"


def _p(oid, name, amt, sec, oem):
    return ProductLine(oid, name, amt, "CAD", amt, raw_attributes={"is_security": sec, "is_oem": oem})


def make_opps():
    v = MV.VERIFIED_MATCHED
    return [
        Opportunity("O1", "Acme Platform", "ACC1", "Acme", "Pat", "Proposal", 1_000_000, close_date="2027-02-10",
                    legacy_id="L1", probability=50, matched_employee_ids=[A, B], verification_status=v,
                    product_extraction_status="extracted",
                    products=[_p("O1", "SecProd", 600_000, True, False), _p("O1", "OtherProd", 400_000, False, False)]),
        Opportunity("O2", "Beta Edge", "ACC2", "Beta", "Quinn", "Negotiation", 500_000, close_date="2027-05-20",
                    legacy_id="L2", probability=70, matched_employee_ids=[A], verification_status=v,
                    product_extraction_status="extracted", products=[_p("O2", "OemProd", 500_000, False, True)]),
        Opportunity("O3", "Acme Renewal", "ACC1", "Acme", "Pat", "Closed Won", 300_000, close_date="2027-03-15",
                    legacy_id="L3", matched_employee_ids=[A], verification_status=v,
                    product_extraction_status="extracted", products=[_p("O3", "SecProd", 300_000, True, False)]),
        Opportunity("O4", "Gamma Deal", "ACC3", "Gamma", "Quinn", "Prospecting", 200_000, close_date="2027-08-01",
                    legacy_id="L4", probability=10, matched_employee_ids=[B], verification_status=v,
                    product_extraction_status="failed"),
        Opportunity("O5", "Delta Deal", "ACC4", "Delta", "Pat", "Closed Lost", 100_000, close_date="2027-11-01",
                    legacy_id="L5", matched_employee_ids=[B], verification_status=v,
                    product_extraction_status="extracted", products=[_p("O5", "OtherProd", 100_000, False, False)]),
        Opportunity("O6", "Eps Deal", "ACC5", "Eps", "Pat", "Weird Stage", 50_000, original_currency="USD",
                    close_date="2027-09-01", legacy_id="L6", matched_employee_ids=[B], verification_status=v,
                    product_extraction_status="extracted",
                    products=[ProductLine("O6", "OtherProd", 50_000, "USD", None, raw_attributes={"is_security": False, "is_oem": False})]),
        Opportunity("O7", "Beta Old", "ACC2", "Beta", "Quinn", "Proposal", 700_000, close_date="2026-12-01",
                    legacy_id="L7", probability=40, matched_employee_ids=[A], verification_status=v,
                    product_extraction_status="extracted", products=[_p("O7", "OtherProd", 700_000, False, False)]),
    ]


def make_ds(opps=None, targets=None, completion="completed") -> DashboardDataset:
    employees = [
        Employee(A, "Alex Alpha", EmployeeRole.MANAGER),
        Employee(B, "Blair Beta", EmployeeRole.DIRECT_REPORT),
    ]
    if targets is None:
        targets = {
            A: TargetConfig(A, 2027, annual_quota=500_000, annual_pipeline_target=2_000_000, pipeline_coverage_multiplier=None,
                            quarterly_pipeline_targets={"Q1": 1_000_000, "Q2": 500_000, "Q3": None, "Q4": None}),
            "team_entire": TargetConfig("team_entire", 2027, annual_quota=1_000_000, annual_pipeline_target=5_000_000,
                                        pipeline_coverage_multiplier=None),
        }
    # A fictional collection whose requested Cadence filters were all observed as applied (verified, complete).
    scope = CadenceCollectionScope(
        observed_filters={"ibm_cons_market": "CAN BU", "offering_market": "Cybersecurity",
                          "quarters": ["NQ", "NQ+1", "NQ+2", "NQ+3"]},
        collected_at="2027-01-01T00:00:00Z", completeness_status="complete",
    )
    return DashboardDataset(
        source=SOURCE_SAMPLE, status=STATUS_OK, is_sample=True, employees=employees,
        opportunities=opps if opps is not None else make_opps(),
        metadata=CollectionMetadata(completion_status=completion, collected_at="2027-01-01T00:00:00Z", cadence_scope=scope),
        target_configs=targets, plan_year=DEFAULT_PLAN_YEAR, collected_at="2027-01-01T00:00:00Z",
    )
