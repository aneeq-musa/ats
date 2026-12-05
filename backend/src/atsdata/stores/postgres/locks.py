from contextlib import contextmanager

from atsdata.stores.postgres.db import connect


@contextmanager
def singleflight(key: str):
    # Session lock survives nested store transactions, and is released on process death.
    with connect() as c:
        c.execute("SELECT pg_advisory_lock(hashtextextended(%s,17))", (key,))
        try:
            yield
        finally:
            c.execute("SELECT pg_advisory_unlock(hashtextextended(%s,17))", (key,))
