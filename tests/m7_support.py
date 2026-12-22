"""Deterministic, fictional builders shared by the M7.1 regression tests.

Everything here is synthetic: invented employees, accounts, opportunities and amounts. Nothing reads
production storage, the real employee configuration, or any network resource.
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional

from dashboard.config import parse_payload
from dashboard.membership import EmployeeMatcher
from dashboard.models import (
    Employee,
    EmployeeRole,
    MembershipVerificationStatus as MV,
    Opportunity,
    ProductLine,
)

STAMP = "2027-01-15T12:00:00Z"
TEAM = "opportunity_team"
QUARTERS = ["NQ", "NQ+1", "NQ+2", "NQ+3"]

A = Employee("emp_a", "Alex Alpha", EmployeeRole.MANAGER, aliases=["A. Alpha"])
B = Employee("emp_b", "Blair Beta", EmployeeRole.DIRECT_REPORT, aliases=["Blaire Beta"])
C = Employee("emp_c", "Chloé Dubois", EmployeeRole.DIRECT_REPORT, aliases=["Chloe Dubois"])
EMPLOYEES = [A, B, C]


def matcher() -> EmployeeMatcher:
    # EmployeeMatcher stamps `normalized_name` onto the Employee objects, so build fresh copies.
    return EmployeeMatcher([
        Employee(e.employee_id, e.display_name, e.role, list(e.aliases)) for e in EMPLOYEES
    ])


def opp_row(oid: str, amount: Any = 100_000.0, *, stage: str = "Proposal", close: Optional[str] = "2027-03-01",
            account: str = "001_ACC_1", account_name: str = "Fictional Account", currency: str = "CAD",
            cad: Any = "auto", probability: Any = "auto", periods: Optional[List[str]] = None,
            **extra: Any) -> Dict[str, Any]:
    """One schema 3.0 opportunity row. `amount=None` omits the amount field entirely."""
    row: Dict[str, Any] = {
        "opportunity_id": oid, "name": f"Deal {oid}", "account_id": account, "account_name": account_name,
        "owner": "Casey Outsider", "stage": stage, "original_currency": currency, "close_date": close,
        "collection_periods": periods if periods is not None else ["NQ"], "is_sample_data": True,
    }
    if amount is not None:
        row["original_amount"] = amount
    if cad == "auto":
        if currency == "CAD" and amount is not None:
            row["cad_amount"] = amount
    elif cad is not None:
        row["cad_amount"] = cad
    if probability == "auto":
        row["probability"] = 50.0
    elif probability is not None:
        row["probability"] = probability
    row.update(extra)
    return row


def team_row(oid: str, status: MV = MV.VERIFIED_MATCHED, names: Iterable[str] = (), ids: Iterable[str] = (),
             source: str = TEAM, **extra: Any) -> Dict[str, Any]:
    rec = {"opportunity_id": oid, "raw_member_names": list(names), "matched_employee_ids": list(ids),
           "verification_status": status.value if isinstance(status, MV) else status,
           "extracted_at": STAMP, "source": source}
    rec.update(extra)
    return rec


def product_row(oid: str, name: str, amount: float = 100_000.0, *, currency: str = "CAD", cad: Any = "auto",
                product_id: Optional[str] = None, **extra: Any) -> Dict[str, Any]:
    row: Dict[str, Any] = {"opportunity_id": oid, "product_name": name, "original_amount": amount,
                           "original_currency": currency}
    if cad == "auto":
        if currency == "CAD":
            row["cad_amount"] = amount
    elif cad is not None:
        row["cad_amount"] = cad
    if product_id:
        row["product_id"] = product_id
    row.update(extra)
    return row


def payload(opps: List[Dict[str, Any]], teams: List[Dict[str, Any]], products: Optional[List[Dict[str, Any]]] = None,
            *, scope: Optional[Dict[str, Any]] = None, schema: str = "3.0", completion: str = "completed") -> Dict[str, Any]:
    meta: Dict[str, Any] = {"collected_at": STAMP, "collection_scope": "IBM Consulting Cadence",
                            "completion_status": completion}
    if scope is not None:
        meta["cadence_scope"] = scope
    return {"schema_version": schema, "metadata": meta, "opportunities": opps,
            "opportunity_memberships": teams, "products": products or []}


def scope_block(*, market: Any = "CAN BU", offering: Any = "Cybersecurity", quarters: Any = None,
                completeness: str = "complete", periods: Any = "auto", requested: Optional[Dict[str, Any]] = None,
                **extra: Any) -> Dict[str, Any]:
    """A cadence_scope payload block. Pass None for an observed value to leave it out (= not observed)."""
    observed: Dict[str, Any] = {}
    if market is not None:
        observed["ibm_cons_market"] = market
    if offering is not None:
        observed["offering_market"] = offering
    q = QUARTERS if quarters is None else quarters
    if q != "omit":
        observed["quarters"] = q
    if periods == "auto":
        periods = [{"relative_label": p, "actual_label": None, "mapping_verified": False} for p in QUARTERS]
    block = {
        "source": "ibm_consulting_cadence",
        "requested": requested or {"ibm_cons_market": "CAN BU", "offering_market": "Cybersecurity",
                                   "relative_quarters": list(QUARTERS)},
        "observed_filters": observed, "periods": periods, "collected_at": STAMP, "completeness_status": completeness,
    }
    block.update(extra)
    return block


def parse(opps, teams, products=None, **kw):
    """parse_payload with the fictional three-employee matcher -> (opportunities, products, memberships, metadata)."""
    return parse_payload(payload(opps, teams, products, **kw), matcher())


def by_id(opps: Iterable[Opportunity]) -> Dict[str, Opportunity]:
    return {o.opportunity_id: o for o in opps}


def opportunity(oid: str, amount: Any = 100_000.0, *, stage: str = "Proposal", close: Optional[str] = "2027-03-01",
                members: Iterable[str] = (), status: MV = MV.VERIFIED_MATCHED, probability: Optional[float] = 50.0,
                currency: str = "CAD", cad: Any = "auto", products: Optional[List[ProductLine]] = None,
                extraction: str = "extracted", account: str = "001_ACC_1", **kw: Any) -> Opportunity:
    """Directly built domain Opportunity (bypasses parsing)."""
    members = list(members)
    if status == MV.VERIFIED_MATCHED and not members:
        status = MV.VERIFIED_NO_MATCH
    args: Dict[str, Any] = dict(
        opportunity_id=oid, name=f"Deal {oid}", account_id=account, account_name="Fictional Account",
        owner="Casey Outsider", stage=stage, original_amount=amount, original_currency=currency,
        close_date=close, probability=probability, matched_employee_ids=members if status.is_verified else [],
        verification_status=status, product_extraction_status=extraction, products=products or [],
        membership_source=TEAM,
    )
    if cad != "auto":
        args["cad_amount"] = cad
    args.update(kw)
    return Opportunity(**args)


def line(oid: str, name: str, amount: float = 100_000.0, *, security: Optional[bool] = None, oem: Optional[bool] = None,
         currency: str = "CAD", cad: Any = "auto", product_id: Optional[str] = None) -> ProductLine:
    attrs: Dict[str, Any] = {}
    if security is not None:
        attrs["is_security"] = security
    if oem is not None:
        attrs["is_oem"] = oem
    return ProductLine(oid, name, amount, currency, amount if (cad == "auto" and currency == "CAD") else (None if cad == "auto" else cad),
                       product_id=product_id, raw_attributes=attrs)
