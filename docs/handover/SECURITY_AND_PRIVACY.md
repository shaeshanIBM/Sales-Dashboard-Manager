# Sales Dashboard Manager — Security and Privacy

**Audience:** the manager who owns the data, and anyone reviewing the tool's security posture.
**Honest status:** the controls below are verified by automated tests **offline, with synthetic data**. The tool has **not** been assessed by an IBM security or privacy team, and it has **not** been run against the live IBM Sales Cloud. Obtain whatever approvals IBM policy requires before live use (see [ACCEPTANCE_CHECKLIST.md](ACCEPTANCE_CHECKLIST.md)).

---

## 1. What the tool is, and is not

| It is | It is not |
|---|---|
| A local analytical dashboard on your own computer. | A web service, shared server or cloud app. |
| A viewer of opportunities the extension could read in **your own** signed-in browser session. | A way to sign in as someone else. |
| Read-only toward Sales Cloud. | Able to change, create or delete anything in Sales Cloud. |

**Employee views are analytical filters, not account impersonation.** Choosing "Taylor Vance" in the selector means "show the locally stored opportunities that list Taylor Vance on the Opportunity Team". It does not use Taylor's identity, permissions, or credentials, and it cannot show anything that was not already collected under *your* access. (Names in this document are fictional.)

## 2. Data handled

| Data | Where it comes from | Where it lives | Sensitivity |
|---|---|---|---|
| Opportunity records (ID, name, account, stage, amount, close date, probability, product lines) | Collected by the extension (not yet enabled live) | `data/opportunities.json` | Client-confidential commercial data |
| Opportunity Team membership | Opportunity Team of each opportunity | Same file; only names that match the configured team are kept | Personnel association |
| Team list (names, aliases) | You | `config/employees.json` | Internal personnel data |
| Targets and quotas | You | `config/targets.json` | Internal, confidential |
| Product Security/OEM decisions | You | `data/security_products.json` | Low |
| Receiver secret and pairing credentials (hashed) | Generated locally | `data/.receiver_secret`, `data/.receiver_pairings.json` | Secret |
| Backups of team, targets, classification | `scripts/onboarding.py --backup` | `config/backups/` | Same as the originals |
| HTML reports you generate | You | Wherever you save the download | Contains opportunity data (team report: **all** of it) |

**Not handled:** no Salesforce/IBM passwords, tokens, cookies or SSO artefacts are read, stored or transmitted by this project. `salesforce_user_id` in the team file is optional and may be `null`.

## 3. Network exposure

- Dashboard: `127.0.0.1:8501` only (`.streamlit/config.toml`, launcher).
- Receiver: `127.0.0.1:8502` only; the code refuses any other host.
- The Python application modules (`app.py`, `dashboard/`) import no outbound network libraries. The launcher uses a local-only health check. The only outbound traffic is `pip` during installation.
- The dashboard's Streamlit usage statistics are switched off, and the "Deploy" toolbar is hidden. **Do not deploy or expose this application.**
- The extension requests host permission only for `http://127.0.0.1:8502/*`.
- The generated report is one self-contained HTML file with no internet calls.

## 4. Local receiver authentication

Summary (details: [ARCHITECTURE.md](ARCHITECTURE.md) section 7):

| Control | Detail |
|---|---|
| Shared secret | 32 random bytes (URL-safe), created on first use, file mode `0600`, must not be a symlink, constant-time comparison. |
| Pairing | Explicit, user-initiated; short-lived (10 min) request; the **dashboard user must approve** it in the sidebar; one-time credential pickup; credentials expire after 24 hours; only SHA-256 hashes stored; revocable (sidebar → **Extension pairing**). |
| Origin allow-list | Exact `chrome-extension://<32 letters a–p>` values in `SALES_DASHBOARD_ALLOWED_ORIGINS`; `*` is refused. Without the variable no extension origin is accepted. |
| Host check | One `Host` header exactly equal to `127.0.0.1:<port>` (defence against DNS rebinding). |
| Input limits | 5 MiB body; record-count caps; JSON duplicate keys and non-standard numbers rejected; 5-second socket timeout. |
| Fail closed | Unreadable pairing store → 503 and nothing written. Invalid payloads are rejected whole; the previous snapshot stays. |
| Replay / ordering | Idempotent collection IDs; same ID with different content rejected; older-than-stored submissions rejected. |
| Rotation | Sidebar → **Local production sales data** → **Revoke receiver secret** (the old secret is atomically replaced by a new random one). Sidebar → **Extension pairing** → **Revoke paired credentials**. |
| Diagnostics | `data/receiver_status.json` stores outcome and a short reason only — never submitted content. |

**Limit of this model:** the receiver trusts any process running as **your own macOS user** that can read `data/.receiver_secret`. It protects against other websites, other network hosts and other local users (with file permissions), not against malware already running as you.

## 5. Local storage protections

- `data/` and `config/` are created `0700` by the installer; receiver-written files are `0600` and written atomically.
- `scripts/onboarding.py --validate` warns if the team file is world-writable.
- Git ignores `data/`, `config/employees.json`, `config/targets.json`, `config/backups/`, `config/*.bak`, `config/*.local.json`, `.receiver_secret`, `.receiver_pairings.json`, `.dashboard.pid`, `.env*`, `*.key`, `*.pem`, `*.log`, `logs/`, `exports/`, and image/CSV/XLSX files (`*.png`, `*.jpg`, `*.jpeg`, `*.csv`, `*.xlsx`).
- **Resolved (M8.4 cleanup):** `config/backups/` is now git-ignored (verified with `git check-ignore`, and enforced by check GIT-1 in `scripts/verify_install.py`). No sensitive file is tracked by Git. Backup files still contain real team names and targets, so keep them out of shared folders and out of hand-made copies of the project folder. Git-based release packages (`git archive`) contain only tracked files and therefore exclude them.
- The repository's example files (`config/employees.example.json`, `config/targets.example.json`) contain **fictional** names only.
- FileVault (full-disk encryption) and an automatic screen lock are the user's responsibility; the tool does not encrypt its files itself.

## 6. Retention and deletion

| To remove… | Do |
|---|---|
| Collected sales data | Sidebar → **Local production sales data** → tick **Confirm clear production sales data** → **Clear local sales data** (removes `data/opportunities.json` and legacy CSV exports, and the production status record). |
| Receiver access | **Revoke receiver secret**; **Revoke paired credentials**; remove the extension from the browser. |
| Everything | Delete the project folder after backing up what you need; securely delete reports and backups you no longer need. |

There is no automatic retention schedule. Stored data is replaced on each successful collection; a snapshot older than 24 hours is flagged stale, but not deleted.

## 7. Report sharing

- A **selected-employee report** contains that person's associated opportunities.
- An **Entire Team report** contains all underlying team data. The dashboard requires a tick-box confirmation: *"I understand this file contains underlying team data and I am authorised to share it."*
- Hiding a view inside the report is not a security control; the data is in the file.
- Sample-data reports are prefixed `SAMPLE_` and bannered.
- Treat reports like any other confidential sales document: share only through approved IBM channels.

## 8. Privacy considerations for the team

- The dashboard associates people with opportunities by Opportunity Team membership. It is **not** a performance rating system and does not compute official sales credit. Pipeline target attainment is an internal planning indicator; official quota attainment is deliberately **Unavailable**.
- Check IBM policy and local labour/privacy rules about analysing direct reports' deal associations before live use; this handover does not provide that approval.
- The extension keeps only names that match the configured team on the verified path; the receiver additionally discards other names when storing.

## 9. Secure-development controls evidenced

Offline tests cover: loopback binding, host/origin checks, token and pairing flows, limits, payload rejection cases, atomic writes, file permissions, absence of secrets in status output, no membership by owner/account, sample/production separation, report confidentiality prompt. See [TEST_EVIDENCE.md](TEST_EVIDENCE.md).

## 10. Open security items

1. ~~`config/backups/` not git-ignored~~ — resolved (above).
2. No independent security review or penetration test.
3. No review of the extension against IBM browser-extension / data-handling policy.
4. Live use of the extension against Sales Cloud requires IBM authorisation and is outstanding ([KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md)).
5. Dependency versions are unpinned in `requirements.txt` (`streamlit`, `pandas`, `plotly`, `numpy`); vulnerability scanning of installed versions is not part of the verification scripts.
6. **Owner decision outstanding (real names in Git history):** the working tree and the next commit contain **fictional names only** (source constants were replaced, `scripts/onboarding.py --init-template` takes names from `--manager-name` / `--direct-report` or uses fictional placeholders, and tests use fictional names). Earlier commits still contain the real manager/direct-report names in `README.md`, `PROJECT_PLAN.md`, `MILESTONE_5_HANDOFF.md`, `dashboard/membership.py` and `tests/test_membership.py` (organisational names only: no targets, opportunity data or financial values). History was **not** rewritten. If the repository will ever leave the team, the owner must decide whether to rewrite history; do that deliberately, outside this project's automation.
