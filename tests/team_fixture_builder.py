"""Builder for the fictional Opportunity Team fixtures in tests/fixtures/opportunity_teams (Milestone 5.2R).

Every page is FICTIONAL: a made-up org, made-up people and made-up record ids. The markup is an ASSUMPTION about how an
Opportunity Team might look (related-list card with "View All", a member table with "Team Member"/"Team Role" headers,
"No items to display", ...). It has NOT been compared with IBM Sales Cloud and proves nothing about the real DOM.

Run `python tests/team_fixture_builder.py` to regenerate the files; tests/test_team_fixtures.py fails if the committed
files differ from this builder's output.
"""
from __future__ import annotations

import html
import json
from pathlib import Path
from typing import Any, Dict, List, Optional

OUT = Path(__file__).resolve().parent / "fixtures" / "opportunity_teams"
ORIGIN = "https://fictional-org.lightning.force.com"
ACCOUNT15 = "001FICT00000002"

# opportunity record ids (15-character form; the extractor canonicalises them to 18 characters)
OPP = {"A": "006FICT00000101", "B": "006FICT00000102", "C": "006FICT00000103", "D": "006FICT00000104", "E": "006FICT00000105"}
OTHER_OPP = "006FICT00000999"
USER = {n: f"005FICT0000000{n}" for n in range(1, 10)}


def member(name: str, role: str = "Team Member", uid: Optional[str] = None) -> Dict[str, str]:
    return {"name": name, "role": role, "uid": uid or ""}


def _row(m: Dict[str, str], truncated: bool = False) -> str:
    name = html.escape(m["name"])
    if truncated:
        cell = f'<span>{name[:-3]}…</span>'
    elif m["uid"]:
        cell = f'<a href="/lightning/r/User/{m["uid"]}/view" data-recordid="{m["uid"]}">{name}</a>'
    else:
        cell = name
    return (f'<tr><td data-label="Team Member">{cell}</td>'
            f'<td data-label="Team Role">{html.escape(m["role"])}</td></tr>')


def _table(members: List[Dict[str, str]], *, aria: str = "Opportunity Team", headers=("Team Member", "Team Role"),
           table_id: str = "", truncated: bool = False, style: str = "") -> str:
    head = "".join(f"<th scope=\"col\">{html.escape(h)}</th>" for h in headers)
    rows = "".join(_row(m, truncated) for m in members)
    ident = f' id="{table_id}"' if table_id else ""
    sty = f' style="{style}"' if style else ""
    return f'<table{ident} aria-label="{html.escape(aria)}"{sty}><thead><tr>{head}</tr></thead><tbody>{rows}</tbody></table>'


CSS = """
body{font-family:sans-serif;margin:12px} .card{border:1px solid #ccc;margin:10px 0;padding:8px}
table{border-collapse:collapse} td,th{border:1px solid #ddd;padding:4px 8px;height:22px;text-align:left}
.slds-spinner{display:inline-block;padding:4px;background:#eef}
#scroller{max-height:110px;overflow-y:auto}
"""

DISTRACTORS = f"""
<article class="card" aria-label="Products">
  <h2>Products (2)</h2><button type="button">View All</button>
  <p>2 items</p>
  <table aria-label="Products"><thead><tr><th>Product Name</th><th>Name</th></tr></thead>
  <tbody><tr><td>Fictional Firewall</td><td>Alex Alpha</td></tr><tr><td>Fictional SIEM</td><td>Blair Beta</td></tr></tbody></table>
</article>
<article class="card" aria-label="Contact Roles">
  <h2>Contact Roles (1)</h2>
  <table aria-label="Contact Roles"><thead><tr><th>Name</th><th>Role</th></tr></thead>
  <tbody><tr><td>Alex Alpha</td><td>Customer Contact</td></tr></tbody></table>
</article>
"""


def build_page(*, title: str, opp: str = OPP["A"], marker: Optional[str] = "SAME", body: str, script: str = "",
               templates: str = "", account: bool = True) -> str:
    marker_id = opp if marker == "SAME" else marker
    marker_html = f'<div id="record-marker" data-recordid="{marker_id}"></div>' if marker_id else ""
    acct = (f'<p class="record-account">Account: <a href="/lightning/r/Account/{ACCOUNT15}/view">Fictional Account Ltd</a></p>'
            if account else "")
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>{html.escape(title)}</title>
<base href="{ORIGIN}/">
<style>{CSS}</style></head>
<body>
<main role="main">
<div class="slds-page-header"><h1 class="slds-page-header__title" title="{html.escape(title)}">{html.escape(title)}</h1>{marker_html}{acct}</div>
{body}
{DISTRACTORS}
</main>
{templates}
<script>
{script}
</script>
</body></html>
"""


def _viewall_script(delay_ms: int = 0, forever: bool = False) -> str:
    return f"""
var btn = document.getElementById('view-all');
if (btn) btn.addEventListener('click', function () {{
  btn.remove();
  document.getElementById('preview').hidden = true;
  var spin = document.getElementById('spin');
  spin.hidden = false;
  {'return;' if forever else ''}
  setTimeout(function () {{ spin.hidden = true; document.getElementById('team-list').hidden = false; }}, {delay_ms});
}});
"""


def team_card(preview: List[Dict[str, str]], full: str, *, heading_count: Optional[str], mode: str = "viewall",
              link_href: str = "") -> str:
    head = f"Opportunity Team ({heading_count})" if heading_count is not None else "Opportunity Team"
    if mode == "direct":
        return (f'<article id="team-card" class="card" aria-label="Opportunity Team"><div><h2>{head}</h2></div>\n'
                f'<div id="team-list">{full}</div></article>')
    if mode == "link":
        control = f'<a id="view-all" href="{html.escape(link_href)}">View All</a>'
        return (f'<article id="team-card" class="card" aria-label="Opportunity Team"><div><h2>{head}</h2>{control}</div>\n'
                f'<table id="preview" aria-label="Opportunity Team"><thead><tr><th>Team Member</th><th>Team Role</th></tr></thead>'
                f'<tbody>{"".join(_row(m) for m in preview)}</tbody></table></article>')
    return (f'<article id="team-card" class="card" aria-label="Opportunity Team"><div><h2>{head}</h2>'
            f'<button id="view-all" type="button">View All</button></div>\n'
            f'<table id="preview" aria-label="Opportunity Team"><thead><tr><th>Team Member</th><th>Team Role</th></tr></thead>'
            f'<tbody>{"".join(_row(m) for m in preview)}</tbody></table>\n'
            f'<div id="spin" class="slds-spinner" role="progressbar" hidden>Loading</div>\n'
            f'<div id="team-list" hidden>{full}</div></article>')


def simple(title: str, members: List[Dict[str, str]], *, opp: str = OPP["A"], count: Optional[int] = None,
           heading_count: Optional[int] = None, mode: str = "viewall", delay_ms: int = 0, forever: bool = False,
           marker: Optional[str] = "SAME", truncated: bool = False, extra_body: str = "") -> str:
    n = len(members) if count is None else count
    hc = n if heading_count is None else heading_count
    full = f'<p>{n} items</p>' + _table(members, truncated=truncated)
    card = team_card(members[:3], full, heading_count=str(hc), mode=mode)
    return build_page(title=title, opp=opp, marker=marker, body=card + extra_body, script=_viewall_script(delay_ms, forever))


# --------------------------------------------------------------------------------------------- the fixture catalogue
def catalogue() -> Dict[str, str]:
    f: Dict[str, str] = {}
    alex_a = member("Alex Alpha", "Opportunity Lead", USER[1])
    blair_b = member("Blair Beta", "Specialist", USER[2])
    out1, out2, out3 = member("Pat Outsider", "Sales", USER[7]), member("Quinn Other", "Delivery", USER[8]), member("Riley Elsewhere", "Support", USER[9])

    # same account (Fictional Account Ltd), three opportunities, three different teams
    f["team_single_match"] = simple("Fictional Platform Renewal", [out1, alex_a, out2], opp=OPP["A"])
    f["team_multi_match"] = simple("Fictional Network Upgrade", [alex_a, out3, blair_b, out1], opp=OPP["B"])
    f["team_no_match"] = simple("Fictional Cloud Migration", [out1, out2, out3], opp=OPP["C"])

    # accents, case, odd whitespace, alias, near-misses
    f["team_accents_alias"] = simple("Fictional Accents Deal", [
        member("ZOË \u00a0 RENÉE", "Specialist"), member("Séamus Ó Brien", "Sales"), member("Bee Beta", "Delivery"),
        member("Alex", "Sales"), member("Alex Alphabet", "Sales"),
    ], opp=OPP["D"])

    # identity problems: a different opportunity is displayed (the URL is checked by the test as well)
    f["team_wrong_opportunity"] = simple("Fictional Other Opportunity", [alex_a, out1], opp=OPP["A"], marker=OTHER_OPP)

    # hidden stale tables from a previously visited opportunity must be ignored
    hidden = (f'<div aria-hidden="true">{_table([alex_a, blair_b], table_id="stale1")}</div>'
              f'<div style="display:none">{_table([alex_a], table_id="stale2")}</div>')
    f["team_hidden_tables"] = simple("Fictional Hidden Tables Deal", [out1, out2], opp=OPP["C"], extra_body=hidden)

    # pagination: the configured employee is only on page 2; 5 members in total
    page1 = [out1, out2, out3]
    page2 = [member("Blair Beta", "Specialist", USER[2]), member("Sam External", "Sales")]
    for key, stalled, count in (("team_pagination", False, 5), ("team_pagination_stalled", True, 5)):
        pager_js = f"""
var P = {json.dumps([page1, page2])}; var cur = 0; var stalled = {str(stalled).lower()};
function rows(ms) {{ return ms.map(function (m) {{ return '<tr><td data-label="Team Member"><a href="/lightning/r/User/' + m.uid + '/view" data-recordid="' + m.uid + '">' + m.name + '</a></td><td data-label="Team Role">' + m.role + '</td></tr>'; }}).join(''); }}
document.getElementById('next').addEventListener('click', function () {{
  if (stalled) return;
  setTimeout(function () {{ cur = 1; document.querySelector('#team-list tbody').innerHTML = rows(P[1].map(function (m) {{ return {{name: m.name, role: m.role, uid: m.uid || '{USER[6]}'}}; }}));
    document.getElementById('pageinfo').textContent = 'Page 2 of 2'; document.getElementById('next').disabled = true; document.getElementById('prev').disabled = false; }}, 120);
}});
"""
        full = (f'<p>{count} items</p>' + _table(page1) +
                '<div class="pager"><button id="prev" type="button" disabled>Previous</button> <span id="pageinfo">Page 1 of 2</span> '
                '<button id="next" type="button">Next</button></div>')
        card = team_card(page1, full, heading_count=str(count))
        f[key] = build_page(title="Fictional Paged Team Deal", opp=OPP["B"], body=card, script=_viewall_script() + pager_js)

    # lazy loading: 12 members, 4 shown first, more appended when the list is scrolled to its bottom
    lazy_members = [member(f"Filler Person{i:02d}", "Sales", USER[6]) for i in range(1, 12)] + [member("Blair Beta", "Specialist", USER[2])]
    lazy_js = f"""
var ALL = {json.dumps(lazy_members)}; var shown = 4; var busy = false;
var sc = document.getElementById('scroller');
function addRows() {{
  var tb = document.querySelector('#team-list tbody');
  ALL.slice(shown, shown + 4).forEach(function (m) {{ var tr = document.createElement('tr');
    tr.innerHTML = '<td data-label="Team Member"><a href="/lightning/r/User/' + m.uid + '/view" data-recordid="' + m.uid + '">' + m.name + '</a></td><td data-label="Team Role">' + m.role + '</td>'; tb.appendChild(tr); }});
  shown += 4;
}}
sc.addEventListener('scroll', function () {{
  if (busy || shown >= ALL.length) return;
  if (sc.scrollTop + sc.clientHeight >= sc.scrollHeight - 4) {{
    busy = true; var s = document.getElementById('lazy-spin'); s.hidden = false;
    setTimeout(function () {{ addRows(); s.hidden = true; busy = false; }}, 150);
  }}
}});
"""
    lazy_full = ('<p>12 items</p><div id="scroller">' + _table(lazy_members[:4], style="width:100%") +
                 '<div id="lazy-spin" class="slds-spinner" role="progressbar" hidden>Loading more</div></div>')
    f["team_lazy_loading"] = build_page(title="Fictional Lazy Team Deal", opp=OPP["D"],
                                        body=team_card(lazy_members[:3], lazy_full, heading_count="12"),
                                        script=_viewall_script() + lazy_js)

    # delayed rendering and a spinner that never ends
    f["team_delayed_render"] = simple("Fictional Delayed Deal", [out1, blair_b, out2], opp=OPP["B"], delay_ms=900)
    f["team_timeout"] = simple("Fictional Never Loads Deal", [out1, out2], opp=OPP["C"], forever=True)

    # empty team, access denial, missing control
    f["team_empty"] = build_page(title="Fictional Empty Team Deal", opp=OPP["E"], body=(
        '<article id="team-card" class="card" aria-label="Opportunity Team"><div><h2>Opportunity Team (0)</h2></div>'
        '<div>No items to display</div></article>'))
    f["team_access_denied"] = build_page(title="Fictional Restricted Deal", opp=OPP["E"], body=(
        '<article id="team-card" class="card" aria-label="Opportunity Team"><div><h2>Opportunity Team</h2></div>'
        '<div class="slds-text-color_error">Insufficient privileges: you do not have access to this list.</div></article>'))
    f["team_missing_control"] = build_page(title="Fictional No Team Card Deal", opp=OPP["E"], body="")

    # incomplete lists: shows fewer rows than announced (employee visible, but the list is not complete)
    f["team_incomplete_count"] = simple("Fictional Short List Deal", [out1, alex_a, out2, out3], opp=OPP["A"], count=6, heading_count=6)
    f["team_incomplete_lower_bound"] = build_page(title="Fictional Open Ended Deal", opp=OPP["A"], body=team_card(
        [out1], f'<p>50+ items</p>' + _table([out1, out2, out3]), heading_count="50+"), script=_viewall_script())

    # parse failures: unrecognised columns, truncated names, ambiguous tables / controls, id conflict
    f["team_unrecognised_columns"] = build_page(title="Fictional Odd Columns Deal", opp=OPP["B"], body=team_card(
        [out1], '<p>2 items</p>' + _table([out1, out2], headers=("Colleague", "Access")), heading_count="2"), script=_viewall_script())
    f["team_truncated_names"] = simple("Fictional Truncated Deal", [member("Alex Alpha", "Lead", USER[1]), member("Pat Outsider", "Sales", USER[7])],
                                       opp=OPP["B"], truncated=True)
    f["team_ambiguous_tables"] = build_page(title="Fictional Two Teams Deal", opp=OPP["B"], body=(
        f'<article class="card" aria-label="Opportunity Team"><h2>Opportunity Team (2)</h2><p>2 items</p>{_table([out1, out2])}</article>'
        f'<article class="card" aria-label="Opportunity Team"><h2>Opportunity Team (2)</h2><p>2 items</p>{_table([alex_a, out3])}</article>'))
    f["team_ambiguous_controls"] = build_page(title="Fictional Two Controls Deal", opp=OPP["B"], body=(
        '<nav><a href="#" role="tab">Opportunity Team</a></nav>'
        '<aside><button type="button">Opportunity Team (3)</button></aside>'))
    conflicting = [member("Alex Alpha", "Lead", USER[5]), out1]
    f["team_identifier_conflict"] = simple("Fictional Identifier Conflict Deal", conflicting, opp=OPP["B"])

    # the list lives on a separate page reached through a real related-list link (the orchestrator navigates)
    rel_url = f"/lightning/r/{OPP['A']}/related/OpportunityTeamMembers/view"
    list_page = build_page(title="Fictional Platform Renewal", opp=OPP["A"], account=False, body=(
        '<article id="team-card" class="card" aria-label="Opportunity Team"><div><h2>Opportunity Team</h2></div>'
        f'<div id="team-list"><p>3 items</p>{_table([out1, alex_a, out2])}</div></article>')).replace("<!DOCTYPE html>", "").strip()
    template = f'<template data-fixture-url="{ORIGIN}{rel_url}">{list_page}</template>'
    f["team_navigation_link"] = build_page(title="Fictional Platform Renewal", opp=OPP["A"], templates=template, body=team_card(
        [out1, alex_a, out2], "", heading_count="3", mode="link", link_href=rel_url))
    f["team_navigation_link_foreign"] = build_page(title="Fictional Platform Renewal", opp=OPP["A"], body=team_card(
        [out1], "", heading_count="3", mode="link", link_href="https://evil.example.com/lightning/r/" + OPP["A"] + "/related/x/view"))
    f["team_navigation_link_other_opportunity"] = build_page(title="Fictional Platform Renewal", opp=OPP["A"], body=team_card(
        [out1], "", heading_count="3", mode="link", link_href=f"/lightning/r/{OPP['B']}/related/OpportunityTeamMembers/view"))

    # full list already displayed, no View All control at all
    f["team_direct_list"] = simple("Fictional Direct List Deal", [out1, alex_a], opp=OPP["A"], mode="direct")

    quick_link_script = f"""
document.getElementById('quick-team').addEventListener('click', function (event) {{
  event.preventDefault();
  document.getElementById('quick-links').setAttribute('data-opened', 'true');
  document.getElementById('quick-team-result').innerHTML = '<article class="card" aria-label="Opportunity Team">'
    + '<h2>Opportunity Team (2)</h2><p>2 items</p>{_table([alex_a, out1])}</article>';
}});
"""
    quick_link_body = (
        '<aside id="quick-links" aria-label="Related List Quick Links"><h2>Related List Quick Links</h2>'
        '<a id="quick-team" href="#" role="link">Opportunity Team</a></aside>'
        '<section class="card" aria-label="Products"><h2>Products</h2>'
        '<table aria-label="Products"><thead><tr><th>Product Name</th><th>Amount</th></tr></thead>'
        '<tbody><tr><td>Fictional Product Alpha</td><td>CAD 100,000</td></tr></tbody></table></section>'
        '<div id="quick-team-result"></div>'
    )
    f["team_related_list_quick_links"] = build_page(
        title="Fictional Quick Links Opportunity", opp=OPP["A"], body=quick_link_body, script=quick_link_script,
    )
    return f


def write_all() -> List[Path]:
    OUT.mkdir(parents=True, exist_ok=True)
    paths = []
    for name, content in catalogue().items():
        p = OUT / f"{name}.html"
        p.write_text(content, encoding="utf-8")
        paths.append(p)
    return paths


if __name__ == "__main__":
    for path in write_all():
        print("wrote", path.relative_to(Path(__file__).resolve().parent.parent))
