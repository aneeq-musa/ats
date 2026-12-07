"""Explicit, narrowly scoped linking of duplicate empty identity records.

This does not move, delete, or rewrite market or content data. It is not an
automatic ticker-based reconciliation algorithm.
"""

from psycopg.types.json import Jsonb

from atsdata.stores.postgres.db import connect


def link_empty_sec_alias(canonical_id: str, alias_id: str, evidence: str):
    if not evidence.strip() or canonical_id == alias_id:
        raise ValueError("EXPLICIT_RECONCILIATION_EVIDENCE_REQUIRED")
    with connect() as c:
        # The migration is a short administrative transaction. Prevent a worker
        # adding an alias reference between the checks and the link.
        c.execute("""LOCK TABLE instruments,instrument_identifier,instrument_identity_alias,
          instrument_provider_mapping,data_coverage,bar_files,records,jobs,quarantine,
          live_subscriptions,live_quotes,stream_bars,sip_recovery_state,tick_windows,dataset_fetches,bar_revisions,
          reconciliation_metrics IN SHARE ROW EXCLUSIVE MODE""")
        rows = c.execute("SELECT instrument_id,ticker,record FROM instruments WHERE instrument_id=ANY(%s)",
                         ([canonical_id, alias_id],)).fetchall()
        found = {row["instrument_id"]: row for row in rows}
        if len(found) != 2:
            raise ValueError("INSTRUMENT_NOT_FOUND")
        canonical, alias = found[canonical_id], found[alias_id]
        old = canonical["record"]
        sec = alias["record"]
        if (sec.get("source") != "sec_edgar" or not sec.get("cik") or
                not canonical["ticker"] or canonical["ticker"] != alias["ticker"] or
                not old.get("primary_exchange") or
                old.get("primary_exchange") != sec.get("primary_exchange") or
                (old.get("cik") and old["cik"] != sec["cik"])):
            raise ValueError("IDENTITIES_REQUIRE_MANUAL_REVIEW")
        links = c.execute("""SELECT 1 FROM instrument_identity_alias
              WHERE alias_id=ANY(%s) OR canonical_id=%s LIMIT 1""",
                          ([canonical_id, alias_id], alias_id)).fetchone()
        if links:
            raise ValueError("EXISTING_ALIAS_REQUIRES_MANUAL_REVIEW")
        tables = ("data_coverage", "bar_files", "records", "quarantine", "live_subscriptions",
                  "live_quotes", "stream_bars", "sip_recovery_state", "tick_windows", "dataset_fetches", "bar_revisions",
                  "reconciliation_metrics", "instrument_provider_mapping")
        for table in tables:
            if c.execute(f"SELECT 1 FROM {table} WHERE instrument_id=%s LIMIT 1", (alias_id,)).fetchone():
                raise ValueError("ALIAS_HAS_DATA_REQUIRES_MIGRATION")
        if c.execute("SELECT 1 FROM jobs WHERE position(%s in payload::text)>0 LIMIT 1", (alias_id,)).fetchone():
            raise ValueError("ALIAS_HAS_JOBS_REQUIRES_MIGRATION")
        # CIK identifies the issuer, not a share class. This copy is only
        # performed as part of the explicit, reviewed link above.
        old["cik"] = sec["cik"]
        c.execute("UPDATE instruments SET record=%s,updated_at=now() WHERE instrument_id=%s",
                  (Jsonb(old), canonical_id))
        c.execute("INSERT INTO instrument_identity_alias(alias_id,canonical_id,evidence) VALUES(%s,%s,%s)",
                  (alias_id, canonical_id, evidence))
