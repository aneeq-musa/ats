import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import yaml

from atsdata.runtime import create_service
from atsdata.stores.postgres.db import connect


def tick(service, now):
    universe = yaml.safe_load(Path("config/universe.yaml").read_text())["symbols"]
    hour = now.replace(minute=0, second=0, microsecond=0)
    day = now.replace(hour=0, minute=0, second=0, microsecond=0)
    slots = [
        ("news", hour, "refresh_news"),
        ("daily", day, "refresh_daily"),
        ("reference", day, "refresh_reference"),
    ]
    closed = [
        session
        for session in service.calendar.sessions((now - timedelta(days=14)).date(), now.date())
        if session.end + timedelta(minutes=20) <= now
    ]
    if closed:
        slots.append(("close", closed[-1].end, "refresh_daily"))
    for name, slot, kind in slots:
        with connect() as c:
            c.execute("SELECT pg_advisory_xact_lock(198505)")
            if c.execute(
                "SELECT 1 FROM scheduled_runs WHERE name=%s AND scheduled_for=%s", (name, slot)
            ).fetchone():
                continue
            job = service.queue.enqueue(
                kind, 3, f"schedule:{name}:{slot.isoformat()}", {"symbols": universe}
            )
            c.execute("INSERT INTO scheduled_runs VALUES(%s,%s,%s)", (name, slot, job))


def run_scheduler(_unused=None):
    service = create_service(3)
    with connect() as owner:
        if not owner.execute("SELECT pg_try_advisory_lock(198506) AS owns").fetchone()["owns"]:
            return
        while True:
            tick(service, datetime.now(UTC))
            time.sleep(30)
