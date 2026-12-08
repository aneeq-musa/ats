CREATE EXTENSION IF NOT EXISTS btree_gist;
CREATE TABLE IF NOT EXISTS instruments (
 instrument_id text PRIMARY KEY, ticker text, name text NOT NULL,
 record jsonb NOT NULL, updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS instrument_identifier (
 instrument_id text REFERENCES instruments, id_type text NOT NULL, id_value text NOT NULL,
 valid_from date, valid_to date, source text NOT NULL,
 UNIQUE NULLS NOT DISTINCT (instrument_id,id_type,id_value,valid_from)
);
CREATE INDEX IF NOT EXISTS identifier_lookup ON instrument_identifier(id_value);
-- Explicitly reviewed aliases preserve old IDs without moving their history.
CREATE TABLE IF NOT EXISTS instrument_identity_alias (
 alias_id text PRIMARY KEY REFERENCES instruments(instrument_id),
 canonical_id text NOT NULL REFERENCES instruments(instrument_id),
 evidence text NOT NULL,
 linked_at timestamptz NOT NULL DEFAULT now(),
 CHECK (alias_id <> canonical_id)
);
-- Provider symbols are distinct from both the canonical instrument and its data feeds.
-- Only verified mappings may be used to choose a provider-specific symbol.
CREATE TABLE IF NOT EXISTS instrument_provider_mapping (
 mapping_id bigserial PRIMARY KEY,
 instrument_id text NOT NULL REFERENCES instruments(instrument_id),
 provider_id text NOT NULL,
 identifier_type text NOT NULL,
 identifier_value text NOT NULL,
 valid_from date,
 valid_to date,
 verification_source text NOT NULL,
 verified_at timestamptz NOT NULL,
 CHECK (valid_from IS NULL OR valid_to IS NULL OR valid_from < valid_to),
 EXCLUDE USING gist (provider_id WITH =, identifier_type WITH =, identifier_value WITH =,
   daterange(valid_from, valid_to, '[)') WITH &&) WHERE (identifier_type = 'SYMBOL')
);
CREATE INDEX IF NOT EXISTS provider_mapping_instrument ON instrument_provider_mapping(instrument_id,provider_id);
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
                     adjustment WITH =, feed WITH =, provider_id WITH =, covered WITH &&)
);
-- Upgrade the historical exclusion constraint once, preserving every row.
DO $$
DECLARE old_constraint text;
BEGIN
 SELECT conname INTO old_constraint FROM pg_constraint
 WHERE conrelid='data_coverage'::regclass AND contype='x'
   AND pg_get_constraintdef(oid) NOT LIKE '%provider_id WITH =%';
 IF old_constraint IS NOT NULL THEN
   EXECUTE format('ALTER TABLE data_coverage DROP CONSTRAINT %I', old_constraint);
   ALTER TABLE data_coverage ADD CONSTRAINT data_coverage_provider_excl
     EXCLUDE USING gist (instrument_id WITH =, dataset WITH =, timeframe WITH =,
                        adjustment WITH =, feed WITH =, provider_id WITH =, covered WITH &&);
 END IF;
END $$;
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
CREATE TABLE IF NOT EXISTS stream_bars (
 instrument_id text NOT NULL, feed text NOT NULL, ts timestamptz NOT NULL,
 payload jsonb NOT NULL, received_at timestamptz NOT NULL,
 PRIMARY KEY(instrument_id,feed,ts)
);
CREATE TABLE IF NOT EXISTS stream_gateway_state (
 feed text PRIMARY KEY, connected boolean NOT NULL, updated_at timestamptz NOT NULL,
 last_event_at timestamptz, error_code text, subscriptions integer NOT NULL DEFAULT 0,
 dropped bigint NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS registry_repair_archive (
 id bigserial PRIMARY KEY, repair_id text NOT NULL, entity text NOT NULL,
 original jsonb NOT NULL, archived_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS sip_recovery_state (
 instrument_id text PRIMARY KEY, checked_through timestamptz NOT NULL,
 updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS tick_windows (
 cache_key text PRIMARY KEY, instrument_id text NOT NULL, dataset text NOT NULL,
 start_at timestamptz NOT NULL, end_at timestamptz NOT NULL, path text NOT NULL,
 fetched_at timestamptz NOT NULL, expires_at timestamptz NOT NULL,
 next_token text, byte_size bigint NOT NULL, last_access timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS consumer_usage (
 consumer text NOT NULL, minute timestamptz NOT NULL, calls integer NOT NULL DEFAULT 0,
 PRIMARY KEY(consumer,minute)
);
CREATE TABLE IF NOT EXISTS provider_lanes (
 provider_id text NOT NULL, lane integer NOT NULL, next_call timestamptz NOT NULL DEFAULT now(),
 PRIMARY KEY(provider_id,lane)
);
CREATE TABLE IF NOT EXISTS request_metrics (
 id bigserial PRIMARY KEY, operation text NOT NULL, latency_ms double precision NOT NULL,
 store_fraction double precision NOT NULL, vendor_calls integer NOT NULL,
 coverage_status text NOT NULL, request_id text, created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS reconciliation_metrics (
 id bigserial PRIMARY KEY, instrument_id text NOT NULL, feed text NOT NULL,
 max_close_bps double precision NOT NULL, compared integer NOT NULL, created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS quality_checks (
 instrument_id text NOT NULL, timeframe text NOT NULL, feed text NOT NULL,
 provider_id text NOT NULL, adjustment text NOT NULL,
 quality_total integer NOT NULL DEFAULT 0, gap_total integer NOT NULL DEFAULT 0,
 quality_items jsonb NOT NULL DEFAULT '[]', gap_items jsonb NOT NULL DEFAULT '[]',
 note text, last_coverage_id bigint NOT NULL DEFAULT 0, updated_at timestamptz NOT NULL DEFAULT now(),
 PRIMARY KEY(instrument_id,timeframe,feed,provider_id,adjustment)
);
ALTER TABLE quality_checks ADD COLUMN IF NOT EXISTS last_coverage_id bigint NOT NULL DEFAULT 0;
CREATE INDEX IF NOT EXISTS audit_consumer_calls ON audit(consumer,created_at) WHERE provider_id IS NOT NULL;

ALTER TABLE instruments ALTER COLUMN ticker DROP NOT NULL;
CREATE TABLE IF NOT EXISTS gateway_state (
 singleton boolean PRIMARY KEY DEFAULT true CHECK(singleton), connected boolean NOT NULL,
 updated_at timestamptz NOT NULL, reconnects bigint NOT NULL DEFAULT 0,
 messages bigint NOT NULL DEFAULT 0, last_event_at timestamptz, dropped bigint NOT NULL DEFAULT 0,
 error_code text
);
CREATE TABLE IF NOT EXISTS dataset_fetches (
 instrument_id text NOT NULL, dataset text NOT NULL, start_at timestamptz NOT NULL,
 end_at timestamptz NOT NULL, provider_ids text[] NOT NULL, fetched_at timestamptz NOT NULL DEFAULT now(),
 expires_at timestamptz NOT NULL, status text NOT NULL, row_count integer NOT NULL,
 PRIMARY KEY(instrument_id,dataset,start_at,end_at)
);
CREATE TABLE IF NOT EXISTS bar_revisions (
 instrument_id text NOT NULL, timeframe text NOT NULL, feed text NOT NULL,
 revision integer NOT NULL, PRIMARY KEY(instrument_id,timeframe,feed)
);

CREATE TABLE IF NOT EXISTS chart_indicators (
 id text PRIMARY KEY CHECK (id ~ '^[a-z0-9][a-z0-9_-]{0,99}$'),
 name text NOT NULL CHECK (length(btrim(name)) BETWEEN 1 AND 100),
 short_name text NOT NULL CHECK (length(btrim(short_name)) BETWEEN 1 AND 100),
 category text NOT NULL CHECK (length(btrim(category)) BETWEEN 1 AND 100),
 color text NOT NULL CHECK (color ~ '^#[0-9a-fA-F]{6}$'),
 formula text NOT NULL CHECK (length(btrim(formula)) BETWEEN 1 AND 20000),
 length integer CHECK (length BETWEEN 1 AND 1000),
 multiplier double precision CHECK (multiplier > 0 AND multiplier < 'Infinity'),
 parameters json NOT NULL DEFAULT '{}' CHECK (
  json_typeof(parameters) = 'object' AND octet_length(parameters::text) <= 16384
 ),
 inputs json NOT NULL DEFAULT '{}' CHECK (
  json_typeof(inputs) = 'object' AND octet_length(inputs::text) <= 32768
 ),
 bounds double precision[] NOT NULL DEFAULT '{}' CHECK (
  cardinality(bounds) = 0 OR (
   cardinality(bounds) = 2 AND bounds[1] IS NOT NULL AND bounds[2] IS NOT NULL
   AND bounds[1] > '-Infinity' AND bounds[2] < 'Infinity' AND bounds[1] < bounds[2]
  )
 ),
 default_visible boolean NOT NULL DEFAULT false,
 enabled boolean NOT NULL DEFAULT true,
 sort_order integer NOT NULL DEFAULT 100
);

-- What was last shipped for each built-in indicator; see stores/postgres/indicators.py.
CREATE TABLE IF NOT EXISTS chart_indicator_seeds (
 id text PRIMARY KEY, definition json NOT NULL
);
DROP TABLE IF EXISTS chart_indicator_migrations;
