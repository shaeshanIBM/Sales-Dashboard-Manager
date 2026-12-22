"""Product Security / OEM classification (Milestone 1 persistence format, reused).

The on-disk format is unchanged from the original dashboard::

    {"security": [...], "not_security": [...], "oem": [...], "not_oem": [...]}

Security and OEM are independent decisions: a product may be both, either, or neither.
A product is "NEW" (unclassified) until a decision has been recorded for *both* flags.

`apply_classification` stamps the decisions onto copies of the product lines
(`raw_attributes["is_security"]` / `["is_oem"]`), which is exactly what the Milestone 3
calculation engine already reads. Undecided flags are left absent so the engine's data
quality diagnostics count them as unclassified.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Set, Union

from dashboard.models import Opportunity, ProductLine


@dataclass
class Classification:
    security: Set[str] = field(default_factory=set)
    not_security: Set[str] = field(default_factory=set)
    oem: Set[str] = field(default_factory=set)
    not_oem: Set[str] = field(default_factory=set)

    def security_decided(self, name: str) -> bool:
        return name in self.security or name in self.not_security

    def oem_decided(self, name: str) -> bool:
        return name in self.oem or name in self.not_oem

    def status(self, name: str) -> str:
        """'NEW' until both flags are decided, then 'Security' or 'Other' (original semantics)."""
        if not self.security_decided(name) or not self.oem_decided(name):
            return "NEW"
        return "Security" if name in self.security else "Other"

    def to_dict(self) -> Dict[str, List[str]]:
        return {
            "security": sorted(self.security),
            "not_security": sorted(self.not_security),
            "oem": sorted(self.oem),
            "not_oem": sorted(self.not_oem),
        }


def load_classification(path: Union[str, Path]) -> Classification:
    p = Path(path)
    if not p.exists():
        return Classification()
    try:
        d = json.loads(p.read_text())
    except (json.JSONDecodeError, OSError):
        return Classification()
    if not isinstance(d, dict):
        return Classification()
    return Classification(
        security=set(d.get("security", [])),
        not_security=set(d.get("not_security", [])),
        oem=set(d.get("oem", [])),
        not_oem=set(d.get("not_oem", [])),
    )


def save_classification(path: Union[str, Path], cls: Classification) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(cls.to_dict(), indent=2))


def classification_from_catalog(catalog: Iterable[Dict[str, Any]]) -> Classification:
    """Deterministic baseline for sample mode from the synthetic product catalog."""
    c = Classification()
    for item in catalog:
        (c.security if item["is_security"] else c.not_security).add(item["name"])
        (c.oem if item["is_oem"] else c.not_oem).add(item["name"])
    return c


def update_classification(
    cls: Classification,
    decisions: Dict[str, Dict[str, bool]],
) -> Classification:
    """Return a new Classification with {product: {"security": bool, "oem": bool}} decisions applied.

    Earlier decisions for products not mentioned are preserved.
    """
    out = Classification(set(cls.security), set(cls.not_security), set(cls.oem), set(cls.not_oem))
    for name, d in decisions.items():
        out.security.discard(name)
        out.not_security.discard(name)
        out.oem.discard(name)
        out.not_oem.discard(name)
        (out.security if d.get("security") else out.not_security).add(name)
        (out.oem if d.get("oem") else out.not_oem).add(name)
    return out


def _stamp(product: ProductLine, cls: Classification) -> ProductLine:
    name = product.product_name.strip()
    attrs = {k: v for k, v in product.raw_attributes.items() if k not in ("is_security", "is_oem")}
    if cls.security_decided(name):
        attrs["is_security"] = name in cls.security
    if cls.oem_decided(name):
        attrs["is_oem"] = name in cls.oem
    return replace(product, raw_attributes=attrs)


def apply_classification(
    opportunities: Iterable[Opportunity],
    cls: Classification,
) -> List[Opportunity]:
    """Return copies of the opportunities whose product lines carry the given classification."""
    out: List[Opportunity] = []
    for opp in opportunities:
        out.append(replace(opp, products=[_stamp(p, cls) for p in opp.products]))
    return out


def count_unclassified_lines(opportunities: Iterable[Opportunity], cls: Classification) -> int:
    """Product lines whose product still needs a Security and/or OEM decision."""
    return sum(1 for o in opportunities for p in o.products if cls.status(p.product_name.strip()) == "NEW")


def product_summary(
    opportunities: Iterable[Opportunity],
    cls: Classification,
) -> List[Dict[str, Any]]:
    """One row per product name for the classification editor."""
    rows: Dict[str, Dict[str, Any]] = {}
    for o in opportunities:
        for p in o.products:
            name = p.product_name.strip()
            r = rows.setdefault(name, {"Product": name, "Lines": 0, "Total": 0.0, "_unavailable": False, "_clients": set(), "_opps": set()})
            r["Lines"] += 1
            amt = p.cad_amount if p.cad_amount is not None else (
                p.original_amount if (p.original_currency or "").upper() == "CAD" else None)
            if amt is None:
                r["_unavailable"] = True  # an unavailable amount is never counted as zero
            else:
                r["Total"] += float(amt)
            r["_clients"].add(o.account_name)
            r["_opps"].add(o.name)
    out = []
    for name, r in rows.items():
        out.append({
            "Product": name,
            "Clients": "; ".join(sorted(r["_clients"])),
            "Opportunities": "; ".join(sorted(r["_opps"])),
            "Status": cls.status(name),
            "Lines": r["Lines"],
            "Total": None if r["_unavailable"] else round(r["Total"], 2),
            "Security": name in cls.security or (not cls.security_decided(name) and "security" in name.lower()),
            "OEM": name in cls.oem,
        })
    out.sort(key=lambda r: ({"NEW": 0, "Security": 1, "Other": 2}[r["Status"]], r["Product"]))
    return out
