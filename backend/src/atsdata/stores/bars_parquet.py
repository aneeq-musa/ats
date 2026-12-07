import hashlib
import os
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq
from psycopg.types.json import Jsonb

from atsdata.domain.calculations import validate_bar
from atsdata.domain.models import Bar, CoverageKey, TimeRange
from atsdata.stores.postgres.db import connect
from atsdata.stores.postgres.ledger import Ledger, key_values


class ParquetStore:
    def __init__(self, root: str):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def write(
        self,
        key: CoverageKey,
        window: TimeRange,
        rows: list[Bar],
        provider: str,
        empty_reason=None,
        volatile_until=None,
        status="COMPLETE",
        coverage_windows=None,
    ):
        if provider != key.provider_id:
            raise ValueError("BAR_PROVIDER_MISMATCH")
        good: list[Bar] = []
        bad: list[tuple[Bar, str]] = []
        seen = set()
        for b in rows:
            reason = validate_bar(b)
            if (
                b.feed.value != key.feed
                or b.instrument_id != key.instrument_id
                or b.timeframe != key.timeframe
                or b.source != provider
            ):
                reason = "CONTRACT_MISMATCH"
            if b.ts in seen:
                reason = "DUPLICATE_KEY"
            seen.add(b.ts)
            if reason:
                bad.append((b, reason))
            else:
                good.append(b)
        if bad:
            status = "PARTIAL"
        with connect() as c:
            c.execute(
                "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))", ("|".join(key_values(key)),)
            )
            for b, reason in bad:
                c.execute(
                    "INSERT INTO quarantine(dataset,instrument_id,payload,reason,provider_id) VALUES(%s,%s,%s,%s,%s)",
                    ("bars", key.instrument_id, Jsonb(b.model_dump(mode="json")), reason, provider),
                )
            revision = c.execute(
                "INSERT INTO bar_revisions(instrument_id,timeframe,feed,revision) VALUES(%s,%s,%s,1) ON CONFLICT(instrument_id,timeframe,feed) DO UPDATE SET revision=bar_revisions.revision+1 RETURNING revision AS n",
                (key.instrument_id, key.timeframe, key.feed),
            ).fetchone()["n"]
            now = datetime.now(UTC)
            for year in sorted({b.ts.year for b in good}):
                subset = [
                    b.model_copy(update={"revision": revision, "ingested_at": now})
                    for b in good
                    if b.ts.year == year
                ]
                file_id = uuid4().hex
                folder = (
                    self.root
                    / "bars"
                    / f"timeframe={key.timeframe}"
                    / f"instrument_id={key.instrument_id}"
                    / f"year={year}"
                )
                folder.mkdir(parents=True, exist_ok=True)
                path = folder / f"part-{file_id}.parquet"
                tmp = path.with_suffix(".parquet.tmp")
                records = []
                for b in subset:
                    record = b.model_dump()
                    record["feed"] = b.feed.value
                    records.append(record)
                table = pa.Table.from_pylist(records)
                pq.write_table(table, tmp, compression="zstd", row_group_size=100000)
                with tmp.open("rb") as stream:
                    os.fsync(stream.fileno())
                tmp.replace(path)
                checksum = hashlib.sha256(path.read_bytes()).hexdigest()
                c.execute(
                    """INSERT INTO bar_files(file_id,instrument_id,timeframe,feed,kind,year,path,row_count,min_ts,max_ts,checksum)
                  VALUES(%s,%s,%s,%s,'DELTA',%s,%s,%s,%s,%s,%s)""",
                    (
                        file_id,
                        key.instrument_id,
                        key.timeframe,
                        key.feed,
                        year,
                        str(path),
                        len(subset),
                        min(b.ts for b in subset),
                        max(b.ts for b in subset),
                        checksum,
                    ),
                )
            if coverage_windows is None:
                Ledger.record(
                    c, key, window,
                    "EMPTY_CONFIRMED" if empty_reason and status != "PARTIAL" else status,
                    provider, len(good), now, empty_reason, volatile_until, revision=revision,
                )
            else:
                for covered in coverage_windows:
                    count = sum(covered.start <= b.ts < covered.end for b in good)
                    Ledger.record(c, key, covered, 'COMPLETE' if count and not bad else 'PARTIAL',
                                  provider, count, now, None if count else 'UNEXPLAINED',
                                  volatile_until, revision=revision)
            if good and all(b.source_kind == "LIVE_AGG" for b in good):
                c.execute(
                    "UPDATE data_coverage SET quality_grade='UNVERIFIED' WHERE instrument_id=%s AND dataset='bars' AND timeframe=%s AND feed=%s AND provider_id=%s AND covered=tstzrange(%s,%s,'[)')",
                    (key.instrument_id, key.timeframe, key.feed, key.provider_id, window.start, window.end),
                )
        return len(good)

    def read(self, key: CoverageKey, start: datetime, end: datetime, as_of: datetime | None = None):
        with connect() as c:
            files = c.execute(
                """SELECT path FROM bar_files WHERE instrument_id=%s AND timeframe=%s AND feed=%s
              AND superseded_by IS NULL AND min_ts<%s AND max_ts>=%s""",
                (key.instrument_id, key.timeframe, key.feed, end, start),
            ).fetchall()
        if not files:
            return []
        paths = [r["path"] for r in files]
        with duckdb.connect() as d:
            result = d.execute(
                """SELECT * EXCLUDE(rank) FROM (
              SELECT *,row_number() OVER(PARTITION BY ts ORDER BY (source_kind='HISTORICAL') DESC,revision DESC,ingested_at DESC) AS rank
              FROM read_parquet(?,hive_partitioning=false,union_by_name=true)
              WHERE ts>=? AND ts<? AND ingested_at<=? AND source=?) WHERE rank=1 ORDER BY ts""",
                (paths, start, end, as_of or datetime.max.replace(tzinfo=UTC), key.provider_id),
            ).to_arrow_table()
        assert result is not None
        return [Bar.model_validate(r) for r in result.to_pylist()]

    def oldest_bars(self, instrument_id: str):
        with connect() as c:
            return c.execute(
                """SELECT timeframe,feed,min(min_ts) AS oldest_bar_at
                FROM bar_files WHERE instrument_id=%s AND superseded_by IS NULL
                GROUP BY timeframe,feed""",
                (instrument_id,),
            ).fetchall()

    def verify(self):
        with connect() as c:
            files = c.execute(
                "SELECT path,checksum FROM bar_files WHERE superseded_by IS NULL"
            ).fetchall()
        return [
            {
                "path": f["path"],
                "valid": Path(f["path"]).exists()
                and hashlib.sha256(Path(f["path"]).read_bytes()).hexdigest() == f["checksum"],
            }
            for f in files
        ]
