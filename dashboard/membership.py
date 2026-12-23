"""Name normalization and employee matching module.

Provides robust, accent-insensitive, case-insensitive, whitespace-normalized
full-name matching for Opportunity Team members against configured employees.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Dict, Iterable, List, Optional, Set, Tuple

from dashboard.models import Employee


def normalize_name(name: Optional[str]) -> str:
    """Normalize a person's name for comparison.

    Transformations:
    - Unicode NFKD decomposition
    - Strips combining diacritical marks (accent-insensitivity)
    - Lowercase conversion (case-insensitivity)
    - Replaces non-breaking spaces and tabs with single standard space
    - Strips leading/trailing whitespace
    - Normalizes internal multiple consecutive whitespaces to a single space

    Examples:
        'Renée Lévesque'   -> 'renee levesque'
        'Renee Levesque'   -> 'renee levesque'
        'RENÉE LÉVESQUE'   -> 'renee levesque'
        'Renée   Lévesque' -> 'renee levesque'
        'Jordan Taylor' -> 'jordan taylor'
    """
    if name is None:
        return ""
    if not isinstance(name, str):
        name = str(name)

    # Unicode NFKD decomposition
    nfkd = unicodedata.normalize("NFKD", name)
    # Strip combining diacritical marks (category 'Mn')
    stripped = "".join(c for c in nfkd if unicodedata.category(c) != "Mn")
    # Lowercase
    lowered = stripped.lower()
    # Normalize all whitespace characters to single spaces and strip
    cleaned = re.sub(r"\s+", " ", lowered).strip()
    return cleaned


class EmployeeMatcher:
    """Registry and exact-match engine for configured employees."""

    def __init__(self, employees: Iterable[Employee]) -> None:
        self._employees: List[Employee] = []
        self._id_map: Dict[str, Employee] = {}
        # Map normalized string -> Employee
        self._lookup: Dict[str, Employee] = {}

        self._register_all(employees)

    def _register_all(self, employees: Iterable[Employee]) -> None:
        seen_ids: Set[str] = set()

        for emp in employees:
            if not isinstance(emp, Employee):
                raise TypeError(f"Expected Employee instance, got {type(emp)}")

            # Check duplicate ID
            if emp.employee_id in seen_ids:
                raise ValueError(f"Duplicate employee identifier found in configuration: '{emp.employee_id}'")
            seen_ids.add(emp.employee_id)

            norm_display = normalize_name(emp.display_name)
            if not norm_display:
                raise ValueError(f"Employee '{emp.employee_id}' has an empty or whitespace-only display name")

            emp.normalized_name = norm_display

            # Check conflicts on display name
            if norm_display in self._lookup:
                existing = self._lookup[norm_display]
                raise ValueError(
                    f"Configuration conflict: normalized display name '{norm_display}' for employee '{emp.employee_id}' "
                    f"conflicts with existing employee '{existing.employee_id}' ('{existing.display_name}')"
                )
            self._lookup[norm_display] = emp

            # Register aliases
            for alias in emp.aliases:
                norm_alias = normalize_name(alias)
                if not norm_alias:
                    continue
                if norm_alias in self._lookup:
                    existing = self._lookup[norm_alias]
                    if existing.employee_id != emp.employee_id:
                        raise ValueError(
                            f"Configuration conflict: normalized alias '{norm_alias}' for employee '{emp.employee_id}' "
                            f"conflicts with employee '{existing.employee_id}' ('{existing.display_name}')"
                        )
                else:
                    self._lookup[norm_alias] = emp

            self._employees.append(emp)
            self._id_map[emp.employee_id] = emp

    @property
    def employees(self) -> List[Employee]:
        """List of registered employees."""
        return list(self._employees)

    @property
    def employee_ids(self) -> List[str]:
        """List of registered employee IDs."""
        return [emp.employee_id for emp in self._employees]

    def get_employee_by_id(self, employee_id: str) -> Optional[Employee]:
        """Get an employee by their unique application employee ID."""
        return self._id_map.get(employee_id)

    def match_name(self, raw_name: Optional[str]) -> Optional[Employee]:
        """Exact normalized full-name matching against configured display names and aliases.

        Returns:
            The matched Employee if an exact normalized match is found, otherwise None.
            Substrings or single-word partial matches (like 'Jordan' for 'Jordan Taylor')
            are deliberately rejected.
        """
        norm = normalize_name(raw_name)
        if not norm:
            return None
        return self._lookup.get(norm)

    def match_names(self, raw_names: Iterable[str]) -> List[Employee]:
        """Match a collection of raw names (e.g. Opportunity Team members) to unique Employees."""
        matched: Dict[str, Employee] = {}
        for name in raw_names:
            emp = self.match_name(name)
            if emp is not None and emp.employee_id not in matched:
                matched[emp.employee_id] = emp
        return list(matched.values())

    def match_employee_ids(self, raw_names: Iterable[str]) -> List[str]:
        """Match a collection of raw names and return sorted list of unique employee IDs."""
        employees = self.match_names(raw_names)
        return sorted(emp.employee_id for emp in employees)
