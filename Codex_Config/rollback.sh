#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
echo "Codex reconnect rollback - $(uname -s)"
echo "Restores the latest backup created by this tool. Type YES when asked, or pass --yes."
if command -v python3 >/dev/null 2>&1 && python3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3,11) else 1)"; then
  exec python3 "./fix_reconnect.py" rollback "$@"
fi
echo "Python 3.11+ was not found."
exit 1
