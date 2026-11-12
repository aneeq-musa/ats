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
                    "SELECT payload,revision,available_at FROM records WHERE instrument_id=%s AND dataset=%s AND provider_id=%s AND natural_key=%s ORDER BY revision DESC LIMIT 1",
                    (instrument_id, dataset, provider, natural),
                ).fetchone()
                if latest:

                    def comparable(r):
                        return {
                            k: v for k, v in r.items() if k not in ("computed_at", "available_at")
                        }

                    if comparable(latest["payload"]) == comparable(row):
                        continue
                    available = datetime.fromisoformat(row["available_at"].replace("Z", "+00:00"))
                    if (
                        dataset in ("news", "sentiment", "corp_actions")
                        and available <= latest["available_at"]
                    ):
                        row = dict(row, available_at=datetime.now(UTC).isoformat())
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

    def summary(self, sid):
        with connect() as c:
            return c.execute(
                "SELECT dataset,provider_id,count(*) AS rows,min(event_time) AS first,max(event_time) AS last,max(ingested_at) AS fetched_at FROM records WHERE instrument_id=%s GROUP BY dataset,provider_id",
                (sid,),
            ).fetchall()

    def quarantine(self, dataset, sid, provider, payload, reason):
        with connect() as c:
            c.execute(
                "INSERT INTO quarantine(dataset,instrument_id,provider_id,payload,reason) VALUES(%s,%s,%s,%s,%s)",
                (dataset, sid, provider, Jsonb(payload), reason),
            )

    def mark_fetch(self, sid, dataset, start, end, providers, row_count, status="COMPLETE"):
        with connect() as c:
            c.execute(
                """INSERT INTO dataset_fetches(instrument_id,dataset,start_at,end_at,provider_ids,expires_at,status,row_count)
              VALUES(%s,%s,%s,%s,%s,now()+interval '1 hour',%s,%s) ON CONFLICT(instrument_id,dataset,start_at,end_at)
              DO UPDATE SET fetched_at=now(),expires_at=excluded.expires_at,status=excluded.status,row_count=excluded.row_count,
              provider_ids=excluded.provider_ids""",
                (sid, dataset, start, end, providers, status, row_count),
            )

    def fetch_status(self, sid, dataset, start=None, end=None):
        with connect() as c:
            return c.execute(
                """SELECT * FROM dataset_fetches WHERE instrument_id=%s AND dataset=%s AND expires_at>now()
              AND (%s::timestamptz IS NULL OR start_at<=%s::timestamptz)
              AND (%s::timestamptz IS NULL OR end_at>=%s::timestamptz) ORDER BY fetched_at DESC LIMIT 1""",
                (sid, dataset, start, start, end, end),
            ).fetchone()
