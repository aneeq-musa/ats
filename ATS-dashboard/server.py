"""Local, read-only ATS inventory. Requires Docker Compose and the ATS Postgres service."""
import json
import subprocess
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PAGE = Path(__file__).with_name("index.html")
SQL = r"""
BEGIN READ ONLY;
SET LOCAL statement_timeout = '30s';
WITH coverage_groups AS (
 SELECT instrument_id, dataset, timeframe, feed, provider_id, status, quality_grade,
        sum(row_count) AS reported_rows, count(*) AS intervals,
        min(lower(covered)) AS first_start, max(upper(covered)) AS last_end
 FROM data_coverage
 GROUP BY instrument_id, dataset, timeframe, feed, provider_id, status, quality_grade
), coverage AS (
 SELECT instrument_id, jsonb_agg(to_jsonb(c) - 'instrument_id' ORDER BY dataset, timeframe, feed, provider_id, status, quality_grade) AS items
 FROM coverage_groups c GROUP BY instrument_id
), record_groups AS (
 SELECT instrument_id, dataset, provider_id, count(*) AS stored_rows
 FROM records GROUP BY instrument_id, dataset, provider_id
), stored AS (
 SELECT instrument_id, jsonb_agg(to_jsonb(r) - 'instrument_id' ORDER BY dataset, provider_id) AS items
 FROM record_groups r GROUP BY instrument_id
)
SELECT coalesce(jsonb_agg(jsonb_build_object(
 'id', i.instrument_id, 'ticker', i.ticker, 'name', i.name,
 'type', i.record->>'instrument_type', 'exchange', i.record->>'primary_exchange',
 'identity_source', i.record->>'source', 'instrument_status', i.record->>'status',
 'coverage', coalesce(c.items, '[]'::jsonb), 'stored', coalesce(s.items, '[]'::jsonb)
) ORDER BY i.ticker NULLS LAST, i.instrument_id), '[]'::jsonb) FROM instruments i
LEFT JOIN coverage c USING (instrument_id) LEFT JOIN stored s USING (instrument_id);
COMMIT;
"""


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/":
            return self.send(200, "text/html; charset=utf-8", PAGE.read_bytes())
        if self.path == "/api/instruments":
            try:
                result = subprocess.run(
                    ["docker", "compose", "exec", "-T", "postgres", "psql", "-X", "-q", "-A", "-t", "-v", "ON_ERROR_STOP=1", "-U", "ats", "-d", "ats"],
                    input=SQL, text=True, capture_output=True, cwd=ROOT, timeout=40, check=True,
                )
                payload = json.dumps({"instruments": json.loads(result.stdout)}).encode()
                return self.send(200, "application/json", payload)
            except (OSError, subprocess.SubprocessError, ValueError):
                return self.send(503, "application/json", json.dumps({"error": "Database unavailable or query failed. Check that Docker and the ATS Postgres service are running, then refresh."}).encode())
        self.send(404, "text/plain", b"Not found")

    def send(self, status, content_type, body):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    print(f"ATS-dashboard: http://127.0.0.1:{args.port}", flush=True)
    ThreadingHTTPServer(("127.0.0.1", args.port), Handler).serve_forever()
