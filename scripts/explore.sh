#!/usr/bin/env bash
# Open the DuckDB UI (http://localhost:4213) over the ATS Postgres + Parquet data.
# Expects `docker compose up -d postgres` (or an SSH tunnel to the VM forwarding local 5433)
# and data/parquet present in the project folder.
set -euo pipefail
cd "$(dirname "$0")/.."

# macOS defaults to 256 open files; the bars view spans ~1,000 Parquet files.
ulimit -n 10240 2>/dev/null || ulimit -n "$(ulimit -Hn)" 2>/dev/null || true

if command -v duckdb >/dev/null 2>&1; then
  exec duckdb -ui -init scripts/explore.sql
elif [ -x "$HOME/.local/bin/duckdb" ]; then
  exec "$HOME/.local/bin/duckdb" -ui -init scripts/explore.sql
elif [ -x .venv/bin/python ]; then
  # Fallback: the duckdb Python package (already a project dependency) can serve the same UI.
  exec .venv/bin/python - <<'EOF'
import duckdb, pathlib, time
con = duckdb.connect()
con.execute(pathlib.Path("scripts/explore.sql").read_text())
con.execute("CALL start_ui_server()")
print("DuckDB UI running at http://localhost:4213 (Ctrl+C to stop)")
while True:
    time.sleep(3600)
EOF
else
  echo "duckdb not found. Install it: brew install duckdb" >&2
  exit 1
fi
