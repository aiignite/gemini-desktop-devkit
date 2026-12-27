#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DEVKIT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
PARENT_REPO="$(cd "${DEVKIT_DIR}/../.." 2>/dev/null && pwd || true)"

export PATH="/opt/homebrew/opt/node@22/bin:/opt/homebrew/opt/node@20/bin:/opt/homebrew/bin:/usr/local/bin:${HOME}/.local/bin:/usr/bin:/bin:${PATH:-}"
export NODE_OPTIONS="${NODE_OPTIONS:---max-old-space-size=8192}"
export PYTHONUNBUFFERED="1"
export PYTHONDONTWRITEBYTECODE="1"
export OBJC_DISABLE_INITIALIZE_FORK_SAFETY="YES"

# Auto-infer DEVKIT_REPO_DIR when GUI host launches without env vars from / or $HOME
if [[ -z "${DEVKIT_REPO_DIR:-}" ]]; then
  if [[ -e "${PWD}/.git" || -f "${PWD}/.gemini-devkit.json" ]]; then
    export DEVKIT_REPO_DIR="${PWD}"
  elif [[ -n "${PARENT_REPO}" && ( -e "${PARENT_REPO}/.git" || -f "${PARENT_REPO}/.gemini-devkit.json" ) ]]; then
    export DEVKIT_REPO_DIR="${PARENT_REPO}"
  fi
fi

# Fast-path (<5ms, zero subprocess probe) when DEVKIT_PYTHON was pre-verified at build/install time
if [[ -n "${DEVKIT_PYTHON:-}" && -x "${DEVKIT_PYTHON}" ]]; then
  exec "${DEVKIT_PYTHON}" "${SCRIPT_DIR}/dev_turbo_mcp.py" "$@"
fi

# Fallback discovery when launched manually or by GUI without DEVKIT_PYTHON
pick_python() {
  local candidates=("${DEVKIT_DIR}/.venv/bin/python")
  if [[ -n "${DEVKIT_REPO_DIR:-}" ]]; then
    candidates+=("${DEVKIT_REPO_DIR}/.venv/bin/python" "${DEVKIT_REPO_DIR}/backend/.venv/bin/python")
  fi
  if [[ -n "${PARENT_REPO}" ]]; then
    candidates+=("${PARENT_REPO}/.venv/bin/python" "${PARENT_REPO}/backend/.venv/bin/python")
  fi
  candidates+=("$(command -v python3 || true)")
  for py in "${candidates[@]}"; do
    if [[ -n "${py}" && -x "${py}" ]]; then
      if "${py}" -c "import mcp" >/dev/null 2>&1; then
        echo "${py}"
        return 0
      fi
    fi
  done
  command -v python3
}

PYTHON_BIN="$(pick_python)"
exec "${PYTHON_BIN}" "${SCRIPT_DIR}/dev_turbo_mcp.py" "$@"
