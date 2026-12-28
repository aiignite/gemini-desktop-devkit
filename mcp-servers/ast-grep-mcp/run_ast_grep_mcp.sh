#!/usr/bin/env bash
# Self-contained adaptive launcher for bundled ast-grep-mcp server (requires `ast-grep` binary + Python mcp & pyyaml).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DEVKIT_DIR="$(cd "${SCRIPT_DIR}/../.." && pwd)"
PARENT_REPO="$(cd "${DEVKIT_DIR}/../.." 2>/dev/null && pwd || true)"

export PATH="${HOME}/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:${PATH:-}"
export PYTHONUNBUFFERED="1"
export PYTHONDONTWRITEBYTECODE="1"

if [[ -z "${AST_GREP_PATH:-}" ]]; then
  AST_GREP_PATH="$(command -v ast-grep || command -v sg || true)"
  if [[ -n "${AST_GREP_PATH}" ]]; then
    export AST_GREP_PATH
  fi
fi

if [[ -n "${DEVKIT_PYTHON:-}" && -x "${DEVKIT_PYTHON}" ]]; then
  exec "${DEVKIT_PYTHON}" "${SCRIPT_DIR}/main.py" "$@"
fi

pick_python() {
  local candidates=(
    "${SCRIPT_DIR}/.venv/bin/python"
    "${DEVKIT_DIR}/.venv/bin/python"
  )
  if [[ -n "${DEVKIT_REPO_DIR:-}" ]]; then
    candidates+=("${DEVKIT_REPO_DIR}/.venv/bin/python" "${DEVKIT_REPO_DIR}/backend/.venv/bin/python")
  fi
  if [[ -n "${PARENT_REPO}" ]]; then
    candidates+=("${PARENT_REPO}/.venv/bin/python" "${PARENT_REPO}/backend/.venv/bin/python")
  fi
  candidates+=("$(command -v python3 || true)")
  for py in "${candidates[@]}"; do
    if [[ -n "${py}" && -x "${py}" ]]; then
      if "${py}" -c "import mcp, yaml" >/dev/null 2>&1; then
        echo "${py}"
        return 0
      fi
    fi
  done
  command -v python3
}

PYTHON_BIN="$(pick_python)"
exec "${PYTHON_BIN}" "${SCRIPT_DIR}/main.py" "$@"
