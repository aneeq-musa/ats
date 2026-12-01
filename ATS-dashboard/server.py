"""Local, read-only ATS inventory. Requires Docker Compose and the ATS Postgres service."""
import json
import re
import shutil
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

HEALTH_SQL = r"""
BEGIN READ ONLY;
SET LOCAL statement_timeout = '30s';
SELECT jsonb_build_object(
 'gateway', (SELECT to_jsonb(g) FROM gateway_state g LIMIT 1),
 'providers', (SELECT coalesce(jsonb_agg(to_jsonb(p)), '[]') FROM provider_control p),
 'activity', (SELECT coalesce(jsonb_agg(to_jsonb(a)), '[]') FROM (
   SELECT provider_id, dataset, max(ingested_at) AS last_stored FROM records GROUP BY provider_id,dataset
 ) a),
 'coverage_activity', (SELECT coalesce(jsonb_agg(to_jsonb(a)), '[]') FROM (
   SELECT provider_id, dataset, feed, max(fetched_at) AS last_reported FROM data_coverage GROUP BY provider_id,dataset,feed
 ) a),
 'jobs', (SELECT coalesce(jsonb_agg(to_jsonb(j)), '[]') FROM (
   SELECT kind,state,count(*) AS count,max(updated_at) AS last_update FROM jobs GROUP BY kind,state
 ) j),
 'recent_failed', (SELECT coalesce(jsonb_agg(to_jsonb(j)), '[]') FROM (
   SELECT kind,updated_at,attempts FROM jobs WHERE state='FAILED' ORDER BY updated_at DESC LIMIT 8
 ) j),
 'queue', (SELECT jsonb_build_object(
   'queued',count(*) FILTER (WHERE state='QUEUED'),
   'ready',count(*) FILTER (WHERE state='QUEUED' AND run_after <= now()),
   'oldest_ready',min(run_after) FILTER (WHERE state='QUEUED' AND run_after <= now()),
   'running',count(*) FILTER (WHERE state='RUNNING'),
   'oldest_running',min(locked_at) FILTER (WHERE state='RUNNING'),
   'running_over_5m',count(*) FILTER (WHERE state='RUNNING' AND locked_at < now()-interval '5 minutes'),
   'failed_24h',count(*) FILTER (WHERE state='FAILED' AND updated_at >= now()-interval '24 hours'),
   'failed_total',count(*) FILTER (WHERE state='FAILED')) FROM jobs),
 'usage_day', current_date,
 'usage', (SELECT coalesce(jsonb_agg(to_jsonb(u)), '[]') FROM provider_usage u WHERE day=current_date),
 'database_bytes', pg_database_size(current_database()),
 'freshness', (SELECT coalesce(jsonb_agg(to_jsonb(f)), '[]') FROM (
   SELECT i.ticker, b.instrument_id,b.timeframe,b.feed,max(b.max_ts) AS last_bar,max(b.created_at) AS last_registered
   FROM bar_files b JOIN instruments i USING (instrument_id) WHERE b.superseded_by IS NULL
   GROUP BY i.ticker,b.instrument_id,b.timeframe,b.feed ORDER BY i.ticker,b.instrument_id,b.feed,b.timeframe
 ) f),
 'quarantine', (SELECT count(*) FROM quarantine WHERE resolution IS NULL),
 'subscriptions', (SELECT count(*) FROM live_subscriptions WHERE expires_at > now()),
 'as_of', now()
);
COMMIT;
"""

BARS_SQL = r"""
BEGIN READ ONLY;
SET LOCAL statement_timeout = '30s';
WITH ledger AS (
 SELECT instrument_id,timeframe,feed,provider_id,adjustment,sum(row_count) AS ledger_rows,
 count(*) AS intervals, count(*) FILTER (WHERE status <> 'COMPLETE') AS attention_intervals,
 array_agg(DISTINCT status) AS statuses, array_agg(DISTINCT quality_grade) AS qualities,
 min(lower(covered)) AS coverage_start,max(upper(covered)) AS coverage_end,
 max(verified_at) AS last_verified
 FROM data_coverage WHERE dataset='bars' GROUP BY instrument_id,timeframe,feed,provider_id,adjustment
), files AS (
 SELECT instrument_id,timeframe,feed,sum(row_count) AS file_rows,count(*) AS files,
 min(min_ts) AS first_bar,max(max_ts) AS last_bar
 FROM bar_files WHERE superseded_by IS NULL GROUP BY instrument_id,timeframe,feed
), issues AS (
 SELECT instrument_id,timeframe,feed,provider_id,adjustment,
 count(*) AS total, jsonb_agg(jsonb_build_object('start',lower(covered),'end',upper(covered),
 'status',status,'reason',empty_reason,'quality',quality_grade,'rows',row_count)
 ORDER BY lower(covered) DESC) FILTER (WHERE rn <= 10) AS recent
 FROM (SELECT *, row_number() OVER (PARTITION BY instrument_id,timeframe,feed,provider_id,adjustment
 ORDER BY lower(covered) DESC) AS rn FROM data_coverage WHERE dataset='bars' AND status <> 'COMPLETE') d
 GROUP BY instrument_id,timeframe,feed,provider_id,adjustment
)
SELECT coalesce(jsonb_agg(jsonb_build_object('id',i.instrument_id,'ticker',i.ticker,'name',i.name,
 'timeframe',k.timeframe,'feed',k.feed,'provider',k.provider_id,'adjustment',k.adjustment,
 'ledger_rows',k.ledger_rows,'intervals',k.intervals,'attention_intervals',k.attention_intervals,
 'statuses',k.statuses,'qualities',k.qualities,'coverage_start',k.coverage_start,'coverage_end',k.coverage_end,
 'last_verified',k.last_verified,'file_rows',f.file_rows,'files',f.files,'first_bar',f.first_bar,'last_bar',f.last_bar,
 'issues',coalesce(e.recent,'[]'::jsonb),'issue_total',coalesce(e.total,0))
 ORDER BY i.ticker,i.instrument_id,k.feed,k.timeframe), '[]'::jsonb)
FROM instruments i JOIN ledger k USING(instrument_id)
LEFT JOIN files f USING(instrument_id,timeframe,feed)
LEFT JOIN issues e USING(instrument_id,timeframe,feed,provider_id,adjustment);
COMMIT;
"""


def query(sql):
    result = subprocess.run(
        ["docker", "compose", "exec", "-T", "postgres", "psql", "-X", "-q", "-A", "-t", "-v", "ON_ERROR_STOP=1", "-U", "ats", "-d", "ats"],
        input=sql, text=True, capture_output=True, cwd=ROOT, timeout=40, check=True,
    )
    return json.loads(result.stdout)


def services():
    try:
        result = subprocess.run(["docker", "compose", "ps", "--all", "--format", "json"],
                                text=True, capture_output=True, cwd=ROOT, timeout=10, check=True)
        return [{k: row.get(k) for k in ("Service", "State", "Health", "Status")}
                for row in (json.loads(line) for line in result.stdout.splitlines() if line.strip())]
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def configured_providers():
    text = (ROOT / "config" / "providers.yaml").read_text(encoding="utf-8").split("\nrouting:", 1)[0]
    return re.findall(r"^  ([a-zA-Z0-9_]+):\s*$", text, re.MULTILINE)


def provider_budgets():
    text = (ROOT / "config" / "providers.yaml").read_text(encoding="utf-8").split("\nrouting:", 1)[0]
    matches = re.split(r"(?m)^  ([a-zA-Z0-9_]+):\s*$", text)
    budgets = {}
    for index in range(1, len(matches), 2):
        found = re.search(r"(?m)^      daily_calls:\s*(\d+)\s*$", matches[index + 1])
        if found:
            budgets[matches[index]] = int(found.group(1))
    return budgets


def local_disk():
    try:
        usage = shutil.disk_usage(ROOT / "data" / "parquet")
        return {"total": usage.total, "free": usage.free, "used": usage.used}
    except OSError:
        return None


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/":
            return self.send(200, "text/html; charset=utf-8", PAGE.read_bytes())
        if self.path == "/app.js":
            return self.send(200, "text/javascript; charset=utf-8", PAGE.with_name("app.js").read_bytes())
        if self.path in ("/api/instruments", "/api/health", "/api/bars"):
            try:
                if self.path == "/api/instruments":
                    data = {"instruments": query(SQL)}
                elif self.path == "/api/bars":
                    data = {"bars": query(BARS_SQL)}
                else:
                    data = query(HEALTH_SQL)
                    data["services"] = services()
                    data["configured_providers"] = configured_providers()
                    data["budgets"] = provider_budgets()
                    data["local_disk"] = local_disk()
                payload = json.dumps(data).encode()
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
