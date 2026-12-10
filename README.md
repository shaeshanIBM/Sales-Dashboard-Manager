# IBM Sales Cloud Manager Dashboard

A local manager sales dashboard for **Dhruva Suthar** and the sales team (Christian Couture, Steve Drennan, Serge Mélone, Himanshu Sawhney).

## Architecture Overview

```
sales_dashboard_manager/
├── app.py                      # Streamlit dashboard application (port 8501)
├── report_template.html        # Interactive HTML report template
├── config/
│   ├── employees.example.json  # Committed template with fictional employees
│   ├── targets.example.json    # Committed template with target structure
│   └── employees.json          # Local gitignored employee configuration
├── dashboard/
│   ├── __init__.py             # Public package exports
│   ├── models.py               # Core data models & verification status enums
│   ├── membership.py           # Accent/case/whitespace name normalization & matcher
│   ├── association.py          # Opportunity association, deduplication & filtering
│   ├── config.py               # Configuration loaders & v1/v2 payload parser
│   ├── metrics.py              # Financial calculation engine & data quality diagnostics
│   └── sample_data.py          # Deterministic synthetic data generator (Scenarios A-J)
├── scripts/
│   └── verify_metrics.py       # Developer calculation verification CLI utility
├── extension/                  # Chrome/Edge extension (Milestone 5)
└── tests/                      # Automated test suite (72 tests)
```

## Key Modules and Concepts

### 1. Account Team Membership Inclusion
Inclusion in manager and employee views is determined by **Account Team membership**, not Opportunity Owner alone.
- An opportunity belongs to an Account (by Salesforce `account_id`).
- When the Account Team is verified, the opportunity inherits the matched configured employee IDs.
- Opportunities on verified accounts with no configured employees are excluded from individual views.
- Unverified accounts (`UNVERIFIED`, `TIMEOUT`, `ACCESS_DENIED`, `PARSING_ERROR`, `LEGACY_UNAVAILABLE`) are distinguished from verified empty / no-match accounts.

### 2. Name Normalization & Matching (`dashboard/membership.py`)
- Unicode NFKD decomposition + accent/diacritical mark stripping.
- Case folding (`lower()`) and whitespace collapse/trimming.
- Exact normalized full-name matching against display names and configured aliases.
- Rejection of partial or first-name-only matches (e.g. `Christian` will not match `Christian Couture`).
- Configuration conflict detection for duplicate identifiers or overlapping aliases.

### 3. Deduplication & Conflict Detection (`dashboard/association.py`)
- **Opportunities**: Deduplicated strictly by Salesforce opportunity record ID (`opportunity_id`). Name or account matching is never used.
  - Many-to-many employee associations are merged as a union.
  - Conflicting amounts or account IDs across duplicate records are detected and flagged.
- **Accounts**: Deduplicated strictly by Salesforce account record ID (`account_id`), preserving separate accounts that may have identical display names.

### 4. Deterministic Filtering Verification
Given opportunities with shared account memberships:
- Opportunity A ($1.0M CAD, Emp A & Emp B)
- Opportunity B ($0.5M CAD, Emp A)
- Opportunity C ($0.25M CAD, Emp B)
Results:
- **Employee A**: 2 opportunities = $1.5M CAD
- **Employee B**: 2 opportunities = $1.25M CAD
- **Entire Team**: 3 unique opportunities = $1.75M CAD (deduplicated)

### 5. Calculation Engine & Financial Formulas (`dashboard/metrics.py`)
- **Stage Normalization**: Explicit mappings for `Open`, `Closed Won`, `Closed Lost`, and `Unknown`. Unknown stages remain `Unknown` and are never assumed Open.
- **Qualified Pipeline**: Open opportunities meeting explicit stage criteria (`Qualify`, `Qualification`, `Proposal`, `Negotiation`). `Prospecting` is Open but not Qualified.
- **Weighted Pipeline**: `Sum(Opportunity CAD Amount * Normalized Probability)` for open opportunities with valid probabilities. Missing probabilities are tracked without inventing values.
- **Win Rate**: `Closed Won Count / (Closed Won Count + Closed Lost Count) * 100`. Returns `None` if no closed deals.
- **Pipeline Target Attainment (%)**: `Associated Open Pipeline / Pipeline Target * 100`. Not capped at 100%.
- **Pipeline Coverage (x)**: `Associated Open Pipeline / Annual Sales Quota`.
- **Official Quota Attainment (%)**: `Verified Credited Sales / Sales Quota * 100`. Returns `None` (unavailable) when credited sales is unverified, because Account Team membership alone does not establish official sales credit.
- **Associated Closed-Won Proxy (%)**: `Associated Closed-Won Value / Sales Quota * 100` (clearly identified as an associated-sales proxy).
- **Security & OEM Calculations**: Product classifications are independent and may overlap. Product line amounts are extracted and joined by stable IDs without duplicating opportunity amounts.
- **Quarterly & Annual Performance**: Opportunities are assigned to quarters (Q1-Q4) by close date; quarterly and annual totals reconcile exactly.

### 6. Synthetic Data Generator (`dashboard/sample_data.py`)
- **Seed Determinism**: Fixed seed (`seed=42`) generates identical records and financial results.
- **Scale**: 125 fictional opportunities, 28 accounts, 5 employees, 206 product lines.
- **Scenarios A–J**: Covers single employee associations, shared memberships, unrelated accounts, unverified access error states, duplicate and conflicting IDs, duplicate account names, multi-currency (CAD, USD converted, EUR unconverted), missing targets, incomplete product extractions, and empty employee views.
- **Sample Isolation**: Persistent `SAMPLE DATA` banner and metadata tags prevent synthetic data from mixing with production data.

## Testing and Verification

Run the developer verification CLI utility:

```bash
python3 scripts/verify_metrics.py
```

Run the full automated test suite (72 tests):

```bash
.venv/bin/python -m pytest -v
```

Run the baseline Streamlit test:

```bash
.venv/bin/python -m pytest tests/test_baseline.py
```

Launch the local Streamlit dashboard:

```bash
.venv/bin/streamlit run app.py
```
Open `http://127.0.0.1:8501` in your browser.
