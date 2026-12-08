from datetime import datetime
from zoneinfo import ZoneInfo

from atsdata.stores.postgres.db import connect
from atsdata.workers import scheduler


def _et(y, m, d, h, mi):
    return datetime(y, m, d, h, mi, tzinfo=ZoneInfo("America/New_York"))


def _close_check_count(c):
    return c.execute("SELECT count(*) AS n FROM scheduled_runs WHERE name IN ('close','quality_check')").fetchone()["n"]


def test_eod_jobs_do_not_fire_before_830pm_et_on_a_session_day(service):
    with connect() as c:
        c.execute("DELETE FROM scheduled_runs")
    scheduler.tick(service, _et(2024, 1, 3, 16, 5).astimezone(ZoneInfo("UTC")))  # regular close, well before 8:30pm ET
    with connect() as c:
        assert _close_check_count(c) == 0


def test_eod_jobs_fire_at_830pm_et_on_a_session_day(service):
    with connect() as c:
        c.execute("DELETE FROM scheduled_runs")
    scheduler.tick(service, _et(2024, 1, 3, 20, 30).astimezone(ZoneInfo("UTC")))
    with connect() as c:
        assert _close_check_count(c) == 2


def test_eod_jobs_do_not_fire_on_a_non_session_day(service):
    with connect() as c:
        c.execute("DELETE FROM scheduled_runs")
    scheduler.tick(service, _et(2024, 1, 6, 20, 30).astimezone(ZoneInfo("UTC")))  # Saturday
    with connect() as c:
        assert _close_check_count(c) == 0
