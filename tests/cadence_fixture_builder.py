"""Generate fictional, self-contained M5.3R Cadence fixtures."""
from __future__ import annotations

from pathlib import Path

OUT = Path(__file__).resolve().parent / "fixtures" / "cadence"
ORIGIN = "https://fictional-org.lightning.force.com"


def shell(body: str, observed: dict[str, str] | None = None, quarters: list[str] | None = None, stale: bool = False) -> str:
    markers = ""
    if observed:
        for key, value in observed.items():
            markers += f'<div data-cadence-observed="{key}">{value}</div>'
    if quarters:
        markers += '<div data-cadence-observed="quarters">' + ','.join(quarters) + '</div>'
        for quarter in quarters:
            markers += f'<button aria-pressed="true" data-quarter="{quarter}">{quarter}</button>'
    stale_marker = '<div data-loading="true">Refreshing</div>' if stale else ""
    return f'''<!doctype html><html><head><meta charset="utf-8"><base href="{ORIGIN}/"></head><body>
<a href="/lightning/page/home">ISC main page</a>
<a href="/lightning/r/Cadence/Fictitious/view">IBM Consulting Cadence</a>
{markers}{stale_marker}{body}
</body></html>'''


def opportunity_table(rows: str, account_subtotals: str = "") -> str:
    return f'''<table data-cadence-opportunities aria-label="Cadence Opportunities">
<thead><tr><th>Opportunity</th><th>Account</th><th>Stage</th><th>Amount</th><th>Close Date</th></tr></thead>
<tbody>{rows}{account_subtotals}</tbody></table>'''


def catalogue() -> dict[str, str]:
    ids = ["006FICT00000001", "006FICT00000002", "006FICT00000003", "006FICT00000004"]
    canonical = [ids[0] + "AAA", ids[1] + "AAA", ids[2] + "AAA", ids[3] + "AAA"]
    q = ["NQ", "NQ+1", "NQ+2", "NQ+3"]
    refresh_fixture = shell(
        '<button type="button" data-fixture-apply>Apply filters</button>'
        '<div data-fixture-refresh-status>Waiting</div>'
        + opportunity_table(f'<tr><td><a href="/lightning/r/Opportunity/{canonical[0]}/view">Stale Fictional Row</a></td><td>Fictional Account</td><td>Proposal</td><td>CAD 10,000</td><td>2027-03-31</td></tr>'),
        {"ibm_cons_market": "CAN BU", "offering_market": "Cybersecurity"}, q,
    )
    refresh_fixture = refresh_fixture.replace(
        "</body>",
        '<script>document.querySelector("[data-fixture-apply]").addEventListener("click",function(){'
        'document.querySelector("[data-fixture-refresh-status]").textContent="Refreshing";'
        'document.querySelector("table[aria-label=\\\"Cadence Opportunities\\\"]").setAttribute("data-loading","true");'
        'setTimeout(function(){var body=document.querySelector("table[aria-label=\\\"Cadence Opportunities\\\"] tbody");'
        'body.innerHTML="<tr><td><a href=\\\"/lightning/r/Opportunity/' + canonical[0] + '/view\\\">Refreshed Fictional Row</a></td>'
        '<td>Fictional Account</td><td>Proposal</td><td>CAD 10,000</td><td>2027-03-31</td></tr>";'
        'document.querySelector("table[aria-label=\\\"Cadence Opportunities\\\"]").removeAttribute("data-loading");'
        'document.querySelector("[data-fixture-refresh-status]").textContent="Refreshed";},80);});</script></body>',
    )
    return {
        "cadence_isc_home": shell('<h1>ISC Fictional Home</h1><a href="/lightning/r/Cadence/Fictitious/view">IBM Consulting Cadence</a>'),
        "cadence_filters_simultaneous": shell(opportunity_table(''), {"ibm_cons_market": "CAN BU", "offering_market": "Cybersecurity"}, q),
        "cadence_multi_quarter_refresh": refresh_fixture,
        "cadence_filters_exclusive": shell(opportunity_table(''), {"ibm_cons_market": "CAN BU", "offering_market": "Cybersecurity"}, ["NQ"]),
        "cadence_filters_wrong": shell(opportunity_table(''), {"ibm_cons_market": "USA BU", "offering_market": "Cybersecurity"}, q),
        "cadence_filters_unverified": shell(opportunity_table('')), 
        "cadence_stale_table": shell(opportunity_table(f'<tr><td><a href="/lightning/r/Opportunity/{canonical[0]}/view">Alpha Fictional</a></td><td>Fictional Alpha Account</td><td>Proposal</td><td>CAD 500,000</td><td>2027-03-31</td></tr>'), {"ibm_cons_market": "CAN BU", "offering_market": "Cybersecurity"}, q, stale=True),
        "cadence_grouping_and_duplicates": shell(opportunity_table(
            f'<tr><td><a href="/lightning/r/Opportunity/{canonical[0]}/view">Shared Alpha</a></td><td>Fictional Alpha Account</td><td>Proposal</td><td>CAD 500,000</td><td>2027-03-31</td></tr>'
            f'<tr><td><a href="/lightning/r/Opportunity/{canonical[1]}/view">Shared Beta</a></td><td>Fictional Alpha Account</td><td>Negotiation</td><td>CAD 750,000</td><td>2027-06-30</td></tr>'
            f'<tr><td><a href="/lightning/r/Opportunity/{canonical[0]}/view">Shared Alpha</a></td><td>Fictional Alpha Account</td><td>Proposal</td><td>CAD 500,000</td><td>2027-03-31</td></tr>',
            '<tr><td colspan="3"><strong>Fictional Alpha Account subtotal</strong></td><td>CAD 1,750,000</td><td></td></tr>'),
            {"ibm_cons_market": "CAN BU", "offering_market": "Cybersecurity"}, q),
        "cadence_different_teams": shell(opportunity_table(
            f'<tr><td><a href="/lightning/r/Opportunity/{canonical[0]}/view">Team Alpha</a></td><td>One Shared Account</td><td>Proposal</td><td>CAD 100,000</td><td>2027-03-31</td></tr>'
            f'<tr><td><a href="/lightning/r/Opportunity/{canonical[1]}/view">Team Beta</a></td><td>One Shared Account</td><td>Proposal</td><td>CAD 200,000</td><td>2027-06-30</td></tr>'),
            {"ibm_cons_market": "CAN BU", "offering_market": "Cybersecurity"}, q),
        "cadence_unrelated_unverified": shell(opportunity_table(
            f'<tr><td><a href="/lightning/r/Opportunity/{canonical[2]}/view">Unrelated Fictional</a></td><td>Fictional Other Account</td><td>Proposal</td><td>CAD 100,000</td><td>2027-03-31</td></tr>'
            f'<tr><td>Unverified Missing Link</td><td>Fictional Unknown Account</td><td>Proposal</td><td>CAD 300,000</td><td>2027-06-30</td></tr>'),
            {"ibm_cons_market": "CAN BU", "offering_market": "Cybersecurity"}, q),
        "cadence_product_failure": shell(opportunity_table(f'<tr><td><a href="/lightning/r/Opportunity/{canonical[3]}/view">Product Failure Fictional</a></td><td>Fictional Product Account</td><td>Negotiation</td><td>CAD 900,000</td><td>2027-09-30</td></tr>'), {"ibm_cons_market": "CAN BU", "offering_market": "Cybersecurity"}, q),
        "cadence_partial_quarter": shell(opportunity_table(f'<tr><td><a href="/lightning/r/Opportunity/{canonical[1]}/view">Partial Quarter Fictional</a></td><td>Fictional Partial Account</td><td>Proposal</td><td>CAD 640,000</td><td>2027-12-31</td></tr>'), {"ibm_cons_market": "CAN BU", "offering_market": "Cybersecurity"}, ["NQ", "NQ+2"]),
        "cadence_cancelled": shell(opportunity_table(f'<tr><td><a href="/lightning/r/Opportunity/{canonical[0]}/view">Cancelled Fictional</a></td><td>Fictional Cancel Account</td><td>Proposal</td><td>CAD 100,000</td><td>2027-03-31</td></tr>'), {"ibm_cons_market": "CAN BU", "offering_market": "Cybersecurity"}, q),
    }


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for name, content in catalogue().items():
        (OUT / f"{name}.html").write_text(content, encoding="utf-8")


if __name__ == "__main__":
    main()
