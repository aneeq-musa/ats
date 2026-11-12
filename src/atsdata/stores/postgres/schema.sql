CREATE EXTENSION IF NOT EXISTS btree_gist;
CREATE TABLE IF NOT EXISTS instruments (
 instrument_id text PRIMARY KEY, ticker text NOT NULL, name text NOT NULL,
 record jsonb NOT NULL, updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS instrument_identifier (
 instrument_id text REFERENCES instruments, id_type text NOT NULL, id_value text NOT NULL,
 valid_from date, valid_to date, source text NOT NULL,
 UNIQUE NULLS NOT DISTINCT (instrument_id,id_type,id_value,valid_from)
);
CREATE INDEX IF NOT EXISTS identifier_lookup ON instrument_identifier(id_value);
CREATE TABLE IF NOT EXISTS data_coverage (
 id bigserial PRIMARY KEY, instrument_id text NOT NULL, dataset text NOT NULL,
 timeframe text NOT NULL DEFAULT '', adjustment text NOT NULL DEFAULT 'RAW',
 feed text NOT NULL DEFAULT 'UNKNOWN', covered tstzrange NOT NULL,
 status text NOT NULL, provider_id text NOT NULL, row_count integer NOT NULL,
 fetched_at timestamptz NOT NULL, volatile_until timestamptz, revision integer NOT NULL DEFAULT 1,
 note text, empty_reason text, quality_grade text NOT NULL DEFAULT 'UNVERIFIED',
 verified_by text[], verified_at timestamptz, max_deviation jsonb,
 CHECK (lower_inc(covered) AND NOT upper_inc(covered) AND NOT isempty(covered)),
 EXCLUDE USING gist (instrument_id WITH =, dataset WITH =, timeframe WITH =,
                     adjustment WITH =, feed WITH =, covered WITH &&)
);
CREATE TABLE IF NOT EXISTS jobs (
 id bigserial PRIMARY KEY, kind text NOT NULL, priority smallint NOT NULL CHECK(priority BETWEEN 0 AND 3),
 dedupe_key text, payload jsonb NOT NULL, state text NOT NULL DEFAULT 'QUEUED',
 attempts integer NOT NULL DEFAULT 0, max_attempts integer NOT NULL DEFAULT 5,
 run_after timestamptz NOT NULL DEFAULT now(), locked_by text, locked_at timestamptz,
 progress jsonb, error text, created_at timestamptz DEFAULT now(), updated_at timestamptz DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS jobs_singleflight ON jobs(dedupe_key) WHERE state IN ('QUEUED','RUNNING');
CREATE INDEX IF NOT EXISTS jobs_claim ON jobs(state,priority,run_after);
CREATE TABLE IF NOT EXISTS bar_files (
 file_id text PRIMARY KEY, instrument_id text NOT NULL, timeframe text NOT NULL,
 feed text NOT NULL, kind text NOT NULL, year integer NOT NULL, path text NOT NULL,
 row_count integer NOT NULL, min_ts timestamptz NOT NULL, max_ts timestamptz NOT NULL,
 checksum text NOT NULL, created_at timestamptz NOT NULL DEFAULT now(), superseded_by text
);
CREATE TABLE IF NOT EXISTS records (
 id bigserial PRIMARY KEY, instrument_id text NOT NULL, dataset text NOT NULL,
 natural_key text NOT NULL, event_time timestamptz NOT NULL,
 available_at timestamptz NOT NULL, ingested_at timestamptz NOT NULL DEFAULT now(),
 provider_id text NOT NULL, revision integer NOT NULL DEFAULT 1, payload jsonb NOT NULL,
 UNIQUE(instrument_id,dataset,natural_key,provider_id,revision)
);
CREATE INDEX IF NOT EXISTS records_pit ON records(instrument_id,dataset,available_at);
CREATE TABLE IF NOT EXISTS quarantine (
 id bigserial PRIMARY KEY, dataset text NOT NULL, instrument_id text NOT NULL,
 payload jsonb NOT NULL, reason text NOT NULL, provider_id text NOT NULL,
 created_at timestamptz DEFAULT now(), resolution text
);
CREATE TABLE IF NOT EXISTS provider_usage (
 provider_id text NOT NULL, day date NOT NULL DEFAULT current_date,
 calls integer NOT NULL DEFAULT 0, bytes bigint NOT NULL DEFAULT 0, cost numeric NOT NULL DEFAULT 0,
 PRIMARY KEY(provider_id,day)
);
CREATE TABLE IF NOT EXISTS provider_control (
 provider_id text PRIMARY KEY, next_call timestamptz NOT NULL DEFAULT now(),
 failures integer NOT NULL DEFAULT 0, open_until timestamptz
);
CREATE TABLE IF NOT EXISTS scheduled_runs (
 name text NOT NULL, scheduled_for timestamptz NOT NULL, job_id bigint REFERENCES jobs,
 PRIMARY KEY(name,scheduled_for)
);
CREATE TABLE IF NOT EXISTS audit (
 id bigserial PRIMARY KEY, consumer text NOT NULL, request_id text NOT NULL,
 operation text NOT NULL, provider_id text, created_at timestamptz DEFAULT now()
);
CREATE TABLE IF NOT EXISTS live_subscriptions (
 consumer text NOT NULL, instrument_id text NOT NULL, symbol text NOT NULL,
 channel text NOT NULL, expires_at timestamptz NOT NULL, PRIMARY KEY(consumer,instrument_id,channel)
);
CREATE TABLE IF NOT EXISTS live_quotes (
 instrument_id text PRIMARY KEY, payload jsonb NOT NULL, updated_at timestamptz NOT NULL
);
