"""Local, read-only ATS inventory. Requires Docker Compose and the ATS Postgres service."""
import json
import re
import secrets
import shutil
import subprocess
import threading
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parent.parent
PAGE = Path(__file__).with_name("index.html")
DISCOVERY_WORKER = Path(__file__).with_name('discovery_worker.py')
catalog_lock = threading.Lock()
catalog = {'assets': [], 'at': 0}
previews = {}


def discovery_call(operation, payload):
    result = subprocess.run(['docker','compose','exec','-T','app','python','-c',
                             DISCOVERY_WORKER.read_text(encoding='utf-8-sig'),operation],
                            input=json.dumps(payload),text=True,capture_output=True,
                            cwd=ROOT,timeout=90)
    try:
        response=json.loads(result.stdout)
    except ValueError:
        raise RuntimeError('ATS app is unavailable. Start the ATS app and try again.') from None
    if not response.get('ok'):
        raise RuntimeError(response.get('error','Discovery failed'))
    return response['data']


def discovery_catalog():
    with catalog_lock:
        if not catalog['assets'] or time.monotonic()-catalog['at']>3600:
            catalog['assets']=discovery_call('assets',{})
            catalog['at']=time.monotonic()
        return catalog['assets']
DELETE_TABLES = ('bar_files', 'bar_revisions', 'data_coverage', 'dataset_fetches',
                 'instrument_provider_mapping', 'live_quotes', 'live_subscriptions', 'stream_bars', 'sip_recovery_state',
                 'quarantine', 'reconciliation_metrics', 'records', 'tick_windows')


def scheduled_symbols():
    text = (ROOT / 'backend' / 'config' / 'universe.yaml').read_text(encoding='utf-8')
    match = re.fullmatch(r'\s*symbols:\s*\[([A-Za-z0-9.,\-\s]*)\]\s*', text)
    if not match:
        raise ValueError('Cannot safely verify the scheduled ticker universe')
    return [s.strip().upper() for s in match.group(1).split(',') if s.strip()]


def deletion_blockers():
    checks = ','.join(
        f"CASE WHEN EXISTS(SELECT 1 FROM {table} t WHERE t.instrument_id=i.instrument_id) THEN '{table}' END"
        for table in DELETE_TABLES
    )
    sql = f"""BEGIN READ ONLY;
    SET LOCAL statement_timeout='30s';
    SELECT coalesce(jsonb_agg(jsonb_build_object('id',i.instrument_id,'ticker',i.ticker,
      'reasons',array_remove(ARRAY[{checks},
        CASE WHEN EXISTS(SELECT 1 FROM instrument_identity_alias a WHERE a.alias_id=i.instrument_id OR a.canonical_id=i.instrument_id) THEN 'linked identity' END,
        CASE WHEN EXISTS(SELECT 1 FROM jobs j WHERE position(i.instrument_id in j.payload::text)>0 OR upper(j.payload->>'instrument')=upper(i.ticker)) THEN 'jobs' END
      ],NULL))), '[]'::jsonb) FROM instruments i;
    COMMIT;"""
    records = query(sql)
    protected = set(scheduled_symbols())
    bars_root = ROOT / 'data' / 'parquet' / 'bars'
    for item in records:
        if (item['ticker'] or '').upper() in protected:
            item['reasons'].append('scheduled universe')
        if not re.fullmatch(r'[0-9A-HJKMNP-TV-Z]{26}', item['id']):
            item['reasons'].append('invalid ID')
        elif any(bars_root.glob('timeframe=*/instrument_id=' + item['id'])):
            item['reasons'].append('bar files or directory')
    return records


def delete_sql(instrument_id, protected_symbols):
    """Build a transaction for a strictly validated instrument ID and universe."""
    if not re.fullmatch(r'[0-9A-HJKMNP-TV-Z]{26}', instrument_id):
        raise ValueError('Invalid instrument ID')
    if any(not re.fullmatch(r'[A-Z][A-Z0-9.\-]{0,14}', x) for x in protected_symbols):
        raise ValueError('Invalid scheduled universe')
    universe = ','.join("'" + s + "'" for s in protected_symbols) or "''"
    tables = ', '.join(('instruments', 'instrument_identifier', 'instrument_identity_alias',
                        'jobs', *DELETE_TABLES))
    checks = '\n'.join(f"IF EXISTS (SELECT 1 FROM {table} WHERE instrument_id = '{instrument_id}') THEN RAISE EXCEPTION 'REFERENCED:{table}'; END IF;" for table in DELETE_TABLES)
    return f"""
BEGIN;
SET LOCAL lock_timeout='5s';
LOCK TABLE {tables} IN ACCESS EXCLUSIVE MODE;
DO $$ BEGIN
 IF NOT EXISTS (SELECT 1 FROM instruments WHERE instrument_id='{instrument_id}') THEN RAISE EXCEPTION 'NOT_FOUND'; END IF;
 IF EXISTS (SELECT 1 FROM instruments WHERE instrument_id='{instrument_id}' AND upper(ticker) IN ({universe})) THEN RAISE EXCEPTION 'SCHEDULED_UNIVERSE'; END IF;
 IF EXISTS (SELECT 1 FROM instrument_identity_alias WHERE alias_id='{instrument_id}' OR canonical_id='{instrument_id}') THEN RAISE EXCEPTION 'REFERENCED:instrument_identity_alias'; END IF;
 IF EXISTS (SELECT 1 FROM jobs WHERE position('{instrument_id}' in payload::text)>0 OR upper(payload->>'instrument')=(SELECT upper(ticker) FROM instruments WHERE instrument_id='{instrument_id}')) THEN RAISE EXCEPTION 'REFERENCED:jobs'; END IF;
 {checks}
END $$;
DELETE FROM instrument_identifier WHERE instrument_id='{instrument_id}';
DELETE FROM instruments WHERE instrument_id='{instrument_id}';
COMMIT;
"""


def delete_empty_instrument(instrument_id):
    if not re.fullmatch(r'[0-9A-HJKMNP-TV-Z]{26}', instrument_id):
        return 400, 'Invalid instrument ID.'
    state = services()
    if state is None or any(next((s for s in state if s['Service'] == name), {}).get('State') not in ('exited', 'stopped') for name in ('app', 'worker', 'gateway')):
        return 409, 'Stop the ATS app, worker and gateway before deleting an instrument. The database must remain running.'
    try:
        universe = scheduled_symbols()
        bars_root = ROOT / 'data' / 'parquet' / 'bars'
        if any(bars_root.glob('timeframe=*/instrument_id=' + instrument_id)):
            return 409, 'Stored bar files or a bar directory still reference this instrument.'
        sql = delete_sql(instrument_id, universe)
        result = subprocess.run(['docker','compose','exec','-T','postgres','psql','-X','-q',
                                 '-v','ON_ERROR_STOP=1','-U','ats','-d','ats'],
                                input=sql,text=True,capture_output=True,cwd=ROOT,timeout=30)
        if result.returncode:
            if 'NOT_FOUND' in result.stderr:
                return 404, 'Instrument no longer exists.'
            if 'SCHEDULED_UNIVERSE' in result.stderr:
                return 409, 'Ticker is in the scheduled universe and may be recreated; remove it from scheduled maintenance first.'
            found = re.search(r'REFERENCED:([a-z_]+)', result.stderr)
            if found:
                return 409, 'Deletion blocked: this instrument is referenced by ' + found.group(1) + '.'
            return 409, 'Deletion could not be completed; the database may be busy or contain other references.'
        return 200, 'Instrument and its own identifiers deleted.'
    except (OSError, ValueError, subprocess.SubprocessError):
        return 503, 'Unable to verify references or reach the database.'
SQL = r"""
BEGIN READ ONLY;
SET LOCAL statement_timeout = '30s';
WITH coverage_groups AS (
 SELECT instrument_id, dataset, timeframe, feed, provider_id, adjustment,
        array_agg(DISTINCT status ORDER BY status) AS statuses,
        array_agg(DISTINCT quality_grade ORDER BY quality_grade) AS qualities,
        sum(row_count) AS reported_rows, count(*) AS intervals,
        min(lower(covered)) AS first_start, max(upper(covered)) AS last_end
 FROM data_coverage
 GROUP BY instrument_id, dataset, timeframe, feed, provider_id, adjustment
), coverage AS (
 SELECT instrument_id, jsonb_agg(to_jsonb(c) - 'instrument_id' ORDER BY dataset, timeframe, feed, provider_id, adjustment) AS items
 FROM coverage_groups c GROUP BY instrument_id
), record_groups AS (
 SELECT instrument_id, dataset, provider_id, count(*) AS stored_rows
 FROM records GROUP BY instrument_id, dataset, provider_id
), stored AS (
 SELECT instrument_id, jsonb_agg(to_jsonb(r) - 'instrument_id' ORDER BY dataset, provider_id) AS items
 FROM record_groups r GROUP BY instrument_id
)
SELECT coalesce(jsonb_agg(jsonb_build_object(
 'id', i.instrument_id, 'ticker', i.ticker, 'name', i.name, 'canonical_id', a.canonical_id,
 'type', i.record->>'instrument_type', 'exchange', i.record->>'primary_exchange',
 'tick_size', i.record->>'tick_size', 'currency', i.record->>'currency',
 'sector', i.record->>'sector', 'industry', i.record->>'industry',
 'description', i.record->>'description', 'website', i.record->>'website',
 'listing_date', i.record->>'listing_date', 'cik', i.record->>'cik',
 'last_sec_filing', (SELECT max(r.event_time) FROM records r WHERE r.instrument_id=i.instrument_id
   AND r.dataset='earnings' AND r.provider_id='sec_edgar'),
 'fund_reference', (SELECT r.payload FROM records r WHERE r.instrument_id=i.instrument_id
   AND r.dataset='fund_reference' AND r.provider_id='sec_edgar' ORDER BY r.ingested_at DESC LIMIT 1),
 'last_dividend', (SELECT max(r.payload->>'ex_date') FROM records r
   WHERE r.instrument_id=i.instrument_id AND r.dataset='corp_actions'
     AND r.payload->>'action_type' IN ('CASH_DIVIDEND','DIVIDEND')
     AND r.payload->>'ex_date' <= current_date::text),
 'identity_source', i.record->>'source', 'instrument_status', i.record->>'status',
 'coverage', coalesce(c.items, '[]'::jsonb), 'stored', coalesce(s.items, '[]'::jsonb)
) ORDER BY i.ticker NULLS LAST, i.instrument_id), '[]'::jsonb) FROM instruments i
LEFT JOIN coverage c USING (instrument_id) LEFT JOIN stored s USING (instrument_id)
LEFT JOIN instrument_identity_alias a ON a.alias_id=i.instrument_id;
COMMIT;
"""

CHART_INSTRUMENTS_SQL = r"""
BEGIN READ ONLY;
SET LOCAL statement_timeout = '30s';
SELECT coalesce(jsonb_agg(jsonb_build_object('id',instrument_id,'ticker',ticker,'name',name)
  ORDER BY ticker), '[]'::jsonb) FROM instruments;
COMMIT;
"""

QUARANTINE_SQL = r"""
BEGIN READ ONLY;
SET LOCAL statement_timeout = '30s';
SELECT coalesce(jsonb_agg(to_jsonb(q) ORDER BY q.created_at DESC), '[]') FROM (
  SELECT qu.id, qu.created_at, qu.dataset, qu.provider_id, qu.reason, qu.payload,
    coalesce(i.ticker, qu.instrument_id) AS ticker
  FROM quarantine qu LEFT JOIN instruments i ON i.instrument_id = qu.instrument_id
  WHERE qu.resolution IS NULL
  ORDER BY qu.created_at DESC
  LIMIT 500
) q;
COMMIT;
"""

FAILED_JOBS_SQL = r"""
BEGIN READ ONLY;
SET LOCAL statement_timeout = '30s';
SELECT coalesce(jsonb_agg(to_jsonb(j) ORDER BY j.updated_at DESC), '[]') FROM (
  SELECT j.id, j.kind, j.updated_at, j.created_at, j.attempts, j.error, j.payload->>'dataset' AS dataset,
    coalesce(i.ticker, j.payload->>'instrument') AS instrument
  FROM jobs j LEFT JOIN instruments i ON i.instrument_id = j.payload->>'instrument'
  WHERE j.state = 'FAILED' AND j.updated_at >= now() - interval '24 hours'
  ORDER BY j.updated_at DESC
  LIMIT 500
) j;
COMMIT;
"""

NEWS_SQL = r"""
BEGIN READ ONLY;
SET LOCAL statement_timeout = '30s';
SELECT coalesce(jsonb_agg(to_jsonb(n)), '[]') FROM (
  SELECT r.id, r.ingested_at, r.provider_id,
    r.payload->>'headline' AS headline, r.payload->>'summary' AS summary,
    r.payload->>'publisher' AS publisher, r.payload->>'url' AS url,
    r.payload->>'published_at' AS published_at,
    coalesce(i.ticker, r.instrument_id) AS ticker,
    coalesce(r.payload->'related_symbols', '[]'::jsonb) AS related_symbols
  FROM records r LEFT JOIN instruments i ON i.instrument_id = r.instrument_id
  WHERE r.dataset = 'news'
  ORDER BY r.ingested_at DESC
  LIMIT 1000
) n;
COMMIT;
"""

HEALTH_SQL = r"""
BEGIN READ ONLY;
SET LOCAL statement_timeout = '30s';
SELECT jsonb_build_object(
 'gateway', (SELECT to_jsonb(g) FROM gateway_state g LIMIT 1),
 'sip_gateway', (SELECT to_jsonb(g) FROM stream_gateway_state g WHERE feed='DELAYED_SIP'),
 'providers', (SELECT coalesce(jsonb_agg(to_jsonb(p)), '[]') FROM provider_control p),
 'activity', (SELECT coalesce(jsonb_agg(to_jsonb(a)), '[]') FROM (
   SELECT provider_id, dataset, max(ingested_at) AS last_stored FROM records GROUP BY provider_id,dataset
 ) a),
 'reference_activity', (SELECT coalesce(jsonb_agg(to_jsonb(a)), '[]') FROM (
   SELECT p->>'provider' AS provider_id, max(p->>'fetched_at') AS last_stored
   FROM instruments i CROSS JOIN LATERAL jsonb_array_elements(coalesce(i.record->'reference_provenance','[]'::jsonb)) p
   WHERE p->>'provider' IS NOT NULL GROUP BY p->>'provider'
 ) a),
 'coverage_activity', (SELECT coalesce(jsonb_agg(to_jsonb(a)), '[]') FROM (
   SELECT provider_id, dataset, feed, max(fetched_at) AS last_reported FROM data_coverage GROUP BY provider_id,dataset,feed
 ) a),
 'jobs', (SELECT coalesce(jsonb_agg(to_jsonb(j)), '[]') FROM (
   SELECT kind,state,count(*) AS count,max(updated_at) AS last_update FROM jobs GROUP BY kind,state
 ) j),
 'extended_backfill', (SELECT jsonb_build_object('queued',count(*) FILTER (WHERE state='QUEUED'),
   'running',count(*) FILTER (WHERE state='RUNNING'),'done',count(*) FILTER (WHERE state='DONE'),
   'failed',count(*) FILTER (WHERE state='FAILED'),
   'reported_bars',coalesce(sum((progress->>'bars')::bigint),0),
   'unverified_empty_windows',coalesce(sum((progress->>'unverified_empty_windows')::bigint),0),
   'last_update',max(updated_at)) FROM jobs WHERE kind='extended_backfill'),
 'sip_recovery', (SELECT jsonb_build_object('queued',count(*) FILTER (WHERE state='QUEUED'),
   'quota_wait',count(*) FILTER (WHERE state='QUEUED' AND error='QUOTA_EXHAUSTED'),
   'running',count(*) FILTER (WHERE state='RUNNING'), 'failed',count(*) FILTER (WHERE state='FAILED'),
   'done',count(*) FILTER (WHERE state='DONE'),'last_update',max(updated_at))
   FROM jobs WHERE kind='sip_recovery'),
 'scheduled', (SELECT coalesce(jsonb_agg(to_jsonb(s)), '[]') FROM (
   SELECT DISTINCT ON (r.name) r.name,r.scheduled_for,j.id,j.kind,j.state,j.updated_at,j.error
   FROM scheduled_runs r JOIN jobs j ON j.id=r.job_id
   ORDER BY r.name,r.scheduled_for DESC
 ) s),
 'recent_failed', (SELECT coalesce(jsonb_agg(to_jsonb(j)), '[]') FROM (
   SELECT j.id,j.kind,j.updated_at,j.attempts,j.error,j.payload->>'dataset' AS dataset,
          coalesce(i.ticker,j.payload->>'instrument') AS instrument
   FROM jobs j LEFT JOIN instruments i ON i.instrument_id=j.payload->>'instrument'
   WHERE j.state='FAILED' ORDER BY j.updated_at DESC LIMIT 10
 ) j),
 'failure_groups', (SELECT coalesce(jsonb_agg(to_jsonb(f)), '[]') FROM (
   SELECT kind,error,count(*) AS total,max(updated_at) AS last_update
   FROM jobs WHERE state='FAILED' AND updated_at>=now()-interval '24 hours'
   GROUP BY kind,error ORDER BY count(*) DESC
 ) f),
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
 'system_consumer_calls', (SELECT count(*) FROM audit WHERE consumer='system' AND provider_id IS NOT NULL AND created_at>=current_date),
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
 'issues',coalesce(e.recent,'[]'::jsonb),'issue_total',coalesce(e.total,0),
 'quality_total',coalesce(q.quality_total,0),'gap_total',coalesce(q.gap_total,0),
 'quality_checked_at',q.updated_at)
 ORDER BY i.ticker,i.instrument_id,k.feed,k.timeframe), '[]'::jsonb)
FROM instruments i JOIN ledger k USING(instrument_id)
LEFT JOIN files f USING(instrument_id,timeframe,feed)
LEFT JOIN issues e USING(instrument_id,timeframe,feed,provider_id,adjustment)
LEFT JOIN quality_checks q USING(instrument_id,timeframe,feed,provider_id,adjustment);
COMMIT;
"""


def query(sql):
    result = subprocess.run(
        ["docker", "compose", "exec", "-T", "postgres", "psql", "-X", "-q", "-A", "-t", "-v", "ON_ERROR_STOP=1", "-U", "ats", "-d", "ats"],
        input=sql, text=True, encoding="utf-8", capture_output=True, cwd=ROOT, timeout=40, check=True,
    )
    return json.loads(result.stdout)


def latest_bar_prices():
    """Retrieve latest available closes from active manifests without vendor requests."""
    code = r'''
import json
import duckdb
from atsdata.stores.postgres.db import connect
with connect() as conn:
    rows=conn.execute("""WITH latest AS (
       SELECT instrument_id,max(max_ts) AS latest FROM bar_files
       WHERE superseded_by IS NULL AND timeframe='1m' GROUP BY instrument_id
       ) SELECT b.instrument_id,b.path FROM bar_files b JOIN latest l USING(instrument_id)
       WHERE b.superseded_by IS NULL AND b.timeframe='1m' AND b.max_ts=l.latest""").fetchall()
paths={}
for row in rows: paths.setdefault(row['instrument_id'],[]).append(row['path'])
result={}
with duckdb.connect() as db:
    for sid,files in paths.items():
        try:
            r=db.execute("""SELECT close,CAST(ts AS VARCHAR),source,feed FROM read_parquet(?,
              hive_partitioning=false,union_by_name=true) ORDER BY ts DESC,
              (source_kind='HISTORICAL') DESC,revision DESC,ingested_at DESC LIMIT 1""",[files]).fetchone()
            if r: result[sid]={'price':r[0],'at':r[1],'provider':r[2],'feed':r[3]}
        except Exception: pass
print(json.dumps(result,default=str))
'''
    try:
        result = subprocess.run(['docker','compose','exec','-T','app','python','-c',code],
                                text=True,capture_output=True,cwd=ROOT,timeout=40,check=True)
        return json.loads(result.stdout)
    except (OSError, subprocess.SubprocessError, ValueError):
        return {}


def services():
    try:
        result = subprocess.run(["docker", "compose", "ps", "--all", "--format", "json"],
                                text=True, capture_output=True, cwd=ROOT, timeout=10, check=True)
        return [{k: row.get(k) for k in ("Service", "State", "Health", "Status")}
                for row in (json.loads(line) for line in result.stdout.splitlines() if line.strip())]
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def configured_providers():
    text = (ROOT / "backend" / "config" / "providers.yaml").read_text(encoding="utf-8").split("\nrouting:", 1)[0]
    return re.findall(r"^  ([a-zA-Z0-9_]+):\s*$", text, re.MULTILINE)


def provider_budgets():
    text = (ROOT / "backend" / "config" / "providers.yaml").read_text(encoding="utf-8").split("\nrouting:", 1)[0]
    matches = re.split(r"(?m)^  ([a-zA-Z0-9_]+):\s*$", text)
    budgets = {}
    for index in range(1, len(matches), 2):
        found = re.search(r"(?m)^      daily_calls:\s*(\d+)\s*$", matches[index + 1])
        if found:
            budgets[matches[index]] = int(found.group(1))
    return budgets


def provider_limits():
    """Read configured limits without requiring third-party dashboard dependencies."""
    text = (ROOT / 'backend' / 'config' / 'providers.yaml').read_text(encoding='utf-8').split('\nrouting:', 1)[0]
    matches = re.split(r'(?m)^  ([a-zA-Z0-9_]+):\s*$', text)
    limits = {}
    for index in range(1, len(matches), 2):
        block = matches[index + 1]
        daily = re.search(r'(?m)^      daily_calls:\s*(\d+)\s*$', block)
        rpm = re.search(r'(?m)^      requests_per_min:\s*([\d.]+)\s*$', block)
        slots = re.search(r'(?m)^      ws_symbols:\s*(\d+)\s*$', block)
        limits[matches[index]] = {
            'daily_calls': int(daily.group(1)) if daily else None,
            'background_cap': int(int(daily.group(1)) * 0.4) if daily else None,
            'requests_per_min': float(rpm.group(1)) if rpm else None,
            'ws_slots': int(slots.group(1)) if slots else None,
        }
    return limits


def local_disk():
    try:
        usage = shutil.disk_usage(ROOT / "data" / "parquet")
        return {"total": usage.total, "free": usage.free, "used": usage.used}
    except OSError:
        return None


def temporary_feed_test():
    """Read a temporary collector's own log; it is not an ATS scheduled job."""
    candidates = sorted((ROOT / 'data' / 'parquet').glob('_feed_test_*/activity.jsonl'))
    if not candidates:
        return None
    try:
        events = [json.loads(line) for line in candidates[-1].read_text(encoding='utf-8').splitlines() if line.strip()]
        polls = {}
        for event in events:
            if event.get('event') in ('sip_poll', 'sip_poll_error'):
                polls[event.get('ticker')] = event
        return {'name': candidates[-1].parent.name, 'polls': list(polls.values()),
                'finished': any(event.get('event') in ('finished', 'fatal') for event in events)}
    except (OSError, ValueError):
        return None


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        expected = f'127.0.0.1:{self.server.server_port}'
        if self.headers.get('Host') != expected or self.headers.get('Origin') != 'http://' + expected:
            return self.send(403, 'application/json', b'{"error":"Invalid request origin."}')
        if self.path not in ('/api/discovery/preview','/api/discovery/add'):
            return self.send(404, 'application/json', b'{"error":"Not found."}')
        try:
            length=int(self.headers.get('Content-Length','0'))
            if length <= 0 or length > 4096:
                raise ValueError('Invalid request')
            payload=json.loads(self.rfile.read(length))
            if self.path == '/api/discovery/preview':
                asset=next((a for a in discovery_catalog() if a['id']==payload.get('asset_id')),None)
                if not asset:
                    raise ValueError('Asset is no longer in the catalog. Search again.')
                preview=discovery_call('preview',{'asset':asset})
                token=secrets.token_urlsafe(24)
                with catalog_lock:
                    previews.clear()
                    previews[token]={'preview':preview,'at':time.monotonic()}
                result={'preview':preview,'token':token}
            else:
                token=payload.get('token')
                with catalog_lock:
                    ticket=previews.pop(token,None)
                if not ticket or time.monotonic()-ticket['at']>600:
                    raise ValueError('Review expired. Select the instrument again.')
                result=discovery_call('add',{'preview':ticket['preview']})
            return self.send(200,'application/json',json.dumps(result).encode())
        except (ValueError,RuntimeError,OSError,subprocess.SubprocessError) as exc:
            return self.send(400,'application/json',json.dumps({'error':str(exc)}).encode())

    def do_DELETE(self):
        expected = f'127.0.0.1:{self.server.server_port}'
        if self.headers.get('Host') != expected or self.headers.get('Origin') != 'http://' + expected:
            return self.send(403, 'application/json', b'{"error":"Invalid request origin."}')
        match = re.fullmatch(r'/api/instruments/([0-9A-HJKMNP-TV-Z]{26})', self.path)
        if not match:
            return self.send(400, 'application/json', b'{"error":"Invalid instrument ID."}')
        status, message = delete_empty_instrument(match.group(1))
        return self.send(status, 'application/json', json.dumps({'message': message} if status == 200 else {'error': message}).encode())

    def do_GET(self):
        parsed=urlsplit(self.path)
        if parsed.path == '/api/quality-detail':
            expected=f'127.0.0.1:{self.server.server_port}'
            if self.headers.get('Host') != expected or self.headers.get('X-ATS-Local') != '1':
                return self.send(403,'application/json',b'{"error":"Invalid request origin."}')
            try:
                params=parse_qs(parsed.query)
                values={key:params.get(key,[''])[0] for key in ('id','timeframe','feed','provider','adjustment','page','kind')}
                if (not re.fullmatch(r'[0-9A-HJKMNP-TV-Z]{26}',values['id'])
                        or not all(re.fullmatch(r'[A-Za-z0-9_\-]{1,40}',values[key]) for key in ('timeframe','feed','provider','adjustment'))
                        or not re.fullmatch(r'\d{1,7}',values['page'])
                        or values['kind'] not in ('quality','gap')):
                    raise ValueError('Invalid quality-detail request')
                data=discovery_call('quality_detail',values)
                return self.send(200,'application/json',json.dumps(data).encode())
            except (ValueError,RuntimeError,OSError,subprocess.SubprocessError) as exc:
                return self.send(503,'application/json',json.dumps({'error':str(exc)}).encode())
        if parsed.path == '/api/discovery/search':
            expected=f'127.0.0.1:{self.server.server_port}'
            if self.headers.get('Host') != expected or self.headers.get('X-ATS-Local') != '1':
                return self.send(403,'application/json',b'{"error":"Invalid request origin."}')
            try:
                q=parse_qs(parsed.query).get('q',[''])[0].strip().lower()
                if len(q)<2 or len(q)>40:
                    return self.send(200,'application/json',b'{"assets":[]}')
                assets=discovery_catalog()
                matches=[a for a in assets if q in (a.get('symbol') or '').lower() or q in (a.get('name') or '').lower()]
                matches.sort(key=lambda a:(not a['symbol'].lower().startswith(q),a['symbol']))
                return self.send(200,'application/json',json.dumps({'assets':matches[:50]}).encode())
            except (OSError,RuntimeError,subprocess.SubprocessError) as exc:
                return self.send(503,'application/json',json.dumps({'error':str(exc)}).encode())
        if parsed.path == '/api/chart/instruments':
            try:
                return self.send(200, 'application/json', json.dumps({'instruments': query(CHART_INSTRUMENTS_SQL)}).encode())
            except (OSError, subprocess.SubprocessError, ValueError):
                return self.send(503, 'application/json', b'{"error":"Database unavailable or query failed."}')
        if parsed.path == '/api/news':
            try:
                return self.send(200, 'application/json', json.dumps({'news': query(NEWS_SQL)}).encode())
            except (OSError, subprocess.SubprocessError, ValueError):
                return self.send(503, 'application/json', b'{"error":"Database unavailable or query failed."}')
        if parsed.path == '/api/quarantine':
            try:
                return self.send(200, 'application/json', json.dumps({'quarantine': query(QUARANTINE_SQL)}).encode())
            except (OSError, subprocess.SubprocessError, ValueError):
                return self.send(503, 'application/json', b'{"error":"Database unavailable or query failed."}')
        if parsed.path == '/api/failed-jobs':
            try:
                return self.send(200, 'application/json', json.dumps({'jobs': query(FAILED_JOBS_SQL)}).encode())
            except (OSError, subprocess.SubprocessError, ValueError):
                return self.send(503, 'application/json', b'{"error":"Database unavailable or query failed."}')
        if parsed.path == '/api/chart/bars':
            expected = f'127.0.0.1:{self.server.server_port}'
            if self.headers.get('Host') != expected or self.headers.get('X-ATS-Local') != '1':
                return self.send(403, 'application/json', b'{"error":"Invalid request origin."}')
            try:
                params = parse_qs(parsed.query)
                values = {key: params.get(key, [''])[0] for key in ('id', 'timeframe', 'from', 'to')}
                if not re.fullmatch(r'[0-9A-HJKMNP-TV-Z]{26}', values['id']) or values['timeframe'] not in ('1m', '1d'):
                    raise ValueError('Invalid chart request')
                datetime.fromisoformat(values['from']); datetime.fromisoformat(values['to'])
                return self.send(200, 'application/json', json.dumps(discovery_call('chart_bars', values)).encode())
            except (ValueError, RuntimeError, OSError, subprocess.SubprocessError) as exc:
                return self.send(400, 'application/json', json.dumps({'error': str(exc)}).encode())
        if self.path == "/":
            return self.send(200, "text/html; charset=utf-8", PAGE.read_bytes())
        if self.path == "/app.js":
            return self.send(200, "text/javascript; charset=utf-8", PAGE.with_name("app.js").read_bytes())
        if self.path == "/chart.js":
            return self.send(200, "text/javascript; charset=utf-8", PAGE.with_name("chart.js").read_bytes())
        if self.path == "/news.js":
            return self.send(200, "text/javascript; charset=utf-8", PAGE.with_name("news.js").read_bytes())
        if self.path == "/vendor/lightweight-charts.js":
            return self.send(200, "text/javascript; charset=utf-8", (PAGE.parent / "vendor" / "lightweight-charts.js").read_bytes())
        if self.path in ("/api/instruments", "/api/health", "/api/bars", "/api/latest-market"):
            try:
                if self.path == "/api/instruments":
                    data = {"instruments": query(SQL), "bars": query(BARS_SQL),
                            "prices": latest_bar_prices(), "deletion": deletion_blockers()}
                elif self.path == "/api/bars":
                    data = {"bars": query(BARS_SQL)}
                elif self.path == "/api/latest-market":
                    data = discovery_call('latest_market', {})
                else:
                    data = query(HEALTH_SQL)
                    data["services"] = services()
                    data["configured_providers"] = configured_providers()
                    try:
                        data["scheduled_universe"] = query("""BEGIN READ ONLY; SELECT coalesce(jsonb_agg(i.instrument_id),'[]'::jsonb) FROM instruments i LEFT JOIN instrument_identity_alias a ON a.alias_id=i.instrument_id WHERE a.alias_id IS NULL AND i.record->>'status'='ACTIVE' AND EXISTS (SELECT 1 FROM instrument_provider_mapping m WHERE m.instrument_id=i.instrument_id AND m.provider_id='alpaca' AND m.identifier_type='ASSET_ID'); COMMIT;""")
                    except (ValueError, OSError, subprocess.SubprocessError):
                        data["scheduled_universe"] = None
                    data["budgets"] = provider_budgets()
                    data["limits"] = provider_limits()
                    configured = re.search(r'(?m)^consumer_daily_vendor_calls:\s*(\d+)\s*$', (ROOT / 'backend' / 'config' / 'providers.yaml').read_text(encoding='utf-8'))
                    data["system_consumer_limit"] = int(configured.group(1)) if configured else 1000
                    data["local_disk"] = local_disk()
                    data["temporary_feed_test"] = temporary_feed_test()
                    try:
                        data["market_session"] = discovery_call('market', {})
                    except (ValueError, RuntimeError, OSError, subprocess.SubprocessError):
                        data["market_session"] = None
                    try:
                        data["next_scheduled_runs"] = discovery_call('next_scheduled_runs', {})
                    except (ValueError, RuntimeError, OSError, subprocess.SubprocessError):
                        data["next_scheduled_runs"] = None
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
