#!/usr/bin/env bash
# ==============================================================================
# IBM Sales Cloud Manager Dashboard - Application Launcher (M8.2)
# ==============================================================================
# Convenient local application launcher for macOS and supported POSIX environments.
#
# Usage:
#   ./launch.sh [OPTIONS]
#
# Options:
#   --no-browser        Do not open browser automatically after startup
#   --stop              Stop any running dashboard instance
#   --status            Display running status of the dashboard
#   --background, -b    Start the dashboard in the background and return
#   --check-only        Validate prerequisites and port status without launching
#   --allowed-origins ORIGIN  Set allowed extension origin for pairing
#   --port PORT         Custom dashboard port (default: 8501, loopback only)
#   --venv PATH         Specify virtual environment path
#   --python PATH       Specify Python 3 binary path
#   --quiet, -q         Suppress non-essential progress output
#   -h, --help          Show this help message
# ==============================================================================

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "${SCRIPT_DIR}"

# 1. Unprivileged execution check
if [ "$(id -u)" -eq 0 ]; then
    echo "[ERROR] The dashboard must NOT be run as root or with sudo." >&2
    echo "This application runs strictly as an unprivileged local user on your workstation." >&2
    exit 1
fi

# 2. Locate Python binary
PYTHON_BIN=""
CUSTOM_VENV=""

# Quick check if custom python or venv passed in arguments
ARGS=("$@")
for ((i=0; i<${#ARGS[@]}; i++)); do
    if [[ "${ARGS[i]}" == "--python" && $((i+1)) -lt ${#ARGS[@]} ]]; then
        PYTHON_BIN="${ARGS[i+1]}"
    elif [[ "${ARGS[i]}" == "--venv" && $((i+1)) -lt ${#ARGS[@]} ]]; then
        CUSTOM_VENV="${ARGS[i+1]}"
    fi
done

if [ -z "${PYTHON_BIN}" ]; then
    if [ -n "${CUSTOM_VENV}" ] && [ -x "${CUSTOM_VENV}/bin/python" ]; then
        PYTHON_BIN="${CUSTOM_VENV}/bin/python"
    elif [ -x "${SCRIPT_DIR}/.venv/bin/python" ]; then
        PYTHON_BIN="${SCRIPT_DIR}/.venv/bin/python"
    elif command -v python3 >/dev/null 2>&1; then
        PYTHON_BIN="$(command -v python3)"
    else
        echo "[ERROR] No Python 3 executable found." >&2
        echo "Please run './install.sh' to set up the local environment." >&2
        exit 1
    fi
fi

# 3. Launch via scripts/launcher.py
exec "${PYTHON_BIN}" "${SCRIPT_DIR}/scripts/launcher.py" "$@"
