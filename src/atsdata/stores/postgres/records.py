from datetime import UTC, datetime

from psycopg.types.json import Jsonb

from atsdata.stores.postgres.db import connect


class Records:
    def save(self, instrument_id: str, dataset: str, provider: str, rows: list[dict]):
        with connect() as c:
            for row in rows:
                natural = str(row["natural_key"])
                c.execute(
                    "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
                    (f"{instrument_id}:{dataset}:{provider}:{natural}",),
                )
                latest = c.execute(
                    "SELECT payload,revision FROM records WHERE instrument_id=%s AND dataset=%s AND provider_id=%s AND natural_key=%s ORDER BY revision DESC LIMIT 1",
                    (instrument_id, dataset, provider, natural),
                ).fetchone()
                if latest and latest["payload"] == row:
                    continue
                revision = latest["revision"] + 1 if latest else 1
                c.execute(
                    """INSERT INTO records(instrument_id,dataset,natural_key,event_time,available_at,provider_id,revision,payload)
                  VALUES(%s,%s,%s,%s,%s,%s,%s,%s)""",
                    (
                        instrument_id,
                        dataset,
                        natural,
                        row["event_time"],
                        row["available_at"],
                        provider,
                        revision,
                        Jsonb(row),
                    ),
                )

    def read(self, instrument_id: str, dataset: str, as_of: datetime | None = None):
        with connect() as c:
            return c.execute(
                """SELECT DISTINCT ON (natural_key,provider_id) * FROM records
              WHERE instrument_id=%s AND dataset=%s AND available_at<=%s
              ORDER BY natural_key,provider_id,available_at DESC,revision DESC""",
                (instrument_id, dataset, as_of or datetime.now(UTC)),
            ).fetchall()
