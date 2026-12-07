"""Cross-process call reservations, quota accounting, and breaker state."""

import time
from datetime import UTC, datetime, timedelta

from atsdata.domain.models import LicenseViolation, ProviderUnavailable, QuotaExhausted
from atsdata.ports.context import request_context
from atsdata.stores.postgres.db import connect


class ProviderControl:
    def __init__(self, config: dict, env: str = "dev"):
        self.config = config
        self.env = env
        for provider in config["providers"]:
            self.license(provider)

    def license(self, provider):
        p = self.config["providers"][provider]
        if self.env == "prod" and (
            p["license_class"] == "PERSONAL" or not p.get("license_verified_on")
        ):
            raise LicenseViolation(f"{provider}: production license unverified")

    def reserve(self, provider, priority=1):
        self.license(provider)
        p = self.config["providers"][provider]
        if not p.get("enabled"):
            raise ProviderUnavailable()
        rpm = p["limits"]["requests_per_min"]
        # P0/P1 each have 30% reserved, P2/P3 collectively 40%; shared aggregate
        # spacing also applies, preventing bursts above vendor limits across processes.
        while True:
            wait = 0.0
            with connect() as c:
                c.execute(
                    "INSERT INTO provider_control(provider_id) VALUES(%s) ON CONFLICT DO NOTHING",
                    (provider,),
                )
                state = c.execute(
                    "SELECT * FROM provider_control WHERE provider_id=%s FOR UPDATE", (provider,)
                ).fetchone()
                now = datetime.now(UTC)
                if state["open_until"] and state["open_until"] > now:
                    raise ProviderUnavailable("circuit open")
                lane = priority if priority < 2 else 2
                c.execute(
                    "INSERT INTO provider_lanes(provider_id,lane) VALUES(%s,%s) ON CONFLICT DO NOTHING",
                    (provider, lane),
                )
                lane_row = c.execute(
                    "SELECT next_call FROM provider_lanes WHERE provider_id=%s AND lane=%s FOR UPDATE",
                    (provider, lane),
                ).fetchone()
                wait = max(
                    0,
                    (state["next_call"] - now).total_seconds(),
                    (lane_row["next_call"] - now).total_seconds(),
                )
                if not wait:
                    if state["open_until"] is not None:
                        c.execute(
                            "UPDATE provider_control SET open_until=now()+interval '30 seconds' WHERE provider_id=%s",
                            (provider,),
                        )
                    context = request_context.get()
                    consumer = context.get("consumer", "system")
                    c.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,57))", (consumer,))
                    used = c.execute(
                        "SELECT count(*) AS n FROM audit WHERE consumer=%s AND provider_id IS NOT NULL AND created_at>=current_date",
                        (consumer,),
                    ).fetchone()["n"]
                    if used >= self.config.get("consumer_daily_vendor_calls", 1000):
                        raise QuotaExhausted("consumer vendor-call budget")
                    c.execute(
                        "INSERT INTO audit(consumer,request_id,operation,provider_id) VALUES(%s,%s,%s,%s)",
                        (
                            consumer,
                            context.get("request_id") or "background",
                            context.get("operation", "background"),
                            provider,
                        ),
                    )
                    c.execute(
                        "INSERT INTO provider_usage(provider_id) VALUES(%s) ON CONFLICT DO NOTHING",
                        (provider,),
                    )
                    usage = c.execute(
                        "SELECT calls FROM provider_usage WHERE provider_id=%s AND day=current_date FOR UPDATE",
                        (provider,),
                    ).fetchone()
                    quota = p["budget"]["daily_calls"]
                    cap = quota if priority <= 1 else int(quota * 0.4)
                    if usage["calls"] >= cap:
                        raise QuotaExhausted()
                    c.execute(
                        "UPDATE provider_usage SET calls=calls+1 WHERE provider_id=%s AND day=current_date",
                        (provider,),
                    )
                    share = 0.3 if lane < 2 else 0.4
                    c.execute(
                        "UPDATE provider_lanes SET next_call=%s WHERE provider_id=%s AND lane=%s",
                        (now + timedelta(seconds=60 / (rpm * share)), provider, lane),
                    )
                    c.execute(
                        "UPDATE provider_control SET next_call=%s WHERE provider_id=%s",
                        (now + timedelta(seconds=60 / rpm), provider),
                    )
            if not wait:
                return
            time.sleep(min(wait, 0.2))

    def success(self, provider):
        with connect() as c:
            c.execute(
                "UPDATE provider_control SET failures=0,open_until=NULL WHERE provider_id=%s",
                (provider,),
            )

    def failure(self, provider, retry_after=0):
        with connect() as c:
            c.execute(
                """UPDATE provider_control SET failures=failures+1,
              open_until=CASE WHEN failures>=4 THEN now()+interval '30 seconds' ELSE open_until END,
              next_call=GREATEST(next_call,now()+%s*interval '1 second') WHERE provider_id=%s""",
                (retry_after, provider),
            )

    def observed(self, provider, byte_count, headers):
        with connect() as c:
            c.execute(
                "UPDATE provider_usage SET bytes=bytes+%s WHERE provider_id=%s AND day=current_date",
                (byte_count, provider),
            )
            remaining = next(
                (
                    v
                    for k, v in headers.items()
                    if k.lower() in ("x-ratelimit-remaining", "x-rate-limit-remaining")
                ),
                None,
            )
            if remaining == "0":
                reset = next((v for k, v in headers.items()
                              if k.lower() in ('x-ratelimit-reset', 'x-rate-limit-reset')), None)
                try:
                    reset_at = datetime.fromtimestamp(float(reset), UTC)
                    if reset_at <= datetime.now(UTC):
                        reset_at = datetime.now(UTC) + timedelta(seconds=60)
                except (TypeError, ValueError, OverflowError, OSError):
                    reset_at = datetime.now(UTC) + timedelta(seconds=60)
                c.execute(
                    "UPDATE provider_control SET next_call=GREATEST(next_call,%s) WHERE provider_id=%s",
                    (reset_at, provider),
                )
