from datetime import UTC, datetime

from atsdata.domain.calculations import subtract
from atsdata.domain.models import CoverageKey, TimeRange
from atsdata.stores.postgres.db import connect


def key_values(key: CoverageKey):
    return (key.instrument_id, key.dataset, key.timeframe, key.adjustment, key.feed)


KEY_WHERE = "instrument_id=%s AND dataset=%s AND timeframe=%s AND adjustment=%s AND feed=%s"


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
    ):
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
                        """INSERT INTO data_coverage(instrument_id,dataset,timeframe,adjustment,feed,covered,status,provider_id,row_count,fetched_at,empty_reason,quality_grade,volatile_until)
                      VALUES(%s,%s,%s,%s,%s,tstzrange(%s,%s,'[)'),%s,%s,%s,%s,%s,%s,%s)""",
                        (
                            *key_values(key),
                            lo,
                            hi,
                            row["status"],
                            row["provider_id"],
                            row["row_count"],
                            row["fetched_at"],
                            row["empty_reason"],
                            row["quality_grade"],
                            row["volatile_until"],
                        ),
                    )
        c.execute(
            """INSERT INTO data_coverage(instrument_id,dataset,timeframe,adjustment,feed,covered,status,provider_id,row_count,fetched_at,empty_reason,quality_grade,volatile_until)
          VALUES(%s,%s,%s,%s,%s,tstzrange(%s,%s,'[)'),%s,%s,%s,%s,%s,'SINGLE_SOURCE',%s)""",
            (
                *key_values(key),
                window.start,
                window.end,
                status,
                provider,
                row_count,
                fetched_at or datetime.now(UTC),
                empty_reason,
                volatile_until,
            ),
        )
