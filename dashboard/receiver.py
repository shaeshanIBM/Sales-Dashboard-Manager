"""Authenticated loopback receiver and schema-3 persistence boundary."""
from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import http.server
import json
import math
import os
import re
import secrets
import tempfile
import threading
import uuid
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from dashboard import paths
from dashboard.config import (
    employee_configuration_fingerprint,
    extension_employee_config,
    load_employee_config,
    parse_payload,
)
from dashboard.models import (
    PAYLOAD_SCHEMA_VERSION,
    CadenceCollectionScope,
    MembershipVerificationStatus,
    REQUESTED_RELATIVE_QUARTERS,
    SOURCE_CADENCE,
    ScopeVerificationStatus,
)

MAX_BODY_BYTES = 5 * 1024 * 1024
MAX_OPPORTUNITIES = 5_000
MAX_MEMBERSHIPS = 5_000
MAX_PRODUCTS = 20_000
MAX_TEXT_LENGTH = 2_000
_OPPORTUNITY_ID = re.compile(r"^006[A-Za-z0-9]{12}(?:[A-Za-z0-9]{3})?$")
_ACCOUNT_ID = re.compile(r"^001[A-Za-z0-9]{12}(?:[A-Za-z0-9]{3})?$")
_CURRENCY = re.compile(r"^[A-Z]{3}$")
_EXTENSION_ORIGIN = re.compile(r"^chrome-extension://[a-p]{32}$")
_INGEST_LOCK = threading.RLock()
_PAIRING_TTL_SECONDS = 10 * 60
_PAIRING_CREDENTIAL_TTL_SECONDS = 24 * 60 * 60
_PENDING_DELIVERY: Dict[str, str] = {}
MAX_RECENT_COLLECTIONS = 50
_MAX_STATUS_REASON = 200
_FAILURE_OUTCOMES = ("rejected", "stale", "storage_unavailable")
_SUCCESS_OUTCOMES = ("stored", "duplicate")


class ReceiverValidationError(ValueError):
    """A request failed the schema-3 ingestion contract."""


class StaleSubmission(ReceiverValidationError):
    """A submission is older than the stored snapshot and must not replace it."""


def _private_directory(directory: Path) -> None:
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        directory.chmod(0o700)
    except OSError:
        pass


def _atomic_replace(path: Path, content: bytes, mode: int = 0o600) -> None:
    _private_directory(path.parent)
    fd, temp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    temp_path = Path(temp_name)
    try:
        try:
            os.fchmod(fd, mode)
        except OSError:
            pass
        with os.fdopen(fd, "wb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp_path, path)
        try:
            path.chmod(mode)
        except OSError:
            pass
        try:
            dir_fd = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(dir_fd)
            finally:
                os.close(dir_fd)
        except OSError:
            pass
    finally:
        try:
            temp_path.unlink()
        except FileNotFoundError:
            pass


def ensure_receiver_secret(secret_path: Optional[Path] = None) -> str:
    """Create or read a private, locally generated receiver secret."""
    target = secret_path or paths.receiver_secret_file()
    _private_directory(target.parent)
    with _INGEST_LOCK:
        if target.is_symlink():
            raise OSError("Receiver secret path must not be a symbolic link")
        if target.exists():
            secret = target.read_text(encoding="ascii").strip()
            if len(secret) < 40:
                raise OSError("Receiver secret file is invalid")
            try:
                target.chmod(0o600)
            except OSError:
                pass
            return secret
        secret = secrets.token_urlsafe(32)
        fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="ascii") as stream:
            stream.write(secret + "\n")
            stream.flush()
            os.fsync(stream.fileno())
        return secret


def rotate_receiver_secret(secret_path: Optional[Path] = None) -> str:
    """Revoke the previous receiver secret by atomically replacing it."""
    target = secret_path or paths.receiver_secret_file()
    secret = secrets.token_urlsafe(32)
    with _INGEST_LOCK:
        _atomic_replace(target, (secret + "\n").encode("ascii"))
    return secret


def _pairing_store() -> Dict[str, Any]:
    target = paths.receiver_pairings_file()
    if not target.exists():
        return {"pairings": [], "credentials": []}
    try:
        value = json.loads(target.read_text(encoding="utf-8"))
        if isinstance(value, dict) and isinstance(value.get("pairings"), list) and isinstance(value.get("credentials"), list):
            return value
    except (OSError, ValueError, TypeError):
        pass
    raise OSError("Pairing credential store is invalid")


def _save_pairing_store(store: Dict[str, Any]) -> None:
    _atomic_replace(paths.receiver_pairings_file(), _json_bytes(store))


def create_pairing() -> Dict[str, str]:
    """Create an explicitly initiated, short-lived pairing challenge."""
    now = dt.datetime.now(dt.timezone.utc)
    pairing_id = secrets.token_urlsafe(24)
    nonce = secrets.token_urlsafe(32)
    approval_code = secrets.token_urlsafe(18)
    record = {
        "pairing_id": pairing_id,
        "nonce_sha256": hashlib.sha256(nonce.encode("ascii")).hexdigest(),
        "approval_code_sha256": hashlib.sha256(approval_code.encode("ascii")).hexdigest(),
        "created_at": now.isoformat(),
        "expires_at": (now + dt.timedelta(seconds=_PAIRING_TTL_SECONDS)).isoformat(),
        "status": "pending",
    }
    with _INGEST_LOCK:
        store = _pairing_store()
        store["pairings"] = [item for item in store["pairings"]
                             if item.get("status") == "pending" and str(item.get("expires_at", "")) > now.isoformat()][-19:] + [record]
        _save_pairing_store(store)
    return {"pairing_id": pairing_id, "pairing_nonce": nonce, "approval_code": approval_code,
            "expires_in": str(_PAIRING_TTL_SECONDS)}


def list_pending_pairings() -> list:
    now = dt.datetime.now(dt.timezone.utc)
    with _INGEST_LOCK:
        store = _pairing_store()
        pending = []
        for item in store["pairings"]:
            try:
                expires = dt.datetime.fromisoformat(str(item.get("expires_at", "")))
            except ValueError:
                continue
            if item.get("status") == "pending" and expires > now:
                pending.append({"pairing_id": item["pairing_id"], "approval_code": "[displayed only in the dashboard pairing prompt]",
                                "expires_at": item["expires_at"]})
        return pending


def approve_pairing(pairing_id: str) -> Dict[str, str]:
    """Approve a pending pairing from the trusted dashboard and issue a revocable credential."""
    now = dt.datetime.now(dt.timezone.utc)
    credential = secrets.token_urlsafe(32)
    credential_hash = hashlib.sha256(credential.encode("ascii")).hexdigest()
    with _INGEST_LOCK:
        store = _pairing_store()
        found = None
        for item in store["pairings"]:
            if item.get("pairing_id") == pairing_id:
                try:
                    expires = dt.datetime.fromisoformat(str(item.get("expires_at", "")))
                except ValueError:
                    continue
                if item.get("status") == "pending" and expires > now:
                    found = item
                    break
        if found is None:
            raise ValueError("Pairing request is missing or expired")
        found["status"] = "approved"
        found["approved_at"] = now.isoformat()
        found["credential_sha256"] = credential_hash
        store["credentials"] = [item for item in store["credentials"] if not item.get("revoked")][-49:] + [{
            "credential_sha256": credential_hash,
            "issued_at": now.isoformat(),
            "expires_at": (now + dt.timedelta(seconds=_PAIRING_CREDENTIAL_TTL_SECONDS)).isoformat(),
            "revoked": False,
            "pairing_id": pairing_id,
        }]
        _save_pairing_store(store)
        _PENDING_DELIVERY[pairing_id] = credential
    return {"pairing_id": pairing_id, "status": "approved", "expires_in": str(_PAIRING_CREDENTIAL_TTL_SECONDS)}


def pairing_status(pairing_id: str, pairing_nonce: str) -> Dict[str, str]:
    """One-time, nonce-authenticated credential pickup for the trusted extension context."""
    nonce_hash = hashlib.sha256(pairing_nonce.encode("ascii")).hexdigest()
    with _INGEST_LOCK:
        store = _pairing_store()
        item = next((item for item in store["pairings"] if item.get("pairing_id") == pairing_id), None)
        if item is None:
            raise ValueError("Unknown pairing request")
        if not hmac.compare_digest(str(item.get("nonce_sha256", "")), nonce_hash):
            raise ValueError("Invalid pairing nonce")
        if item.get("status") == "pending":
            try:
                expires = dt.datetime.fromisoformat(str(item.get("expires_at", "")))
            except ValueError:
                expires = None
            if expires is None or expires <= dt.datetime.now(dt.timezone.utc):
                raise ValueError("Pairing request has expired")
            return {"status": "pending"}
        if item.get("status") != "approved":
            raise ValueError("Pairing request is not approved")
        credential = _PENDING_DELIVERY.pop(pairing_id, None)
        if credential is None:
            raise ValueError("Pairing credential was already consumed or is unavailable")
        item["status"] = "delivered"
        _save_pairing_store(store)
        return {"status": "approved", "credential": credential}


def revoke_pairing_credentials(pairing_id: Optional[str] = None) -> int:
    """Revoke one paired application credential or all paired credentials."""
    with _INGEST_LOCK:
        store = _pairing_store()
        revoked = 0
        now = dt.datetime.now(dt.timezone.utc).isoformat()
        for item in store["credentials"]:
            if not item.get("revoked") and (pairing_id is None or item.get("pairing_id") == pairing_id):
                item["revoked"] = True
                item["revoked_at"] = now
                revoked += 1
        _save_pairing_store(store)
        if pairing_id is None:
            _PENDING_DELIVERY.clear()
        else:
            _PENDING_DELIVERY.pop(pairing_id, None)
    return revoked


def rotate_pairing_credentials() -> int:
    """Revoke all current application pairing credentials; a new credential requires pairing again."""
    return revoke_pairing_credentials()


def pairing_summary() -> Dict[str, int]:
    """Counts of pairing records for operator diagnostics; never includes identifiers, secrets, or hashes."""
    now = dt.datetime.now(dt.timezone.utc)
    summary = {"active": 0, "expired": 0, "revoked": 0, "pending": 0}
    with _INGEST_LOCK:
        store = _pairing_store()
        for item in store["credentials"]:
            if item.get("revoked"):
                summary["revoked"] += 1
                continue
            try:
                expires = dt.datetime.fromisoformat(str(item.get("expires_at", "")))
            except ValueError:
                summary["expired"] += 1
                continue
            summary["active" if expires > now else "expired"] += 1
        summary["pending"] = len(list_pending_pairings())
    return summary


def reset_unreadable_pairing_store() -> bool:
    """Replace an unreadable pairing store with an empty one (fail-closed: every pairing is revoked).

    Returns False, without touching anything, when the store is readable.
    """
    with _INGEST_LOCK:
        try:
            _pairing_store()
            return False
        except OSError:
            pass
        _save_pairing_store({"pairings": [], "credentials": []})
        _PENDING_DELIVERY.clear()
    return True


def valid_pairing_credential(token: str) -> bool:
    if not isinstance(token, str) or not token.isascii():
        return False
    digest = hashlib.sha256(token.encode("ascii")).hexdigest()
    now = dt.datetime.now(dt.timezone.utc)
    with _INGEST_LOCK:
        store = _pairing_store()
        for item in store["credentials"]:
            if item.get("revoked"):
                continue
            try:
                expires = dt.datetime.fromisoformat(str(item.get("expires_at", "")))
            except ValueError:
                continue
            if expires > now and hmac.compare_digest(str(item.get("credential_sha256", "")), digest):
                return True
    return False


def receiver_identity() -> Dict[str, Any]:
    with _INGEST_LOCK:
        try:
            config_fingerprint = employee_configuration_fingerprint(paths.production_employees_file())
        except (FileNotFoundError, ValueError, OSError):
            config_fingerprint = None
    return {
        "status": "ready" if config_fingerprint else "employee_configuration_required",
        "receiver_id": "sales-dashboard-loopback-v1",
        "receiver_origin": "http://127.0.0.1:8502",
        "schema_version": PAYLOAD_SCHEMA_VERSION,
        "employee_configuration_fingerprint": config_fingerprint,
        "pairing_required": True,
    }


def receiver_extension_employee_config() -> Dict[str, Any]:
    package = extension_employee_config(paths.production_employees_file())
    if "targets" in package or "annual_quota" in json.dumps(package).lower():
        raise ValueError("Employee package includes unrelated confidential fields")
    return package


def _timestamp(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value or len(value) > 64:
        raise ReceiverValidationError(f"{label} is required")
    try:
        parsed = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ReceiverValidationError(f"{label} must be an ISO-8601 timestamp") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ReceiverValidationError(f"{label} must include a timezone")
    return value


def _text(value: Any, label: str, *, required: bool = False) -> str:
    if value is None and not required:
        return ""
    if not isinstance(value, str) or len(value) > MAX_TEXT_LENGTH:
        raise ReceiverValidationError(f"{label} must be text no longer than {MAX_TEXT_LENGTH} characters")
    if required and not value.strip():
        raise ReceiverValidationError(f"{label} is required")
    return value


def _finite_number(value: Any, label: str, *, optional: bool = False) -> Optional[float]:
    if value is None and optional:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ReceiverValidationError(f"{label} must be a finite number")
    try:
        number = float(value)
    except OverflowError as exc:
        raise ReceiverValidationError(f"{label} must be finite and non-negative") from exc
    if not math.isfinite(number) or number < 0:
        raise ReceiverValidationError(f"{label} must be finite and non-negative")
    return number


def _array(value: Any, label: str, maximum: int) -> list:
    if not isinstance(value, list) or len(value) > maximum:
        raise ReceiverValidationError(f"{label} must be a list with at most {maximum} records")
    return value


def _scope(payload: Dict[str, Any]) -> CadenceCollectionScope:
    metadata = payload.get("metadata")
    if not isinstance(metadata, dict):
        raise ReceiverValidationError("metadata must be an object")
    try:
        scope = CadenceCollectionScope.from_dict(metadata.get("cadence_scope"))
    except (TypeError, ValueError, AttributeError) as exc:
        raise ReceiverValidationError("Cadence collection scope is invalid") from exc
    if scope.source != SOURCE_CADENCE:
        raise ReceiverValidationError("Unsupported collection source")
    if (scope.requested_cons_market != "CAN BU"
            or scope.requested_offering_market != "Cybersecurity"
            or scope.requested_relative_quarters != list(REQUESTED_RELATIVE_QUARTERS)):
        raise ReceiverValidationError("Requested Cadence filters or quarters do not match the approved scope")
    if scope.verification_status != ScopeVerificationStatus.VERIFIED:
        raise ReceiverValidationError("Observed Cadence filters or quarters do not verify the requested scope")
    if scope.completeness_status != "complete":
        raise ReceiverValidationError("Cadence scope is incomplete")
    period_labels = [period.relative_label for period in scope.periods]
    if (len(period_labels) != len(REQUESTED_RELATIVE_QUARTERS)
            or set(period_labels) != set(REQUESTED_RELATIVE_QUARTERS)):
        raise ReceiverValidationError("All four requested Cadence period records are required")
    return scope


def validate_payload(payload: Any, matcher: Any) -> Tuple[Dict[str, Any], str]:
    """Validate schema 3.0 and return a minimized, dashboard-compatible payload."""
    if not isinstance(payload, dict) or payload.get("schema_version") != PAYLOAD_SCHEMA_VERSION:
        raise ReceiverValidationError("Only schema 3.0 payloads are accepted")
    if "account_memberships" in payload:
        raise ReceiverValidationError("Legacy account-level membership is unsupported")
    metadata = payload.get("metadata")
    if not isinstance(metadata, dict):
        raise ReceiverValidationError("metadata must be an object")
    try:
        expected_fingerprint = employee_configuration_fingerprint(paths.production_employees_file())
    except (FileNotFoundError, ValueError, OSError) as exc:
        raise ReceiverValidationError("Employee configuration is unavailable") from exc
    if not isinstance(metadata.get("employee_configuration_fingerprint"), str):
        raise ReceiverValidationError("employee_configuration_fingerprint is required")
    if not hmac.compare_digest(metadata["employee_configuration_fingerprint"], expected_fingerprint):
        raise ReceiverValidationError("Employee configuration fingerprint mismatch")
    try:
        collection_id = str(uuid.UUID(str(metadata.get("collection_id", ""))))
    except (ValueError, AttributeError, TypeError) as exc:
        raise ReceiverValidationError("A valid collection_id is required") from exc
    collected_at = _timestamp(metadata.get("collected_at"), "metadata.collected_at")
    if metadata.get("collection_scope") != "IBM Consulting Cadence":
        raise ReceiverValidationError("Unsupported collection identity")
    mode = metadata.get("source_mode")
    if mode not in ("production", "synthetic"):
        raise ReceiverValidationError("metadata.source_mode must be production or synthetic")
    if metadata.get("completion_status") != "completed":
        raise ReceiverValidationError("Partial or failed collections are not accepted as complete")
    scope = _scope(payload)

    opp_raw = _array(payload.get("opportunities"), "opportunities", MAX_OPPORTUNITIES)
    membership_raw = _array(payload.get("opportunity_memberships"), "opportunity_memberships", MAX_MEMBERSHIPS)
    product_raw = _array(payload.get("products", []), "products", MAX_PRODUCTS)

    sample_markers = []
    opportunities = []
    by_id: Dict[str, Dict[str, Any]] = {}
    signature_by_id: Dict[str, Tuple[Any, ...]] = {}
    allowed_periods = set(REQUESTED_RELATIVE_QUARTERS)
    for index, row in enumerate(opp_raw):
        if not isinstance(row, dict):
            raise ReceiverValidationError(f"opportunities[{index}] must be an object")
        oid = row.get("opportunity_id")
        if not isinstance(oid, str) or not _OPPORTUNITY_ID.fullmatch(oid):
            raise ReceiverValidationError(f"opportunities[{index}] has an invalid stable opportunity identifier")
        account_id = _text(row.get("account_id", ""), f"opportunities[{index}].account_id")
        if account_id and not _ACCOUNT_ID.fullmatch(account_id):
            raise ReceiverValidationError(f"opportunities[{index}] has an invalid account identifier")
        name = _text(row.get("name"), f"opportunities[{index}].name", required=True)
        account_name = _text(row.get("account_name", ""), f"opportunities[{index}].account_name")
        owner = _text(row.get("owner", ""), f"opportunities[{index}].owner")
        stage = _text(row.get("stage", ""), f"opportunities[{index}].stage")
        currency = row.get("original_currency")
        if not isinstance(currency, str) or not _CURRENCY.fullmatch(currency):
            raise ReceiverValidationError(f"opportunities[{index}].original_currency must be a three-letter currency code")
        original_amount = _finite_number(row.get("original_amount"), f"opportunities[{index}].original_amount")
        cad_amount = _finite_number(row.get("cad_amount"), f"opportunities[{index}].cad_amount", optional=True)
        if currency == "CAD" and cad_amount is not None and abs(cad_amount - original_amount) > 0.01:
            raise ReceiverValidationError(f"opportunities[{index}] has inconsistent CAD amounts")
        probability = row.get("probability")
        if probability is not None:
            probability = _finite_number(probability, f"opportunities[{index}].probability")
            if probability > 100:
                raise ReceiverValidationError(f"opportunities[{index}].probability must be between 0 and 100")
        close_date = row.get("close_date")
        if close_date is not None:
            if not isinstance(close_date, str):
                raise ReceiverValidationError(f"opportunities[{index}].close_date must be an ISO date")
            try:
                dt.date.fromisoformat(close_date)
            except ValueError as exc:
                raise ReceiverValidationError(f"opportunities[{index}].close_date must be an ISO date") from exc
        periods = _array(row.get("collection_periods"), f"opportunities[{index}].collection_periods", 4)
        if not periods or any(period not in allowed_periods for period in periods) or len(set(periods)) != len(periods):
            raise ReceiverValidationError(f"opportunities[{index}] has invalid collection periods")
        sample_markers.append(row.get("is_sample_data") is True)
        signature = (account_id, account_name, currency, original_amount, cad_amount, stage, close_date, probability)
        if oid in signature_by_id and signature_by_id[oid] != signature:
            raise ReceiverValidationError("Conflicting duplicate opportunity records")
        signature_by_id[oid] = signature
        clean = {
            "opportunity_id": oid, "name": name, "account_id": account_id,
            "account_name": account_name, "owner": owner, "stage": stage,
            "original_amount": original_amount, "original_currency": currency,
            "cad_amount": cad_amount, "close_date": close_date,
            "next_step": _text(row.get("next_step"), f"opportunities[{index}].next_step"),
            "legacy_id": _text(row.get("legacy_id"), f"opportunities[{index}].legacy_id"),
            "probability": probability,
            "product_extraction_status": row.get("product_extraction_status", "pending"),
            "collection_periods": list(periods),
        }
        if clean["product_extraction_status"] not in ("extracted", "empty", "pending", "failed"):
            raise ReceiverValidationError(f"opportunities[{index}] has an invalid product extraction status")
        if oid in by_id:
            for period in periods:
                if period not in by_id[oid]["collection_periods"]:
                    by_id[oid]["collection_periods"].append(period)
        else:
            by_id[oid] = clean
        opportunities.append(clean)

    if mode == "production" and any(sample_markers):
        raise ReceiverValidationError("Synthetic records cannot be written to production storage")
    if mode == "synthetic" and sample_markers and not all(sample_markers):
        raise ReceiverValidationError("A synthetic collection cannot mix marked and unmarked records")

    memberships = []
    membership_ids = set()
    allowed_status = {
        MembershipVerificationStatus.VERIFIED_MATCHED.value,
        MembershipVerificationStatus.VERIFIED_NO_MATCH.value,
        MembershipVerificationStatus.VERIFIED_EMPTY.value,
    }
    for index, record in enumerate(membership_raw):
        if not isinstance(record, dict):
            raise ReceiverValidationError(f"opportunity_memberships[{index}] must be an object")
        oid = record.get("opportunity_id")
        if oid not in by_id or oid in membership_ids:
            raise ReceiverValidationError("Membership references must uniquely match opportunity identifiers")
        membership_ids.add(oid)
        if record.get("source") != "opportunity_team":
            raise ReceiverValidationError("Only Opportunity Team membership is accepted")
        status = record.get("verification_status")
        if status not in allowed_status:
            raise ReceiverValidationError("Completed collections require verified membership statuses")
        extracted_at = _timestamp(record.get("extracted_at"), f"opportunity_memberships[{index}].extracted_at")
        names = _array(record.get("raw_member_names"), f"opportunity_memberships[{index}].raw_member_names", 100)
        if any(not isinstance(name, str) or not name.strip() or len(name) > 200 for name in names):
            raise ReceiverValidationError("Membership names must be non-empty text")
        claimed_ids = _array(record.get("matched_employee_ids"), f"opportunity_memberships[{index}].matched_employee_ids", 100)
        if any(not isinstance(employee_id, str) for employee_id in claimed_ids):
            raise ReceiverValidationError("Membership employee identifiers must be text")
        derived_ids = sorted(set(matcher.match_employee_ids(names)))
        if status == MembershipVerificationStatus.VERIFIED_MATCHED.value:
            if not derived_ids or sorted(set(claimed_ids)) != derived_ids or len(names) == 0:
                raise ReceiverValidationError("Verified membership IDs do not match configured employee names")
            if any(matcher.match_name(name) is None for name in names):
                raise ReceiverValidationError("Only configured employee names may be retained")
        elif claimed_ids or names or derived_ids:
            raise ReceiverValidationError("No-match and empty membership records cannot grant employee membership")
        evidence = record.get("verification_evidence")
        if not isinstance(evidence, dict) or evidence.get("complete") is not True:
            raise ReceiverValidationError("Verified membership requires complete extraction evidence")
        members_read = evidence.get("members_read")
        if isinstance(members_read, bool) or not isinstance(members_read, int) or members_read < 0 or members_read > 10_000:
            raise ReceiverValidationError("Membership extraction evidence has an invalid member count")
        extraction_status = evidence.get("extraction_status")
        if status == MembershipVerificationStatus.VERIFIED_MATCHED.value:
            if extraction_status != "complete_verified" or members_read < len(names):
                raise ReceiverValidationError("Matched membership lacks complete-team evidence")
        elif status == MembershipVerificationStatus.VERIFIED_NO_MATCH.value:
            if extraction_status != "complete_verified" or members_read < 1:
                raise ReceiverValidationError("No-match status lacks evidence of a non-empty team")
        elif extraction_status != "empty_verified" or members_read != 0:
            raise ReceiverValidationError("Empty status lacks empty-team evidence")
        roles_raw = record.get("member_roles", {})
        if not isinstance(roles_raw, dict):
            raise ReceiverValidationError("member_roles must be an object")
        if any(key not in derived_ids or not isinstance(value, str) or len(value) > 200 for key, value in roles_raw.items()):
            raise ReceiverValidationError("Roles may only reference configured employees")
        memberships.append({
            "opportunity_id": oid,
            "raw_member_names": list(names) if status == MembershipVerificationStatus.VERIFIED_MATCHED.value else [],
            "matched_employee_ids": derived_ids if status == MembershipVerificationStatus.VERIFIED_MATCHED.value else [],
            "verification_status": status,
            "extracted_at": extracted_at,
            "source": "opportunity_team",
            "member_roles": dict(roles_raw),
            "verification_evidence": {
                "complete": True, "members_read": members_read, "extraction_status": extraction_status,
            },
        })
    if membership_ids != set(by_id):
        raise ReceiverValidationError("Every opportunity must have one matching Opportunity Team record")

    products = []
    for index, product in enumerate(product_raw):
        if not isinstance(product, dict):
            raise ReceiverValidationError(f"products[{index}] must be an object")
        oid = product.get("opportunity_id")
        if oid not in by_id:
            raise ReceiverValidationError("Product references an unknown opportunity")
        product_name = _text(product.get("product_name"), f"products[{index}].product_name", required=True)
        product_currency = product.get("original_currency")
        if not isinstance(product_currency, str) or not _CURRENCY.fullmatch(product_currency):
            raise ReceiverValidationError(f"products[{index}].original_currency must be a three-letter currency code")
        product_amount = _finite_number(product.get("original_amount"), f"products[{index}].original_amount")
        product_cad = _finite_number(product.get("cad_amount"), f"products[{index}].cad_amount", optional=True)
        products.append({
            "opportunity_id": oid, "product_name": product_name,
            "original_amount": product_amount, "original_currency": product_currency,
            "cad_amount": product_cad, "product_id": _text(product.get("product_id"), f"products[{index}].product_id"),
        })

    clean_payload = {
        "schema_version": PAYLOAD_SCHEMA_VERSION,
        "metadata": {
            "collection_id": collection_id,
            "collected_at": collected_at,
            "collection_scope": "IBM Consulting Cadence",
            "completion_status": "completed",
            "source_mode": mode,
            "employee_configuration_fingerprint": expected_fingerprint,
            "cadence_scope": scope.to_dict(),
            "diagnostics": {"is_sample_data": mode == "synthetic"},
        },
        "opportunities": opportunities,
        "opportunity_memberships": memberships,
        "products": products,
    }
    try:
        parsed_opps, _, _, _ = parse_payload(clean_payload, matcher)
    except (TypeError, ValueError, KeyError, AttributeError) as exc:
        raise ReceiverValidationError("Schema 3.0 payload could not be parsed by dashboard models") from exc
    if len(parsed_opps) != len(by_id) or any(not opp.verification_status.is_verified for opp in parsed_opps):
        raise ReceiverValidationError("Payload does not produce fully verified dashboard opportunities")
    return clean_payload, mode


def _origin_allowlist() -> set:
    values = [value.strip() for value in os.environ.get("SALES_DASHBOARD_ALLOWED_ORIGINS", "").split(",") if value.strip()]
    if any(value == "*" or not _EXTENSION_ORIGIN.fullmatch(value) for value in values):
        raise RuntimeError("Allowed origins must be explicit Chrome extension origins")
    return set(values)


def _json_bytes(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")


def _unique_json_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON object key")
        result[key] = value
    return result


def _reject_json_constant(_value):
    raise ValueError("Non-standard JSON numeric constant")


def _parse_instant(value: Any) -> Optional[dt.datetime]:
    try:
        parsed = dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None and parsed.utcoffset() is not None else None


def _persist(payload: Dict[str, Any], mode: str) -> str:
    """Atomically replace only the selected source's snapshot and retain bounded replay metadata."""
    target = paths.synthetic_receiver_payload_file() if mode == "synthetic" else paths.production_payload_file()
    collection_id = payload["metadata"]["collection_id"]
    digest = hashlib.sha256(_json_bytes(payload)).hexdigest()
    with _INGEST_LOCK:
        recent = []
        previous_collected_at = None
        if target.exists():
            try:
                previous = json.loads(target.read_text(encoding="utf-8"))
                recent = list((previous.get("_receiver") or {}).get("recent_collections") or [])
                previous_collected_at = _parse_instant((previous.get("metadata") or {}).get("collected_at"))
            except (OSError, ValueError, AttributeError, TypeError):
                recent = []
                previous_collected_at = None
        for item in recent:
            if isinstance(item, dict) and item.get("collection_id") == collection_id:
                if item.get("sha256") == digest:
                    return "duplicate"
                raise ReceiverValidationError("Collection ID has already been used with different content")
        incoming_collected_at = _parse_instant(payload["metadata"].get("collected_at"))
        if (previous_collected_at is not None and incoming_collected_at is not None
                and incoming_collected_at < previous_collected_at):
            raise StaleSubmission("Submission is older than the stored snapshot and was not applied")
        recent.append({"collection_id": collection_id, "sha256": digest})
        recent = recent[-MAX_RECENT_COLLECTIONS:]
        stored = dict(payload)
        stored["_receiver"] = {
            "received_at": dt.datetime.now(dt.timezone.utc).isoformat(),
            "payload_sha256": digest,
            "recent_collections": recent,
        }
        _atomic_replace(target, _json_bytes(stored))
    return "stored"


def _clean_status_entry(entry: Any) -> Dict[str, Any]:
    """Keep only well-typed, bounded, non-confidential status fields."""
    clean: Dict[str, Any] = {}
    if not isinstance(entry, dict):
        return clean
    attempt = entry.get("last_attempt")
    if (isinstance(attempt, dict) and isinstance(attempt.get("at"), str)
            and attempt.get("outcome") in _FAILURE_OUTCOMES + _SUCCESS_OUTCOMES):
        clean["last_attempt"] = {
            "at": attempt["at"][:64],
            "outcome": attempt["outcome"],
            "reason": str(attempt.get("reason", ""))[:_MAX_STATUS_REASON],
        }
    success = entry.get("last_success")
    if isinstance(success, dict) and isinstance(success.get("at"), str):
        clean["last_success"] = {key: str(success.get(key, ""))[:64] for key in ("at", "collection_id", "collected_at")}
    return clean


def read_receiver_status() -> Dict[str, Dict[str, Any]]:
    """Sanitized outcome of the latest authenticated submissions; tolerant of a missing or corrupt file."""
    try:
        value = json.loads(paths.receiver_status_file().read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError, RecursionError):
        return {}
    if not isinstance(value, dict):
        return {}
    return {mode: _clean_status_entry(value.get(mode)) for mode in ("production", "synthetic")
            if _clean_status_entry(value.get(mode))}


def record_submission_outcome(mode: str, outcome: str, reason: str = "",
                              collection_id: str = "", collected_at: str = "") -> None:
    """Record the outcome of an authenticated submission. Never raises and never stores submitted content."""
    if mode not in ("production", "synthetic") or outcome not in _FAILURE_OUTCOMES + _SUCCESS_OUTCOMES:
        return
    now = dt.datetime.now(dt.timezone.utc).isoformat()
    try:
        with _INGEST_LOCK:
            current = read_receiver_status()
            entry = current.get(mode, {})
            entry["last_attempt"] = {"at": now, "outcome": outcome, "reason": reason[:_MAX_STATUS_REASON]}
            if outcome == "stored":
                entry["last_success"] = {"at": now, "collection_id": collection_id, "collected_at": collected_at}
            current[mode] = entry
            _atomic_replace(paths.receiver_status_file(), _json_bytes(current))
    except (OSError, ValueError, TypeError):
        pass


def clear_local_sales_data() -> int:
    """Remove production sales snapshots and legacy receiver exports only."""
    candidates = (
        paths.production_payload_file(),
        paths.production_payload_file().with_suffix(".csv"),
        paths.data_dir() / "products.csv",
    )
    removed = 0
    with _INGEST_LOCK:
        for path in candidates:
            try:
                path.unlink()
                removed += 1
            except FileNotFoundError:
                pass
        # Submission-outcome diagnostics describe the removed snapshot; they are not counted as sales data.
        try:
            current = read_receiver_status()
            current.pop("production", None)
            if current:
                _atomic_replace(paths.receiver_status_file(), _json_bytes(current))
            else:
                paths.receiver_status_file().unlink()
        except (OSError, FileNotFoundError):
            pass
    return removed


def create_receiver_server(host: str = "127.0.0.1", port: int = 8502) -> http.server.HTTPServer:
    """Build the documented loopback-only HTTP receiver."""
    if host != "127.0.0.1":
        raise ValueError("The sales receiver may bind only to 127.0.0.1")
    ensure_receiver_secret()
    allowed_origins = _origin_allowlist()

    class Handler(http.server.BaseHTTPRequestHandler):
        server_version = "SalesDashboardReceiver/1"
        sys_version = ""

        def setup(self):
            super().setup()
            self.connection.settimeout(5)

        def log_message(self, _format, *args):
            return

        def _respond(self, status: int, message: str, origin: Optional[str] = None) -> None:
            body = _json_bytes({"status": message})
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            if origin:
                self.send_header("Access-Control-Allow-Origin", origin)
                self.send_header("Vary", "Origin")
            self.end_headers()
            try:
                self.wfile.write(body)
            except OSError:
                pass

        def _respond_json(self, status: int, value: Dict[str, Any], origin: Optional[str] = None) -> None:
            body = _json_bytes(value)
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            if origin:
                self.send_header("Access-Control-Allow-Origin", origin)
                self.send_header("Vary", "Origin")
            self.end_headers()
            try:
                self.wfile.write(body)
            except OSError:
                pass

        def _origin(self) -> Tuple[bool, Optional[str]]:
            origins = self.headers.get_all("Origin", [])
            if len(origins) > 1:
                return False, None
            if not origins:
                return True, None
            origin = origins[0]
            return origin in allowed_origins, origin if origin in allowed_origins else None

        def _host_ok(self) -> bool:
            hosts = self.headers.get_all("Host", [])
            return len(hosts) == 1 and hosts[0] == self.server.allowed_host

        def do_OPTIONS(self):
            allowed, origin = self._origin()
            requested_method = self.headers.get("Access-Control-Request-Method", "")
            requested_headers = {header.strip().lower() for header in self.headers.get("Access-Control-Request-Headers", "").split(",") if header.strip()}
            approved_methods = (
                ("/data", "POST", {"content-type", "x-receiver-token"}),
                ("/pair/start", "POST", {"content-type"}),
                ("/pair/status", "POST", {"content-type"}),
                ("/identity", "GET", set()),
                ("/config", "GET", {"x-receiver-token"}),
            )
            match = next((entry for entry in approved_methods
                          if entry[0] == self.path and entry[1] == requested_method
                          and requested_headers.issubset(entry[2])), None)
            if (match is None or not self._host_ok() or not allowed or origin is None):
                self._respond(403, "forbidden")
                return
            self.send_response(204)
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Receiver-Token")
            self.send_header("Access-Control-Max-Age", "300")
            self.send_header("Vary", "Origin")
            self.send_header("Content-Length", "0")
            self.end_headers()

        def do_POST(self):
            allowed, origin = self._origin()
            if not self._host_ok() or not allowed:
                self._respond(403, "forbidden")
                return
            if self.path == "/pair/start":
                if origin is None:
                    self._respond(403, "forbidden")
                    return
                try:
                    pairing = create_pairing()
                except OSError:
                    self._respond(503, "receiver_unavailable", origin)
                    return
                self._respond_json(201, {"status": "pending", "pairing_id": pairing["pairing_id"],
                                        "pairing_nonce": pairing["pairing_nonce"],
                                        "approval_code": pairing["approval_code"],
                                        "expires_in": pairing["expires_in"]}, origin)
                return
            if self.path == "/pair/status":
                if origin is None:
                    self._respond(403, "forbidden")
                    return
                try:
                    length = int(self.headers.get("Content-Length", "0"))
                    if length <= 0 or length > 4096:
                        raise ValueError("Invalid pairing status request")
                    body = self.rfile.read(length)
                    data = json.loads(body.decode("utf-8"), object_pairs_hook=_unique_json_object,
                                      parse_constant=_reject_json_constant)
                    if set(data) != {"pairing_id", "pairing_nonce"}:
                        raise ValueError("Invalid pairing message")
                    result = pairing_status(str(data["pairing_id"]), str(data["pairing_nonce"]))
                    self._respond_json(200, result, origin)
                except (UnicodeDecodeError, ValueError, TypeError, RecursionError, OSError):
                    self._respond(400, "invalid_pairing_request", origin)
                return
            if self.path != "/data":
                self._respond(404, "not_found", origin)
                return
            tokens = self.headers.get_all("X-Receiver-Token", [])
            try:
                secret = ensure_receiver_secret()
            except OSError:
                self._respond(503, "receiver_unavailable", origin)
                return
            try:
                authenticated = (len(tokens) == 1 and tokens[0].isascii()
                                 and (hmac.compare_digest(tokens[0], secret) or valid_pairing_credential(tokens[0])))
            except OSError:
                # An unreadable pairing store fails closed: nothing is accepted and nothing is written.
                self._respond(503, "receiver_unavailable", origin)
                return
            if not authenticated:
                self._respond(401, "unauthorized", origin)
                return

            # From here the caller is authenticated, so the outcome is recorded as a (sanitized) refresh status.
            def fail(status: int, code: str, reason: str, outcome: str = "rejected", mode: str = "production") -> None:
                record_submission_outcome(mode, outcome, reason)
                self._respond(status, code, origin)

            content_types = self.headers.get_all("Content-Type", [])
            if len(content_types) != 1 or self.headers.get_content_type() != "application/json":
                fail(415, "unsupported_media_type", "Submission was not JSON")
                return
            charset = self.headers.get_content_charset()
            if charset and charset.lower() != "utf-8":
                fail(415, "unsupported_media_type", "Submission was not UTF-8 JSON")
                return
            if self.headers.get("Transfer-Encoding"):
                fail(411, "content_length_required", "Submission length was not declared")
                return
            lengths = self.headers.get_all("Content-Length", [])
            if len(lengths) != 1:
                fail(411, "content_length_required", "Submission length was not declared")
                return
            try:
                length = int(lengths[0])
            except ValueError:
                fail(400, "invalid_content_length", "Submission length was invalid")
                return
            if length <= 0:
                fail(400, "empty_request", "Submission was empty")
                return
            if length > MAX_BODY_BYTES:
                fail(413, "request_too_large", "Submission was too large")
                return
            body = self.rfile.read(length)
            if len(body) != length:
                fail(400, "incomplete_request", "Submission was incomplete")
                return
            try:
                data = json.loads(body.decode("utf-8"), object_pairs_hook=_unique_json_object,
                                  parse_constant=_reject_json_constant)
            except (UnicodeDecodeError, ValueError, RecursionError):
                fail(400, "invalid_json", "Submission was not valid JSON")
                return
            claimed = (data.get("metadata") or {}).get("source_mode") if isinstance(data, dict) and isinstance(data.get("metadata"), dict) else None
            claimed_mode = claimed if claimed in ("production", "synthetic") else "production"
            try:
                _manager, _reports, matcher = load_employee_config(paths.production_employees_file())
                clean_payload, mode = validate_payload(data, matcher)
            except FileNotFoundError:
                self._respond(503, "employee_configuration_required", origin)
                return
            except ReceiverValidationError as exc:
                fail(422, "payload_rejected", str(exc), mode=claimed_mode)
                return
            except (OSError, ValueError, TypeError, OverflowError, RecursionError):
                fail(422, "payload_rejected", "Submission did not satisfy the collection contract", mode=claimed_mode)
                return
            try:
                result = _persist(clean_payload, mode)
            except StaleSubmission as exc:
                fail(422, "payload_rejected", str(exc), outcome="stale", mode=mode)
                return
            except ReceiverValidationError as exc:
                fail(422, "payload_rejected", str(exc), mode=mode)
                return
            except OSError:
                fail(503, "storage_unavailable", "The local snapshot could not be written; the previous snapshot is unchanged",
                     outcome="storage_unavailable", mode=mode)
                return
            except (ValueError, TypeError, OverflowError, RecursionError):
                fail(422, "payload_rejected", "Submission did not satisfy the collection contract", mode=mode)
                return
            record_submission_outcome(mode, result, "", clean_payload["metadata"]["collection_id"],
                                      clean_payload["metadata"]["collected_at"])
            self._respond(200 if result == "duplicate" else 201, result, origin)

        def do_GET(self):
            allowed, origin = self._origin()
            if not self._host_ok() or not allowed:
                self._respond(403, "forbidden")
                return
            if self.path == "/identity":
                if origin is None:
                    self._respond(403, "forbidden")
                    return
                self._respond_json(200, receiver_identity(), origin)
                return
            if self.path == "/config":
                if origin is None:
                    self._respond(403, "forbidden")
                    return
                tokens = self.headers.get_all("X-Receiver-Token", [])
                try:
                    secret = ensure_receiver_secret()
                except OSError:
                    self._respond(503, "receiver_unavailable", origin)
                    return
                try:
                    authenticated = (len(tokens) == 1 and tokens[0].isascii()
                                     and (hmac.compare_digest(tokens[0], secret) or valid_pairing_credential(tokens[0])))
                except OSError:
                    self._respond(503, "receiver_unavailable", origin)
                    return
                if not authenticated:
                    self._respond(401, "unauthorized", origin)
                    return
                try:
                    self._respond_json(200, receiver_extension_employee_config(), origin)
                except (FileNotFoundError, ValueError, OSError):
                    self._respond(503, "employee_configuration_required", origin)
                return
            if self.path == "/data":
                self._respond(405, "method_not_allowed", origin)
                return
            self._respond(404, "not_found", origin)

        def _method_not_allowed(self):
            self._respond(405, "method_not_allowed")

        do_HEAD = _method_not_allowed
        do_PUT = _method_not_allowed
        do_PATCH = _method_not_allowed
        do_DELETE = _method_not_allowed
        do_TRACE = _method_not_allowed
        do_CONNECT = _method_not_allowed

    server = http.server.HTTPServer((host, port), Handler)
    server.allowed_host = f"{host}:{getattr(server, 'server_port', port)}"
    server.timeout = 1
    return server