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
│   └── config.py               # Configuration loaders & v1/v2 payload parser
├── extension/                  # Chrome/Edge extension (Milestone 4)
└── tests/                      # Automated test suite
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

## Testing and Verification

Run the full automated test suite:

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
