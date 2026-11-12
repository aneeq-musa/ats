import hashlib
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pyarrow as pa
import pyarrow.parquet as pq

from atsdata.domain.models import CoverageKey, TimeRange
from atsdata.stores.postgres.db import connect
from atsdata.stores.postgres.ledger import Ledger


class TickCache:
    def __init__(self, root, ttl_days=30, max_gb=1):
        self.root = Path(root) / "ticks"
        self.root.mkdir(parents=True, exist_ok=True)
        self.ttl_days = ttl_days
        self.max_bytes = max_gb * 1024**3

    def key(self, sid, kind, start, end, limit, token):
        return hashlib.sha256(
            json.dumps([sid, kind, start.isoformat(), end.isoformat(), limit, token]).encode()
        ).hexdigest()

    def get(self, key):
        self.evict()
        with connect() as c:
            row = c.execute(
                "UPDATE tick_windows SET last_access=now() WHERE cache_key=%s AND expires_at>now() RETURNING *",
                (key,),
            ).fetchone()
        if row and Path(row["path"]).exists():
            data = [json.loads(x["payload"]) for x in pq.read_table(row["path"]).to_pylist()]
            return data, row["next_token"], row["fetched_at"]
        return None

    def put(self, key, sid, kind, start, end, rows, next_token):
        now = datetime.now(UTC)
        path = self.root / (uuid4().hex + ".parquet")
        tmp = path.with_suffix(".tmp")
        pq.write_table(
            pa.table({"payload": pa.array([json.dumps(r) for r in rows], type=pa.string())}),
            tmp,
            compression="zstd",
        )
        tmp.replace(path)
        dataset = "ticks_" + kind
        with connect() as c:
            c.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))", (sid + dataset,))
            c.execute(
                """INSERT INTO tick_windows(cache_key,instrument_id,dataset,start_at,end_at,path,fetched_at,expires_at,next_token,byte_size)
             VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT(cache_key) DO UPDATE SET
             path=excluded.path,fetched_at=excluded.fetched_at,expires_at=excluded.expires_at,next_token=excluded.next_token,byte_size=excluded.byte_size""",
                (
                    key,
                    sid,
                    dataset,
                    start,
                    end,
                    str(path),
                    now,
                    now + timedelta(days=self.ttl_days),
                    next_token,
                    path.stat().st_size,
                ),
            )
            Ledger.record(
                c,
                CoverageKey(instrument_id=sid, dataset=dataset, feed="SIP"),
                TimeRange(start=start, end=end),
                "PARTIAL" if next_token else "COMPLETE",
                "alpaca",
                len(rows),
                now,
                volatile_until=now + timedelta(days=self.ttl_days),
            )
        self.evict()
        return now

    def evict(self):
        remove = []
        with connect() as c:
            c.execute("SELECT pg_advisory_xact_lock(198504)")
            rows = c.execute("SELECT * FROM tick_windows ORDER BY last_access DESC").fetchall()
            total = 0
            for r in rows:
                total += r["byte_size"]
                if r["expires_at"] < datetime.now(UTC) or total > self.max_bytes:
                    remove.append(r)
                    c.execute("DELETE FROM tick_windows WHERE cache_key=%s", (r["cache_key"],))
                    c.execute(
                        "DELETE FROM data_coverage WHERE instrument_id=%s AND dataset=%s AND covered && tstzrange(%s,%s,'[)')",
                        (r["instrument_id"], r["dataset"], r["start_at"], r["end_at"]),
                    )
        for r in remove:
            Path(r["path"]).unlink(missing_ok=True)
