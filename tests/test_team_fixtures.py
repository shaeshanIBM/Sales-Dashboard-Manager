"""Milestone 5.2R: the Opportunity Team fixtures are generated, fictional and cover the required scenarios."""
from __future__ import annotations

import re

from team_fixture_builder import ORIGIN, OUT, catalogue

REQUIRED = {
    "same account, different teams": {"team_single_match", "team_multi_match", "team_no_match"},
    "one matching employee": {"team_single_match"},
    "multiple matching employees": {"team_multi_match"},
    "no configured employee matches": {"team_no_match"},
    "accented / normalized names and aliases": {"team_accents_alias"},
    "incorrect opportunity identity": {"team_wrong_opportunity"},
    "hidden tables": {"team_hidden_tables"},
    "pagination": {"team_pagination", "team_pagination_stalled"},
    "lazy loading and delayed rendering": {"team_lazy_loading", "team_delayed_render", "team_timeout"},
    "empty team": {"team_empty"},
    "access denial": {"team_access_denied"},
    "missing controls": {"team_missing_control", "team_ambiguous_controls"},
    "incomplete membership lists": {"team_incomplete_count", "team_incomplete_lower_bound"},
    "parse failures": {"team_unrecognised_columns", "team_truncated_names", "team_ambiguous_tables", "team_identifier_conflict"},
    "related-list navigation": {"team_navigation_link", "team_navigation_link_foreign", "team_navigation_link_other_opportunity"},
    "related-list quick links": {"team_related_list_quick_links"},
}


def test_committed_fixtures_match_the_generator():
    built = catalogue()
    on_disk = {p.stem: p.read_text(encoding="utf-8") for p in OUT.glob("*.html")}
    assert set(on_disk) == set(built), "run `python tests/team_fixture_builder.py`"
    for name, content in built.items():
        assert on_disk[name] == content, f"{name}.html is stale; run `python tests/team_fixture_builder.py`"


def test_every_required_scenario_has_a_fixture():
    names = set(catalogue())
    for scenario, needed in REQUIRED.items():
        assert needed <= names, scenario


def test_fixtures_are_fictional_and_self_contained():
    for name, content in catalogue().items():
        hosts = set(re.findall(r"https?://([A-Za-z0-9.-]+)", content))
        assert hosts <= {"fictional-org.lightning.force.com", "evil.example.com"}, (name, hosts)
        assert "ibm.com" not in content.lower() and "salesforce.com" not in content.lower().replace("fictional-org.lightning.force.com", "")
        assert not re.search(r"<script[^>]+src=", content) and "<link" not in content          # no external resources
        assert ORIGIN in content
