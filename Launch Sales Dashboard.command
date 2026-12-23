#!/usr/bin/env bash
# ==============================================================================
# Launch Sales Dashboard (macOS Double-Click Launcher) - M8.2
# ==============================================================================
# Double-clickable macOS launcher script. Runs unprivileged in Terminal.
# ==============================================================================

# Ensure execution from the application workspace directory
DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$DIR"

echo "========================================================================"
echo " Starting IBM Sales Cloud Manager Dashboard..."
echo "========================================================================"

if [ ! -f "./launch.sh" ]; then
    echo "[ERROR] launch.sh was not found in: $DIR"
    echo ""
    read -n 1 -s -r -p "Press any key to close..."
    echo ""
    exit 1
fi

chmod +x "./launch.sh" 2>/dev/null || true

# Execute the local launcher
./launch.sh "$@"
EXIT_CODE=$?

if [ $EXIT_CODE -ne 0 ]; then
    echo ""
    echo "========================================================================"
    echo " Dashboard exited with code $EXIT_CODE."
    echo " If prerequisites are missing, please run ./install.sh first."
    echo "========================================================================"
    echo ""
    read -n 1 -s -r -p "Press any key to close this window..."
    echo ""
fi

exit $EXIT_CODE
