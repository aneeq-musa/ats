from psycopg.types.json import Jsonb

from atsdata.stores.postgres.db import connect


class PostgresQueue:
    def enqueue(self, kind: str, priority: int, dedupe_key: str, payload: dict) -> int:
        with connect() as conn:
            conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))", (dedupe_key,))
            existing = conn.execute(
                "SELECT id FROM jobs WHERE dedupe_key=%s AND state IN ('QUEUED','RUNNING')",
                (dedupe_key,),
            ).fetchone()
            if existing:
                return existing["id"]
            return conn.execute(
                "INSERT INTO jobs(kind,priority,dedupe_key,payload) VALUES(%s,%s,%s,%s) RETURNING id",
                (kind, priority, dedupe_key, Jsonb(payload)),
            ).fetchone()["id"]

    def claim(self, worker: str, priorities: list[int]) -> dict | None:
        with connect() as conn:
            return conn.execute(
                """UPDATE jobs SET state='RUNNING',locked_by=%s,locked_at=now(),
              attempts=attempts+1,updated_at=now() WHERE id=(
              SELECT id FROM jobs WHERE state='QUEUED' AND priority=ANY(%s) AND run_after<=now()
              ORDER BY priority,run_after,id FOR UPDATE SKIP LOCKED LIMIT 1) RETURNING *""",
                (worker, priorities),
            ).fetchone()

    def finish(self, job_id: int):
        with connect() as conn:
            conn.execute("UPDATE jobs SET state='DONE',updated_at=now() WHERE id=%s", (job_id,))

    def fail(self, job_id: int, code: str, delay: float = 2):
        with connect() as conn:
            conn.execute(
                """UPDATE jobs SET state=CASE WHEN attempts>=max_attempts THEN 'FAILED' ELSE 'QUEUED' END,
              error=%s,run_after=now()+%s*interval '1 second',updated_at=now() WHERE id=%s""",
                (code, delay, job_id),
            )

    def reap(self):
        with connect() as conn:
            conn.execute("""UPDATE jobs SET state='QUEUED',locked_by=NULL,locked_at=NULL
              WHERE state='RUNNING' AND locked_at<now()-interval '5 minutes'""")
