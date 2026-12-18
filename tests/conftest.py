"""Shared test fixtures.

Every test runs against temporary storage directories (via the SALES_DASHBOARD_* environment
overrides), so no test can read or overwrite the developer's real local configuration, targets,
classifications or received data.
"""
from __future__ import annotations

import http.server
import json

import pytest

from dashboard import paths
from dashboard.datasets import load_sample_dataset
from dashboard.sample_data import generate_sample_data


class DummyServer:
    """Stands in for HTTPServer so UI tests never bind port 8502."""

    def __init__(self, *a, **k):
        pass

    def serve_forever(self):
        pass


@pytest.fixture(autouse=True)
def isolated_storage(tmp_path, monkeypatch):
    data = tmp_path / "data"
    cfg = tmp_path / "config"
    data.mkdir()
    cfg.mkdir()
    monkeypatch.setenv("SALES_DASHBOARD_DATA_DIR", str(data))
    monkeypatch.setenv("SALES_DASHBOARD_CONFIG_DIR", str(cfg))
    return tmp_path


@pytest.fixture
def no_listener(monkeypatch):
    monkeypatch.setattr(http.server, "HTTPServer", DummyServer)


@pytest.fixture
def sample_ds():
    return load_sample_dataset()


def _employee_json(employees):
    def one(e):
        return {"employee_id": e.employee_id, "display_name": e.display_name, "role": e.role.value,
                "aliases": list(e.aliases), "salesforce_user_id": None}
    return {"schema_version": "1.0", "manager": one(employees[0]), "direct_reports": [one(e) for e in employees[1:]]}


@pytest.fixture
def write_production_employees():
    """Writes a local employee configuration (using the FICTIONAL sample employees) to the temp config dir."""
    def _write():
        base = generate_sample_data(seed=42, plan_year=2027)
        paths.production_employees_file().write_text(json.dumps(_employee_json(base.employees)))
        return base
    return _write


@pytest.fixture
def write_production_payload(write_production_employees):
    """Writes the synthetic v3.0 payload (opportunity-level memberships) as if it had been received from the browser extension."""
    def _write():
        base = write_production_employees()
        paths.production_payload_file().write_text(json.dumps(base.to_payload_dict()))
        return base
    return _write
