"""Milestone 5.2R: the JavaScript employee matcher equals the Python EmployeeMatcher (names, aliases, conflicts)."""
from __future__ import annotations

import json
import subprocess

import pytest

from dashboard.membership import EmployeeMatcher, normalize_name
from dashboard.models import Employee
from extension_harness import NODE
from test_extension_extraction import REPO, needs_node

EMPLOYEES = [  # fictional, accented on purpose
    {"employee_id": "emp_1", "display_name": "Séverine Mélange", "aliases": ["S. Melange", "Sev Mélange"]},
    {"employee_id": "emp_2", "display_name": "Noël Fournier", "aliases": []},
    {"employee_id": "emp_3", "display_name": "Zoë Renée", "aliases": ["Zoe R."]},
    {"employee_id": "emp_4", "display_name": "John Smith", "aliases": ["J. Smith"]},
    {"employee_id": "emp_5", "display_name": "İlker Ünal", "aliases": []},
]

NAMES = [
    "Séverine Mélange", "SÉVERINE MÉLANGE", "severine melange", "Severine   Melange", "Séverine\u00a0Mélange", "\tSéverine Mélange\n",
    "Se\u0301verine Me\u0301lange",                                   # decomposed accents
    "Sev Mélange", "S. Melange", "Séverine", "Mélange", "Mélange, Séverine",          # alias / partial / reversed
    "Noël Fournier", "NOEL FOURNIER", "Noel  Fournier ", "Noel", "Noël Fournier Jr",
    "Zoë Renée", "ZOË  RENÉE", "zoe renee", "Zoe R.", "Zoe R",
    "Ｊｏｈｎ　Ｓｍｉｔｈ", "John Smith", "J. Smith", "john\u2003smith", "John\u2009Smith",   # full-width, ideographic / em / thin space
    "İlker Ünal", "ilker unal", "ILKER UNAL",                                         # dotted capital I
    "ﬁne name", "Straße", "ΣΊΣΥΦΟΣ", "Ñandú",
    "John\x85Smith", "John\x1fSmith", "John\ufeffSmith", "John\u200bSmith",           # NEL, unit separator, BOM, zero-width space
    "", " ", "   ", "-", "Pat Outsider",
]

CONFLICTS = {
    "duplicate id": [{"employee_id": "a", "display_name": "One Name"}, {"employee_id": "a", "display_name": "Two Name"}],
    "duplicate normalized display name": [{"employee_id": "a", "display_name": "Zoë Renée"}, {"employee_id": "b", "display_name": "ZOE  RENEE"}],
    "alias equals another display name": [{"employee_id": "a", "display_name": "One Name"}, {"employee_id": "b", "display_name": "Two Name", "aliases": ["one  name"]}],
    "alias shared by two employees": [{"employee_id": "a", "display_name": "One Name", "aliases": ["X Y"]}, {"employee_id": "b", "display_name": "Two Name", "aliases": ["x y"]}],
    "empty display name": [{"employee_id": "a", "display_name": "   "}],
    "own alias repeated is fine": [{"employee_id": "a", "display_name": "One Name", "aliases": ["one name", "", "ONE NAME"]}],
}


def _py_error(config):
    try:
        EmployeeMatcher([Employee(employee_id=e["employee_id"], display_name=e["display_name"], aliases=e.get("aliases", [])) for e in config])
        return False
    except ValueError:
        return True


def _node(script: str):
    r = subprocess.run([NODE, "-e", script], cwd=REPO, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


@needs_node
def test_normalization_is_identical_in_python_and_javascript():
    js = _node("const M=require('./extension/employee_match.js');"
               f"process.stdout.write(JSON.stringify({json.dumps(NAMES)}.map(M.normalizeName)));")
    py = [normalize_name(n) for n in NAMES]
    mismatches = [(n, p, j) for n, p, j in zip(NAMES, py, js) if p != j]
    assert not mismatches, mismatches


@needs_node
def test_matching_results_are_identical_in_python_and_javascript():
    py_matcher = EmployeeMatcher([Employee(employee_id=e["employee_id"], display_name=e["display_name"], aliases=e["aliases"]) for e in EMPLOYEES])
    py = [py_matcher.match_employee_ids([n]) for n in NAMES]
    js = _node("const M=require('./extension/employee_match.js');"
               f"const m=M.createMatcher({json.dumps(EMPLOYEES)});"
               f"process.stdout.write(JSON.stringify({json.dumps(NAMES)}.map((n)=>m.matchEmployeeIds([n]))));")
    assert py == js
    assert py[NAMES.index("Séverine")] == [] and py[NAMES.index("Mélange, Séverine")] == []        # partial / reversed never match
    assert py[NAMES.index("Sev Mélange")] == ["emp_1"] and py[NAMES.index("ilker unal")] == ["emp_5"]
    # sets of names: sorted, unique ids
    group = ["Zoe R.", "John Smith", "Séverine Mélange", "zoe renee", "Pat Outsider"]
    js_group = _node("const M=require('./extension/employee_match.js');"
                     f"const m=M.createMatcher({json.dumps(EMPLOYEES)});process.stdout.write(JSON.stringify(m.matchEmployeeIds({json.dumps(group)})));")
    assert js_group == py_matcher.match_employee_ids(group) == ["emp_1", "emp_3", "emp_4"]


@needs_node
@pytest.mark.parametrize("label", sorted(CONFLICTS))
def test_configuration_conflicts_are_rejected_identically(label):
    config = CONFLICTS[label]
    js_error = _node("const M=require('./extension/employee_match.js');let e=false;"
                     f"try{{M.createMatcher({json.dumps(config)})}}catch(x){{e=true}}process.stdout.write(JSON.stringify(e));")
    assert js_error == _py_error(config) == (label != "own alias repeated is fine")
