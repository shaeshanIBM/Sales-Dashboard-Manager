"""Milestone 1 baseline tests. Synthetic data only; no network, no Salesforce."""
import http.server
import py_compile
import tomllib
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parent.parent
APP = str(ROOT / "app.py")


class _DummyServer:
    """Stands in for HTTPServer so tests never bind port 8502."""

    def __init__(self, *a, **k):
        pass

    def serve_forever(self):
        pass


@pytest.fixture
def no_listener(monkeypatch):
    monkeypatch.setattr(http.server, "HTTPServer", _DummyServer)


def run_sample(no_listener):
    at = AppTest.from_file(APP, default_timeout=120).run()
    at.sidebar.radio[0].set_value("Sample data").run()
    return at


def test_app_compiles():
    py_compile.compile(APP, doraise=True)


def test_salesforce_api_removed():
    src = Path(APP).read_text()
    for token in ("simple_salesforce", "load_salesforce", "SOQL", "os.getenv", "SF_ACCESS_TOKEN"):
        assert token not in src
    assert "simple-salesforce" not in (ROOT / "requirements.txt").read_text()


def test_sample_data_runs_without_exceptions(no_listener):
    at = run_sample(no_listener)
    assert [e.value for e in at.exception] == []
    assert at.title[0].value == "Sales Opportunities"


def test_source_options_exclude_salesforce_api(no_listener):
    at = run_sample(no_listener)
    assert list(at.sidebar.radio[0].options) == ["Browser extension", "Upload CSV/Excel", "Sample data"]


def test_streamlit_config_is_local_only():
    cfg = tomllib.loads((ROOT / ".streamlit" / "config.toml").read_text())
    assert cfg["server"]["address"] == "127.0.0.1"
    assert cfg["server"]["port"] == 8501
    assert cfg["server"]["headless"] is True
    assert cfg["browser"]["gatherUsageStats"] is False


def test_report_is_built_from_sample_data(no_listener):
    at = run_sample(no_listener)
    assert not at.exception
    assert at.sidebar.number_input[0].label == "Pipe target 4x ($M CAD)"  # rendered after build_report inputs
