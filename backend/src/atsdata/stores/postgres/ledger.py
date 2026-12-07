from datetime import UTC, datetime

import duckdb

from atsdata.domain.calculations import subtract
from atsdata.domain.models import CoverageKey, TimeRange
from atsdata.stores.postgres.db import connect


def key_values(key: CoverageKey):
    return (key.instrument_id, key.dataset, key.timeframe, key.adjustment, key.feed, key.provider_id)


KEY_WHERE = "instrument_id=%s AND dataset=%s AND timeframe=%s AND adjustment=%s AND feed=%s AND provider_id=%s"


class Ledger:
    def missing(self, key: CoverageKey, start: datetime, end: datetime):
        with connect() as c:
            rows = c.execute(
                f"""SELECT lower(covered) AS start,upper(covered) AS end FROM data_coverage
              WHERE {KEY_WHERE} AND status IN ('COMPLETE','EMPTY_CONFIRMED')
              AND (volatile_until IS NULL OR volatile_until>now())""",
                key_values(key),
            ).fetchall()
        return subtract(TimeRange(start=start, end=end), [TimeRange(**r) for r in rows])

    def summary(self, instrument_id: str):
        with connect() as c:
            return c.execute(
                "SELECT *,lower(covered) AS start,upper(covered) AS end FROM data_coverage WHERE instrument_id=%s ORDER BY lower(covered)",
                (instrument_id,),
            ).fetchall()

    @staticmethod
    def record(
        c,
        key,
        window,
        status,
        provider,
        row_count,
        fetched_at=None,
        empty_reason=None,
        volatile_until=None,
        revision=1,
    ):
        if key.provider_id != provider:
            raise ValueError("COVERAGE_PROVIDER_MISMATCH")
        # Serialized callers replace only intersecting coverage, preserving both outside fragments.
        old = c.execute(
            f"SELECT * FROM data_coverage WHERE {KEY_WHERE} AND covered && tstzrange(%s,%s,'[)') FOR UPDATE",
            (*key_values(key), window.start, window.end),
        ).fetchall()
        for row in old:
            c.execute("DELETE FROM data_coverage WHERE id=%s", (row["id"],))
            for lo, hi in [
                (row["covered"].lower, min(window.start, row["covered"].upper)),
                (max(window.end, row["covered"].lower), row["covered"].upper),
            ]:
                if lo < hi:
                    c.execute(
                        """INSERT INTO data_coverage(instrument_id,dataset,timeframe,adjustment,feed,provider_id,covered,status,row_count,fetched_at,empty_reason,quality_grade,volatile_until,revision,note)
                      VALUES(%s,%s,%s,%s,%s,%s,tstzrange(%s,%s,'[)'),%s,%s,%s,%s,%s,%s,%s,%s)""",
                        (
                            *key_values(key),
                            lo,
                            hi,
                            row["status"],
                            Ledger.count_rows(c, key, lo, hi)
                            if key.dataset == "bars"
                            else row["row_count"],
                            row["fetched_at"],
                            row["empty_reason"],
                            row["quality_grade"],
                            row["volatile_until"],
                            row["revision"],
                            row["note"],
                        ),
                    )
        c.execute(
            """INSERT INTO data_coverage(instrument_id,dataset,timeframe,adjustment,feed,provider_id,covered,status,row_count,fetched_at,empty_reason,quality_grade,volatile_until,revision)
          VALUES(%s,%s,%s,%s,%s,%s,tstzrange(%s,%s,'[)'),%s,%s,%s,%s,'SINGLE_SOURCE',%s,%s)""",
            (
                *key_values(key),
                window.start,
                window.end,
                status,
                row_count,
                fetched_at or datetime.now(UTC),
                empty_reason,
                volatile_until,
                revision,
            ),
        )

    def annotate(self, key, window, note):
        with connect() as c:
            c.execute(
                f"UPDATE data_coverage SET note=%s WHERE {KEY_WHERE} AND covered && tstzrange(%s,%s,'[)')",
                (note, *key_values(key), window.start, window.end),
            )

    @staticmethod
    def count_rows(c, key, start, end):
        paths = [
            r["path"]
            for r in c.execute(
                "SELECT path FROM bar_files WHERE instrument_id=%s AND timeframe=%s AND feed=%s AND superseded_by IS NULL AND min_ts<%s AND max_ts>=%s",
                (key.instrument_id, key.timeframe, key.feed, end, start),
            ).fetchall()
        ]
        if not paths:
            return 0
        with duckdb.connect() as query:
            result = query.execute(
                "SELECT count(DISTINCT ts) FROM read_parquet(?,hive_partitioning=false,union_by_name=true) WHERE ts>=? AND ts<? AND source=?",
                (paths, start, end, key.provider_id),
            ).fetchone()
            assert result is not None
            return result[0]
