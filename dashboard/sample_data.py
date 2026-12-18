"""Deterministic Synthetic Data Generator for Sales Dashboard Manager.

Generates realistic, completely fictional opportunity, Opportunity Team membership,
product line, and target datasets for development, testing, and demonstration.

Guarantees:
1. Determinism: A fixed random seed produces identical records and financial results.
2. Opportunity-level membership: every opportunity has its OWN Opportunity Team. Accounts only
   supply a typical roster that opportunities deviate from (different members, shared teams,
   no configured employee, unverified), so account membership is never inherited.
3. Complete scenario coverage: Scenarios A through J plus owner-not-on-team, overlapping Cadence
   quarter collections and a rolling window spanning two calendar years.
4. Isolation: Persistent SAMPLE DATA indicators; no production data or credentials.
5. Scale: >= 100 opportunities, >= 25 accounts, 5 employees, 2027 plan year + multi-year.

Membership uses its own RNG stream, so amounts, stages, close dates and products are identical to the
Milestone 3 baseline; only the employee associations changed (documented in MILESTONE_5_HANDOFF.md).
"""
from __future__ import annotations

import random
from dataclasses import dataclass, replace
from typing import Any, Dict, List, Optional, Set, Tuple

from dashboard.association import (
    accounts_from_opportunities,
    apply_opportunity_memberships,
    deduplicate_opportunities,
)
from dashboard.membership import EmployeeMatcher
from dashboard.metrics import parse_close_date_quarter
from dashboard.models import (
    MEMBERSHIP_SOURCE_OPPORTUNITY_TEAM,
    PAYLOAD_SCHEMA_VERSION,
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
    TargetConfig,
)


@dataclass
class SampleDataset:
    """Container for a complete synthetic dataset."""
    opportunities: List[Opportunity]
    products: List[ProductLine]
    opportunity_memberships: List[OpportunityMembership]
    metadata: CollectionMetadata
    target_configs: Dict[str, TargetConfig]
    employees: List[Employee]
    manager: Employee
    direct_reports: List[Employee]
    is_sample_data: bool = True

    @property
    def accounts(self) -> List[AccountRecord]:
        """Account metadata (id + name) derived from the opportunities; not a membership source."""
        return accounts_from_opportunities(self.opportunities)

    def to_payload_dict(self) -> Dict[str, Any]:
        """Convert the dataset into a versioned 3.0 JSON-compatible payload dictionary.

        An opportunity collected under several Cadence periods is emitted once per period, exactly as
        overlapping quarter collections would deliver it; the parser deduplicates by record ID.
        """
        opp_records: List[Dict[str, Any]] = []
        for o in self.opportunities:
            for label in (o.collection_periods or [None]):
                opp_records.append({
                    "opportunity_id": o.opportunity_id,
                    "name": o.name,
                    "account_id": o.account_id,
                    "account_name": o.account_name,
                    "owner": o.owner,
                    "stage": o.stage,
                    "original_amount": o.original_amount,
                    "original_currency": o.original_currency,
                    "cad_amount": o.cad_amount,
                    "close_date": o.close_date,
                    "next_step": o.next_step,
                    "legacy_id": o.legacy_id,
                    "probability": o.probability,
                    "product_extraction_status": o.product_extraction_status,
                    "collection_periods": [label] if label else [],
                    "is_sample_data": True,
                })
        meta_scope = self.metadata.cadence_scope
        return {
            "schema_version": PAYLOAD_SCHEMA_VERSION,
            "metadata": {
                "schema_version": self.metadata.schema_version,
                "collected_at": self.metadata.collected_at,
                "collection_scope": self.metadata.collection_scope,
                "completion_status": self.metadata.completion_status,
                "cadence_scope": meta_scope.to_dict() if meta_scope else None,
                "diagnostics": {
                    **self.metadata.diagnostics,
                    "is_sample_data": True,
                    "indicator": "SAMPLE DATA",
                },
            },
            "opportunity_memberships": [
                {
                    "opportunity_id": m.opportunity_id,
                    "raw_member_names": m.raw_member_names,
                    "matched_employee_ids": m.matched_employee_ids,
                    "verification_status": m.verification_status.value,
                    "extracted_at": m.extracted_at,
                    "source": m.source,
                    "member_roles": m.member_roles,
                    "diagnostics": m.diagnostics,
                }
                for m in self.opportunity_memberships
            ],
            "opportunities": opp_records,
            "products": [
                {
                    "opportunity_id": p.opportunity_id,
                    "product_name": p.product_name,
                    "original_amount": p.original_amount,
                    "original_currency": p.original_currency,
                    "cad_amount": p.cad_amount,
                    "product_id": p.product_id,
                    "raw_attributes": p.raw_attributes,
                }
                for p in self.products
            ],
        }


# Standard fictional product catalog with predefined classifications
SYNTHETIC_PRODUCT_CATALOG: List[Dict[str, Any]] = [
    # Security products
    {"name": "Security Threat Defense Platform", "is_security": True, "is_oem": False},
    {"name": "Identity Governance & Access Suite", "is_security": True, "is_oem": False},
    {"name": "SIEM Cloud Sentinel Enterprise", "is_security": True, "is_oem": False},
    {"name": "Endpoint Zero-Trust Guard", "is_security": True, "is_oem": False},
    {"name": "Data Privacy & Compliance Vault", "is_security": True, "is_oem": False},
    # OEM products
    {"name": "OEM Embedded Data Engine", "is_security": False, "is_oem": True},
    {"name": "OEM Realtime Streaming SDK", "is_security": False, "is_oem": True},
    {"name": "OEM Hardware Acceleration Module", "is_security": False, "is_oem": True},
    # Overlapping (Both Security & OEM)
    {"name": "OEM Cryptographic Gateway Firmware", "is_security": True, "is_oem": True},
    {"name": "OEM Secure Micro-Kernel Core", "is_security": True, "is_oem": True},
    # Non-security, Non-OEM infrastructure & software products
    {"name": "Cloud Virtual Compute Clusters", "is_security": False, "is_oem": False},
    {"name": "Enterprise Database Modernization", "is_security": False, "is_oem": False},
    {"name": "Application Integration Hub", "is_security": False, "is_oem": False},
    {"name": "Business Process Automation Engine", "is_security": False, "is_oem": False},
    {"name": "AI Analytics & Forecasting Workspace", "is_security": False, "is_oem": False},
]

SECURITY_PRODUCT_NAMES: Set[str] = {p["name"] for p in SYNTHETIC_PRODUCT_CATALOG if p["is_security"]}
OEM_PRODUCT_NAMES: Set[str] = {p["name"] for p in SYNTHETIC_PRODUCT_CATALOG if p["is_oem"]}


def get_default_synthetic_employees() -> Tuple[Employee, List[Employee], EmployeeMatcher]:
    """Return the default 5 fictional employee records."""
    manager = Employee(
        employee_id="emp_01",
        display_name="Jordan Miller",
        role=EmployeeRole.MANAGER,
        aliases=["J. Miller", "Jordan M."],
        salesforce_user_id="005_MGR_01",
    )
    direct_reports = [
        Employee(
            employee_id="emp_02",
            display_name="Taylor Vance",
            role=EmployeeRole.DIRECT_REPORT,
            aliases=["T. Vance", "Taylor V."],
            salesforce_user_id="005_REP_02",
        ),
        Employee(
            employee_id="emp_03",
            display_name="Morgan Reed",
            role=EmployeeRole.DIRECT_REPORT,
            aliases=["M. Reed", "Morgan R."],
            salesforce_user_id="005_REP_03",
        ),
        Employee(
            employee_id="emp_04",
            display_name="Sam Casey",
            role=EmployeeRole.DIRECT_REPORT,
            aliases=["S. Casey", "Sam C."],
            salesforce_user_id="005_REP_04",
        ),
        Employee(
            employee_id="emp_05",
            display_name="Riley Harper",
            role=EmployeeRole.DIRECT_REPORT,
            aliases=["R. Harper", "Riley H."],
            salesforce_user_id="005_REP_05",
        ),
    ]
    all_employees = [manager] + direct_reports
    matcher = EmployeeMatcher(all_employees)
    return manager, direct_reports, matcher


def generate_sample_data(
    seed: int = 42,
    plan_year: int = 2027,
    employee_override: Optional[Tuple[Employee, List[Employee], EmployeeMatcher]] = None,
) -> SampleDataset:
    """Generate a complete, deterministic synthetic dataset.

    Args:
        seed: Random seed for deterministic generation.
        plan_year: Primary target year (default 2027).
        employee_override: Optional tuple of (manager, direct_reports, matcher).
            If not provided, uses standard fictional employees.

    Returns:
        SampleDataset containing opportunities, products, accounts, targets, and metadata.
    """
    rng = random.Random(seed)

    if employee_override:
        manager, direct_reports, matcher = employee_override
    else:
        manager, direct_reports, matcher = get_default_synthetic_employees()

    all_employees = [manager] + direct_reports
    emp_ids = [e.employee_id for e in all_employees]

    # 1. Accounts Generation (28 distinct accounts covering Scenarios A-F)
    # Each account carries a TYPICAL Opportunity Team roster ("members") and a typical verification state.
    # These are only a starting profile: every opportunity gets its own Opportunity Team below, which
    # frequently differs from the account profile, so nothing is inherited from the account.
    # Scenario A: typically a single employee (accounts 1-12)
    # Scenario B: typically shared employees (accounts 13-18)
    # Scenario C: typically no configured employee (accounts 19-21)
    # Scenario D: typically unverifiable Opportunity Teams (accounts 22-25)
    # Scenario F: Duplicate display names with different account IDs (accounts 26 and 27)
    # Additional active account (account 28)

    fictional_account_defs: List[Dict[str, Any]] = [
        # Scenario A: Single employee accounts
        {"id": "001_ACCT_001", "name": "Apex Global Dynamics", "members": [manager.display_name], "status": MembershipVerificationStatus.VERIFIED_MATCHED},
        {"id": "001_ACCT_002", "name": "Summit Logistics Inc", "members": [manager.display_name], "status": MembershipVerificationStatus.VERIFIED_MATCHED},
        {"id": "001_ACCT_003", "name": "Nexus Financial Group", "members": [direct_reports[0].display_name], "status": MembershipVerificationStatus.VERIFIED_MATCHED},
        {"id": "001_ACCT_004", "name": "Pinnacle Health Systems", "members": [direct_reports[0].display_name], "status": MembershipVerificationStatus.VERIFIED_MATCHED},
        {"id": "001_ACCT_005", "name": "Vanguard Retail Corp", "members": [direct_reports[1].display_name], "status": MembershipVerificationStatus.VERIFIED_MATCHED},
        {"id": "001_ACCT_006", "name": "Aegis Security Solutions", "members": [direct_reports[1].display_name], "status": MembershipVerificationStatus.VERIFIED_MATCHED},
        {"id": "001_ACCT_007", "name": "Crestview Energy Ltd", "members": [direct_reports[2].display_name], "status": MembershipVerificationStatus.VERIFIED_MATCHED},
        {"id": "001_ACCT_008", "name": "Horizon Media Labs", "members": [direct_reports[2].display_name], "status": MembershipVerificationStatus.VERIFIED_MATCHED},
        {"id": "001_ACCT_009", "name": "Beacon BioTech Research", "members": [direct_reports[3].display_name], "status": MembershipVerificationStatus.VERIFIED_MATCHED},
        {"id": "001_ACCT_010", "name": "Zenith Manufacturing Co", "members": [direct_reports[3].display_name], "status": MembershipVerificationStatus.VERIFIED_MATCHED},
        {"id": "001_ACCT_011", "name": "Meridian Telecommunications", "members": [direct_reports[0].display_name], "status": MembershipVerificationStatus.VERIFIED_MATCHED},
        {"id": "001_ACCT_012", "name": "Sterling Aerospace Systems", "members": [direct_reports[1].display_name], "status": MembershipVerificationStatus.VERIFIED_MATCHED},

        # Scenario B: Shared employee accounts (multiple configured employees on Account Team)
        {"id": "001_ACCT_013", "name": "Atlas Multi-Transit Alliance", "members": [manager.display_name, direct_reports[0].display_name], "status": MembershipVerificationStatus.VERIFIED_MATCHED},
        {"id": "001_ACCT_014", "name": "Solstice Cloud Technologies", "members": [direct_reports[0].display_name, direct_reports[1].display_name], "status": MembershipVerificationStatus.VERIFIED_MATCHED},
        {"id": "001_ACCT_015", "name": "Evergreen Forestry Systems", "members": [direct_reports[1].display_name, direct_reports[2].display_name], "status": MembershipVerificationStatus.VERIFIED_MATCHED},
        {"id": "001_ACCT_016", "name": "BlueSky Hospitality International", "members": [direct_reports[2].display_name, direct_reports[3].display_name], "status": MembershipVerificationStatus.VERIFIED_MATCHED},
        {"id": "001_ACCT_017", "name": "Quantum Robotics Laboratories", "members": [manager.display_name, direct_reports[2].display_name], "status": MembershipVerificationStatus.VERIFIED_MATCHED},
        {"id": "001_ACCT_018", "name": "Oasis Consumer Goods Conglomerate", "members": [direct_reports[0].display_name, direct_reports[2].display_name, direct_reports[3].display_name], "status": MembershipVerificationStatus.VERIFIED_MATCHED},

        # Scenario C: Unrelated accounts (none of the configured employees on Account Team)
        {"id": "001_ACCT_019", "name": "Unrelated Global Holdings", "members": ["Patricia Vance", "David K. North"], "status": MembershipVerificationStatus.VERIFIED_NO_MATCH},
        {"id": "001_ACCT_020", "name": "External Logistics Partners", "members": ["Gregory House", "Allison Cameron"], "status": MembershipVerificationStatus.VERIFIED_NO_MATCH},
        {"id": "001_ACCT_021", "name": "Orion Empty Account Team", "members": [], "status": MembershipVerificationStatus.VERIFIED_EMPTY},

        # Scenario D: Unverified account memberships
        {"id": "001_ACCT_022", "name": "Restricted Access Defense Corp", "members": [], "status": MembershipVerificationStatus.ACCESS_DENIED},
        {"id": "001_ACCT_023", "name": "Timeout Network Systems", "members": [], "status": MembershipVerificationStatus.TIMEOUT},
        {"id": "001_ACCT_024", "name": "Corrupted Parsing Analytics", "members": [], "status": MembershipVerificationStatus.PARSING_ERROR},
        {"id": "001_ACCT_025", "name": "Pending Extraction Entity", "members": [], "status": MembershipVerificationStatus.UNVERIFIED},

        # Scenario F: Duplicate account display names with different account IDs
        {"id": "001_ACCT_026", "name": "Global Logistics Ltd", "members": [direct_reports[0].display_name], "status": MembershipVerificationStatus.VERIFIED_MATCHED},
        {"id": "001_ACCT_027", "name": "Global Logistics Ltd", "members": [direct_reports[3].display_name], "status": MembershipVerificationStatus.VERIFIED_MATCHED},

        # Active account for manager and rep 1
        {"id": "001_ACCT_028", "name": "Centennial Premier Insurance", "members": [manager.display_name, direct_reports[1].display_name], "status": MembershipVerificationStatus.VERIFIED_MATCHED},
    ]

    # Opportunity Team membership uses an independent RNG stream (see module docstring).
    mrng = random.Random(seed * 7919 + 17)
    extracted_at = f"{plan_year}-01-15T12:00:00Z"
    external_names = ["Patricia Vance", "David K. North", "Gregory House", "Allison Cameron", "Priya Anand", "Luca Ferrante"]
    memberships: List[OpportunityMembership] = []

    def make_team(oid: str, adef: Dict[str, Any]) -> OpportunityMembership:
        """Build this opportunity's OWN Opportunity Team (deviates from the account profile)."""
        typical: List[str] = list(adef["members"])
        profile: MembershipVerificationStatus = adef["status"]
        names: List[str]
        status: MembershipVerificationStatus
        diag: Optional[str] = None
        if not profile.is_verified:
            # Scenario D: the Opportunity Team could not be verified for this opportunity
            names, status, diag = [], profile, f"Simulated {profile.value}"
        elif not typical:
            if profile == MembershipVerificationStatus.VERIFIED_EMPTY:
                names, status = [], MembershipVerificationStatus.VERIFIED_EMPTY
            else:
                names = mrng.sample(external_names, 2)
                status = MembershipVerificationStatus.VERIFIED_NO_MATCH
        else:
            r = mrng.random()
            others = [e.display_name for e in all_employees if e.display_name not in typical]
            if r < 0.50:                                   # same team as the account's typical roster
                names = typical
            elif r < 0.65:                                 # a different subset of the roster
                names = [mrng.choice(typical)]
            elif r < 0.77:                                 # shared: roster plus another configured employee
                names = typical + [mrng.choice(others)]
            elif r < 0.85:                                 # a different configured employee entirely
                names = [mrng.choice(others)]
            elif r < 0.93:                                 # no configured employee on this Opportunity Team
                names = mrng.sample(external_names, 2)
            else:                                          # cannot be verified for this opportunity
                names, diag = [], "Simulated unverified Opportunity Team"
                return OpportunityMembership(oid, [], [], MembershipVerificationStatus.UNVERIFIED, extracted_at,
                                             MEMBERSHIP_SOURCE_OPPORTUNITY_TEAM, diagnostics=diag)
            if mrng.random() < 0.25:                       # external (non-configured) members are common
                names = names + [mrng.choice(external_names)]
            status = MembershipVerificationStatus.VERIFIED_NO_MATCH
        ids = matcher.match_employee_ids(names)
        if status.is_verified and ids:
            status = MembershipVerificationStatus.VERIFIED_MATCHED
        elif status.is_verified and not names:
            status = MembershipVerificationStatus.VERIFIED_EMPTY
        return OpportunityMembership(oid, list(names), ids, status, extracted_at,
                                     MEMBERSHIP_SOURCE_OPPORTUNITY_TEAM, diagnostics=diag)

    # 2. Opportunities Generation
    # We will generate 125 distinct opportunities:
    # - ~95 in plan_year (2027) distributed across Q1, Q2, Q3, Q4.
    # - ~15 in 2026 (past year).
    # - ~10 in 2028 (future year).
    # - 5 without valid close dates (for data quality diagnostics).

    deal_themes = [
        "Cloud Modernization & Migration",
        "Threat Detection & SIEM Expansion",
        "Zero-Trust Endpoint Security Rollout",
        "Data Lake Governance & Privacy Vault",
        "OEM Micro-Kernel Integration",
        "Core Banking Platform Refresh",
        "Automated Supply Chain Optimization",
        "Identity & Access Management Phase 2",
        "Embedded Cryptographic Accelerator",
        "Enterprise Analytics & AI Copilot",
        "Hybrid Cloud Virtualization",
        "Realtime Streaming Data Pipeline",
        "Telecommunications Network Slicing",
        "Hospital Patient Records Security",
        "Aerospace Systems Avionics Modernization",
    ]

    stages_pool = [
        ("Prospecting", 10),
        ("Qualification", 25),
        ("Qualify", 25),
        ("Proposal", 50),
        ("Proposal", 60),
        ("Negotiation", 75),
        ("Negotiation", 80),
        ("Won", 100),
        ("Closed Won", 100),
        ("Lost", 0),
        ("Closed Lost", 0),
    ]

    owners = [e.display_name for e in all_employees] + ["Alex External", "Jordan Consultant"]

    raw_opportunities: List[Opportunity] = []
    all_products: List[ProductLine] = []

    opp_counter = 1

    # Date ranges helper
    def random_date_in_quarter(year: int, q: int) -> str:
        month_start = (q - 1) * 3 + 1
        day = rng.randint(1, 28)
        month = month_start + rng.randint(0, 2)
        return f"{year}-{month:02d}-{day:02d}"

    # Generate opportunities for accounts
    # Total targeted: 125 unique opps + 3 duplicate opps for Scenario E
    for acct_def in fictional_account_defs:
        aid = acct_def["id"]
        aname = acct_def["name"]

        # Allocate 3 to 6 opportunities per account
        opp_count_for_acct = rng.randint(3, 6)

        for _ in range(opp_count_for_acct):
            oid = f"006_OPP_{opp_counter:04d}"
            opp_counter += 1
            theme = rng.choice(deal_themes)
            opp_name = f"{aname} – {theme}"
            owner = rng.choice(owners)

            # Assign close date & year distribution
            year_choice = rng.choices([plan_year, plan_year - 1, plan_year + 1, None], weights=[78, 12, 8, 2])[0]
            if year_choice is not None:
                quarter_choice = rng.randint(1, 4)
                close_dt = random_date_in_quarter(year_choice, quarter_choice)
            else:
                close_dt = None

            # Stage & Probability
            stage_entry = rng.choice(stages_pool)
            stage_name = stage_entry[0]
            prob_val = stage_entry[1]

            # Scenario: Unknown stage occasionally (for data quality testing)
            if opp_counter % 23 == 0:
                stage_name = "Under Executive Review"
                prob_val = 30.0

            # Opportunity amount & currency (Scenario G)
            # 80% CAD, 12% USD (with CAD conversion), 5% EUR (no CAD conversion), 3% GBP (with CAD conversion)
            curr_choice = rng.choices(["CAD", "USD", "EUR", "GBP"], weights=[80, 12, 5, 3])[0]
            base_amt = float(rng.randint(25, 2500) * 1000)

            if curr_choice == "CAD":
                orig_amt = base_amt
                cad_amt: Optional[float] = base_amt
            elif curr_choice == "USD":
                orig_amt = base_amt
                cad_amt = round(base_amt * 1.35, 2)  # verified CAD equivalent
            elif curr_choice == "GBP":
                orig_amt = base_amt
                cad_amt = round(base_amt * 1.72, 2)  # verified CAD equivalent
            else:  # EUR without CAD conversion
                orig_amt = base_amt
                cad_amt = None  # unconverted!

            # Probability coverage: some open opps have missing probability
            actual_prob: Optional[float] = float(prob_val)
            if stage_name in ("Prospecting", "Qualification", "Qualify") and opp_counter % 7 == 0:
                actual_prob = None

            # Product line extraction status (Scenario I)
            if opp_counter % 19 == 0:
                prod_ext_status = "failed"
            elif opp_counter % 29 == 0:
                prod_ext_status = "empty"
            else:
                prod_ext_status = "extracted"

            # Create product lines if extracted
            opp_products: List[ProductLine] = []
            if prod_ext_status == "extracted":
                num_prods = rng.randint(1, 3)
                chosen_prods = rng.sample(SYNTHETIC_PRODUCT_CATALOG, num_prods)
                split_weights = [rng.randint(20, 80) for _ in range(num_prods)]
                total_weight = sum(split_weights)

                for idx, prod_meta in enumerate(chosen_prods):
                    p_orig = round(orig_amt * (split_weights[idx] / total_weight), 2)
                    p_cad = round(cad_amt * (split_weights[idx] / total_weight), 2) if cad_amt is not None else None
                    pline = ProductLine(
                        opportunity_id=oid,
                        product_name=prod_meta["name"],
                        original_amount=p_orig,
                        original_currency=curr_choice,
                        cad_amount=p_cad,
                        product_id=f"01t_PROD_{oid}_{idx+1}",
                        raw_attributes={
                            "is_security": prod_meta["is_security"],
                            "is_oem": prod_meta["is_oem"],
                        },
                    )
                    opp_products.append(pline)
                    all_products.append(pline)

            opp = Opportunity(
                opportunity_id=oid,
                name=opp_name,
                account_id=aid,
                account_name=aname,
                owner=owner,
                stage=stage_name,
                original_amount=orig_amt,
                original_currency=curr_choice,
                cad_amount=cad_amt,
                close_date=close_dt,
                next_step="Executive review and pricing approval" if stage_name not in ("Closed Won", "Closed Lost", "Won", "Lost") else None,
                legacy_id=f"LEGACY_{oid}",
                probability=actual_prob,
                product_extraction_status=prod_ext_status,
                products=opp_products,
                is_sample_data=True,
                raw_attributes={"sample_seed": seed, "is_synthetic": True},
            )
            memberships.append(make_team(oid, acct_def))
            raw_opportunities.append(opp)

    # Cadence rolling window (synthetic): four consecutive quarters starting at Q3 of the plan year, so the
    # window spans two calendar years. Labels are synthetic, never an IBM fiscal calendar definition.
    window = [(plan_year + (2 + i) // 4, f"Q{(2 + i) % 4 + 1}") for i in range(4)]   # [(Y,Q3), (Y,Q4), (Y+1,Q1), (Y+1,Q2)]
    rel_labels = ["NQ", "NQ+1", "NQ+2", "NQ+3"]
    q_starts = {"Q1": ("01-01", "03-31"), "Q2": ("04-01", "06-30"), "Q3": ("07-01", "09-30"), "Q4": ("10-01", "12-31")}
    periods = [
        QuarterPeriod(rel, f"{y} {q} (synthetic)", f"{y}-{q_starts[q][0]}", f"{y}-{q_starts[q][1]}", mapping_verified=False)
        for rel, (y, q) in zip(rel_labels, window)
    ]
    in_window = 0
    for idx, opp in enumerate(raw_opportunities):
        y, q = parse_close_date_quarter(opp.close_date)
        if (y, q) in window:
            off = window.index((y, q))
            opp.collection_periods = [rel_labels[off]]
            if idx % 5 == 0 and off < 3:                  # overlapping quarter collections: appears in the next period too
                opp.collection_periods.append(rel_labels[off + 1])
            in_window += 1

    # Apply each opportunity's OWN Opportunity Team (matched by opportunity record ID only)
    memberships_by_id = {m.opportunity_id: m for m in memberships}
    apply_opportunity_memberships(raw_opportunities, memberships_by_id)

    # Scenario E: Inject Duplicate and Conflicting Opportunity records in raw list
    # Duplicate 1: Exact duplicate of first opp (deduplicates cleanly)
    dup_1 = replace(raw_opportunities[0], products=[], is_sample_data=True)
    raw_opportunities.append(dup_1)

    # Duplicate 2: Conflicting CAD amount on second opp (flagged)
    base2 = raw_opportunities[1]
    dup_2 = replace(
        base2, products=[], is_sample_data=True,
        original_amount=base2.original_amount + 50000.0,
        cad_amount=(base2.cad_amount + 50000.0) if base2.cad_amount else 50000.0,
    )
    raw_opportunities.append(dup_2)

    # Duplicate 3: Conflicting Account ID on third opp (flagged)
    dup_3 = replace(raw_opportunities[2], products=[], is_sample_data=True,
                    account_id="001_ACCT_CONFLICTING", account_name="Conflicting Account Name Corp")
    raw_opportunities.append(dup_3)

    # Deduplicate opportunities
    deduped_opps, opp_conflicts = deduplicate_opportunities(raw_opportunities)
    scope = CadenceCollectionScope(
        observed_filters={"ibm_cons_market": "CAN BU", "offering_market": "Cybersecurity", "quarters": list(rel_labels)},
        periods=periods,
        collected_at=extracted_at,
        completeness_status="complete",
    )

    # 3. Target Configurations (Scenario H: manager & reps 1-3 have targets, rep 4 has missing targets)
    target_configs: Dict[str, TargetConfig] = {
        # Entire team target
        "team_entire": TargetConfig(
            entity_id="team_entire",
            target_year=plan_year,
            annual_quota=10000000.0,              # $10.0M
            annual_pipeline_target=40000000.0,    # $40.0M (4x)
            quarterly_quotas={"Q1": 2500000.0, "Q2": 2500000.0, "Q3": 2500000.0, "Q4": 2500000.0},
            quarterly_pipeline_targets={"Q1": 10000000.0, "Q2": 10000000.0, "Q3": 10000000.0, "Q4": 10000000.0},
            pipeline_coverage_multiplier=4.0,
            verified_credited_sales=None,        # Production default is unverified/None
        ),
        # Manager
        manager.employee_id: TargetConfig(
            entity_id=manager.employee_id,
            target_year=plan_year,
            annual_quota=2500000.0,               # $2.5M
            annual_pipeline_target=10000000.0,   # $10.0M
            quarterly_quotas={"Q1": 625000.0, "Q2": 625000.0, "Q3": 625000.0, "Q4": 625000.0},
            quarterly_pipeline_targets={"Q1": 2500000.0, "Q2": 2500000.0, "Q3": 2500000.0, "Q4": 2500000.0},
            pipeline_coverage_multiplier=4.0,
            verified_credited_sales=None,
        ),
        # Direct report 1
        direct_reports[0].employee_id: TargetConfig(
            entity_id=direct_reports[0].employee_id,
            target_year=plan_year,
            annual_quota=2000000.0,               # $2.0M
            annual_pipeline_target=8000000.0,    # $8.0M
            quarterly_quotas={"Q1": 500000.0, "Q2": 500000.0, "Q3": 500000.0, "Q4": 500000.0},
            quarterly_pipeline_targets={"Q1": 2000000.0, "Q2": 2000000.0, "Q3": 2000000.0, "Q4": 2000000.0},
            pipeline_coverage_multiplier=4.0,
            verified_credited_sales=None,
        ),
        # Direct report 2
        direct_reports[1].employee_id: TargetConfig(
            entity_id=direct_reports[1].employee_id,
            target_year=plan_year,
            annual_quota=2000000.0,               # $2.0M
            annual_pipeline_target=8000000.0,    # $8.0M
            quarterly_quotas={"Q1": 500000.0, "Q2": 500000.0, "Q3": 500000.0, "Q4": 500000.0},
            quarterly_pipeline_targets={"Q1": 2000000.0, "Q2": 2000000.0, "Q3": 2000000.0, "Q4": 2000000.0},
            pipeline_coverage_multiplier=4.0,
            verified_credited_sales=None,
        ),
        # Direct report 3
        direct_reports[2].employee_id: TargetConfig(
            entity_id=direct_reports[2].employee_id,
            target_year=plan_year,
            annual_quota=2000000.0,               # $2.0M
            annual_pipeline_target=None,          # Derived via multiplier!
            quarterly_quotas={"Q1": 500000.0, "Q2": 500000.0, "Q3": 500000.0, "Q4": 500000.0},
            quarterly_pipeline_targets={"Q1": None, "Q2": None, "Q3": None, "Q4": None},
            pipeline_coverage_multiplier=4.0,
            verified_credited_sales=None,
        ),
        # Direct report 4 (Scenario H: Missing targets entirely)
        direct_reports[3].employee_id: TargetConfig(
            entity_id=direct_reports[3].employee_id,
            target_year=plan_year,
            annual_quota=None,
            annual_pipeline_target=None,
            quarterly_quotas={"Q1": None, "Q2": None, "Q3": None, "Q4": None},
            quarterly_pipeline_targets={"Q1": None, "Q2": None, "Q3": None, "Q4": None},
            pipeline_coverage_multiplier=4.0,
            verified_credited_sales=None,
        ),
    }

    metadata = CollectionMetadata(
        schema_version=PAYLOAD_SCHEMA_VERSION,
        collected_at=extracted_at,
        collection_scope="synthetic_sample",
        completion_status="completed",
        diagnostics={
            "is_sample_data": True,
            "sample_seed": seed,
            "banner": "SAMPLE DATA – SYNTHETIC DATASET",
            "total_raw_opportunities": len(raw_opportunities),
            "deduplicated_opportunities": len(deduped_opps),
            "opportunity_conflicts": len(opp_conflicts),
            "account_count": len(accounts_from_opportunities(deduped_opps)),
            "opportunities_in_synthetic_cadence_window": in_window,
            "opportunities_outside_synthetic_cadence_window": len(set(o.opportunity_id for o in raw_opportunities)) - in_window,
            "note": "The synthetic sample also contains out-of-window records so annual views can be demonstrated.",
        },
        cadence_scope=scope,
    )

    return SampleDataset(
        opportunities=deduped_opps,
        products=all_products,
        opportunity_memberships=list(memberships_by_id.values()),
        metadata=metadata,
        target_configs=target_configs,
        employees=all_employees,
        manager=manager,
        direct_reports=direct_reports,
        is_sample_data=True,
    )


def generate_empty_employee_fixture() -> Tuple[List[Opportunity], Employee, TargetConfig]:
    """Generate Scenario J: An empty opportunity fixture for an employee.

    Tests that calculations handle empty views gracefully without exceptions.
    """
    empty_emp = Employee(
        employee_id="emp_empty_01",
        display_name="Empty Test User",
        role=EmployeeRole.DIRECT_REPORT,
    )
    empty_target = TargetConfig(
        entity_id="emp_empty_01",
        target_year=2027,
        annual_quota=1000000.0,
        annual_pipeline_target=4000000.0,
    )
    return [], empty_emp, empty_target


REGRESSION_ACCOUNT_ID = "001_REGR_ACCT"
REGRESSION_ACCOUNT_NAME = "Fictional Regression Account"


def generate_membership_regression_fixture() -> Tuple[Dict[str, Any], Employee, List[Employee], EmployeeMatcher]:
    """Hand-checkable schema 3.0 payload proving membership is opportunity-level, not account-level.

    ONE fictional account holds five open opportunities (CAD, plan year 2027) with different Opportunity Teams:

    | id        | amount     | Opportunity Team (verified)       | owner        |
    |-----------|-----------:|-----------------------------------|--------------|
    | 006_REG_A | 1,000,000  | Alex Alpha (A) and Blair Beta (B) | Casey Outsider |
    | 006_REG_B |   500,000  | Alex Alpha (A) only               | Blair Beta (B) - owner is NOT on the team |
    | 006_REG_C |   250,000  | Blair Beta (B) only               | Alex Alpha (A) - owner is NOT on the team |
    | 006_REG_D | 3,000,000  | no configured employee            | Alex Alpha (A) - owner is NOT on the team |
    | 006_REG_E | 2,000,000  | cannot be verified (timeout)      | Blair Beta (B) |

    Expected: A = 2 opps / 1,500,000; B = 2 / 1,250,000; Entire Team = 3 unique / 1,750,000; one associated
    account; D excluded; E unresolved and excluded from verified totals; collection completeness PARTIAL.

    Returns (payload, manager "Alex Alpha" emp_a, [direct report "Blair Beta" emp_b], matcher).
    """
    a = Employee(employee_id="emp_a", display_name="Alex Alpha", role=EmployeeRole.MANAGER)
    b = Employee(employee_id="emp_b", display_name="Blair Beta", role=EmployeeRole.DIRECT_REPORT)
    matcher = EmployeeMatcher([a, b])
    team = MEMBERSHIP_SOURCE_OPPORTUNITY_TEAM
    stamp = "2027-01-15T12:00:00Z"

    def opp(suffix: str, amount: float, owner: str, close: str) -> Dict[str, Any]:
        return {
            "opportunity_id": f"006_REG_{suffix}", "name": f"Regression Opportunity {suffix}",
            "account_id": REGRESSION_ACCOUNT_ID, "account_name": REGRESSION_ACCOUNT_NAME,
            "owner": owner, "stage": "Proposal", "original_amount": amount, "original_currency": "CAD",
            "cad_amount": amount, "close_date": close, "probability": 50.0, "is_sample_data": True,
        }

    def team_rec(suffix: str, names: List[str], status: MembershipVerificationStatus) -> Dict[str, Any]:
        return {
            "opportunity_id": f"006_REG_{suffix}", "raw_member_names": names, "matched_employee_ids": [],
            "verification_status": status.value, "extracted_at": stamp, "source": team,
        }

    V = MembershipVerificationStatus
    payload = {
        "schema_version": PAYLOAD_SCHEMA_VERSION,
        "metadata": {
            "collected_at": stamp, "collection_scope": "synthetic_regression_fixture", "completion_status": "completed",
            "diagnostics": {"is_sample_data": True, "indicator": "SAMPLE DATA"},
        },
        "opportunities": [
            opp("A", 1_000_000.0, "Casey Outsider", "2027-02-10"),
            opp("B", 500_000.0, "Blair Beta", "2027-05-20"),
            opp("C", 250_000.0, "Alex Alpha", "2027-08-01"),
            opp("D", 3_000_000.0, "Alex Alpha", "2027-09-15"),
            opp("E", 2_000_000.0, "Blair Beta", "2027-11-30"),
        ],
        "products": [],
        "opportunity_memberships": [
            team_rec("A", ["Alex Alpha", "Blair Beta", "Sam External"], V.VERIFIED_MATCHED),
            team_rec("B", ["Alex Alpha"], V.VERIFIED_MATCHED),
            team_rec("C", ["Blair Beta"], V.VERIFIED_MATCHED),
            team_rec("D", ["Casey Outsider"], V.VERIFIED_NO_MATCH),
            team_rec("E", [], V.TIMEOUT),
        ],
    }
    return payload, a, [b], matcher
