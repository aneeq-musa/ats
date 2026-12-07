-- DuckDB init for browsing ATS data. Used by backend/scripts/explore.sh from the repository root.
-- Postgres tables appear under the `ats` catalog (read-only);
-- Parquet bars appear as the views `bars` and `bar_index`.
INSTALL postgres;
LOAD postgres;
ATTACH 'postgresql://ats:ats_local@127.0.0.1:5433/ats' AS ats (TYPE postgres, READ_ONLY);

CREATE OR REPLACE VIEW bars AS
  SELECT * FROM read_parquet('data/parquet/bars/**/*.parquet', hive_partitioning = true);
CREATE OR REPLACE VIEW bar_index AS SELECT * FROM ats.public.bar_files;
