import time
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo
from atsdata.runtime import create_service
from atsdata.stores.postgres.db import connect

EOD_HOUR_ET = 20  # equities/ETF EOD maintenance anchor, 8-9pm ET, after the overnight session's own close.
# Futures run on CME hours, not this equities calendar; give them their own anchor/slot when added, not this one.


def scheduled_instruments():
    """Use approved active instrument IDs, not an independently maintained ticker list."""
    with connect() as c:
        return [row['instrument_id'] for row in c.execute("""SELECT i.instrument_id
            FROM instruments i LEFT JOIN instrument_identity_alias a ON a.alias_id=i.instrument_id
            WHERE a.alias_id IS NULL AND i.record->>'status'='ACTIVE'
            AND EXISTS (SELECT 1 FROM instrument_provider_mapping m
                WHERE m.instrument_id=i.instrument_id AND m.provider_id='alpaca'
                AND m.identifier_type='ASSET_ID')
            ORDER BY i.instrument_id""").fetchall()]


def tick(service, now):
    universe = scheduled_instruments()
    hour = now.replace(minute=0, second=0, microsecond=0)
    day = now.replace(hour=0, minute=0, second=0, microsecond=0)
    slots = [
        ("news", hour, "refresh_news"),
        ("daily", day, "refresh_daily"),
        ("reference", day, "refresh_reference"),
        ("sip_recovery", hour, "schedule_sip_recovery"),
    ]
    local = now.astimezone(ZoneInfo("America/New_York"))
    anchor = local.replace(hour=EOD_HOUR_ET, minute=30, second=0, microsecond=0)
    had_session_today = any(
        session.start.astimezone(ZoneInfo("America/New_York")).date() == local.date()
        for session in service.calendar.sessions((local - timedelta(days=1)).date(), local.date())
    )
    if had_session_today and local >= anchor:
        slot = anchor.astimezone(UTC)
        slots.append(("close", slot, "refresh_daily"))
        slots.append(("quality_check", slot, "quality_scan"))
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
