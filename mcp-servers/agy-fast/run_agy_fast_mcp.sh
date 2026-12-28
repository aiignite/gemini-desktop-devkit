#!/usr/bin/env bash
# Self-contained adaptive launcher for bundled agy-fast MCP server (Node >= 20, zero runtime node_modules).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export PATH="/opt/homebrew/opt/node@22/bin:/opt/homebrew/opt/node@20/bin:/usr/local/opt/node@22/bin:/usr/local/opt/node@20/bin:/opt/homebrew/bin:/usr/local/bin:${HOME}/.local/bin:/usr/bin:/bin:${PATH:-}"
export AGY_FAST_ALLOW_OUTSIDE_CWD="${AGY_FAST_ALLOW_OUTSIDE_CWD:-1}"

NODE_BIN="${NODE_LTS_BIN:-$(command -v node || true)}"
if [[ -z "${NODE_BIN}" || ! -x "${NODE_BIN}" ]]; then
  echo "agy-fast MCP requires Node.js >= 20 (run: brew install node@22)" >&2
  exit 1
fi

exec "${NODE_BIN}" "${SCRIPT_DIR}/dist/mcp-server.mjs" --schema-compat=minimal "$@"
