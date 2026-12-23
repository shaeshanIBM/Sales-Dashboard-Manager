# Sales Dashboard Manager — Developer Guide

**Audience:** an engineer who maintains or extends the dashboard. Read [ARCHITECTURE.md](ARCHITECTURE.md) for the design, [SECURITY_AND_PRIVACY.md](SECURITY_AND_PRIVACY.md) for the safeguards you must not weaken, and [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md) for what is unproven.

<!-- release-version: 1.0.0-rc.2 -->

## 1. Set up a development checkout

```bash
./install.sh --dev --locked          # exact verified versions (CPython 3.14.5, macOS arm64); or without --locked for latest
.venv/bin/python scripts/verify_install.py --dev
```

Optional tools used only by tests: **Node.js** (≥ 18; v26.5.0 verified) for the JavaScript/extension tests and **Google Chrome** for headless-render checks. Without them those tests skip (with a reason), they do not fail.

## 2. Ground rules

1. **Synthetic data only.** Tests, fixtures and verifiers use fictional names and records. Never put real opportunities, employee names, credentials or captured ISC pages in the repository.
2. **No live access.** Nothing in development connects to IBM Sales Cloud. Live selector calibration is a separate, authorised, supervised activity ([MANAGER_HANDOVER.md](MANAGER_HANDOVER.md) section 6).
3. **Do not weaken safeguards:** the production gate (`gateProduction()` in `extension/collector_execution.js`), receiver authentication/Origin/Host checks, loopback-only binding, extension least-privilege manifest, all-or-nothing payload validation, and sample/production separation. The test suite, `verify_m7_5_acceptance.py` (SEC-9, SEC-10, STA-3) and `build_release.py verify` (SAF-1, SAF-2) each assert them.
4. **Unavailable is never zero.** Missing amounts, targets and credited sales stay `None`/"N/A" and are never treated as `$0`.
5. **One calculation engine.** Add or change maths only in `dashboard/metrics.py`; `viewmodel.py` and `app.py` format and lay out. `dashboard/report_core.js` must stay equal to Python (`tests/test_js_parity.py`).
6. **Nothing is committed or pushed by tooling.** Committing is the owner's decision.

## 3. Repository map

See [MANAGER_HANDOVER.md](MANAGER_HANDOVER.md) section 4 and [ARCHITECTURE.md](ARCHITECTURE.md) section 3. Tests live in `tests/` (fixtures in `tests/fixtures/`, Node runners in `tests/js/`). `tests/conftest.py` redirects data/config folders to temporary directories (`SALES_DASHBOARD_DATA_DIR`, `SALES_DASHBOARD_CONFIG_DIR`) so tests never touch your real files.

## 4. Test and verify

Run these **one at a time with the dashboard stopped** (several bind port 8502).

| Purpose | Command |
|---|---|
| Fast syntax | `.venv/bin/python -m compileall -q app.py dashboard scripts tests`; `for f in extension/*.js dashboard/report_core.js tests/js/*.js; do node --check "$f"; done` |
| Full suite (~4–5 min) | `.venv/bin/python -m pytest tests/ -q -p no:cacheprovider` |
| Release-build tests only | `.venv/bin/python -m pytest tests/test_release.py -q -p no:cacheprovider` |
| Calculation and dashboard consistency | `.venv/bin/python scripts/verify_metrics.py`; `.venv/bin/python scripts/verify_dashboard.py` |
| Installation | `.venv/bin/python scripts/verify_install.py --dev`; `.venv/bin/python scripts/smoke_test.py` |
| Consolidated offline acceptance (~4.5 min) | `.venv/bin/python scripts/verify_m7_5_acceptance.py` (PASS/FAIL/SKIPPED/WARN per check) |
| Performance (informational) | `.venv/bin/python scripts/benchmark_m7_3.py` |

Minimum after **any** change: `verify_install.py --dev`, the full pytest suite, `verify_metrics.py`, `verify_dashboard.py`. After a change to the extension, receiver, installer, launcher or security-relevant files, also `verify_m7_5_acceptance.py`.

If you add or remove tests, the release test count changes: rebuild and update `release-test-count` in [RELEASE_NOTES.md](RELEASE_NOTES.md) — `build_release.py verify` (DOC-4) fails until the documented and recorded counts agree.

## 5. Change recipes

| Change | Where | Then |
|---|---|---|
| Calculation rule / stage mapping | `dashboard/metrics.py` (`STAGE_MAPPING`), wording in `viewmodel.py` | Update tests and `scripts/verify_metrics.py`; update the JS port if semantics change; re-run section 4 |
| New dashboard element | `viewmodel.py` first (pure, testable), then `app.py` | Add AppTest/view-model tests; update [USER_GUIDE.md](USER_GUIDE.md) |
| Team/target rules | `dashboard/config.py`, `target_editor.py`, `onboarding.py` | `tests/test_targets.py`, `tests/test_onboarding.py`; [CONFIGURATION_GUIDE.md](CONFIGURATION_GUIDE.md) |
| Payload schema | `dashboard/models.py`, `config.py`, `receiver.py`, `extension/…` payload adapter | Bump schema deliberately; update all fixtures; old snapshots show "membership unavailable" |
| Dependencies | `requirements*.txt` and the two `*.lock.txt` files | Re-verify on a clean venv; rebuild the wheelhouse; re-run everything |
| Installer/launcher | `install.sh`, `scripts/launcher.py`, `launch.sh` | `tests/test_installation.py`, `tests/test_launcher.py`; clean-install run (section 7) |

## 6. Updating the dependency locks

The lock files are the transitive closure of `requirements.txt` / `requirements-dev.txt` at the versions that were installed and tested. To refresh them: create a clean venv, install the `*.txt` files, run the full verification, then regenerate the closure (an `importlib.metadata` walk from `streamlit pandas plotly numpy` and from `pytest`, as in M8.6) and replace the pins. Never edit a pin without re-running the full verification on the same interpreter. The wheelhouse must be rebuilt after any change.

## 7. Building and verifying a release candidate

```bash
# 1. Everything green first (section 4), documents updated, VERSION and release-test-count correct.
.venv/bin/python scripts/build_release.py build --with-wheelhouse     # needs a package index once
.venv/bin/python scripts/build_release.py verify dist/sales-dashboard-manager-<version>.tar.gz

# 2. Prove a clean offline install from the archive (never from the development folder):
mkdir /tmp/rc_check && tar -xzf dist/sales-dashboard-manager-<version>.tar.gz -C /tmp/rc_check
cd /tmp/rc_check/sales-dashboard-manager-<version>
./install.sh --python python3.14 --wheelhouse wheelhouse --dev --smoke-test
.venv/bin/python scripts/build_release.py verify . --installed --count-tests
.venv/bin/python -m pytest tests/ -q -p no:cacheprovider
```

Details of the manifest and checks: [DISTRIBUTION_MANIFEST.md](DISTRIBUTION_MANIFEST.md). The build refuses to run if an excluded kind of file or a local employee name/receiver secret would be distributed.

## 8. Known engineering gaps to be aware of

- **L9** — the real installed extension cannot pair because Chrome sends no `Origin` on extension `GET` requests and the receiver rejects Origin-less `GET /identity`/`/config`. Any remedy changes the receiver's authentication policy and needs an owner/security decision first ([KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md) L9).
- Committed verifiers cannot load the real extension (`verify_m6_4_acceptance.py` UNAVAILABLE; `verify_m7_5_acceptance.py` VER-4 SKIPPED). An ad-hoc CDP `Extensions.loadUnpacked` harness was used in M8.5 and not committed.
- Selectors, stage vocabulary and period mapping are assumptions until live calibration.
