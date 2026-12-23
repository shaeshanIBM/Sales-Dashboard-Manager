"""Tests for name normalization and employee matching (Milestone 2).

All test data uses fictional names.
"""
import pytest
from dashboard.membership import EmployeeMatcher, normalize_name
from dashboard.models import Employee, EmployeeRole


def test_normalize_name_accents_and_case():
    assert normalize_name("Renée Lévesque") == "renee levesque"
    assert normalize_name("Renee Levesque") == "renee levesque"
    assert normalize_name("RENÉE LÉVESQUE") == "renee levesque"
    assert normalize_name("Renée   Lévesque") == "renee levesque"
    assert normalize_name("  Jordan   Taylor  ") == "jordan taylor"
    assert normalize_name("Éléonore Nuñez") == "eleonore nunez"
    assert normalize_name("") == ""
    assert normalize_name(None) == ""


def test_employee_matcher_exact_and_alias():
    emp1 = Employee(
        employee_id="emp_01",
        display_name="Alex Chen",
        role=EmployeeRole.MANAGER,
        aliases=["Alexander Chen", "A. Chen"],
    )
    emp2 = Employee(
        employee_id="emp_02",
        display_name="Renée Lévesque",
        role=EmployeeRole.DIRECT_REPORT,
        aliases=["Renee Levesque", "R. Levesque"],
    )
    matcher = EmployeeMatcher([emp1, emp2])

    # Exact matching with various casing/accents/spaces
    assert matcher.match_name("Alex Chen") == emp1
    assert matcher.match_name("alex chen") == emp1
    assert matcher.match_name("ALEX   CHEN") == emp1

    # Alias matching
    assert matcher.match_name("Alexander Chen") == emp1
    assert matcher.match_name("A. Chen") == emp1
    assert matcher.match_name("a. chen") == emp1

    # Accented employee
    assert matcher.match_name("Renée Lévesque") == emp2
    assert matcher.match_name("renee levesque") == emp2
    assert matcher.match_name("RENÉE LÉVESQUE") == emp2
    assert matcher.match_name("Renée   Lévesque") == emp2
    assert matcher.match_name("R. Levesque") == emp2


def test_employee_matcher_rejection_of_partial_or_first_name_match():
    emp1 = Employee(
        employee_id="emp_01",
        display_name="Jordan Taylor",
        role=EmployeeRole.DIRECT_REPORT,
    )
    matcher = EmployeeMatcher([emp1])

    # First name alone must NOT match
    assert matcher.match_name("Jordan") is None
    # Last name alone must NOT match
    assert matcher.match_name("Taylor") is None
    # Substring / partial match must NOT match
    assert matcher.match_name("Jordan Taylor Jr") is None
    assert matcher.match_name("Sir Jordan Taylor") is None


def test_employee_matcher_duplicate_id_rejected():
    emp1 = Employee(employee_id="emp_01", display_name="Alex Chen")
    emp2 = Employee(employee_id="emp_01", display_name="Jordan Taylor")

    with pytest.raises(ValueError, match="Duplicate employee identifier"):
        EmployeeMatcher([emp1, emp2])


def test_employee_matcher_name_conflict_rejected():
    emp1 = Employee(employee_id="emp_01", display_name="Alex Chen")
    emp2 = Employee(employee_id="emp_02", display_name="alex chen")  # Same normalized display name

    with pytest.raises(ValueError, match="Configuration conflict"):
        EmployeeMatcher([emp1, emp2])


def test_employee_matcher_alias_conflict_rejected():
    emp1 = Employee(employee_id="emp_01", display_name="Alex Chen", aliases=["A. Chen"])
    emp2 = Employee(employee_id="emp_02", display_name="Amy Chen", aliases=["A. Chen"])  # Conflicting alias

    with pytest.raises(ValueError, match="Configuration conflict"):
        EmployeeMatcher([emp1, emp2])


def test_employee_matcher_match_names_and_ids():
    emp1 = Employee(employee_id="emp_01", display_name="Alex Chen", aliases=["A. Chen"])
    emp2 = Employee(employee_id="emp_02", display_name="Jordan Taylor")
    matcher = EmployeeMatcher([emp1, emp2])

    raw_team = ["A. Chen", "Jordan Taylor", "Unknown Person", "Alex Chen"]  # Duplicate matches & unknown
    matched = matcher.match_names(raw_team)
    assert len(matched) == 2
    assert {e.employee_id for e in matched} == {"emp_01", "emp_02"}

    matched_ids = matcher.match_employee_ids(raw_team)
    assert matched_ids == ["emp_01", "emp_02"]
