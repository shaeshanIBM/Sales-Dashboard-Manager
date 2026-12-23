"""Local storage locations for the dashboard.

Production files and sample-mode files are deliberately kept in separate files so
that editing sample targets or classifications can never overwrite real ones.
All locations are gitignored (`data/`, `config/employees.json`, `config/targets.json`).

The two base directories can be redirected with environment variables
(`SALES_DASHBOARD_DATA_DIR`, `SALES_DASHBOARD_CONFIG_DIR`); the automated tests use
this to run against temporary directories.
"""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def data_dir() -> Path:
    return Path(os.environ.get("SALES_DASHBOARD_DATA_DIR") or ROOT / "data")


def config_dir() -> Path:
    return Path(os.environ.get("SALES_DASHBOARD_CONFIG_DIR") or ROOT / "config")


# ---- production ----
def production_payload_file() -> Path:
    return data_dir() / "opportunities.json"


def synthetic_receiver_payload_file() -> Path:
    return data_dir() / "synthetic_received.json"


def receiver_secret_file() -> Path:
    return data_dir() / ".receiver_secret"


def receiver_pairings_file() -> Path:
    return data_dir() / ".receiver_pairings.json"


def receiver_status_file() -> Path:
    return data_dir() / "receiver_status.json"


def production_classification_file() -> Path:
    return data_dir() / "security_products.json"  # existing Milestone 1 location


def production_employees_file() -> Path:
    return config_dir() / "employees.json"


def production_targets_file() -> Path:
    return config_dir() / "targets.json"


def config_backup_dir() -> Path:
    return config_dir() / "backups"


def example_employees_file() -> Path:
    return config_dir() / "employees.example.json"


def example_targets_file() -> Path:
    return config_dir() / "targets.example.json"


def launcher_pid_file() -> Path:
    return data_dir() / ".dashboard.pid"


# ---- sample (isolated) ----
def sample_classification_file() -> Path:
    return data_dir() / "sample_security_products.json"


def sample_targets_file() -> Path:
    return data_dir() / "sample_targets.json"
