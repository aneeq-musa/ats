"""Read-only inventory of instrument references before an identity migration.

Run from any directory: python scripts/audit_instrument_identity.py AAPL
Uses the existing Compose Postgres service; never downloads market data.
"""

import argparse
import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TICKER = re.compile(r"[A-Z][A-Z0-9.\-]{0,9}\Z")
SQL = """
BEGIN READ ONLY;
SET LOCAL statement_timeout = '30s';
WITH selected AS (
 SELECT instrument_id, ticker, name, record->>'source' AS identity_source,
        record->>'issuer_id' AS issuer_id, record->>'cik' AS cik,
        record->>'primary_exchange' AS exchange
 FROM instruments WHERE upper(ticker) = :'ticker'
)
SELECT coalesce(jsonb_agg(jsonb_build_object(
 'instrument', to_jsonb(i),
 'identifiers', (SELECT coalesce(jsonb_agg(to_jsonb(x) - 'instrument_id'), '[]')
                 FROM instrument_identifier x WHERE x.instrument_id=i.instrument_id),
 'coverage', (SELECT coalesce(jsonb_agg(to_jsonb(c)), '[]') FROM (
   SELECT dataset,timeframe,feed,provider_id,status,count(*) AS intervals,sum(row_count) AS reported_rows
   FROM data_coverage WHERE instrument_id=i.instrument_id GROUP BY 1,2,3,4,5) c),
 'files', (SELECT coalesce(jsonb_agg(to_jsonb(f)), '[]') FROM (
   SELECT timeframe,feed,count(*) AS active_files,sum(row_count) AS file_rows,
          min(min_ts) AS first_timestamp,max(max_ts) AS last_timestamp
   FROM bar_files WHERE instrument_id=i.instrument_id AND superseded_by IS NULL GROUP BY 1,2) f),
 'content', (SELECT coalesce(jsonb_agg(to_jsonb(r)), '[]') FROM (
   SELECT dataset,provider_id,count(*) AS stored_rows FROM records
   WHERE instrument_id=i.instrument_id GROUP BY 1,2) r),
 'references', jsonb_build_object(
   'jobs', (SELECT count(*) FROM jobs j WHERE j.payload->>'instrument'=i.instrument_id),
   'subscriptions', (SELECT count(*) FROM live_subscriptions s WHERE s.instrument_id=i.instrument_id),
   'live_quotes', (SELECT count(*) FROM live_quotes q WHERE q.instrument_id=i.instrument_id),
   'tick_windows', (SELECT count(*) FROM tick_windows t WHERE t.instrument_id=i.instrument_id),
   'quarantine', (SELECT count(*) FROM quarantine q WHERE q.instrument_id=i.instrument_id),
   'dataset_fetches', (SELECT count(*) FROM dataset_fetches d WHERE d.instrument_id=i.instrument_id),
   'bar_revisions', (SELECT count(*) FROM bar_revisions b WHERE b.instrument_id=i.instrument_id),
   'reconciliation_metrics', (SELECT count(*) FROM reconciliation_metrics r WHERE r.instrument_id=i.instrument_id)
 )
) ORDER BY i.instrument_id), '[]'::jsonb) FROM selected i;
COMMIT;
"""


def audit(ticker):
    ticker = ticker.strip().upper()
    if not TICKER.fullmatch(ticker):
        raise ValueError("Enter a ticker of up to 10 letters, digits, dots or hyphens.")
    result = subprocess.run(
        ["docker", "compose", "exec", "-T", "postgres", "psql", "-X", "-q", "-A", "-t",
         "-v", "ON_ERROR_STOP=1", "-v", "ticker=" + ticker, "-U", "ats", "-d", "ats"],
        input=SQL, text=True, capture_output=True, check=True, timeout=40, cwd=ROOT,
    )
    return json.loads(result.stdout)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ticker")
    args = parser.parse_args()
    try:
        print(json.dumps({"ticker": args.ticker.upper(), "records": audit(args.ticker)}, indent=2))
    except (ValueError, OSError, subprocess.SubprocessError):
        parser.exit(1, "Unable to audit: invalid ticker or local ATS database unavailable.\n")


if __name__ == "__main__":
    main()
