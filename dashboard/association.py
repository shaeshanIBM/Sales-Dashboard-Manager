"""Employee opportunity association, deduplication, and filtering module.

Associates opportunities with employees based on verified Account Team membership,
deduplicates opportunity and account records by Salesforce record IDs,
detects conflicts, and filters opportunities for individual and team views.
"""
from __future__ import annotations

from typing import Dict, Iterable, List, Optional, Set, Tuple

from dashboard.models import AccountMembership, MembershipVerificationStatus, Opportunity, ProductLine


def associate_opportunities(
    opportunities: Iterable[Opportunity],
    account_memberships: Dict[str, AccountMembership],
) -> List[Opportunity]:
    """Associate opportunities with Account Team memberships by account record ID.

    Rules:
    1. Each opportunity belongs to one Salesforce account (by account_id).
    2. An opportunity inherits the verified matching employee IDs from its account.
    3. Opportunity ownership alone does not establish inclusion.
    4. Unverified accounts retain their unverified/error status so they are distinguishable
       from verified accounts with no matching employees.
    """
    associated: List[Opportunity] = []

    for opp in opportunities:
        acct_id = opp.account_id
        if acct_id in account_memberships:
            membership = account_memberships[acct_id]
            opp.matched_employee_ids = sorted(list(set(membership.matched_employee_ids)))
            opp.verification_status = membership.verification_status
        else:
            # If no membership record exists for this account, mark as unverified
            # (unless it already had a legacy or specific status)
            if opp.verification_status == MembershipVerificationStatus.VERIFIED_MATCHED:
                # If it had no membership object, cannot be verified matched
                opp.verification_status = MembershipVerificationStatus.UNVERIFIED
                opp.matched_employee_ids = []
            elif opp.verification_status not in (
                MembershipVerificationStatus.LEGACY_UNAVAILABLE,
                MembershipVerificationStatus.ACCESS_DENIED,
                MembershipVerificationStatus.TIMEOUT,
                MembershipVerificationStatus.PARSING_ERROR,
            ):
                opp.verification_status = MembershipVerificationStatus.UNVERIFIED
                opp.matched_employee_ids = []
        associated.append(opp)

    return associated


def deduplicate_accounts(
    accounts: Iterable[AccountMembership],
) -> Tuple[Dict[str, AccountMembership], List[Dict[str, str]]]:
    """Deduplicate account membership records by Salesforce account record ID (account_id).

    Preserves separate accounts even if they share identical display names.
    Merges matching employee IDs and checks for verification status conflicts.

    Returns:
        (deduplicated_accounts_dict, conflicts_list)
    """
    deduped: Dict[str, AccountMembership] = {}
    conflicts: List[Dict[str, str]] = []

    for acct in accounts:
        aid = acct.account_id
        if not aid:
            continue
        if aid not in deduped:
            # Create a shallow copy with a new set/list of matched employees
            deduped[aid] = AccountMembership(
                account_id=acct.account_id,
                account_name=acct.account_name,
                raw_member_names=list(set(acct.raw_member_names)),
                matched_employee_ids=sorted(list(set(acct.matched_employee_ids))),
                verification_status=acct.verification_status,
                extracted_at=acct.extracted_at,
                diagnostics=acct.diagnostics,
            )
        else:
            existing = deduped[aid]
            # Merge matched employee IDs
            merged_emp_ids = sorted(list(set(existing.matched_employee_ids) | set(acct.matched_employee_ids)))
            existing.matched_employee_ids = merged_emp_ids

            # Merge raw member names
            merged_raw = sorted(list(set(existing.raw_member_names) | set(acct.raw_member_names)))
            existing.raw_member_names = merged_raw

            # Check status conflicts
            if existing.verification_status != acct.verification_status:
                conflict_msg = (
                    f"Conflicting verification status for account '{aid}' ('{acct.account_name}'): "
                    f"'{existing.verification_status}' vs '{acct.verification_status}'"
                )
                conflicts.append({"account_id": aid, "type": "status_conflict", "message": conflict_msg})
                # If one is VERIFIED_MATCHED, prioritize it
                if acct.verification_status == MembershipVerificationStatus.VERIFIED_MATCHED:
                    existing.verification_status = MembershipVerificationStatus.VERIFIED_MATCHED

    return deduped, conflicts


def deduplicate_opportunities(
    opportunities: Iterable[Opportunity],
) -> Tuple[List[Opportunity], List[Dict[str, str]]]:
    """Deduplicate opportunity records by stable Salesforce opportunity record ID (opportunity_id).

    Does NOT deduplicate by opportunity name or account name.
    Preserves valid many-to-many employee associations.
    Detects and flags conflicting amounts or account IDs across duplicate records.

    Returns:
        (deduplicated_opportunities_list, conflicts_list)
    """
    deduped_map: Dict[str, Opportunity] = {}
    conflicts: List[Dict[str, str]] = []

    for opp in opportunities:
        oid = opp.opportunity_id
        if not oid:
            # Records without an opportunity_id cannot be safely deduplicated by ID, keep as-is
            continue

        if oid not in deduped_map:
            # Create a clone
            deduped_map[oid] = Opportunity(
                opportunity_id=opp.opportunity_id,
                name=opp.name,
                account_id=opp.account_id,
                account_name=opp.account_name,
                owner=opp.owner,
                stage=opp.stage,
                original_amount=opp.original_amount,
                original_currency=opp.original_currency,
                cad_amount=opp.cad_amount,
                close_date=opp.close_date,
                next_step=opp.next_step,
                legacy_id=opp.legacy_id,
                probability=opp.probability,
                matched_employee_ids=sorted(list(set(opp.matched_employee_ids))),
                verification_status=opp.verification_status,
                product_extraction_status=opp.product_extraction_status,
                products=list(opp.products),
                conflicts=list(opp.conflicts),
                is_sample_data=opp.is_sample_data,
                raw_attributes=dict(opp.raw_attributes),
            )
        else:
            existing = deduped_map[oid]

            # Detect conflicting account ID
            if existing.account_id != opp.account_id:
                msg = (
                    f"Conflicting account ID for opportunity '{oid}': "
                    f"'{existing.account_id}' vs '{opp.account_id}'"
                )
                conflicts.append({"opportunity_id": oid, "type": "account_conflict", "message": msg})
                existing.conflicts.append(msg)

            # Detect conflicting amount
            if abs((existing.cad_amount or 0.0) - (opp.cad_amount or 0.0)) > 0.01:
                msg = (
                    f"Conflicting CAD amount for opportunity '{oid}': "
                    f"${existing.cad_amount} vs ${opp.cad_amount}"
                )
                conflicts.append({"opportunity_id": oid, "type": "amount_conflict", "message": msg})
                existing.conflicts.append(msg)

            # Union matched employee IDs (preserve many-to-many associations)
            merged_emps = sorted(list(set(existing.matched_employee_ids) | set(opp.matched_employee_ids)))
            existing.matched_employee_ids = merged_emps

            # Merge products if new products exist
            existing_prod_names = {p.product_name for p in existing.products}
            for p in opp.products:
                if p.product_name not in existing_prod_names:
                    existing.products.append(p)
                    existing_prod_names.add(p.product_name)

            # If the duplicate has verified status, adopt it
            if opp.verification_status == MembershipVerificationStatus.VERIFIED_MATCHED:
                existing.verification_status = MembershipVerificationStatus.VERIFIED_MATCHED

    return list(deduped_map.values()), conflicts


def filter_by_employee(
    opportunities: Iterable[Opportunity],
    employee_id: str,
) -> List[Opportunity]:
    """Filter opportunities associated with a specific employee through verified Account Team membership.

    Only opportunities where the employee is in `matched_employee_ids` AND
    `verification_status == VERIFIED_MATCHED` are included.
    """
    if not employee_id:
        return []

    return [
        opp
        for opp in opportunities
        if opp.verification_status == MembershipVerificationStatus.VERIFIED_MATCHED
        and employee_id in opp.matched_employee_ids
    ]


def filter_entire_team(
    opportunities: Iterable[Opportunity],
    employee_ids: Optional[Iterable[str]] = None,
) -> List[Opportunity]:
    """Filter the unique union of opportunities associated with any configured team employee.

    Returns each unique opportunity record (by opportunity_id) exactly once,
    avoiding double-counting opportunities associated with multiple team members.
    """
    emp_set = set(employee_ids) if employee_ids is not None else None
    seen_ids: Set[str] = set()
    result: List[Opportunity] = []

    for opp in opportunities:
        if opp.verification_status != MembershipVerificationStatus.VERIFIED_MATCHED:
            continue
        if not opp.matched_employee_ids:
            continue

        # Check if opportunity matches any of the target employee IDs
        if emp_set is not None:
            if not any(eid in emp_set for eid in opp.matched_employee_ids):
                continue

        if opp.opportunity_id not in seen_ids:
            seen_ids.add(opp.opportunity_id)
            result.append(opp)

    return result
