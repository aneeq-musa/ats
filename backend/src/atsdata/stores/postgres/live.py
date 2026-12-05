from datetime import UTC, datetime

from psycopg.types.json import Jsonb

from atsdata.stores.postgres.db import connect


class LiveState:
    def subscribe(self, consumer, instruments, channels, limit=30):
        if not set(channels) <= {"trades", "quotes", "bars_1m"}:
            raise ValueError("unsupported channel")
        # Bars are locally derived from trades and share that upstream slot.
        channels = {"trades" if ch == "bars_1m" else ch for ch in channels}
        with connect() as c:
            c.execute("SELECT pg_advisory_xact_lock(198502)")
            c.execute("DELETE FROM live_subscriptions WHERE expires_at<now()")
            current = {
                (r["instrument_id"], r["channel"])
                for r in c.execute(
                    "SELECT DISTINCT instrument_id,channel FROM live_subscriptions"
                ).fetchall()
            }
            requested = {(i["instrument_id"], ch) for i in instruments for ch in channels}
            if len(current | requested) > limit:
                return {
                    "status": "LIVE_LIMIT_REACHED",
                    "slots_used": len(current),
                    "limit": limit,
                    "fallback": "get_quote (IEX REST polling)",
                }
            for i in instruments:
                for ch in channels:
                    c.execute(
                        """INSERT INTO live_subscriptions VALUES(%s,%s,%s,%s,now()+interval '5 minutes')
                      ON CONFLICT(consumer,instrument_id,channel) DO UPDATE SET expires_at=excluded.expires_at""",
                        (consumer, i["instrument_id"], i["ticker"], ch),
                    )
            return {
                "status": "SUBSCRIBED",
                "slots_used": len(current | requested),
                "limit": limit,
                "lease_seconds": 300,
                "consumer": consumer,
            }

    def release(self, consumer):
        with connect() as c:
            c.execute("DELETE FROM live_subscriptions WHERE consumer=%s", (consumer,))

    def desired(self):
        with connect() as c:
            rows = c.execute(
                "SELECT DISTINCT instrument_id,symbol,channel FROM live_subscriptions WHERE expires_at>now()"
            ).fetchall()
        return rows

    def quote(self, sid):
        with connect() as c:
            return c.execute("SELECT * FROM live_quotes WHERE instrument_id=%s", (sid,)).fetchone()

    def save_quote(self, sid, payload):
        with connect() as c:
            c.execute(
                """INSERT INTO live_quotes VALUES(%s,%s,%s) ON CONFLICT(instrument_id)
              DO UPDATE SET payload=excluded.payload,updated_at=excluded.updated_at""",
                (sid, Jsonb(payload), datetime.now(UTC)),
            )

    def gateway_update(
        self, connected, messages=0, reconnect=False, last_event=None, dropped=0, error_code=None
    ):
        with connect() as c:
            c.execute(
                """INSERT INTO gateway_state(singleton,connected,updated_at,reconnects,messages,last_event_at,dropped,error_code)
              VALUES(true,%s,now(),%s,%s,%s,%s,%s) ON CONFLICT(singleton) DO UPDATE SET connected=excluded.connected,
              updated_at=excluded.updated_at,reconnects=gateway_state.reconnects+excluded.reconnects,
              messages=gateway_state.messages+excluded.messages,last_event_at=COALESCE(excluded.last_event_at,gateway_state.last_event_at),
              dropped=excluded.dropped,error_code=excluded.error_code""",
                (connected, int(reconnect), messages, last_event, dropped, error_code),
            )

    def publish(self, channel, payload):
        import json

        publisher = getattr(self, "_publisher", None)
        if publisher is None or publisher.closed:
            publisher = connect()
            publisher.autocommit = True
            self._publisher = publisher
        publisher.execute(
            "SELECT pg_notify('ats_live_events',%s)",
            (
                json.dumps(
                    {
                        "channel": channel,
                        "instrument_id": payload["instrument_id"],
                        "event": payload,
                    },
                    default=str,
                ),
            ),
        )

    async def events(self, consumer, instruments, channels, limit, ready):
        import asyncio
        import json
        import os
        import time

        import psycopg

        ids = {i["instrument_id"] for i in instruments}
        wanted = set(channels)
        try:
            async with await psycopg.AsyncConnection.connect(
                os.environ.get(
                    "DATABASE_URL", "postgresql://postgres:ats_local_test@127.0.0.1:55432/ats"
                ),
                autocommit=True,
            ) as connection:
                await connection.execute("LISTEN ats_live_events")
                ready.set()
                renewed = time.monotonic()
                while True:
                    async for notification in connection.notifies(timeout=1):
                        message = json.loads(notification.payload)
                        if message["instrument_id"] in ids and message["channel"] in wanted:
                            yield message["event"]
                    if time.monotonic() - renewed > 240:
                        await asyncio.to_thread(
                            self.subscribe, consumer, instruments, channels, limit
                        )
                        renewed = time.monotonic()
        finally:
            await asyncio.to_thread(self.release, consumer)
