#!/usr/bin/env bash
# =============================================================================
# Chess Observatory — environment bootstrap
# =============================================================================
# Run from the repository root (or anywhere; it locates itself):
#
#     ./setup.sh                 # set up, verify, print the start command
#     ./setup.sh --check         # diagnose only, change nothing
#     ./setup.sh --run           # set up, then launch the local server
#
# Design rules:
#   * Linux first (the project ships a local web app: Python backend + browser UI).
#   * Never uses sudo, never edits system files, never deletes user data.
#   * Idempotent: safe to run as many times as you like.
#   * Every failure names the problem and the exact command that fixes it.
# =============================================================================

set -Eeuo pipefail
IFS=$'\n\t'

# ---------------------------------------------------------------------------
# Constants and output helpers
# ---------------------------------------------------------------------------
SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
cd "$SCRIPT_DIR"

MIN_PY_MAJOR=3
MIN_PY_MINOR=14
MIN_NODE_MAJOR=22
UV_INSTALL_URL="https://astral.sh/uv/install.sh"
DEFAULT_URL="http://127.0.0.1:8765"

CHECK_ONLY=0
ASSUME_YES=0
RUN_AFTER=0
FAILURES=0
WARNINGS=0

if [[ -t 1 ]]; then
    C_RESET=$'\033[0m'; C_BOLD=$'\033[1m'; C_DIM=$'\033[2m'
    C_RED=$'\033[31m'; C_GREEN=$'\033[32m'; C_YELLOW=$'\033[33m'
    C_BLUE=$'\033[34m'; C_CYAN=$'\033[36m'
else
    C_RESET=""; C_BOLD=""; C_DIM=""; C_RED=""; C_GREEN=""
    C_YELLOW=""; C_BLUE=""; C_CYAN=""
fi

say()  { printf '%s\n' "$*"; }
step() { printf '\n%s==>%s %s%s%s\n' "$C_CYAN" "$C_RESET" "$C_BOLD" "$*" "$C_RESET"; }
ok()   { printf '  %s✓%s %s\n' "$C_GREEN" "$C_RESET" "$*"; }
warn() { printf '  %s!%s %s\n' "$C_YELLOW" "$C_RESET" "$*"; WARNINGS=$((WARNINGS + 1)); }
fail() { printf '  %s✗%s %s\n' "$C_RED" "$C_RESET" "$*"; FAILURES=$((FAILURES + 1)); }
hint() { printf '    %s%s%s\n' "$C_DIM" "$*" "$C_RESET"; }

die() {
    printf '\n%sERROR:%s %s\n' "$C_RED" "$C_RESET" "$*" >&2
    exit 1
}

on_error() {
    local exit_code=$?
    printf '\n%sUnexpected failure%s at line %s (exit %s).\n' \
        "$C_RED" "$C_RESET" "${BASH_LINENO[0]:-?}" "$exit_code" >&2
    printf 'Re-run with %s--check%s for a diagnosis, or open an issue with this output.\n' \
        "$C_BOLD" "$C_RESET" >&2
    exit "$exit_code"
}
trap on_error ERR

usage() {
    cat <<'EOF'
Chess Observatory — environment bootstrap

Usage: ./setup.sh [options]

Options:
  --check           Diagnose only; install nothing, change nothing.
  --run             Launch the local server after a successful setup.
  -y, --yes         Assume "yes" for interactive prompts.
  -h, --help        Show this help and exit.

The script checks: Linux, Python >= 3.14, uv, Node.js >= 22, npm, project
files, the Python environment, and the frontend build. It prints the exact
command and URL for the workspace when it finishes.
EOF
}

while (($#)); do
    case "$1" in
        --check)        CHECK_ONLY=1 ;;
        --run)          RUN_AFTER=1 ;;
        -y|--yes)       ASSUME_YES=1 ;;
        -h|--help)      usage; exit 0 ;;
        *)              die "Unknown option: $1 (try --help)" ;;
    esac
    shift
done

ask() {
    # ask "<question>" -> 0 for yes
    local question=$1
    if ((ASSUME_YES)); then
        return 0
    fi
    if [[ ! -t 0 ]]; then
        return 1
    fi
    local reply=""
    printf '%s%s%s %s[Y/n]%s ' "$C_BOLD" "$question" "$C_RESET" "$C_DIM" "$C_RESET"
    read -r reply || true
    case "${reply,,}" in
        ""|y|yes) return 0 ;;
        *)        return 1 ;;
    esac
}

# ---------------------------------------------------------------------------
# 1. Operating system
# ---------------------------------------------------------------------------
step "Operating system"
if [[ "$(uname -s)" != "Linux" ]]; then
    fail "This project targets Linux first (found: $(uname -s))."
    hint "The browser UI itself is portable; Linux is the supported host (plan D9)."
    exit 1
fi

DISTRO_ID="unknown"; DISTRO_LIKE=""
if [[ -r /etc/os-release ]]; then
    # shellcheck disable=SC1091
    DISTRO_ID=$(. /etc/os-release; printf '%s' "${ID:-unknown}")
    # shellcheck disable=SC1091
    DISTRO_LIKE=$(. /etc/os-release; printf '%s' "${ID_LIKE:-}")
fi
ok "Linux (${DISTRO_ID}${DISTRO_LIKE:+, like ${DISTRO_LIKE}})"

# ---------------------------------------------------------------------------
# 2. Python
# ---------------------------------------------------------------------------
step "Python ${MIN_PY_MAJOR}.${MIN_PY_MINOR}+"
PYTHON_BIN=""
for candidate in "${PYTHON:-}" python3.14 python3; do
    [[ -z "$candidate" ]] && continue
    command -v "$candidate" >/dev/null 2>&1 || continue
    if "$candidate" -c "import sys; raise SystemExit(0 if sys.version_info[:2] >= (${MIN_PY_MAJOR}, ${MIN_PY_MINOR}) else 1)" 2>/dev/null; then
        PYTHON_BIN=$candidate
        break
    fi
done

if [[ -z "$PYTHON_BIN" ]]; then
    fail "No Python >= ${MIN_PY_MAJOR}.${MIN_PY_MINOR} found."
    hint "Ubuntu/Debian: sudo apt install python${MIN_PY_MAJOR}.${MIN_PY_MINOR}"
    hint "Fedora:        sudo dnf install python${MIN_PY_MAJOR}.${MIN_PY_MINOR}"
    hint "Arch:          sudo pacman -S python"
    hint "Or install uv, which can fetch a suitable Python automatically."
else
    ok "Found $("$PYTHON_BIN" -c 'import sys; print(sys.executable)') ($("$PYTHON_BIN" -V 2>&1))"
fi

# ---------------------------------------------------------------------------
# 3. uv
# ---------------------------------------------------------------------------
step "uv (Python project manager)"
if command -v uv >/dev/null 2>&1; then
    ok "Found $(uv --version 2>/dev/null | head -n1)"
elif ((CHECK_ONLY)); then
    fail "uv is not installed."
    hint "Install it: curl -LsSf ${UV_INSTALL_URL} | sh"
else
    warn "uv is not installed."
    hint "Official installer: curl -LsSf ${UV_INSTALL_URL} | sh"
    if ask "Install uv now from astral.sh?"; then
        if command -v curl >/dev/null 2>&1; then
            curl -LsSf "$UV_INSTALL_URL" | sh
            export PATH="${HOME}/.local/bin:${PATH}"
            hash -r
            if command -v uv >/dev/null 2>&1; then
                ok "uv installed ($(uv --version | head -n1))"
                # Remove the failure counter bump if warn() was counted.
                WARNINGS=$((WARNINGS > 0 ? WARNINGS - 1 : 0))
            else
                fail "uv installed but not on PATH. Add ~/.local/bin to PATH and re-run."
            fi
        else
            fail "curl is not available; install curl or install uv manually."
            hint "https://docs.astral.sh/uv/getting-started/installation/"
        fi
    else
        fail "uv is required. Re-run and accept the install, or install it manually."
    fi
fi

# ---------------------------------------------------------------------------
# 4. Node.js and npm (frontend toolchain)
# ---------------------------------------------------------------------------
step "Node.js ${MIN_NODE_MAJOR}+ and npm"
if command -v node >/dev/null 2>&1; then
    NODE_VERSION=$(node -v 2>/dev/null | sed 's/^v//')
    NODE_MAJOR=${NODE_VERSION%%.*}
    if [[ "$NODE_MAJOR" =~ ^[0-9]+$ ]] && ((NODE_MAJOR >= MIN_NODE_MAJOR)); then
        ok "Found Node.js v${NODE_VERSION}"
    else
        fail "Node.js v${NODE_VERSION:-?} is too old (need >= ${MIN_NODE_MAJOR})."
        hint "Use your distro packages, or install Node ${MIN_NODE_MAJOR} LTS from https://nodejs.org/"
    fi
else
    fail "Node.js is not installed (need >= ${MIN_NODE_MAJOR} LTS)."
    hint "Ubuntu/Debian: sudo apt install nodejs npm"
    hint "Or install Node ${MIN_NODE_MAJOR} LTS from https://nodejs.org/"
fi

if command -v npm >/dev/null 2>&1; then
    ok "Found npm $(npm --version 2>/dev/null)"
else
    fail "npm is not installed (it normally ships with Node.js)."
    hint "Install npm with your Node.js distribution and re-run."
fi

# ---------------------------------------------------------------------------
# 5. Project files
# ---------------------------------------------------------------------------
step "Project files"
if [[ ! -f pyproject.toml ]]; then
    fail "pyproject.toml not found in ${SCRIPT_DIR}"
    hint "This repository has not been scaffolded yet (plan Phase 0, step 2)."
    hint "Once it exists, re-run ./setup.sh"
    exit 1
fi
ok "pyproject.toml found"

if [[ -f uv.lock ]]; then
    ok "uv.lock found (dependencies pinned)"
else
    warn "uv.lock missing; it will be generated on first sync."
fi

FRONTEND_DIR=""
HAS_FRONTEND=0
if [[ -f package.json ]]; then
    FRONTEND_DIR="."
elif [[ -f web/package.json ]]; then
    FRONTEND_DIR="web"
fi

if (( ${#FRONTEND_DIR} > 0 )); then
    HAS_FRONTEND=1
    ok "package.json found (${FRONTEND_DIR})"
    if [[ -f "${FRONTEND_DIR}/package-lock.json" ]]; then
        ok "package-lock.json found (dependencies pinned)"
    else
        warn "package-lock.json missing; it will be generated on first install."
    fi
elif [[ -d web ]]; then
    warn "web/ exists but has no package.json yet (expected during Phase 0)."
else
    warn "No frontend workspace yet (expected before Phase 0 finishes)."
fi

# ---------------------------------------------------------------------------
# 6. Install
# ---------------------------------------------------------------------------
if ((CHECK_ONLY)); then
    step "Install (skipped: --check)"
else
    step "Installing Python dependencies with uv sync"
    if uv sync; then
        ok "Python environment ready at ${SCRIPT_DIR}/.venv"
    else
        fail "uv sync failed."
        hint "Run 'uv sync -v' to see the full resolver output."
        exit 1
    fi

    step "Installing frontend dependencies with npm ci"
    if ((HAS_FRONTEND)); then
        if ( cd "$FRONTEND_DIR" && npm ci ); then
            ok "Frontend dependencies installed"
        else
            fail "npm ci failed."
            hint "Run 'npm install' once to regenerate package-lock.json, then retry."
            exit 1
        fi
    else
        say "  ${C_DIM}Skipping (no package.json yet).${C_RESET}"
    fi
fi

# ---------------------------------------------------------------------------
# 7. Verify
# ---------------------------------------------------------------------------
step "Verifying the installation"
verify_python() {
    uv run python - "$@" <<'PY'
import sys
print(f"  python  {sys.version.split()[0]}  ({sys.executable})")
PY
}

if ((CHECK_ONLY)); then
    say "  ${C_DIM}Skipping package verification (--check).${C_RESET}"
else
    if verify_python; then ok "Interpreter works"; else fail "Interpreter cannot run through uv"; fi

    if uv run python -c "import numpy; print(f'  numpy   {numpy.__version__}')" 2>/dev/null; then
        ok "numpy imports"
    else
        warn "numpy is not importable yet."
    fi

    if ((HAS_FRONTEND)); then
        if ( cd "$FRONTEND_DIR" && npx tsc --noEmit ) >/dev/null 2>&1; then
            ok "TypeScript typecheck passes"
        else
            warn "TypeScript typecheck failed or is not configured yet."
        fi
        if ( cd "$FRONTEND_DIR" && npm run build ) >/dev/null 2>&1; then
            ok "Frontend build succeeds"
        else
            warn "Frontend build failed or is not configured yet."
        fi
    fi
fi

# ---------------------------------------------------------------------------
# 8. Application self-check (best effort until the CLI exists)
# ---------------------------------------------------------------------------
step "Application self-check"
if ((CHECK_ONLY)); then
    say "  ${C_DIM}Skipping (--check).${C_RESET}"
elif uv run chess-obs doctor >/dev/null 2>&1; then
    uv run chess-obs doctor | sed 's/^/  /'
    ok "doctor passed"
elif uv run python -c "import chess_observatory" >/dev/null 2>&1; then
    warn "Package imports, but 'chess-obs doctor' is not available yet."
    hint "Expected until the CLI skeleton lands."
else
    warn "The package is not importable yet."
    hint "Expected before the core scaffolding lands; re-run ./setup.sh afterwards."
fi

# ---------------------------------------------------------------------------
# 9. Browser note (PDF export uses a headless Chromium-family browser)
# ---------------------------------------------------------------------------
step "Browser"
if command -v chromium >/dev/null 2>&1 || command -v chromium-browser >/dev/null 2>&1 \
    || command -v google-chrome >/dev/null 2>&1 || command -v google-chrome-stable >/dev/null 2>&1; then
    ok "Chromium-family browser found (PDF export available)"
else
    warn "No Chromium-family browser found."
    hint "The workspace needs a current Chromium or Firefox to open; PDF export needs Chromium."
fi

# ---------------------------------------------------------------------------
# 10. Summary and start command
# ---------------------------------------------------------------------------
step "Summary"
if ((FAILURES > 0)); then
    printf '  %s%d problem(s)%s, %d warning(s). Fix the items marked ✗ and re-run.\n' \
        "$C_RED" "$FAILURES" "$C_RESET" "$WARNINGS"
    exit 1
fi
printf '  %sEnvironment OK%s with %d warning(s).\n' "$C_GREEN" "$C_RESET" "$WARNINGS"

say ""
say "${C_BOLD}Start Chess Observatory${C_RESET}"
say ""
say "    ${C_CYAN}uv run chess-obs serve${C_RESET}"
say ""
say "  Then open ${C_CYAN}${DEFAULT_URL}${C_RESET} in Chromium or Firefox."
say ""
say "  Or, to set up and launch in one step next time:"
say "    ${C_DIM}./setup.sh --run${C_RESET}"
say ""
say "${C_BOLD}Useful commands${C_RESET}"
say ""
say "    uv run chess-obs doctor                     # verify install, engines, data files"
say "    uv run chess-obs perft 5                    # move-generation self-test"
say "    uv run chess-obs analyze --fen \"<FEN>\"      # analysis report (text/JSON/Markdown)"
say "    uv run chess-obs engines list               # reference engines found on PATH"
say "    npm --prefix web run dev                    # frontend dev server (Vite)"
say ""
say "${C_BOLD}First run${C_RESET}"
say ""
say "  · The workspace opens with the 'Research' preset; switch layouts in View ▸ Layouts."
say "  · Change the look in View ▸ Theme (20 themes) and View ▸ Board palette."
say "  · The server binds 127.0.0.1; it is a local tool, not a hosted service."
say ""
say "  Docs: docs/user/  ·  Troubleshooting: uv run chess-obs doctor"
say ""

if ((RUN_AFTER)); then
    step "Launching"
    exec uv run chess-obs serve
fi
