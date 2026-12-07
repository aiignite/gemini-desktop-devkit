#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DEVKIT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"

export PATH="/opt/homebrew/opt/node@22/bin:/opt/homebrew/opt/node@20/bin:/opt/homebrew/bin:/usr/local/bin:${HOME}/.local/bin:/usr/bin:/bin:${PATH:-}"
export NODE_OPTIONS="${NODE_OPTIONS:---max-old-space-size=8192}"
export PYTHONUNBUFFERED="1"
export PYTHONDONTWRITEBYTECODE="1"
export OBJC_DISABLE_INITIALIZE_FORK_SAFETY="YES"

# Resolve Python interpreter containing the `mcp` package
pick_python() {
  local candidates=()
  if [[ -n "${DEVKIT_PYTHON:-}" ]]; then
    candidates+=("${DEVKIT_PYTHON}")
  fi
  if [[ -n "${DEVKIT_REPO_DIR:-}" ]]; then
    candidates+=("${DEVKIT_REPO_DIR}/.venv/bin/python" "${DEVKIT_REPO_DIR}/backend/.venv/bin/python")
  fi
  candidates+=("${DEVKIT_DIR}/.venv/bin/python" "$(command -v python3 || true)")
  for py in "${candidates[@]}"; do
    if [[ -n "${py}" && -x "${py}" ]]; then
      if "${py}" -c "import mcp" >/dev/null 2>&1; then
        echo "${py}"
        return 0
      fi
    fi
  done
  # Fallback to python3 if none matched (will surface a clear import error)
  command -v python3
}

PYTHON_BIN="$(pick_python)"
exec "${PYTHON_BIN}" "${SCRIPT_DIR}/dev_turbo_mcp.py" "$@"
