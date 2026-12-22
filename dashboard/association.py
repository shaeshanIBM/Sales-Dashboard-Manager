"""Employee opportunity association, deduplication, and filtering module.

Employee association is established PER OPPORTUNITY from verified Opportunity Team membership.
It is never inherited from the account, never inferred from the opportunity owner, and never
copied from sibling opportunities of the same account. Accounts remain plain metadata used for
account-based filtering, reporting and distinct account counts.
"""
from __future__ import annotations

from typing import Dict, Iterable, List, Optional, Set, Tuple

from dashboard.models import (
    MEMBERSHIP_SOURCE_OPPORTUNITY_TEAM,
    AccountRecord,
    MembershipVerificationStatus,
    Opportunity,
    OpportunityMembership,
)

_PRESERVED_ERROR_STATUSES = (
    MembershipVerificationStatus.LEGACY_UNAVAILABLE,
    MembershipVerificationStatus.ACCESS_DENIED,
    MembershipVerificationStatus.TIMEOUT,
    MembershipVerificationStatus.PARSING_ERROR,
)


def deduplicate_opportunity_memberships(
    memberships: Iterable[OpportunityMembership],
) -> Tuple[Dict[str, OpportunityMembership], List[Dict[str, str]]]:
    """Merge membership records by opportunity record ID (and only by that ID).

    * Two verified records are merged (union of matched employees, raw names, roles).
    * A verified record wins over an unverified/error record for the same opportunity; the
      disagreement is reported as a conflict.
    * Records whose source is not the Opportunity Team are never treated as verified.
    """
    deduped: Dict[str, OpportunityMembership] = {}
    conflicts: List[Dict[str, str]] = []

    for m in memberships:
        oid = m.opportunity_id
        if not oid:
            continue
        if oid not in deduped:
            deduped[oid] = OpportunityMembership(
                opportunity_id=oid,
                raw_member_names=sorted(set(m.raw_member_names)),
                matched_employee_ids=list(m.matched_employee_ids),
                verification_status=m.verification_status,
                extracted_at=m.extracted_at,
                source=m.source,
                member_roles=dict(m.member_roles),
                account_id=m.account_id,
                account_name=m.account_name,
                diagnostics=m.diagnostics,
            )
            continue

        ex = deduped[oid]
        if ex.verification_status != m.verification_status:
            conflicts.append({
                "opportunity_id": oid,
                "type": "membership_status_conflict",
                "message": (f"Conflicting membership status for opportunity '{oid}': "
                            f"'{ex.verification_status.value}' vs '{m.verification_status.value}'"),
            })
        ex_ok = ex.source == MEMBERSHIP_SOURCE_OPPORTUNITY_TEAM and ex.verification_status.is_verified
        m_ok = m.source == MEMBERSHIP_SOURCE_OPPORTUNITY_TEAM and m.verification_status.is_verified
        if m_ok and not ex_ok:
            ex.verification_status = m.verification_status
            ex.source = m.source
            ex.matched_employee_ids = list(m.matched_employee_ids)
            ex.raw_member_names = sorted(set(m.raw_member_names))
            ex.member_roles = dict(m.member_roles)
            ex.extracted_at = m.extracted_at
            ex.diagnostics = m.diagnostics
        elif m_ok and ex_ok:
            ex.matched_employee_ids = sorted(set(ex.matched_employee_ids) | set(m.matched_employee_ids))
            ex.raw_member_names = sorted(set(ex.raw_member_names) | set(m.raw_member_names))
            ex.member_roles = {**ex.member_roles, **m.member_roles}
            if ex.matched_employee_ids:
                ex.verification_status = MembershipVerificationStatus.VERIFIED_MATCHED
    return deduped, conflicts


def apply_opportunity_memberships(
    opportunities: Iterable[Opportunity],
    memberships: Dict[str, OpportunityMembership],
) -> List[Opportunity]:
    """Apply Opportunity Team membership to opportunities, matched by opportunity record ID only.

    Rules:
    1. An opportunity is verified only through its OWN membership record from the Opportunity Team.
    2. No membership record (or a record from any other source) -> the opportunity is UNVERIFIED
       (or keeps an explicit legacy/error state) and carries no employee association.
    3. Owner, account and sibling opportunities are never consulted.
    4. Unverified/error states stay distinguishable from verified-unrelated opportunities.
    """
    out: List[Opportunity] = []
    for opp in opportunities:
        m = memberships.get(opp.opportunity_id)
        if m is not None and m.source == MEMBERSHIP_SOURCE_OPPORTUNITY_TEAM:
            opp.verification_status = m.verification_status
            opp.matched_employee_ids = list(m.matched_employee_ids) if m.verification_status.is_verified else []
            opp.membership_source = m.source
            opp.membership_extracted_at = m.extracted_at
            opp.team_roles = dict(m.member_roles) if m.verification_status.is_verified else {}
        else:
            opp.matched_employee_ids = []
            opp.membership_source = None
            opp.membership_extracted_at = None
            opp.team_roles = {}
            if opp.verification_status not in _PRESERVED_ERROR_STATUSES:
                opp.verification_status = MembershipVerificationStatus.UNVERIFIED
        out.append(opp)
    return out


def accounts_from_opportunities(opportunities: Iterable[Opportunity]) -> List[AccountRecord]:
    """Distinct account metadata (by account record ID) taken from the opportunities."""
    deduped, _ = deduplicate_accounts(
        AccountRecord(o.account_id, o.account_name) for o in opportunities if o.account_id
    )
    return list(deduped.values())


def deduplicate_accounts(
    accounts: Iterable[AccountRecord],
) -> Tuple[Dict[str, AccountRecord], List[Dict[str, str]]]:
    """Deduplicate account metadata by Salesforce account record ID (account_id).

    Preserves separate accounts even if they share identical display names. Reports a conflict
    when the same account ID is seen with different display names (first name is kept).
    """
    deduped: Dict[str, AccountRecord] = {}
    conflicts: List[Dict[str, str]] = []
    for acct in accounts:
        aid = acct.account_id
        if not aid:
            continue
        if aid not in deduped:
            deduped[aid] = AccountRecord(acct.account_id, acct.account_name)
        elif deduped[aid].account_name != acct.account_name:
            conflicts.append({
                "account_id": aid,
                "type": "account_name_conflict",
                "message": f"Account '{aid}' has conflicting names: '{deduped[aid].account_name}' vs '{acct.account_name}'",
            })
    return deduped, conflicts


def deduplicate_opportunities(
    opportunities: Iterable[Opportunity],
) -> Tuple[List[Opportunity], List[Dict[str, str]]]:
    """Deduplicate opportunity records by stable Salesforce opportunity record ID (opportunity_id).

    Does NOT deduplicate by opportunity name or account name.
    Preserves valid many-to-many employee associations (union of verified members).
    Merges the Cadence collection periods an opportunity appeared under.
    Detects and flags conflicting amounts or account IDs across duplicate records.

    Returns:
        (deduplicated_opportunities_list, conflicts_list)
    """
    deduped_map: Dict[str, Opportunity] = {}
    conflicts: List[Dict[str, str]] = []

    for opp in opportunities:
        oid = opp.opportunity_id
        if not oid:
            continue

        if oid not in deduped_map:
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
                matched_employee_ids=sorted(set(opp.matched_employee_ids)),
                verification_status=opp.verification_status,
                product_extraction_status=opp.product_extraction_status,
                products=list(opp.products),
                conflicts=list(opp.conflicts),
                is_sample_data=opp.is_sample_data,
                raw_attributes=dict(opp.raw_attributes),
                membership_source=opp.membership_source,
                membership_extracted_at=opp.membership_extracted_at,
                team_roles=dict(opp.team_roles),
                collection_periods=list(opp.collection_periods),
            )
        else:
            existing = deduped_map[oid]

            if existing.account_id != opp.account_id:
                msg = (
                    f"Conflicting account ID for opportunity '{oid}': "
                    f"'{existing.account_id}' vs '{opp.account_id}'"
                )
                conflicts.append({"opportunity_id": oid, "type": "account_conflict", "message": msg})
                existing.conflicts.append(msg)

            if (existing.cad_amount is None) != (opp.cad_amount is None) or (
                    existing.cad_amount is not None and abs(existing.cad_amount - opp.cad_amount) > 0.01):
                def _shown(value):
                    return "unavailable" if value is None else f"${value}"
                msg = (
                    f"Conflicting CAD amount for opportunity '{oid}': "
                    f"{_shown(existing.cad_amount)} vs {_shown(opp.cad_amount)}"
                )
                conflicts.append({"opportunity_id": oid, "type": "amount_conflict", "message": msg})
                existing.conflicts.append(msg)

            # Union matched employee IDs (preserve many-to-many associations)
            existing.matched_employee_ids = sorted(set(existing.matched_employee_ids) | set(opp.matched_employee_ids))
            existing.team_roles = {**existing.team_roles, **opp.team_roles}

            # Union of the Cadence periods this opportunity was collected under
            for label in opp.collection_periods:
                if label not in existing.collection_periods:
                    existing.collection_periods.append(label)

            existing_prod_names = {p.product_name for p in existing.products}
            for p in opp.products:
                if p.product_name not in existing_prod_names:
                    existing.products.append(p)
                    existing_prod_names.add(p.product_name)

            # A verified Opportunity Team record is adopted over an unverified one
            if opp.verification_status == MembershipVerificationStatus.VERIFIED_MATCHED:
                existing.verification_status = MembershipVerificationStatus.VERIFIED_MATCHED
                existing.membership_source = opp.membership_source or existing.membership_source
                existing.membership_extracted_at = opp.membership_extracted_at or existing.membership_extracted_at
            elif opp.verification_status.is_verified and not existing.verification_status.is_verified:
                existing.verification_status = opp.verification_status
                existing.membership_source = opp.membership_source
                existing.membership_extracted_at = opp.membership_extracted_at

    for opp in deduped_map.values():
        opp.collection_periods = sorted(opp.collection_periods, key=_period_sort_key)
    return list(deduped_map.values()), conflicts


def _period_sort_key(label: str) -> Tuple[int, str]:
    if label == "NQ":
        return (0, label)
    if label.startswith("NQ+") and label[3:].isdigit():
        return (int(label[3:]), label)
    return (99, label)


def is_verified_member(opp: Opportunity, employee_id: str) -> bool:
    """True only when `employee_id` is a verified member of THIS opportunity's Opportunity Team."""
    return (
        opp.verification_status == MembershipVerificationStatus.VERIFIED_MATCHED
        and opp.membership_source in (None, MEMBERSHIP_SOURCE_OPPORTUNITY_TEAM)
        and employee_id in opp.matched_employee_ids
    )


def filter_by_employee(
    opportunities: Iterable[Opportunity],
    employee_id: str,
) -> List[Opportunity]:
    """Opportunities where the employee is a verified member of the specific Opportunity Team.

    Opportunity owner, account ownership and sibling opportunities never grant inclusion.
    """
    if not employee_id:
        return []
    return [opp for opp in opportunities if is_verified_member(opp, employee_id)]


def filter_entire_team(
    opportunities: Iterable[Opportunity],
    employee_ids: Optional[Iterable[str]] = None,
) -> List[Opportunity]:
    """Deduplicated union of opportunities whose verified Opportunity Team has at least one configured employee.

    Returns each unique opportunity record (by opportunity_id) exactly once, so amounts are never
    multiplied when several employees are members.
    """
    emp_set = set(employee_ids) if employee_ids is not None else None
    seen_ids: Set[str] = set()
    result: List[Opportunity] = []

    for opp in opportunities:
        if opp.verification_status != MembershipVerificationStatus.VERIFIED_MATCHED:
            continue
        if opp.membership_source not in (None, MEMBERSHIP_SOURCE_OPPORTUNITY_TEAM):
            continue
        if not opp.matched_employee_ids:
            continue
        if emp_set is not None and not any(eid in emp_set for eid in opp.matched_employee_ids):
            continue
        if opp.opportunity_id not in seen_ids:
            seen_ids.add(opp.opportunity_id)
            result.append(opp)

    return result
