from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

import psycopg
import pytest

from atsdata.stores.postgres.db import connect, migrate
from atsdata.stores.postgres.queue import PostgresQueue

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def database():
    migrate()
    with connect() as c:
        c.execute("TRUNCATE jobs, data_coverage CASCADE")


def test_two_workers_never_claim_same_job():
    q = PostgresQueue()
    ids = {q.enqueue("test", 1, f"job-{i}", {}) for i in range(30)}

    def drain(worker):
        claimed = []
        while row := q.claim(worker, [1]):
            claimed.append(row["id"])
            q.finish(row["id"])
        return claimed

    with ThreadPoolExecutor(2) as pool:
        groups = list(pool.map(drain, ["one", "two"]))
    assert set(groups[0]).isdisjoint(groups[1])
    assert set(groups[0] + groups[1]) == ids


def test_btree_gist_rejects_overlap_and_accepts_adjacent():
    sql = """INSERT INTO data_coverage(instrument_id,dataset,feed,covered,status,provider_id,row_count,fetched_at)
      VALUES('a','bars','SIP',tstzrange(%s,%s,'[)'),'COMPLETE','test',1,now())"""

    def insert(a, b):
        with connect() as c:
            c.execute(sql, (datetime(2024, 1, a, tzinfo=UTC), datetime(2024, 1, b, tzinfo=UTC)))

    insert(1, 3)
    with pytest.raises(psycopg.errors.ExclusionViolation):
        insert(2, 4)
    insert(3, 4)
