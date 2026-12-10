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
    for token in ("simple_salesforce", "load_salesforce", "SOQL", "os.getenv", "SF_ACCESS_TOKEN", "file_uploader", "read_excel"):
        assert token not in src
    reqs = (ROOT / "requirements.txt").read_text()
    assert "simple-salesforce" not in reqs
    assert "openpyxl" not in reqs


def test_sample_data_runs_without_exceptions(no_listener):
    at = run_sample(no_listener)
    assert [e.value for e in at.exception] == []
    # Milestone 4 intentionally renamed the page (was "Sales Opportunities").
    assert at.title[0].value == "Sales Cloud Manager Dashboard"


def test_source_options_supported_data_sources_only(no_listener):
    at = run_sample(no_listener)
    assert list(at.sidebar.radio[0].options) == ["Browser extension", "Sample data"]


def test_sample_data_uses_milestone3_generator(no_listener):
    at = run_sample(no_listener)
    assert not at.exception
    # Verify SAMPLE DATA warning is rendered
    warnings = [w.value for w in at.warning]
    assert any("SAMPLE DATA" in w for w in warnings)


def test_streamlit_config_is_local_only():
    cfg = tomllib.loads((ROOT / ".streamlit" / "config.toml").read_text())
    assert cfg["server"]["address"] == "127.0.0.1"
    assert cfg["server"]["port"] == 8501
    assert cfg["server"]["headless"] is True
    assert cfg["browser"]["gatherUsageStats"] is False


def test_report_is_built_from_sample_data(no_listener):
    at = run_sample(no_listener)
    assert not at.exception
    # Milestone 4 intentionally removed the fixed "Pipe target 4x ($M CAD)" sidebar input: targets are now configured
    # per employee/team. The report export section is the replacement for the original "build report" step.
    assert not [n for n in at.sidebar.number_input if "4x" in n.label]
    assert [b.label for b in at.button if b.label == "Prepare report"] == ["Prepare report"]
