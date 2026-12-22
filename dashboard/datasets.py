"""Dashboard data sources.

Exactly two operational data sources exist:

* ``sample``      - the deterministic Milestone 3 synthetic dataset (always labelled SAMPLE DATA).
* ``production``  - the payload posted by the browser extension to the local receiver,
                    plus the local (gitignored) employee and target configuration.

The two are completely isolated: different classification files, different target files,
and production mode never falls back to synthetic data.

Production payload handling is intentionally conservative. Employee membership is only ever taken
from verified OPPORTUNITY TEAM records (payload schema 3.0). A legacy payload (v1, or the account-level
v2) carries no verified Opportunity Team membership, so none of its opportunities are assigned to any
employee until fresh opportunity-level verification arrives.
"""
from __future__ import annotations

import hashlib
import json
import threading
import weakref
from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from typing import Any, Callable, Dict, Hashable, List, Optional, Tuple

from dashboard import paths
from dashboard.association import accounts_from_opportunities, filter_entire_team
from dashboard.classification import (
    Classification,
    apply_classification,
    classification_from_catalog,
    load_classification,
)
from dashboard.config import (
    employee_configuration_fingerprint,
    load_employee_config,
    load_target_config,
    parse_payload,
)
from dashboard.membership import EmployeeMatcher
from dashboard.metrics import parse_close_date_quarter
from dashboard.models import (
    PAYLOAD_SCHEMA_VERSION,
    AccountRecord,
    CollectionMetadata,
    Employee,
    MembershipVerificationStatus,
    Opportunity,
    OpportunityMembership,
    TargetConfig,
)
from dashboard.receiver import read_receiver_status
from dashboard.sample_data import SYNTHETIC_PRODUCT_CATALOG, SampleDataset, generate_sample_data

DEFAULT_PLAN_YEAR = 2027
# A stored snapshot older than this is still shown (it is the last valid data) but is labelled as no longer current.
STALE_AFTER_HOURS = 24
TEAM_ENTITY_ID = "team_entire"

SOURCE_SAMPLE = "sample"
SOURCE_PRODUCTION = "production"

# Dataset status codes
STATUS_OK = "ok"
STATUS_NO_DATA = "no_data"                          # production: nothing received yet
STATUS_SETUP_REQUIRED = "setup_required"            # production: local employee config missing/invalid
STATUS_MEMBERSHIP_UNAVAILABLE = "membership_unavailable"  # production: legacy payload, no Opportunity Team data
STATUS_ERROR = "error"                              # production: payload unreadable


class DerivedValues:
    """Memo store for values derived from ONE cached dataset (comparison table, annual metrics, quality report, ...).

    It belongs to exactly one `DashboardDataset` object (checked through a weak reference, so a `dataclasses.replace`
    copy or any other object can never read it) and is discarded with that object: a new snapshot, new targets, a new
    classification, a new employee configuration or a new plan year is a different cached dataset with an empty store.
    Entries are additionally keyed by a state token of the dataset's replaceable fields.
    """

    def __init__(self, owner: "DashboardDataset") -> None:
        self._owner = weakref.ref(owner)
        self._values: Dict[Hashable, Any] = {}
        self.hits = 0
        self.misses = 0

    def owns(self, ds: "DashboardDataset") -> bool:
        return self._owner() is ds

    def get(self, ds: "DashboardDataset", name: Hashable, factory: Callable[[], Any]) -> Any:
        if not self.owns(ds):
            return factory()
        key = (dataset_state_token(ds), name)
        try:
            value = self._values[key]
        except KeyError:
            self.misses += 1
            value = self._values[key] = factory()
        else:
            self.hits += 1
        return value


def dataset_state_token(ds: "DashboardDataset") -> Tuple[Any, ...]:
    """Identity of everything a derived value reads, so replacing any field of a cached dataset bypasses stale values."""
    return (ds.source, ds.status, ds.plan_year, id(ds.opportunities), len(ds.opportunities), id(ds.employees), len(ds.employees),
            id(ds.target_configs), id(ds.classification), id(ds.metadata))


@dataclass
class DashboardDataset:
    source: str
    status: str
    status_message: str = ""
    is_sample: bool = False
    employees: List[Employee] = field(default_factory=list)  # manager first
    opportunities: List[Opportunity] = field(default_factory=list)  # classification applied, deduplicated
    opportunity_memberships: List[OpportunityMembership] = field(default_factory=list)
    metadata: CollectionMetadata = field(default_factory=CollectionMetadata)
    classification: Classification = field(default_factory=Classification)
    target_configs: Dict[str, TargetConfig] = field(default_factory=dict)  # for `plan_year` only
    plan_year: int = DEFAULT_PLAN_YEAR
    legacy_opportunity_count: int = 0
    collected_at: Optional[str] = None
    # Reasons the stored snapshot is no longer current (empty when current). Never blocks display of the snapshot.
    stale_reasons: List[str] = field(default_factory=list)
    # Latest authenticated submission that failed after the stored snapshot was accepted, if any:
    # {"at", "outcome", "reason"}. The stored snapshot remains the last successful collection.
    last_refresh_failure: Optional[Dict[str, str]] = None
    # Set only by `load_dataset_cached`: a content digest of every input of this dataset, and its derived-value memo.
    # Both stay None for datasets built by `load_dataset` (and for any copy), which then never use a memo.
    content_key: Optional[str] = field(default=None, repr=False, compare=False)
    derived: Optional[DerivedValues] = field(default=None, repr=False, compare=False)

    @property
    def is_cached(self) -> bool:
        """True only for the very object `load_dataset_cached` returned (never for a copy made with `replace`)."""
        return self.derived is not None and self.derived.owns(self)

    def derive(self, name: Hashable, factory: Callable[[], Any]) -> Any:
        """Compute `factory()`, memoised for the lifetime of this dataset when it came from the cache."""
        return factory() if self.derived is None else self.derived.get(self, name, factory)

    @property
    def manager(self) -> Optional[Employee]:
        return self.employees[0] if self.employees else None

    @property
    def employee_ids(self) -> List[str]:
        return [e.employee_id for e in self.employees]

    @property
    def classification_path(self):
        return paths.sample_classification_file() if self.is_sample else paths.production_classification_file()

    @property
    def targets_path(self):
        return paths.sample_targets_file() if self.is_sample else paths.production_targets_file()

    @property
    def has_employees(self) -> bool:
        return bool(self.employees)

    @property
    def has_opportunity_data(self) -> bool:
        return self.status in (STATUS_OK, STATUS_MEMBERSHIP_UNAVAILABLE) and bool(self.opportunities)

    def known_years(self) -> List[int]:
        years = {DEFAULT_PLAN_YEAR, self.plan_year}
        for o in self.opportunities:
            y, _ = parse_close_date_quarter(o.close_date)
            if y:
                years.add(y)
        return sorted(years)

    @property
    def accounts(self) -> List[AccountRecord]:
        """Distinct account metadata (id + name). Used for filtering and counts, never for membership."""
        return accounts_from_opportunities(self.opportunities)

    def team_scope(self) -> List[Opportunity]:
        return filter_entire_team(self.opportunities, self.employee_ids)


@lru_cache(maxsize=1)
def _baseline_sample() -> SampleDataset:
    # Seed and plan year are fixed so sample mode always restores the same baseline.
    return generate_sample_data(seed=42, plan_year=DEFAULT_PLAN_YEAR)


def sample_baseline_classification() -> Classification:
    return classification_from_catalog(SYNTHETIC_PRODUCT_CATALOG)


def _load_year_targets(path, year: int) -> Dict[str, TargetConfig]:
    if not path.exists():
        return {}
    try:
        return load_target_config(path, year=year)
    except (ValueError, OSError):
        return {}


def targets_for_year(is_sample: bool, year: int) -> Dict[str, TargetConfig]:
    """Effective targets for one year. Sample and production use different files."""
    if is_sample:
        saved = _load_year_targets(paths.sample_targets_file(), year)
        if saved:
            return saved
        if year == DEFAULT_PLAN_YEAR and not paths.sample_targets_file().exists():
            return {k: v for k, v in _baseline_sample().target_configs.items() if v.target_year == year}
        return {}
    return _load_year_targets(paths.production_targets_file(), year)


def load_sample_dataset(plan_year: int = DEFAULT_PLAN_YEAR) -> DashboardDataset:
    base = _baseline_sample()

    cls_path = paths.sample_classification_file()
    cls = load_classification(cls_path) if cls_path.exists() else sample_baseline_classification()

    targets = targets_for_year(True, plan_year)

    return DashboardDataset(
        source=SOURCE_SAMPLE,
        status=STATUS_OK,
        is_sample=True,
        employees=list(base.employees),
        opportunities=apply_classification(base.opportunities, cls),
        opportunity_memberships=list(base.opportunity_memberships),
        metadata=base.metadata,
        classification=cls,
        target_configs=targets,
        plan_year=plan_year,
        collected_at=base.metadata.collected_at,
    )


def _last_refresh_failure() -> Optional[Dict[str, str]]:
    attempt = read_receiver_status().get("production", {}).get("last_attempt")
    if attempt and attempt.get("outcome") in ("rejected", "stale", "storage_unavailable"):
        return dict(attempt)
    return None


def _stale_reasons(payload: Dict, collected_at: Optional[str], now: Optional[datetime] = None) -> List[str]:
    """Why a stored production snapshot is no longer current (age and employee-configuration drift)."""
    reasons: List[str] = []
    now = now or datetime.now(timezone.utc)
    try:
        collected = datetime.fromisoformat(str(collected_at).replace("Z", "+00:00"))
        if collected.tzinfo is not None and now - collected > timedelta(hours=STALE_AFTER_HOURS):
            reasons.append(f"The snapshot was collected more than {STALE_AFTER_HOURS} hours ago.")
    except ValueError:
        reasons.append("The snapshot has no valid collection timestamp, so its age cannot be verified.")
    stored = (payload.get("metadata") or {}).get("employee_configuration_fingerprint") if isinstance(payload, dict) else None
    if isinstance(stored, str):
        try:
            if stored != employee_configuration_fingerprint(paths.production_employees_file()):
                reasons.append("The employee configuration has changed since this snapshot was collected.")
        except (ValueError, OSError):
            pass
    return reasons


def load_production_dataset(plan_year: int = DEFAULT_PLAN_YEAR) -> DashboardDataset:
    return _load_production(plan_year)[0]


def _load_production(plan_year: int) -> Tuple[DashboardDataset, Optional[Dict]]:
    """Build the production dataset. The second value is the decoded payload when one was parsed (else None)."""
    ds = DashboardDataset(source=SOURCE_PRODUCTION, status=STATUS_NO_DATA, plan_year=plan_year)
    ds.last_refresh_failure = _last_refresh_failure()

    # 1. Local employee configuration (never falls back to the committed fictional example).
    emp_path = paths.production_employees_file()
    matcher: Optional[EmployeeMatcher] = None
    if not emp_path.exists():
        ds.status = STATUS_SETUP_REQUIRED
        ds.status_message = (
            "Local employee configuration not found. Copy config/employees.example.json to "
            "config/employees.json and enter your manager and direct-report names."
        )
        return ds, None
    try:
        manager, direct_reports, matcher = load_employee_config(emp_path)
    except ValueError as exc:
        ds.status = STATUS_SETUP_REQUIRED
        ds.status_message = f"Local employee configuration is invalid: {exc}"
        return ds, None
    except OSError:
        # Operating-system error text can contain file paths, so it is replaced by a generic message.
        ds.status = STATUS_SETUP_REQUIRED
        ds.status_message = "Local employee configuration could not be read. Check that config/employees.json exists and is readable."
        return ds, None
    ds.employees = [manager] + list(direct_reports)

    # 2. Local targets and classification (production files only).
    ds.target_configs = targets_for_year(False, plan_year)
    ds.classification = load_classification(paths.production_classification_file())

    # 3. Received payload.
    payload_path = paths.production_payload_file()
    if not payload_path.exists():
        ds.status = STATUS_NO_DATA
        ds.status_message = "Waiting for browser extension data."
        return ds, None
    try:
        payload = json.loads(payload_path.read_text(encoding="utf-8"))
        opps, _products, memberships, metadata = parse_payload(payload, matcher)
    except (ValueError, OSError, AttributeError, TypeError, KeyError, RecursionError):
        # Deliberately generic: exception text could echo stored content or local paths.
        ds.status = STATUS_ERROR
        ds.status_message = (
            "The stored snapshot could not be read. The file has not been modified or replaced, and no sample "
            "data is substituted. Submit a new complete collection to recover."
        )
        return ds, None

    ds.metadata = metadata
    ds.opportunity_memberships = memberships
    ds.opportunities = apply_classification(opps, ds.classification)
    ds.collected_at = metadata.collected_at or datetime.fromtimestamp(payload_path.stat().st_mtime).strftime("%Y-%m-%d %H:%M")
    ds.stale_reasons = _stale_reasons(payload, metadata.collected_at)

    legacy = [o for o in opps if o.verification_status == MembershipVerificationStatus.LEGACY_UNAVAILABLE]
    ds.legacy_opportunity_count = len(legacy)
    if metadata.schema_version != PAYLOAD_SCHEMA_VERSION or (opps and len(legacy) == len(opps)):
        ds.status = STATUS_MEMBERSHIP_UNAVAILABLE
        ds.status_message = (
            f"The received data is a legacy payload (schema {metadata.schema_version}) without verified "
            "Opportunity Team membership. Account-level membership is not accepted as opportunity-level "
            "membership, so no opportunities have been assigned to any employee. A fresh collection that "
            "verifies each opportunity's Opportunity Team is required."
        )
    else:
        ds.status = STATUS_OK
    return ds, payload


def load_dataset(source: str, plan_year: int = DEFAULT_PLAN_YEAR) -> DashboardDataset:
    if source == SOURCE_SAMPLE:
        return load_sample_dataset(plan_year)
    if source == SOURCE_PRODUCTION:
        return load_production_dataset(plan_year)
    raise ValueError(f"Unsupported data source: {source!r}")


# --------------------------------------------------------------------------- content-keyed dataset cache
# Reloading and re-parsing the stored snapshot on every Streamlit rerun (each employee toggle, filter change or
# sort) is the largest per-interaction cost for a large snapshot. `load_dataset_cached` keeps the most recent
# production datasets, keyed by a digest of the CONTENT of every file the dataset is built from, so any change to the
# snapshot, the employee configuration, the targets or the product classification (or a different plan year) is a
# different key and loads fresh. Nothing is keyed by time or by modification time alone.
_CACHE_MAX_ENTRIES = 3
_cache_lock = threading.Lock()
_cache: "OrderedDict[str, Tuple[DashboardDataset, Optional[Dict]]]" = OrderedDict()
cache_stats = {"hits": 0, "misses": 0, "uncacheable": 0}


def clear_dataset_cache() -> None:
    with _cache_lock:
        _cache.clear()
        cache_stats.update(hits=0, misses=0, uncacheable=0)


def _production_content_key(plan_year: int) -> Optional[str]:
    """Digest of the content of every production input file, or None when one cannot be read (then nothing is cached)."""
    digest = hashlib.sha256()
    digest.update(f"production|{plan_year}|".encode("utf-8"))
    for path in (paths.production_employees_file(), paths.production_payload_file(),
                 paths.production_classification_file(), paths.production_targets_file()):
        digest.update(f"|{path}|".encode("utf-8"))
        try:
            data = path.read_bytes()
            # The payload's modification time is displayed when the snapshot carries no collection timestamp.
            mtime = path.stat().st_mtime_ns if path == paths.production_payload_file() else 0
        except FileNotFoundError:
            digest.update(b"missing")
            continue
        except OSError:
            return None
        digest.update(f"{len(data)}|{mtime}|".encode("utf-8"))
        digest.update(data)
    return digest.hexdigest()


def load_dataset_cached(source: str, plan_year: int = DEFAULT_PLAN_YEAR) -> DashboardDataset:
    """`load_dataset` with reuse of an unchanged production snapshot.

    The returned production dataset is shared between callers and must be treated as read-only. Time-dependent
    information (the latest failed refresh and the stale-snapshot reasons) is recomputed on every call. Sample data is
    small, deterministic and file-overridable, so it is always built fresh and is never mixed with production entries.
    """
    if source != SOURCE_PRODUCTION:
        return load_dataset(source, plan_year)
    key = _production_content_key(plan_year)
    if key is None:
        cache_stats["uncacheable"] += 1
        return load_production_dataset(plan_year)
    with _cache_lock:
        entry = _cache.get(key)
        if entry is not None:
            _cache.move_to_end(key)
    if entry is None:
        cache_stats["misses"] += 1
        ds, payload = _load_production(plan_year)
        if _production_content_key(plan_year) != key:       # an input changed while loading: do not cache a mixed view
            return ds
        ds.content_key = key
        ds.derived = DerivedValues(ds)
        # Keep only what the time-dependent stale check needs, not the whole decoded payload.
        meta = payload.get("metadata") if isinstance(payload, dict) else None
        stub = None if payload is None else {"metadata": {
            "employee_configuration_fingerprint": meta.get("employee_configuration_fingerprint") if isinstance(meta, dict) else None}}
        entry = (ds, stub)
        with _cache_lock:
            _cache[key] = entry
            while len(_cache) > _CACHE_MAX_ENTRIES:
                _cache.popitem(last=False)
        return ds
    cache_stats["hits"] += 1
    ds, payload = entry
    ds.last_refresh_failure = _last_refresh_failure()
    if payload is not None:
        ds.stale_reasons = _stale_reasons(payload, ds.metadata.collected_at)
    return ds


def dataset_signature(ds: DashboardDataset) -> str:
    """A string that changes whenever anything the dashboard or a report shows for this dataset changes.

    A dataset from the cache already carries a digest of its inputs. Any other dataset (sample data, or a copy) is
    digested from its content, so the signature never depends on object identity or on a data source label alone.
    """
    h = hashlib.sha256()
    h.update(f"{ds.source}|{ds.status}|{ds.plan_year}|{ds.collected_at}|{ds.is_sample}|{len(ds.opportunities)}|".encode("utf-8"))
    h.update(json.dumps(ds.classification.to_dict(), sort_keys=True).encode("utf-8"))
    h.update(repr(sorted((k, repr(v)) for k, v in ds.target_configs.items())).encode("utf-8"))
    h.update(repr([(e.employee_id, e.display_name) for e in ds.employees]).encode("utf-8"))
    h.update(repr(ds.metadata.cadence_scope).encode("utf-8"))
    if ds.is_cached and ds.content_key:
        h.update(ds.content_key.encode("utf-8"))
    else:
        for o in ds.opportunities:
            h.update(repr((o.opportunity_id, o.stage, o.close_date, o.original_amount, o.original_currency, o.cad_amount,
                           o.probability, o.verification_status.value, tuple(o.matched_employee_ids), o.product_extraction_status,
                           tuple((p.product_id, p.product_name, p.cad_amount, p.original_amount, p.original_currency,
                                  p.raw_attributes.get("is_security"), p.raw_attributes.get("is_oem")) for p in o.products))
                          ).encode("utf-8"))
    h.update(f"|{ds.status_message}".encode("utf-8"))
    return h.hexdigest()
