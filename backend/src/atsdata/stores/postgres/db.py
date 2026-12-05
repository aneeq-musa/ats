import os
from pathlib import Path

import psycopg
from psycopg.rows import dict_row


def connect():
    return psycopg.connect(
        os.environ.get("DATABASE_URL", "postgresql://postgres:ats_local_test@127.0.0.1:55432/ats"),
        row_factory=dict_row,
    )


def migrate():
    # Imported here because the catalog module uses this module's connection.
    from atsdata.stores.postgres.indicators import sync_catalog, upgrade_schema

    with connect() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(198501)")
        catalog = conn.execute("SELECT to_regclass('chart_indicators') AS catalog").fetchone()
        conn.execute(Path(__file__).with_name("schema.sql").read_text())
        upgrade_schema(conn)
        sync_catalog(conn, catalog["catalog"] is not None)
