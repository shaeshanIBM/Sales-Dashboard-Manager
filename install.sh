#!/usr/bin/env bash
# ==============================================================================
# IBM Sales Cloud Manager Dashboard - Local Installation Script
# ==============================================================================
# Prepares a reproducible local environment on an IBM-managed workstation
# without requiring an IDE, AI coding assistant, or administrator privileges.
#
# Usage:
#   ./install.sh [OPTIONS]
#
# Options:
#   --locked       Install the exact verified versions (requirements.lock.txt) instead of latest
#   --wheelhouse DIR  Offline install from a local wheel folder (implies --locked; never contacts a package index)
#   --dev          Install development dependencies (pytest) in addition to runtime
#   --smoke-test   Run an offline synthetic smoke test after installation
#   --check-only   Validate prerequisites and existing install without modifying anything
#   --venv PATH    Specify virtual environment path (default: .venv)
#   --python PATH  Specify Python 3 executable (default: python3)
#   --quiet        Suppress non-essential progress messages
#   -h, --help     Show this help message
# ==============================================================================

set -euo pipefail

# Workspace root is the directory containing this script
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "${SCRIPT_DIR}"

VENV_PATH=".venv"
PYTHON_BIN="python3"
INSTALL_DEV=false
LOCKED=false
WHEELHOUSE=""
RUN_SMOKE=false
CHECK_ONLY=false
QUIET=false

# ------------------------------------------------------------------------------
# Argument Parsing
# ------------------------------------------------------------------------------
while [[ $# -gt 0 ]]; do
    case "$1" in
        --dev)
            INSTALL_DEV=true
            shift
            ;;
        --locked)
            LOCKED=true
            shift
            ;;
        --wheelhouse)
            if [[ $# -lt 2 ]]; then
                echo "[ERROR] --wheelhouse requires a directory." >&2
                exit 1
            fi
            WHEELHOUSE="$2"
            LOCKED=true
            shift 2
            ;;
        --smoke-test)
            RUN_SMOKE=true
            shift
            ;;
        --check-only)
            CHECK_ONLY=true
            shift
            ;;
        --venv)
            VENV_PATH="$2"
            shift 2
            ;;
        --python)
            PYTHON_BIN="$2"
            shift 2
            ;;
        --quiet)
            QUIET=true
            shift
            ;;
        -h|--help)
            echo "IBM Sales Cloud Manager Dashboard - Installer"
            echo "Usage: ./install.sh [OPTIONS]"
            echo ""
            echo "Options:"
            echo "  --locked       Install the exact verified versions (requirements.lock.txt) instead of latest"
            echo "  --wheelhouse DIR  Offline install from a local wheel folder (implies --locked; never contacts a package index)"
            echo "  --dev          Install development dependencies (pytest) in addition to runtime"
            echo "  --smoke-test   Run an offline synthetic smoke test after installation"
            echo "  --check-only   Validate prerequisites and existing install without modifying anything"
            echo "  --venv PATH    Specify virtual environment path (default: .venv)"
            echo "  --python PATH  Specify Python 3 executable (default: python3)"
            echo "  --quiet        Suppress non-essential progress messages"
            echo "  -h, --help     Show this help message"
            exit 0
            ;;
        *)
            echo "[ERROR] Unknown option: $1" >&2
            echo "Run './install.sh --help' for available options." >&2
            exit 1
            ;;
    esac
done

log() {
    if [ "${QUIET}" = false ]; then
        echo "$@"
    fi
}

log_step() {
    if [ "${QUIET}" = false ]; then
        echo "==> $@"
    fi
}

log_error() {
    echo "[ERROR] $@" >&2
}

log_warn() {
    echo "[WARN]  $@" >&2
}

# ------------------------------------------------------------------------------
# Banner
# ------------------------------------------------------------------------------
log "========================================================================"
log " IBM Sales Cloud Manager Dashboard - Installation & Deployment Setup"
log "========================================================================"

# ------------------------------------------------------------------------------
# Step 1: Enterprise Policy & Privilege Check
# ------------------------------------------------------------------------------
log_step "Checking workstation execution privileges..."

if [ "$(id -u)" -eq 0 ]; then
    log_error "Installation must NOT be run as root or with sudo."
    log_error "This application runs strictly as an unprivileged local user on your workstation."
    exit 1
fi
log "  [PASS] Running as unprivileged standard user."

# ------------------------------------------------------------------------------
# Step 2: Operating System & Platform Check
# ------------------------------------------------------------------------------
log_step "Checking operating system..."
OS_NAME="$(uname -s)"
OS_ARCH="$(uname -m)"

if [ "${OS_NAME}" = "Darwin" ]; then
    log "  [PASS] macOS (${OS_ARCH}) detected - primary supported platform."
else
    log_warn "Detected ${OS_NAME} (${OS_ARCH}). macOS is the primary verified platform."
    log_warn "Standard operations should function, but extension browser integration is verified on macOS Chrome/Edge."
fi

# ------------------------------------------------------------------------------
# Step 3: Python 3 Prerequisite Check
# ------------------------------------------------------------------------------
log_step "Checking Python 3 prerequisite (${PYTHON_BIN})..."

if ! command -v "${PYTHON_BIN}" >/dev/null 2>&1; then
    log_error "Python 3 executable '${PYTHON_BIN}' was not found in PATH."
    log_error "Please install Python 3.10+ (Python 3.14 recommended) via IBM Self Service, Homebrew, or python.org."
    exit 1
fi

PY_VERSION_OUTPUT="$("${PYTHON_BIN}" -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}")' 2>/dev/null || echo "failed")"

if [ "${PY_VERSION_OUTPUT}" = "failed" ]; then
    log_error "Failed to execute '${PYTHON_BIN}'. Please verify your Python installation."
    exit 1
fi

PY_COMPATIBLE="$("${PYTHON_BIN}" -c 'import sys; print("ok" if sys.version_info >= (3, 10) else "too_old")')"

if [ "${PY_COMPATIBLE}" != "ok" ]; then
    log_error "Found Python ${PY_VERSION_OUTPUT}, but Python 3.10 or newer is required."
    log_error "Please upgrade Python via IBM Self Service or Homebrew."
    exit 1
fi

log "  [PASS] Python ${PY_VERSION_OUTPUT} is compatible (>= 3.10)."

# Check venv module
if ! "${PYTHON_BIN}" -c "import venv" >/dev/null 2>&1; then
    log_error "Python 'venv' module is missing from '${PYTHON_BIN}'."
    log_error "Please ensure standard library venv support is installed."
    exit 1
fi

# ------------------------------------------------------------------------------
# Check-Only Mode Handler
# ------------------------------------------------------------------------------
if [ "${CHECK_ONLY}" = true ]; then
    log_step "Running validation in check-only mode..."
    VERIFY_ARGS=()
    if [ "${INSTALL_DEV}" = true ]; then
        VERIFY_ARGS+=("--dev")
    fi
    if [ "${QUIET}" = true ]; then
        VERIFY_ARGS+=("--quiet")
    fi

    if [ -x "${VENV_PATH}/bin/python" ]; then
        "${VENV_PATH}/bin/python" scripts/verify_install.py ${VERIFY_ARGS[@]+"${VERIFY_ARGS[@]}"}
    else
        "${PYTHON_BIN}" scripts/verify_install.py ${VERIFY_ARGS[@]+"${VERIFY_ARGS[@]}"}
    fi
    exit $?
fi

# ------------------------------------------------------------------------------
# Step 4: Virtual Environment Setup (Safe & Reusable)
# ------------------------------------------------------------------------------
log_step "Preparing virtual environment at '${VENV_PATH}'..."

if [ -f "${VENV_PATH}/bin/python" ]; then
    VENV_PY_VER="$("${VENV_PATH}/bin/python" -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")' 2>/dev/null || echo "broken")"
    if [ "${VENV_PY_VER}" != "broken" ]; then
        log "  [INFO] Reusing existing virtual environment (Python ${VENV_PY_VER})."
    else
        log "  [WARN] Existing virtual environment at '${VENV_PATH}' is broken. Recreating..."
        rm -rf "${VENV_PATH}"
        "${PYTHON_BIN}" -m venv "${VENV_PATH}"
    fi
else
    log "  [INFO] Creating new virtual environment with '${PYTHON_BIN}'..."
    "${PYTHON_BIN}" -m venv "${VENV_PATH}"
fi

VENV_PY="${VENV_PATH}/bin/python"
VENV_PIP="${VENV_PATH}/bin/pip"

if [ ! -x "${VENV_PY}" ] || [ ! -x "${VENV_PIP}" ]; then
    log_error "Virtual environment at '${VENV_PATH}' does not contain working python/pip binaries."
    exit 1
fi

log "  [PASS] Virtual environment ready at '${VENV_PATH}'."

# ------------------------------------------------------------------------------
# Step 5: Install Runtime Dependencies
# ------------------------------------------------------------------------------
REQ_RUNTIME="requirements.txt"
REQ_DEV="requirements-dev.txt"
PIP_SOURCE_ARGS=()
if [ "${LOCKED}" = true ]; then
    REQ_RUNTIME="requirements.lock.txt"
    REQ_DEV="requirements-dev.lock.txt"
fi
if [ -n "${WHEELHOUSE}" ]; then
    if [ ! -d "${WHEELHOUSE}" ]; then
        log_error "Wheelhouse directory '${WHEELHOUSE}' does not exist."
        exit 1
    fi
    PIP_SOURCE_ARGS=(--no-index --find-links "${WHEELHOUSE}")
    log "  [INFO] Offline mode: installing only from '${WHEELHOUSE}' (no package index)."
fi
log_step "Installing runtime dependencies (${REQ_RUNTIME})..."

if [ ! -f "${REQ_RUNTIME}" ]; then
    log_error "${REQ_RUNTIME} not found in workspace root."
    exit 1
fi

"${VENV_PIP}" install --disable-pip-version-check -q ${PIP_SOURCE_ARGS[@]+"${PIP_SOURCE_ARGS[@]}"} -r "${REQ_RUNTIME}" || {
    log_error "Failed to install runtime dependencies."
    if [ -n "${WHEELHOUSE}" ]; then
        log_error "The wheelhouse must contain wheels for this Python version and platform (the release wheelhouse is CPython 3.14, macOS arm64)."
    else
        log_error "Check your network connection or corporate proxy settings."
    fi
    exit 1
}
log "  [PASS] Runtime dependencies installed."

# ------------------------------------------------------------------------------
# Step 6: Install Development Dependencies (if requested)
# ------------------------------------------------------------------------------
if [ "${INSTALL_DEV}" = true ]; then
    log_step "Installing development dependencies (${REQ_DEV})..."
    if [ -f "${REQ_DEV}" ]; then
        "${VENV_PIP}" install --disable-pip-version-check -q ${PIP_SOURCE_ARGS[@]+"${PIP_SOURCE_ARGS[@]}"} -r "${REQ_DEV}" || {
            log_error "Failed to install development dependencies."
            exit 1
        }
        log "  [PASS] Development dependencies installed."
    else
        log_warn "${REQ_DEV} not found; skipping dev dependencies."
    fi
fi

# ------------------------------------------------------------------------------
# Step 7: Prepare Local Directories & Configuration (Safe & Non-Destructive)
# ------------------------------------------------------------------------------
log_step "Preparing local directory structure and configuration..."

mkdir -p data config .streamlit
chmod 700 data config 2>/dev/null || true

# Preserve existing configuration without overwriting
if [ ! -f "config/employees.json" ]; then
    if [ -f "config/employees.example.json" ]; then
        cp config/employees.example.json config/employees.json
        log "  [INFO] Initialized 'config/employees.json' from template (fictional employee names)."
        log "         Update 'config/employees.json' with your authorized local team names for production use."
    fi
else
    log "  [PASS] Existing 'config/employees.json' preserved (will NOT overwrite)."
fi

if [ -f "config/targets.json" ]; then
    log "  [PASS] Existing 'config/targets.json' preserved."
fi

# ------------------------------------------------------------------------------
# Step 8: Validate Installation
# ------------------------------------------------------------------------------
log_step "Validating installation and environment..."

VERIFY_OPTS=()
if [ "${INSTALL_DEV}" = true ]; then
    VERIFY_OPTS+=("--dev")
fi
if [ "${QUIET}" = true ]; then
    VERIFY_OPTS+=("--quiet")
fi

"${VENV_PY}" scripts/verify_install.py ${VERIFY_OPTS[@]+"${VERIFY_OPTS[@]}"}

# ------------------------------------------------------------------------------
# Step 9: Synthetic Smoke Test (if requested)
# ------------------------------------------------------------------------------
if [ "${RUN_SMOKE}" = true ]; then
    log_step "Running synthetic offline smoke test..."
    SMOKE_OPTS=()
    if [ "${QUIET}" = true ]; then
        SMOKE_OPTS+=("--quiet")
    fi
    "${VENV_PY}" scripts/smoke_test.py ${SMOKE_OPTS[@]+"${SMOKE_OPTS[@]}"}
fi

# ------------------------------------------------------------------------------
# Completion & Next Steps
# ------------------------------------------------------------------------------
log ""
log "========================================================================"
log " Installation Complete!"
log "========================================================================"
log ""
log "To launch the Sales Dashboard Manager:"
log "  ./launch.sh                # start (opens http://127.0.0.1:8501); stop with Ctrl+C or ./launch.sh --stop"
log "  (equivalent: ${VENV_PATH}/bin/streamlit run app.py --server.address 127.0.0.1 --server.port 8501 --server.headless true --browser.gatherUsageStats false)"
log ""
log "Then open your browser at: http://127.0.0.1:8501"
log ""
log "To run the synthetic smoke test at any time:"
log "  ${VENV_PATH}/bin/python scripts/smoke_test.py"
log ""
log "To pair the browser extension:"
log "  1. In Chrome/Edge, load unpacked extension from: ${SCRIPT_DIR}/extension"
log "  2. Copy the extension origin (chrome-extension://<id>)"
log "  3. Launch dashboard with: ./launch.sh --allowed-origins chrome-extension://<id>"
log "  4. In popup, click 'Pair local receiver' and approve in the dashboard sidebar."
log "  (Live collection is disabled in this release; see docs/handover/KNOWN_LIMITATIONS.md.)"
log "========================================================================"
