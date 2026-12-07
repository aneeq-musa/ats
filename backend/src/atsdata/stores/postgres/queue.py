from psycopg.types.json import Jsonb

from atsdata.ports.context import request_context
from atsdata.stores.postgres.db import connect


class PostgresQueue:
    def enqueue(self, kind: str, priority: int, dedupe_key: str, payload: dict) -> int:
        context = request_context.get()
        if context:
            payload = dict(
                payload,
                _context={
                    k: context[k] for k in ("consumer", "request_id", "operation") if k in context
                },
            )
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
            conn.execute("UPDATE jobs SET state='DONE',error=NULL,locked_by=NULL,locked_at=NULL,updated_at=now() WHERE id=%s", (job_id,))

    def set_progress(self, job_id: int, progress: dict):
        with connect() as conn:
            conn.execute("UPDATE jobs SET progress=%s,updated_at=now() WHERE id=%s", (Jsonb(progress),job_id))

    def heartbeat(self, job_id: int, worker: str):
        with connect() as conn:
            conn.execute("UPDATE jobs SET locked_at=now() WHERE id=%s AND state='RUNNING' AND locked_by=%s", (job_id,worker))

    def fail(self, job_id: int, code: str, delay: float = 2, terminal: bool = False):
        with connect() as conn:
            conn.execute(
                """UPDATE jobs SET state=CASE WHEN %s OR attempts>=max_attempts THEN 'FAILED' ELSE 'QUEUED' END,
              error=%s,run_after=now()+%s*interval '1 second',updated_at=now() WHERE id=%s""",
                (terminal, code, delay, job_id),
            )

    def defer_quota(self, job_id: int):
        """Wait for the database accounting day to change without burning retries."""
        with connect() as conn:
            conn.execute("""UPDATE jobs SET state='QUEUED',error='QUOTA_EXHAUSTED',
              attempts=GREATEST(attempts-1,0),run_after=(current_date+1)::timestamptz,
              locked_by=NULL,locked_at=NULL,updated_at=now() WHERE id=%s""", (job_id,))

    def reap(self):
        with connect() as conn:
            conn.execute("""UPDATE jobs SET state='QUEUED',locked_by=NULL,locked_at=NULL
              WHERE state='RUNNING' AND locked_at<now()-interval '5 minutes'""")

    def status(self, job_id):
        with connect() as c:
            row = c.execute(
                "SELECT id,kind,priority,state,attempts,progress,error,created_at,updated_at FROM jobs WHERE id=%s",
                (job_id,),
            ).fetchone()
        return row

    def for_instrument(self, sid):
        with connect() as c:
            return c.execute(
                "SELECT id,kind,priority,state,progress,error FROM jobs WHERE payload->>'instrument'=%s ORDER BY id",
                (sid,),
            ).fetchall()
