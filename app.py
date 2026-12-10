"""Sales Opportunities dashboard.

Data sources (pick in the sidebar):
  1. Browser extension (local listener on 127.0.0.1:8502)
  2. Sample data (deterministic synthetic dataset for testing)

The Salesforce API and CSV/Excel upload options have been removed.
"""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pandas as pd
import streamlit as st

st.set_page_config(page_title="Sales Opportunities", layout="wide")

# Salesforce column labels / API names -> standard names used by the dashboard
COLUMN_MAP = {
    "opportunity name": "Name", "name": "Name",
    "account name": "Account", "account.name": "Account", "account": "Account",
    "stage": "Stage", "stagename": "Stage",
    "amount": "Amount", "amount (usd)": "Amount",
    "close date": "CloseDate", "closedate": "CloseDate",
    "probability (%)": "Probability", "probability": "Probability",
    "opportunity owner": "Owner", "owner full name": "Owner", "owner.name": "Owner", "owner": "Owner",
    "type": "Type", "lead source": "LeadSource", "leadsource": "LeadSource",
    "forecast category": "ForecastCategory", "forecastcategoryname": "ForecastCategory",
}

def parse_amount(s: pd.Series) -> pd.Series:
    # "USD 16,429,500.00 (CAD 24,644,250.00)" -> use the converted value in parentheses
    amt = s.astype(str).str.replace(r"^.*\(([^)]*)\).*$", r"\1", regex=True)
    return pd.to_numeric(amt.str.replace(r"[^\d.\-]", "", regex=True), errors="coerce").fillna(0)


PLAN_YEAR = 2027  # year of the "Target Deals" plan table
PIPE_TARGET_M = 24.0  # "Pipe Target 4x" ($M) from 2027 Target Deals.xlsx
REPORT_TEMPLATE = (Path(__file__).parent / "report_template.html").read_text()


def build_report(base, init, plan_year=PLAN_YEAR, pipe_target=PIPE_TARGET_M):
    """Self-contained HTML with its own filters (quarter, stage, owner, Security/Total)."""
    from datetime import datetime

    from plotly.offline import get_plotlyjs

    has_sec = "Security Amount" in base.columns
    d = base["CloseDate"]
    rows = pd.DataFrame({
        "n": base["Name"].astype(str), "a": base["Account"].astype(str), "s": base["Stage"].astype(str),
        "o": base["Owner"].astype(str),
        "d": d.dt.strftime("%Y-%m-%d").fillna(""),
        "m": d.dt.strftime("%Y-%m").fillna(""),
        "q": (d.dt.year.astype("Int64").astype(str) + " Q" + d.dt.quarter.astype("Int64").astype(str)).where(d.notna(), "No close date"),
        "x": (base["Next Step"].fillna("").astype(str) if "Next Step" in base.columns else ""),
        "id": (base["_oppId"] if "_oppId" in base.columns else base["Opportunity Legacy Id"] if "Opportunity Legacy Id" in base.columns else pd.Series("", index=base.index)).fillna("").astype(str),
        "oem": base["OEM Amount"].round(0) if "OEM Amount" in base.columns else 0,
        "t": base["Total Amount"].round(0),
        "sec": base["Security Amount"].round(0) if has_sec else 0,
    })
    data = {"rows": rows.to_dict("records"), "hasSec": has_sec, "init": init, "planYear": plan_year, "target": pipe_target}
    payload = json.dumps(data).replace("</", "<\\/")
    return (REPORT_TEMPLATE.replace("__GENERATED__", f"{datetime.now():%Y-%m-%d %H:%M}")
            .replace("__PLOTLY__", get_plotlyjs()).replace("__DATA__", payload))


def normalize(df: pd.DataFrame) -> pd.DataFrame:
    df = df.rename(columns=lambda c: COLUMN_MAP.get(str(c).strip().lower(), str(c).strip()))
    for col in ("Name", "Account", "Stage", "Owner"):
        if col not in df:
            df[col] = "(unknown)"
    if "Amount" in df:
        df["Amount"] = parse_amount(df["Amount"])
    else:
        df["Amount"] = 0.0
    df["CloseDate"] = pd.to_datetime(df.get("CloseDate"), errors="coerce")
    df["Probability"] = pd.to_numeric(
        df.get("Probability", pd.Series(dtype=float)).astype(str).str.replace("%", ""),
        errors="coerce",
    )
    return df


def sample_data():
    from dashboard.sample_data import generate_sample_data

    dataset = generate_sample_data(seed=42, plan_year=PLAN_YEAR)
    opp_records = [
        {
            "_oppId": o.opportunity_id,
            "Opportunity Name": o.name,
            "Account Name": o.account_name,
            "Stage": o.stage,
            "Amount": o.cad_amount if o.cad_amount is not None else (o.original_amount if o.original_currency == "CAD" else 0.0),
            "Close Date": o.close_date,
            "Probability (%)": o.probability if o.probability is not None else "",
            "Opportunity Owner": o.owner,
            "Next Step": o.next_step or "",
        }
        for o in dataset.opportunities
    ]
    prod_records = [
        {
            "_oppId": p.opportunity_id,
            "Product": p.product_name,
            "Estimated Total": p.cad_amount if p.cad_amount is not None else p.original_amount,
        }
        for p in dataset.products
    ]
    return pd.DataFrame(opp_records), pd.DataFrame(prod_records)


DATA_FILE = Path(__file__).parent / "data" / "opportunities.json"


def split_payload(data):
    """Extension payload is {opportunities, products}; an old-style plain list is opportunities only."""
    if isinstance(data, dict):
        return data.get("opportunities", []), data.get("products", [])
    return data, []


@st.cache_resource
def start_receiver():
    """Local listener (127.0.0.1:8502) that the browser extension posts query results to."""

    class Handler(BaseHTTPRequestHandler):
        def _cors(self):
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")

        def do_OPTIONS(self):
            self.send_response(204)
            self._cors()
            self.end_headers()

        def do_POST(self):
            body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
            DATA_FILE.parent.mkdir(exist_ok=True)
            DATA_FILE.write_bytes(body)
            opps, prods = split_payload(json.loads(body))
            pd.DataFrame(opps).to_csv(DATA_FILE.with_suffix(".csv"), index=False)
            if prods:
                pd.DataFrame(prods).to_csv(DATA_FILE.with_name("products.csv"), index=False)
            self.send_response(200)
            self._cors()
            self.end_headers()
            self.wfile.write(b"ok")

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 8502), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def load_extension_data():
    opps, prods = split_payload(json.loads(DATA_FILE.read_text()))
    df = pd.json_normalize(opps)
    df = df.drop(columns=[c for c in df.columns if c.endswith("attributes")], errors="ignore")
    return df, (pd.DataFrame(prods) if prods else None)


# ---------------- Sidebar: data source ----------------
st.sidebar.header("Data source")
source = st.sidebar.radio("Load from", ["Browser extension", "Sample data"])

raw = None
products = None
if source == "Browser extension":
    start_receiver()
    st.sidebar.caption("Click the extension in your browser while on IBM Sales Cloud, then press Refresh here.")
    st.sidebar.button("Refresh")
    if DATA_FILE.exists():
        raw, products = load_extension_data()
    else:
        st.sidebar.info("No data received yet.")
else:
    raw, products = sample_data()

st.title("Sales Opportunities")
if source == "Sample data":
    st.warning("⚠️ **SAMPLE DATA** — Synthetic dataset loaded for development and testing.")
if raw is None:
    st.info("Choose a data source in the sidebar to get started.")
    st.stop()

df = normalize(raw)
df["Total Amount"] = df["Amount"]

report_base = df.copy()

# ---------------- Product split (Security only) ----------------
CLASSIFY_FILE = Path(__file__).parent / "data" / "security_products.json"


def load_classification():
    if CLASSIFY_FILE.exists():
        d = json.loads(CLASSIFY_FILE.read_text())
        return (set(d.get("security", [])), set(d.get("not_security", [])),
                set(d.get("oem", [])), set(d.get("not_oem", [])))
    return set(), set(), set(), set()


if products is not None and not products.empty:
    st.sidebar.header("Product split")
    pcols = [c for c in products.columns if c != "_oppId"]
    name_guess = [c for c in pcols if c.lower() in ("product", "product name")] or \
                 [c for c in pcols if "product" in c.lower() and "family" not in c.lower()] or pcols
    amt_guess = [c for c in pcols if any(k in c.lower() for k in ("estimated total", "total price", "sales price", "amount", "price", "total"))] or pcols
    name_col = st.sidebar.selectbox("Product name column", pcols, index=pcols.index(name_guess[0]))
    amt_col = st.sidebar.selectbox("Product amount column", pcols, index=pcols.index(amt_guess[0]))

    pm = products.copy()
    pm["_amt"] = parse_amount(pm[amt_col])
    pm["_name"] = pm[name_col].astype(str).str.strip()

    sec_set, not_set, oem_set, not_oem = load_classification()

    def status(n):
        if n not in sec_set and n not in not_set:
            return "NEW"
        if n not in oem_set and n not in not_oem:
            return "NEW"
        return "Security" if n in sec_set else "Other"

    # where each product is used: client and opportunity names, to make it easier to decide
    _id = "_oppId" if "_oppId" in df else "Opportunity Legacy Id"
    pm["_client"] = pm["_oppId"].map(df.set_index(_id)["Account"]).fillna("")
    pm["_opp"] = pm["_oppId"].map(df.set_index(_id)["Name"]).fillna("")
    join = lambda s: "; ".join(sorted({x for x in s if x}))
    summary = pm.groupby("_name").agg(Lines=("_amt", "size"), Total=("_amt", "sum"),
                                      Clients=("_client", join), Opportunities=("_opp", join)).reset_index()
    summary["Status"] = summary["_name"].map(status)
    n_new = int((summary["Status"] == "NEW").sum())

    with st.expander(f"Which products are Security / OEM?  ({n_new} new to classify)", expanded=n_new > 0):
        if n_new:
            st.warning(f"{n_new} product(s) have not been classified yet. Tick the Security / OEM boxes that apply and click Save. Until then they count as not OEM (Security keeps your earlier choices).")
        editor = summary.rename(columns={"_name": "Product"}).copy()
        # Security: keep the saved choice; only suggest a tick for products never classified
        editor["Security"] = [(p in sec_set) or (p not in not_set and "security" in p.lower()) for p in editor["Product"]]
        editor["OEM"] = [p in oem_set for p in editor["Product"]]
        editor = editor.sort_values(["Status", "Product"], key=lambda c: c.map({"NEW": 0, "Security": 1, "Other": 2}) if c.name == "Status" else c)
        edited = st.data_editor(
            editor[["Security", "OEM", "Product", "Clients", "Opportunities", "Status", "Lines", "Total"]],
            hide_index=True, width="stretch",
            key=f"prod_editor_{len(sec_set)}_{len(not_set)}_{len(oem_set)}_{len(not_oem)}_{len(summary)}",
            disabled=["Product", "Clients", "Opportunities", "Status", "Lines", "Total"],
            column_config={
                "Total": st.column_config.NumberColumn("Total (CAD)", format="dollar", step=1),
                "Clients": st.column_config.TextColumn("Client name", width="medium"),
                "Opportunities": st.column_config.TextColumn("Opportunity description", width="large"),
            },
        )
        if st.button("Save classification"):
            CLASSIFY_FILE.parent.mkdir(exist_ok=True)
            # keep earlier choices for products not in the current data
            known = set(edited["Product"])
            out = {
                "security": sorted((sec_set - known) | set(edited.loc[edited["Security"], "Product"])),
                "not_security": sorted((not_set - known) | set(edited.loc[~edited["Security"], "Product"])),
                "oem": sorted((oem_set - known) | set(edited.loc[edited["OEM"], "Product"])),
                "not_oem": sorted((not_oem - known) | set(edited.loc[~edited["OEM"], "Product"])),
            }
            CLASSIFY_FILE.write_text(json.dumps(out, indent=2))
            st.rerun()

    sec = pm[pm["_name"].isin(sec_set)].groupby("_oppId")["_amt"].sum()
    id_col = "_oppId" if "_oppId" in df else "Opportunity Legacy Id"
    df["Security Amount"] = df[id_col].map(sec).fillna(0)
    oem = pm[pm["_name"].isin(oem_set)].groupby("_oppId")["_amt"].sum()
    df["OEM Amount"] = df[id_col].map(oem).fillna(0)
    if not sec_set:
        st.info("No products are marked as Security yet. Tick them in 'Which products are Security?' and click Save.")

# ---------------- Report (same view as the downloadable file) ----------------
init = {"q": [], "c": [], "s": [], "o": [], "b": "sec" if "Security Amount" in df.columns else "tot"}
pipe_target = st.sidebar.number_input("Pipe target 4x ($M CAD)", value=PIPE_TARGET_M, step=1.0, min_value=0.0,
                                      help="Shown in the Target Deals table. Default 24 comes from 2027 Target Deals.xlsx.")
report_html = build_report(df, init, PLAN_YEAR, pipe_target)
st.iframe(report_html, height="content")

st.sidebar.divider()
st.sidebar.download_button(
    "Download report (HTML)",
    data=report_html,
    file_name="sales_opportunities_report.html",
    mime="text/html",
    help="The same view as on this page, as one file you can send. Opens in any browser.",
)
