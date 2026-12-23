# Sales Dashboard Manager — Distribution Manifest

<!-- release-version: 1.0.0-rc.2 -->

**Release:** 1.0.0-rc.2 (offline release candidate). The machine-readable manifest is generated at build time and shipped **inside** the package as `RELEASE_MANIFEST.json` (with `SHA256SUMS`); this document explains what it lists, what is excluded and how to build and check it. It is not itself a list of hashes, because a file cannot contain its own hash.

---

## 1. What the package contains

| Category (`category` in the manifest) | Contents |
|---|---|
| `application-source` | `app.py`, `report_template.html`, `.gitignore`, `.streamlit/config.toml`, `dashboard/*.py`, `dashboard/report_core.js`, `com.salesdashboard.plist` (unused template, never installed) |
| `extension` | `extension/` — Manifest V3 source: `manifest.json`, `background.js`, `collector_execution.js` (production gate), `cadence_collect.js`, `popup.*`, extraction and matching modules |
| `installer-launcher-tools` | `install.sh`, `launch.sh`, `Launch Sales Dashboard.command`, `scripts/launcher.py`, `scripts/onboarding.py`, `scripts/verify_install.py`, `scripts/smoke_test.py`, `scripts/build_release.py` |
| `example-configuration` | `config/employees.example.json`, `config/targets.example.json` (fictional) |
| `dependency-definitions` | `requirements.txt`, `requirements-dev.txt`, `requirements.lock.txt`, `requirements-dev.lock.txt`, `VERSION` |
| `runtime-dependencies` | `wheelhouse/*.whl` and `wheelhouse/WHEELHOUSE_INFO.txt` — **only** when built with `--with-wheelhouse` |
| `tests-and-verification` | `tests/` (pytest suite, fictional fixtures, Node runners), `scripts/verify_*.py`, `scripts/benchmark_m7_3.py` |
| `documentation` | `README.md`, `PROJECT_PLAN.md`, `MILESTONE_4…8_HANDOFF.md`, `docs/handover/*.md`, plus the Associate Partner quick-start in `docs/handover/` as `.html` (print source) and `.pdf` |

Every entry records `path`, `size`, `sha256`, `category` and `mode`. The top of the manifest records the version, status statement, Git commit and whether uncommitted changes existed at build time, the SHA-256 of both lock files, the wheelhouse Python/platform (if any), the number of tests collected (`tests_collected`) and the list of excluded categories.

## 2. What is excluded, and how that is enforced

| Excluded | Examples | Enforcement |
|---|---|---|
| Virtual environments | `.venv/`, `venv/` | Build **fails** if listed; `verify` fails if present |
| Credentials and pairing secrets | `data/.receiver_secret`, `.receiver_pairings.json`, `.env*`, `*.pem`, `*.key`, `secrets.toml` | same |
| Actual production opportunity data | `data/`, `exports/`, `*.csv`, `*.xlsx` | same |
| Private browser profiles, tool state | Nothing in the project creates, stores or reads a browser profile (the extension keeps its own data inside the browser); `.bob/` and `.conversations/` tool state | Tool-state folders as above. Browser profiles are excluded by construction (the file list comes only from the project's Git file list) and were absent from every package audited in M8.5/M8.6 |
| Confidential logs | `logs/`, `*.log` | same |
| Real employee/target configuration and backups | `config/employees.json`, `config/targets.json`, `config/backups/`, `config/*.local.json`, `config/*.backup.json` | same |
| Temporary files and unnecessary build artefacts | `__pycache__/`, `*.pyc`, `.pytest_cache/`, `.DS_Store`, `*.tmp`, `*.swp`, `*.bak`, `node_modules/`, `dist/`, images | same |
| Internal reference material | `sales_dashboard_share_prompt*.md` | same |
| Local private values | Any employee name/ID found in the build machine's local `config/employees.json` (other than the fictional examples), and the local receiver secret value | Build **fails** if either text appears in any file; `verify` repeats the scan where such local values exist |

The Git history of the **development repository** still holds real organisational names in earlier commits (owner decision, [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md) S2). The **package** does not include Git history.

## 3. Build (engineer, development checkout with Git)

```bash
.venv/bin/python scripts/build_release.py build --with-wheelhouse     # directory + tar.gz + .sha256 under dist/
.venv/bin/python scripts/build_release.py build --skip-test-count --no-archive --out /tmp/rc   # quick check build
```

Output (`dist/` is git-ignored):

```
dist/sales-dashboard-manager-1.0.0-rc.2/                 the package folder
dist/sales-dashboard-manager-1.0.0-rc.2.tar.gz           deterministic archive
dist/sales-dashboard-manager-1.0.0-rc.2.tar.gz.sha256    archive checksum
```

- The file list is `git ls-files --cached --others --exclude-standard`: tracked files plus untracked files that are not ignored. **Nothing is committed by the build.**
- `--with-wheelhouse` runs `pip download --only-binary=:all: --no-deps` for the two lock files and so needs a package index **once, at build time**. The wheels match the interpreter and platform that ran the build (CPython 3.14.5, macOS arm64 for this candidate).
- **Reproducibility:** entries are sorted, timestamps/ownership/modes are fixed and gzip carries no timestamp, so building the same tree twice yields a byte-identical archive (tested in `tests/test_release.py`; the same Python/zlib build is assumed). The archive hash changes whenever any included file changes — including this document.

## 4. Verify

```bash
.venv/bin/python scripts/build_release.py verify dist/sales-dashboard-manager-1.0.0-rc.2.tar.gz   # or the folder
.venv/bin/python scripts/build_release.py verify . --installed --count-tests   # inside an installed package; also re-collects tests
shasum -a 256 -c SHA256SUMS                                           # plain-tool check of every file
```

| Check | What it proves |
|---|---|
| ARC-1 | Archive SHA-256 equals its `.sha256` |
| MAN-1…4 | Manifest parses; every listed file exists with the recorded size and hash; nothing unlisted exists; `SHA256SUMS` agrees |
| EXC-1, EXC-2 | None of the excluded kinds is present; no local employee name or receiver secret appears (skipped, with a reason, where no such local value exists) |
| CMP-1…3 | All required components (installer, launcher, extension, examples, docs, tests, locks) present; regression tests included; scripts executable |
| SAF-1…4 | Extension manifest still least-privilege; `gateProduction()` still returns `ok:false`; Streamlit loopback-only; `.gitignore` still protects data/config/secrets |
| DEP-1…3 | Lock files match the manifest and pin every root requirement; the wheelhouse (if present) has a wheel for every pinned package |
| DOC-1…5 | Version agrees across `VERSION`, manifest and release notes; Markdown links and named scripts/tests/docs resolve; the **documented test count equals the count recorded in the manifest** (and, with `--count-tests`, the count pytest collects from the package) |

`--installed` is for a folder in which `install.sh` has already run: the local run-time state it creates (`.venv/`, `data/`, caches, your own `config/employees.json`, `config/targets.json`, `config/backups/`) is then not part of the distribution and is not judged (reported as `INS-1`); every distributed file is still checked. Without `--installed` any such item is a FAIL. Exit status is non-zero only if a check **FAILS**; SKIPPED checks are listed with their reason (for example `DEP-3` when the package was built without a wheelhouse).

## 5. Transfer and integrity

Send the `.tar.gz` and its `.sha256` through an approved internal channel. On receipt run `shasum -a 256 -c <archive>.sha256`, extract, then `shasum -a 256 -c SHA256SUMS` (commands in [RELEASE_NOTES.md](RELEASE_NOTES.md) section 3). The checksums detect corruption or accidental change; they are **not** a signature and do not prove who built the package.

## 6. What the manifest does not say

It lists files; it does not certify the behaviour of any of them against IBM Sales Cloud, and it makes no claim of IBM approval. See [RELEASE_NOTES.md](RELEASE_NOTES.md) sections 4, 5 and 7.
