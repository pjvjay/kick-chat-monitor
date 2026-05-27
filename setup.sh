#!/usr/bin/env bash
#
# setup.sh — Create/activate virtualenv and install dependencies
#
# Usage:
#   First time:   ./setup.sh
#   Run monitor:  ./setup.sh run
#   Activate env: source ./setup.sh activate
#

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV_DIR="$SCRIPT_DIR/.venv"
REQ_FILE="$SCRIPT_DIR/requirements.txt"
MAIN_SCRIPT="$SCRIPT_DIR/kick_chat_monitor.py"

# Colors
GREEN="\033[92m"
YELLOW="\033[93m"
CYAN="\033[96m"
DIM="\033[2m"
RESET="\033[0m"

info()  { echo -e "  ${CYAN}▸${RESET} $1"; }
ok()    { echo -e "  ${GREEN}✔${RESET} $1"; }
warn()  { echo -e "  ${YELLOW}⚠${RESET} $1"; }

echo ""
echo -e "${CYAN}Kick Chat Monitor — Setup${RESET}"
echo ""

# ── Find Python ──────────────────────────────────────────────────────────────

PYTHON=""
for cmd in python3 python; do
    if command -v "$cmd" &>/dev/null; then
        version=$("$cmd" -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')" 2>/dev/null) || continue
        major=$(echo "$version" | cut -d. -f1)
        minor=$(echo "$version" | cut -d. -f2)
        if [ "$major" -ge 3 ] && [ "$minor" -ge 10 ]; then
            PYTHON="$cmd"
            break
        fi
    fi
done

if [ -z "$PYTHON" ]; then
    warn "Python 3.10+ is required but not found."
    warn "Install it from https://www.python.org/downloads/"
    exit 1
fi

ok "Found $($PYTHON --version)"

# ── Create or reuse virtualenv ───────────────────────────────────────────────

if [ -d "$VENV_DIR" ]; then
    ok "Virtual environment exists at .venv/"
else
    info "Creating virtual environment..."
    "$PYTHON" -m venv "$VENV_DIR"
    ok "Created .venv/"
fi

# ── Activate ─────────────────────────────────────────────────────────────────

source "$VENV_DIR/bin/activate"
ok "Activated virtualenv ($($PYTHON --version))"

# ── Install deps ─────────────────────────────────────────────────────────────

info "Installing dependencies..."
pip install --upgrade pip -q
pip install -r "$REQ_FILE" -q
ok "Dependencies installed"

echo ""

# ── Handle commands ──────────────────────────────────────────────────────────

case "${1:-}" in
    run)
        info "Starting Kick Chat Monitor..."
        echo ""
        "$PYTHON" "$MAIN_SCRIPT"
        ;;
    activate)
        # When sourced: `source ./setup.sh activate`
        ok "Virtualenv is active. Run with: python kick_chat_monitor.py"
        ;;
    *)
        ok "Setup complete! Next steps:"
        echo ""
        echo -e "  ${DIM}# Option 1: Run directly${RESET}"
        echo -e "  ./setup.sh run"
        echo ""
        echo -e "  ${DIM}# Option 2: Activate env, then run manually${RESET}"
        echo -e "  source ./setup.sh activate"
        echo -e "  python kick_chat_monitor.py"
        echo ""
        ;;
esac
