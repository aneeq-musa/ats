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
    with connect() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(198501)")
        conn.execute(Path(__file__).with_name("schema.sql").read_text())
