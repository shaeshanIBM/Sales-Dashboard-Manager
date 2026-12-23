#!/usr/bin/env python3
"""Sales Cloud Manager Dashboard - Application Launcher (M8.2).

Provides a convenient, unprivileged local application launcher for macOS and supported POSIX environments:
- Detects and validates Python >= 3.10 and required runtime dependencies.
- Enforces strict localhost/127.0.0.1 loopback binding for dashboard (port 8501) and receiver (port 8502).
- Detects port conflicts without terminating unrelated processes.
- Avoids starting duplicate application instances (checks health and PID).
- Waits for application readiness before opening the dashboard in the browser.
- Manages graceful shutdown (interactive Ctrl+C or --stop command) without orphaned processes.
- Preserves all local employee configurations, targets, and sales data.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from dataclasses import dataclass
from pathlib import Path
from typing import List

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_HOST = "127.0.0.1"
DEFAULT_DASHBOARD_PORT = 8501
DEFAULT_RECEIVER_PORT = 8502
DEFAULT_TIMEOUT = 25.0


def get_data_dir() -> Path:
    env_dir = os.environ.get("SALES_DASHBOARD_DATA_DIR")
    return Path(env_dir) if env_dir else ROOT / "data"


def get_config_dir() -> Path:
    env_dir = os.environ.get("SALES_DASHBOARD_CONFIG_DIR")
    return Path(env_dir) if env_dir else ROOT / "config"


def get_pid_file() -> Path:
    return get_data_dir() / ".dashboard.pid"


@dataclass
class PrerequisiteCheckResult:
    ok: bool
    issues: list[str]
    remediation: str | None = None


@dataclass
class LauncherStatus:
    running: bool
    pid: int | None
    dashboard_port_open: bool
    receiver_port_open: bool
    dashboard_healthy: bool
    url: str
    message: str


class DashboardLauncher:
    """Manages the lifecycle of the local Sales Cloud Manager Dashboard."""

    def __init__(
        self,
        root_dir: Path = ROOT,
        python_bin: Path | str | None = None,
        host: str = DEFAULT_HOST,
        port: int = DEFAULT_DASHBOARD_PORT,
        receiver_port: int = DEFAULT_RECEIVER_PORT,
        open_browser: bool = True,
        timeout: float = DEFAULT_TIMEOUT,
        allowed_origins: str | None = None,
        quiet: bool = False,
    ) -> None:
        self.root_dir = Path(root_dir).resolve()
        self.host = host
        self.port = port
        self.receiver_port = receiver_port
        self.open_browser = open_browser
        self.timeout = timeout
        self.allowed_origins = allowed_origins or os.environ.get("SALES_DASHBOARD_ALLOWED_ORIGINS")
        self.quiet = quiet
        self.python_bin = self._resolve_python(python_bin)

    def log(self, message: str) -> None:
        if not self.quiet:
            print(message)

    def log_error(self, message: str) -> None:
        print(f"[ERROR] {message}", file=sys.stderr)

    def log_warn(self, message: str) -> None:
        if not self.quiet:
            print(f"[WARN]  {message}")

    def log_step(self, message: str) -> None:
        if not self.quiet:
            print(f"==> {message}")

    def _resolve_python(self, explicit_python: Path | str | None) -> Path:
        """Resolves the appropriate Python executable to run the dashboard."""
        if explicit_python:
            p = Path(explicit_python)
            if p.exists() and os.access(p, os.X_OK):
                return p
            raise FileNotFoundError(f"Specified Python binary not found or not executable: {explicit_python}")

        # Check default virtual environment at root
        venv_py = self.root_dir / ".venv" / "bin" / "python"
        if venv_py.exists() and os.access(venv_py, os.X_OK):
            return venv_py

        # Check current running interpreter if in a virtual environment
        if hasattr(sys, "base_prefix") and sys.prefix != sys.base_prefix:
            curr_py = Path(sys.executable)
            if curr_py.exists():
                return curr_py

        # Fallback to python3 in PATH
        which_py = shutil.which("python3")
        if which_py:
            return Path(which_py)

        return Path(sys.executable)

    def check_prerequisites(self) -> PrerequisiteCheckResult:
        """Validates Python version, permissions, dependencies, and project structure."""
        issues: list[str] = []

        # 1. Unprivileged execution check
        if hasattr(os, "geteuid") and os.geteuid() == 0:
            return PrerequisiteCheckResult(
                ok=False,
                issues=["Running with root/superuser privileges is not permitted."],
                remediation="Run the launcher as a standard unprivileged user without 'sudo'.",
            )

        # 2. Python executable existence
        if not self.python_bin.exists() or not os.access(self.python_bin, os.X_OK):
            return PrerequisiteCheckResult(
                ok=False,
                issues=[f"Python binary '{self.python_bin}' does not exist or is not executable."],
                remediation="Run './install.sh' to set up the project virtual environment.",
            )

        # 3. Python version check (>= 3.10)
        major, minor = (0, 0)
        is_same_py = False
        try:
            is_same_py = self.python_bin.resolve() == Path(sys.executable).resolve()
        except OSError:
            pass

        if is_same_py:
            major, minor = sys.version_info[:2]
        else:
            try:
                ver_proc = subprocess.run(
                    [str(self.python_bin), "-c", "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')"],
                    capture_output=True,
                    text=True,
                    check=True,
                )
                major, minor = map(int, ver_proc.stdout.strip().split("."))
            except Exception as e:
                issues.append(f"Could not verify Python version: {e}")

        if (major, minor) < (3, 10):
            issues.append(f"Python version {major}.{minor} is unsupported. Minimum required is 3.10.")

        # 4. Core files and directories
        app_file = self.root_dir / "app.py"
        if not app_file.exists():
            issues.append(f"Application entry point not found: {app_file}")

        # Ensure data and config directories exist safely
        data_path = get_data_dir()
        config_path = get_config_dir()
        try:
            data_path.mkdir(parents=True, exist_ok=True)
            config_path.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            issues.append(f"Cannot create or access data/config directories: {e}")

        # 5. Dependency check via Python import
        required_mods = ["streamlit", "pandas", "plotly", "numpy"]
        if is_same_py:
            missing = []
            for mod in required_mods:
                try:
                    __import__(mod)
                except ImportError:
                    missing.append(mod)
            if missing:
                issues.append(f"Missing required Python dependencies: {', '.join(missing)}")
        else:
            dep_check_code = (
                "import sys\n"
                "missing = []\n"
                "for mod in ['streamlit', 'pandas', 'plotly', 'numpy']:\n"
                "    try:\n"
                "        __import__(mod)\n"
                "    except ImportError:\n"
                "        missing.append(mod)\n"
                "if missing:\n"
                "    print(','.join(missing))\n"
                "    sys.exit(1)\n"
                "sys.exit(0)\n"
            )
            try:
                dep_proc = subprocess.run(
                    [str(self.python_bin), "-c", dep_check_code],
                    capture_output=True,
                    text=True,
                )
                if dep_proc.returncode != 0:
                    missing_mods = dep_proc.stdout.strip() or "runtime packages"
                    issues.append(f"Missing required Python dependencies: {missing_mods}")
            except Exception as e:
                issues.append(f"Failed to check dependencies: {e}")

        if issues:
            return PrerequisiteCheckResult(
                ok=False,
                issues=issues,
                remediation="Run './install.sh' to install or repair all project dependencies.",
            )

        return PrerequisiteCheckResult(ok=True, issues=[])

    def is_port_in_use(self, port: int) -> bool:
        """Checks if a TCP port is in use on the loopback interface."""
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(0.5)
            return s.connect_ex((self.host, port)) == 0

    def is_dashboard_healthy(self) -> bool:
        """Queries Streamlit's health endpoint to check if the dashboard is responsive."""
        url = f"http://{self.host}:{self.port}/_stcore/health"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "SalesDashboardLauncher/1.0"})
            with urllib.request.urlopen(req, timeout=1.0) as resp:
                return resp.status == 200
        except Exception:
            return False

    def get_stored_pid(self) -> int | None:
        """Reads and validates the PID stored in the launcher PID file."""
        pid_file = get_pid_file()
        if not pid_file.exists():
            return None

        try:
            content = pid_file.read_text(encoding="utf-8").strip()
            pid = int(content)
        except (ValueError, OSError):
            self._cleanup_pid_file()
            return None

        # Check if process is still running
        if self._is_pid_alive(pid):
            return pid

        # Stale PID file
        self._cleanup_pid_file()
        return None

    def _is_pid_alive(self, pid: int) -> bool:
        """Checks if a process with the given PID is alive."""
        try:
            os.kill(pid, 0)
            return True
        except (OSError, ProcessLookupError):
            return False

    def _write_pid_file(self, pid: int) -> None:
        """Writes the PID file with restricted permissions."""
        pid_file = get_pid_file()
        try:
            pid_file.parent.mkdir(parents=True, exist_ok=True)
            pid_file.write_text(f"{pid}\n", encoding="utf-8")
            try:
                os.chmod(pid_file, 0o600)
            except OSError:
                pass
        except OSError as e:
            self.log_warn(f"Could not write PID file '{pid_file}': {e}")

    def _cleanup_pid_file(self) -> None:
        """Removes the launcher PID file."""
        pid_file = get_pid_file()
        try:
            if pid_file.exists():
                pid_file.unlink()
        except OSError:
            pass

    def detect_conflicts(self) -> tuple[str | None, bool]:
        """Detects port conflicts and checks if an existing instance is already running.

        Returns:
            (conflict_error_message, is_duplicate_instance)
        """
        port_8501_in_use = self.is_port_in_use(self.port)
        stored_pid = self.get_stored_pid()
        is_healthy = self.is_dashboard_healthy()

        # If port 8501 is in use
        if port_8501_in_use:
            if is_healthy or stored_pid is not None:
                # Our dashboard is already running!
                return (None, True)
            # Port is occupied by an unrelated service
            return (
                f"Port {self.port} is already in use by another application. "
                "The launcher will not terminate unrelated processes. "
                f"Please close the application using port {self.port} and try again.",
                False,
            )

        # If receiver port 8502 is in use while dashboard is NOT running
        if self.is_port_in_use(self.receiver_port):
            return (
                f"Receiver port {self.receiver_port} is currently occupied by an external process. "
                "The launcher will not terminate unrelated processes. "
                f"Please free port {self.receiver_port} before starting the dashboard.",
                False,
            )

        return (None, False)

    def wait_for_readiness(self, proc: subprocess.Popen) -> bool:
        """Polls application health endpoint until ready or timeout reached."""
        start_time = time.time()
        poll_interval = 0.3

        while time.time() - start_time < self.timeout:
            # Check if process terminated prematurely
            ret = proc.poll()
            if ret is not None:
                self.log_error(f"Dashboard process exited prematurely with return code {ret}.")
                return False

            if self.is_dashboard_healthy():
                return True

            time.sleep(poll_interval)

        self.log_error(f"Timed out after {self.timeout:.1f}s waiting for dashboard to become responsive.")
        return False

    def open_browser_window(self) -> None:
        """Opens the dashboard URL in the user's default browser."""
        url = f"http://{self.host}:{self.port}"
        self.log(f"Opening dashboard in browser: {url}")
        try:
            # On macOS, use open command as primary or fallback to webbrowser
            if platform.system() == "Darwin" and shutil.which("open"):
                subprocess.run(["open", url], check=False)
            else:
                webbrowser.open(url)
        except Exception as e:
            self.log_warn(f"Could not open browser automatically: {e}")
            self.log(f"Please open your browser manually and navigate to: {url}")

    def get_status(self) -> LauncherStatus:
        """Returns the current status of the dashboard application."""
        stored_pid = self.get_stored_pid()
        p8501 = self.is_port_in_use(self.port)
        p8502 = self.is_port_in_use(self.receiver_port)
        healthy = self.is_dashboard_healthy()
        url = f"http://{self.host}:{self.port}"

        if p8501 and healthy:
            msg = f"Dashboard is RUNNING at {url}"
            if stored_pid:
                msg += f" (PID {stored_pid})"
            return LauncherStatus(
                running=True,
                pid=stored_pid,
                dashboard_port_open=p8501,
                receiver_port_open=p8502,
                dashboard_healthy=True,
                url=url,
                message=msg,
            )
        elif p8501 or p8502:
            return LauncherStatus(
                running=False,
                pid=stored_pid,
                dashboard_port_open=p8501,
                receiver_port_open=p8502,
                dashboard_healthy=False,
                url=url,
                message=f"Port conflict: Port 8501={p8501}, Port 8502={p8502} in use by non-responsive process.",
            )
        else:
            return LauncherStatus(
                running=False,
                pid=None,
                dashboard_port_open=False,
                receiver_port_open=False,
                dashboard_healthy=False,
                url=url,
                message="Dashboard is STOPPED.",
            )

    def stop(self) -> int:
        """Stops any running dashboard instance managed by the launcher."""
        self.log_step("Checking for running dashboard instances...")
        stored_pid = self.get_stored_pid()

        if not stored_pid:
            if self.is_dashboard_healthy():
                self.log_warn("Dashboard is responding on port 8501 but no launcher PID file was found.")
                self.log("If started manually, please terminate the process in its active terminal window.")
                return 0
            self.log("No running dashboard instance found.")
            return 0

        self.log(f"Stopping dashboard process (PID {stored_pid})...")
        try:
            # Send SIGTERM for graceful shutdown
            os.kill(stored_pid, signal.SIGTERM)
        except OSError as e:
            self.log_warn(f"Failed to send SIGTERM to PID {stored_pid}: {e}")
            self._cleanup_pid_file()
            return 0

        # Wait up to 5 seconds for clean exit
        start_wait = time.time()
        while time.time() - start_wait < 5.0:
            if not self._is_pid_alive(stored_pid):
                self._cleanup_pid_file()
                self.log(f"Dashboard (PID {stored_pid}) stopped successfully.")
                return 0
            time.sleep(0.2)

        # Force kill if still running after grace period
        self.log_warn(f"Process {stored_pid} did not exit cleanly; sending SIGKILL...")
        try:
            os.kill(stored_pid, signal.SIGKILL)
        except OSError:
            pass

        self._cleanup_pid_file()
        self.log(f"Dashboard (PID {stored_pid}) stopped.")
        return 0

    def start(self, background: bool = False) -> int:
        """Starts the dashboard application."""
        self.log("========================================================================")
        self.log(" IBM Sales Cloud Manager Dashboard - Application Launcher")
        self.log("========================================================================")

        # 1. Prerequisite verification
        self.log_step("Verifying installation and environment prerequisites...")
        prereq = self.check_prerequisites()
        if not prereq.ok:
            self.log_error("Installation prerequisites are not satisfied:")
            for issue in prereq.issues:
                self.log_error(f"  • {issue}")
            if prereq.remediation:
                self.log_error(f"\nRemediation: {prereq.remediation}")
            return 1
        self.log("  Prerequisites verified successfully.")

        # 2. Port conflict and duplicate instance detection
        self.log_step("Checking port availability and running instances...")
        conflict_msg, is_duplicate = self.detect_conflicts()

        if is_duplicate:
            stored_pid = self.get_stored_pid()
            pid_str = f" (PID {stored_pid})" if stored_pid else ""
            self.log(f"Dashboard is already running at http://{self.host}:{self.port}{pid_str}")
            if self.open_browser:
                self.open_browser_window()
            return 0

        if conflict_msg:
            self.log_error("Startup blocked by port conflict:")
            self.log_error(f"  • {conflict_msg}")
            return 1
        self.log("  Ports 8501 and 8502 are available.")

        # 3. Build Streamlit command
        cmd = [
            str(self.python_bin),
            "-m",
            "streamlit",
            "run",
            str(self.root_dir / "app.py"),
            "--server.address",
            self.host,
            "--server.port",
            str(self.port),
            "--server.headless",
            "true",
            "--browser.gatherUsageStats",
            "false",
        ]

        env = os.environ.copy()
        env["PYTHONUNBUFFERED"] = "1"
        if self.allowed_origins:
            env["SALES_DASHBOARD_ALLOWED_ORIGINS"] = self.allowed_origins

        self.log_step("Starting dashboard service (Streamlit + Authenticated Receiver)...")
        self.log(f"  Loopback binding: http://{self.host}:{self.port}")

        # 4. Launch subprocess
        proc = subprocess.Popen(
            cmd,
            cwd=str(self.root_dir),
            env=env,
            stdout=subprocess.DEVNULL if background else None,
            stderr=subprocess.DEVNULL if background else None,
            # Background mode must survive the launching shell/terminal ending; foreground keeps
            # the caller's process group so Ctrl+C still reaches the dashboard.
            start_new_session=background,
        )

        self._write_pid_file(proc.pid)

        # 5. Wait for readiness
        self.log_step(f"Waiting for dashboard readiness on http://{self.host}:{self.port}...")
        ready = self.wait_for_readiness(proc)

        if not ready:
            self.log_error("Application failed to become ready.")
            try:
                proc.terminate()
                proc.wait(timeout=3.0)
            except Exception:
                proc.kill()
            self._cleanup_pid_file()
            return 1

        self.log("\n========================================================================")
        self.log(f" Dashboard is READY at http://{self.host}:{self.port}")
        self.log(f" Authenticated receiver: starts at http://{self.host}:{self.receiver_port} when 'Browser extension' is selected as the data source")
        self.log("========================================================================\n")

        # 6. Open browser
        if self.open_browser:
            self.open_browser_window()

        if background:
            self.log(f"Dashboard running in background with PID {proc.pid}.")
            self.log(f"To stop the dashboard, run: ./launch.sh --stop")
            return 0

        # 7. Foreground interactive mode: handle signals and wait
        self.log("Dashboard is running in the foreground.")
        self.log("Press Ctrl+C to stop the dashboard and receiver.\n")

        stopping: List[threading.Timer] = []

        def handle_signal(sig, frame):
            # Only request the stop here. Calling proc.wait() inside the handler re-enters the main
            # thread's proc.wait() below and can hang (observed on Python 3.15.2); the main wait
            # returns once the child exits, and a timer force-stops a child that ignores SIGTERM.
            if stopping:
                return
            self.log("\nShutdown signal received. Stopping dashboard...")
            timer = threading.Timer(5.0, proc.kill)
            timer.daemon = True
            stopping.append(timer)
            timer.start()
            try:
                proc.terminate()
            except Exception:
                proc.kill()

        signal.signal(signal.SIGINT, handle_signal)
        signal.signal(signal.SIGTERM, handle_signal)

        try:
            return_code = proc.wait()
        except KeyboardInterrupt:
            handle_signal(signal.SIGINT, None)
            return_code = proc.wait()
        self._cleanup_pid_file()
        if stopping:
            stopping[0].cancel()
            self.log("Dashboard stopped cleanly.")
            return 0
        self.log(f"Dashboard process finished (exit code {return_code}).")
        return return_code


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="launcher.py",
        description="Convenient local launcher for the IBM Sales Cloud Manager Dashboard.",
    )
    parser.add_argument(
        "--no-browser",
        action="store_true",
        help="Do not automatically open the dashboard in the browser after startup.",
    )
    parser.add_argument(
        "--check-only",
        action="store_true",
        help="Verify installation prerequisites and port availability without starting the application.",
    )
    parser.add_argument(
        "--stop",
        action="store_true",
        help="Stop any running dashboard instance managed by the launcher.",
    )
    parser.add_argument(
        "--status",
        action="store_true",
        help="Check whether the dashboard is currently running and display status.",
    )
    parser.add_argument(
        "--background",
        "-b",
        action="store_true",
        help="Start the dashboard in the background and return once ready.",
    )
    parser.add_argument(
        "--python",
        type=str,
        default=None,
        help="Specify the Python 3 binary path (default: .venv/bin/python).",
    )
    parser.add_argument(
        "--venv",
        type=str,
        default=None,
        help="Specify the virtual environment directory.",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=DEFAULT_DASHBOARD_PORT,
        help=f"Dashboard port (default: {DEFAULT_DASHBOARD_PORT}). Strict loopback only.",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=DEFAULT_TIMEOUT,
        help=f"Readiness check timeout in seconds (default: {DEFAULT_TIMEOUT}).",
    )
    parser.add_argument(
        "--allowed-origins",
        type=str,
        default=None,
        help="Set SALES_DASHBOARD_ALLOWED_ORIGINS for browser extension pairing.",
    )
    parser.add_argument(
        "--quiet",
        "-q",
        action="store_true",
        help="Suppress non-essential progress output.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    python_bin = args.python
    if not python_bin and args.venv:
        python_bin = str(Path(args.venv) / "bin" / "python")

    launcher = DashboardLauncher(
        root_dir=ROOT,
        python_bin=python_bin,
        port=args.port,
        open_browser=not args.no_browser,
        timeout=args.timeout,
        allowed_origins=args.allowed_origins,
        quiet=args.quiet,
    )

    if args.stop:
        return launcher.stop()

    if args.status:
        st = launcher.get_status()
        print(st.message)
        return 0

    if args.check_only:
        prereq = launcher.check_prerequisites()
        if not prereq.ok:
            launcher.log_error("Prerequisites check FAILED:")
            for issue in prereq.issues:
                launcher.log_error(f"  • {issue}")
            if prereq.remediation:
                launcher.log_error(f"Remediation: {prereq.remediation}")
            return 1
        launcher.log("[PASS] All prerequisites are satisfied.")
        conflict_msg, is_dup = launcher.detect_conflicts()
        if conflict_msg:
            launcher.log_warn(f"Port notice: {conflict_msg}")
        elif is_dup:
            launcher.log("[INFO] Dashboard is already running.")
        else:
            launcher.log("[PASS] Ports 8501 and 8502 are available.")
        return 0

    return launcher.start(background=args.background)


if __name__ == "__main__":
    sys.exit(main())
