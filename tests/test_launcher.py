"""Tests for M8.2 Simplified Application Launcher.

Verifies:
1. Prerequisite verification and compatibility checks in scripts/launcher.py.
2. Strict loopback binding (127.0.0.1) and non-exposure to local network or internet.
3. Port conflict detection without terminating unrelated processes.
4. Avoidance of duplicate application instances when dashboard is already running.
5. Readiness polling, timeout handling, and clear failure reporting on premature exit.
6. Graceful shutdown procedure (--stop and signal handling) and PID file lifecycle.
7. Shell launcher script (launch.sh) and macOS double-click launcher (Launch Sales Dashboard.command).
8. Preservation of configuration files and local sales data.
"""
from __future__ import annotations

import json
import os
import signal
import socket
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

ROOT = Path(__file__).resolve().parent.parent
PY = sys.executable

from scripts.launcher import (
    DEFAULT_DASHBOARD_PORT,
    DEFAULT_HOST,
    DEFAULT_RECEIVER_PORT,
    DashboardLauncher,
    LauncherStatus,
    PrerequisiteCheckResult,
    get_pid_file,
)


@pytest.fixture
def launcher_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Provides an isolated environment for launcher testing."""
    data_dir = tmp_path / "data"
    config_dir = tmp_path / "config"
    data_dir.mkdir(parents=True, exist_ok=True)
    config_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("SALES_DASHBOARD_DATA_DIR", str(data_dir))
    monkeypatch.setenv("SALES_DASHBOARD_CONFIG_DIR", str(config_dir))
    return tmp_path, data_dir, config_dir


# ==============================================================================
# 1. Prerequisite Verification Tests
# ==============================================================================

def test_prerequisites_pass_in_healthy_environment(launcher_env):
    """Prerequisites check must pass in standard project environment."""
    launcher = DashboardLauncher(root_dir=ROOT, python_bin=PY, quiet=True)
    res = launcher.check_prerequisites()
    assert res.ok is True
    assert len(res.issues) == 0


def test_prerequisites_reject_root_execution(launcher_env, monkeypatch: pytest.MonkeyPatch):
    """Prerequisites check must fail if run as root/sudo."""
    launcher = DashboardLauncher(root_dir=ROOT, python_bin=PY, quiet=True)
    monkeypatch.setattr(os, "geteuid", lambda: 0)
    res = launcher.check_prerequisites()
    assert res.ok is False
    assert any("root" in issue.lower() or "superuser" in issue.lower() for issue in res.issues)
    assert res.remediation is not None


def test_prerequisites_detect_invalid_python(launcher_env):
    """Prerequisites check must fail if Python executable is missing."""
    fake_py = ROOT / "nonexistent" / "bin" / "python"
    with pytest.raises(FileNotFoundError):
        DashboardLauncher(root_dir=ROOT, python_bin=fake_py, quiet=True)


def test_prerequisites_detect_outdated_python(launcher_env, monkeypatch: pytest.MonkeyPatch):
    """Prerequisites check must fail when Python < 3.10 is used."""
    launcher = DashboardLauncher(root_dir=ROOT, python_bin=PY, quiet=True)
    monkeypatch.setattr(sys, "version_info", (3, 9, 7, "final", 0))

    res = launcher.check_prerequisites()
    assert res.ok is False
    assert any("3.9" in issue and "unsupported" in issue for issue in res.issues)


def test_prerequisites_detect_missing_dependencies(launcher_env, monkeypatch: pytest.MonkeyPatch):
    """Prerequisites check must report missing runtime dependencies."""
    launcher = DashboardLauncher(root_dir=ROOT, python_bin=PY, quiet=True)

    real_import = __import__

    def mock_import(name, *args, **kwargs):
        if name in ("streamlit", "pandas"):
            raise ImportError(f"No module named '{name}'")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr("builtins.__import__", mock_import)
    res = launcher.check_prerequisites()
    assert res.ok is False
    assert any("streamlit" in issue for issue in res.issues)
    assert "install.sh" in (res.remediation or "")


# ==============================================================================
# 2. Port Conflict and Unrelated Process Safeguards
# ==============================================================================

def test_detect_port_conflict_does_not_kill_unrelated_process(launcher_env):
    """If port 8501 is occupied by an unrelated socket server, detect conflict and DO NOT kill it."""
    # Start an unrelated socket server on an ephemeral port
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("127.0.0.1", 0))
    port = srv.getsockname()[1]
    srv.listen(10)

    try:
        launcher = DashboardLauncher(root_dir=ROOT, python_bin=PY, port=port, quiet=True)
        # Port is occupied by unrelated socket (not responding to Streamlit health)
        conflict_msg, is_dup = launcher.detect_conflicts()
        assert is_dup is False
        assert conflict_msg is not None
        assert f"Port {port} is already in use by another application" in conflict_msg
        assert "The launcher will not terminate unrelated processes" in conflict_msg

        # Ensure the unrelated server socket is still alive and accepting connections
        assert launcher.is_port_in_use(port) is True
    finally:
        srv.close()


def test_detect_receiver_port_conflict_when_dashboard_stopped(launcher_env):
    """If receiver port 8502 is occupied by an external service, detect conflict."""
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("127.0.0.1", 0))
    receiver_port = srv.getsockname()[1]
    srv.listen(1)

    try:
        launcher = DashboardLauncher(
            root_dir=ROOT,
            python_bin=PY,
            port=54321,  # Free port for dashboard
            receiver_port=receiver_port,
            quiet=True,
        )
        conflict_msg, is_dup = launcher.detect_conflicts()
        assert is_dup is False
        assert conflict_msg is not None
        assert f"Receiver port {receiver_port} is currently occupied" in conflict_msg
    finally:
        srv.close()


# ==============================================================================
# 3. Duplicate Instance Detection
# ==============================================================================

def test_avoid_duplicate_instance_when_healthy(launcher_env, monkeypatch: pytest.MonkeyPatch):
    """If dashboard is already responding and healthy, avoid spawning a second instance."""
    launcher = DashboardLauncher(root_dir=ROOT, python_bin=PY, open_browser=False, quiet=True)

    # Mock port in use and dashboard healthy
    monkeypatch.setattr(launcher, "is_port_in_use", lambda port: True if port == 8501 else False)
    monkeypatch.setattr(launcher, "is_dashboard_healthy", lambda: True)

    conflict_msg, is_dup = launcher.detect_conflicts()
    assert conflict_msg is None
    assert is_dup is True

    # Calling start should report already running and return 0 without spawning subprocess
    with patch("subprocess.Popen") as mock_popen:
        ret = launcher.start()
        assert ret == 0
        mock_popen.assert_not_called()


# ==============================================================================
# 4. Process Management & PID File Lifecycle
# ==============================================================================

def test_pid_file_written_and_cleaned_up(launcher_env):
    """PID file must be written on startup and cleaned up on stop."""
    launcher = DashboardLauncher(root_dir=ROOT, python_bin=PY, quiet=True)
    pid_file = get_pid_file()

    # Write a dummy alive PID (current test process PID)
    launcher._write_pid_file(os.getpid())
    assert pid_file.exists()
    assert launcher.get_stored_pid() == os.getpid()

    # Clean up
    launcher._cleanup_pid_file()
    assert not pid_file.exists()
    assert launcher.get_stored_pid() is None


def test_stale_pid_file_automatically_discarded(launcher_env):
    """If PID file references a dead PID, it should be removed automatically."""
    launcher = DashboardLauncher(root_dir=ROOT, python_bin=PY, quiet=True)
    pid_file = get_pid_file()

    # Use a high PID that definitely doesn't exist
    dead_pid = 99999999
    pid_file.write_text(f"{dead_pid}\n", encoding="utf-8")

    # get_stored_pid should detect dead process, cleanup file, and return None
    assert launcher.get_stored_pid() is None
    assert not pid_file.exists()


def test_stop_graceful_when_no_running_instance(launcher_env):
    """Stopping when no instance is running should succeed cleanly with 0."""
    launcher = DashboardLauncher(root_dir=ROOT, python_bin=PY, quiet=True)
    assert launcher.stop() == 0


class _FakeDashboardProcess:
    """Stands in for the Streamlit child: wait() blocks until terminate()/kill() is called."""

    pid = 4242

    def __init__(self) -> None:
        self._stopped = threading.Event()
        self.returncode = None
        self.terminated = False

    def wait(self, timeout=None):
        self._stopped.wait(timeout)
        return self.returncode

    def poll(self):
        return self.returncode

    def terminate(self) -> None:
        self.terminated = True
        self.returncode = -15
        self._stopped.set()

    def kill(self) -> None:
        self.returncode = -9
        self._stopped.set()


def _ready_launcher(monkeypatch: pytest.MonkeyPatch) -> DashboardLauncher:
    launcher = DashboardLauncher(root_dir=ROOT, python_bin=PY, open_browser=False, quiet=True)
    monkeypatch.setattr(launcher, "check_prerequisites", lambda: PrerequisiteCheckResult(ok=True, issues=[]))
    monkeypatch.setattr(launcher, "detect_conflicts", lambda: (None, False))
    monkeypatch.setattr(launcher, "wait_for_readiness", lambda proc: True)
    return launcher


def test_background_start_is_detached_from_the_calling_shell(launcher_env, monkeypatch: pytest.MonkeyPatch):
    """--background must start its own session and release stdout/stderr so the caller can exit or pipe freely."""
    launcher = _ready_launcher(monkeypatch)
    with patch("subprocess.Popen", return_value=_FakeDashboardProcess()) as mock_popen:
        assert launcher.start(background=True) == 0
    kwargs = mock_popen.call_args.kwargs
    assert kwargs["start_new_session"] is True
    assert kwargs["stdout"] == subprocess.DEVNULL
    assert kwargs["stderr"] == subprocess.DEVNULL


def test_foreground_ctrl_c_stops_child_and_returns(launcher_env, monkeypatch: pytest.MonkeyPatch):
    """SIGINT in foreground mode must terminate the child and return 0 without re-entering proc.wait()."""
    launcher = _ready_launcher(monkeypatch)
    fake = _FakeDashboardProcess()
    previous = {sig: signal.getsignal(sig) for sig in (signal.SIGINT, signal.SIGTERM)}
    timer = threading.Timer(0.3, lambda: os.kill(os.getpid(), signal.SIGINT))
    result: list = []
    try:
        with patch("subprocess.Popen", return_value=fake) as mock_popen:
            timer.start()
            result.append(launcher.start(background=False))
    finally:
        timer.cancel()
        for sig, handler in previous.items():
            signal.signal(sig, handler)
    assert result == [0]
    assert fake.terminated is True
    assert mock_popen.call_args.kwargs["start_new_session"] is False
    assert not get_pid_file().exists()


def test_status_reporting(launcher_env, monkeypatch: pytest.MonkeyPatch):
    """Status reporting must reflect STOPPED, RUNNING, or CONFLICT states."""
    launcher = DashboardLauncher(root_dir=ROOT, python_bin=PY, quiet=True)

    # 1. Stopped
    st = launcher.get_status()
    assert st.running is False
    assert "STOPPED" in st.message

    # 2. Running
    monkeypatch.setattr(launcher, "is_port_in_use", lambda port: True if port == 8501 else False)
    monkeypatch.setattr(launcher, "is_dashboard_healthy", lambda: True)
    st = launcher.get_status()
    assert st.running is True
    assert "RUNNING" in st.message


# ==============================================================================
# 5. Application Readiness and Premature Exit Reporting
# ==============================================================================

def test_wait_for_readiness_detects_premature_exit(launcher_env):
    """Launcher must detect premature process exit immediately without waiting for timeout."""
    launcher = DashboardLauncher(root_dir=ROOT, python_bin=PY, timeout=10.0, quiet=True)

    # Mock a process that exited with error code 1
    mock_proc = MagicMock()
    mock_proc.poll.return_value = 1

    ready = launcher.wait_for_readiness(mock_proc)
    assert ready is False


def test_wait_for_readiness_succeeds_when_healthy(launcher_env, monkeypatch: pytest.MonkeyPatch):
    """Launcher reports ready when health endpoint responds 200."""
    launcher = DashboardLauncher(root_dir=ROOT, python_bin=PY, timeout=5.0, quiet=True)

    mock_proc = MagicMock()
    mock_proc.poll.return_value = None
    monkeypatch.setattr(launcher, "is_dashboard_healthy", lambda: True)

    ready = launcher.wait_for_readiness(mock_proc)
    assert ready is True


# ==============================================================================
# 6. CLI & Shell Script Tests
# ==============================================================================

def test_launcher_cli_check_only():
    """scripts/launcher.py --check-only must return exit code 0."""
    proc = subprocess.run(
        [PY, str(ROOT / "scripts" / "launcher.py"), "--check-only"],
        capture_output=True,
        text=True,
        cwd=str(ROOT),
    )
    assert proc.returncode == 0
    assert "[PASS] All prerequisites are satisfied." in proc.stdout


def test_launcher_cli_status():
    """scripts/launcher.py --status must return exit code 0."""
    proc = subprocess.run(
        [PY, str(ROOT / "scripts" / "launcher.py"), "--status"],
        capture_output=True,
        text=True,
        cwd=str(ROOT),
    )
    assert proc.returncode == 0
    assert "Dashboard is" in proc.stdout


def test_launch_sh_help():
    """launch.sh --help must display usage instructions."""
    proc = subprocess.run(
        ["./launch.sh", "--help"],
        capture_output=True,
        text=True,
        cwd=str(ROOT),
    )
    assert proc.returncode == 0
    assert "launcher.py" in proc.stdout.lower()
    assert "--no-browser" in proc.stdout


def test_launch_sh_check_only():
    """launch.sh --check-only must validate environment and exit 0."""
    proc = subprocess.run(
        ["./launch.sh", "--check-only"],
        capture_output=True,
        text=True,
        cwd=str(ROOT),
    )
    assert proc.returncode == 0
    assert "[PASS] All prerequisites are satisfied." in proc.stdout


def test_macos_command_file_exists_and_executable():
    """'Launch Sales Dashboard.command' must be present, executable, and safe."""
    cmd_file = ROOT / "Launch Sales Dashboard.command"
    assert cmd_file.exists()
    assert os.access(cmd_file, os.X_OK)

    content = cmd_file.read_text(encoding="utf-8")
    assert "sudo" not in content.lower(), "Must not contain sudo/privileged execution"
    assert "launch.sh" in content, "Must invoke launch.sh"
    assert 'cd "$DIR"' in content or "cd " in content, "Must change directory to script location"


# ==============================================================================
# 7. Localhost Loopback Enforcement & Data Preservation
# ==============================================================================

def test_strict_loopback_binding_passed_to_streamlit(launcher_env, monkeypatch: pytest.MonkeyPatch):
    """Launcher must explicitly pass --server.address 127.0.0.1 to Streamlit."""
    launcher = DashboardLauncher(root_dir=ROOT, python_bin=PY, quiet=True)

    captured_cmd = []

    def mock_popen(cmd, *args, **kwargs):
        nonlocal captured_cmd
        captured_cmd = cmd
        m = MagicMock()
        m.pid = 12345
        m.poll.return_value = None
        return m

    monkeypatch.setattr(subprocess, "Popen", mock_popen)
    monkeypatch.setattr(launcher, "wait_for_readiness", lambda proc: True)
    monkeypatch.setattr(launcher, "open_browser_window", lambda: None)

    ret = launcher.start(background=True)
    assert ret == 0
    assert "--server.address" in captured_cmd
    addr_idx = captured_cmd.index("--server.address")
    assert captured_cmd[addr_idx + 1] == "127.0.0.1"


def test_launcher_preserves_existing_config_and_data(launcher_env):
    """Launcher must not modify, overwrite, or delete local config or data files."""
    _, data_dir, config_dir = launcher_env

    # Create dummy employee config and data file
    emp_file = config_dir / "employees.json"
    data_file = data_dir / "opportunities.json"
    emp_file.write_text('{"employees": ["custom"]}', encoding="utf-8")
    data_file.write_text('{"opportunities": ["real"]}', encoding="utf-8")

    launcher = DashboardLauncher(root_dir=ROOT, python_bin=PY, quiet=True)
    launcher.check_prerequisites()

    # Verify content preserved intact
    assert emp_file.read_text(encoding="utf-8") == '{"employees": ["custom"]}'
    assert data_file.read_text(encoding="utf-8") == '{"opportunities": ["real"]}'
