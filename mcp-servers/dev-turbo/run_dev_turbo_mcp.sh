#!/usr/bin/env bash
# Unified entrypoint under mcp-servers/dev-turbo/ delegating to engine/run_dev_turbo_mcp.sh (SSOT).
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
exec "${SCRIPT_DIR}/../../engine/run_dev_turbo_mcp.sh" "$@"
