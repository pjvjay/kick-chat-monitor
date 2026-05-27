#!/usr/bin/env bash
#
# run.sh — Activate virtualenv and start the Kick Chat Monitor
#
# Usage:  ./run.sh
#
# Run ./setup.sh first if you haven't set up the virtualenv yet.
#

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV_DIR="$SCRIPT_DIR/.venv"

if [ ! -d "$VENV_DIR" ]; then
    echo -e "\033[93m  ⚠ No .venv found. Running setup first...\033[0m"
    echo ""
    bash "$SCRIPT_DIR/setup.sh"
fi

source "$VENV_DIR/bin/activate"
python "$SCRIPT_DIR/kick_mon.py" "$@"
