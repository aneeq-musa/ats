import json
import os
from datetime import UTC, datetime

from atsdata.stores.postgres.db import connect


def redact(value):
    text = json.dumps(value, default=str)
    for name, secret in os.environ.items():
        if any(word in name for word in ("KEY", "SECRET", "TOKEN", "PASSWORD")) and len(secret) > 7:
            text = text.replace(secret, "[REDACTED]")
    return text


def status():
    with connect() as c:
        jobs = c.execute(
            "SELECT priority,state,count(*) AS count,min(created_at) AS oldest FROM jobs GROUP BY priority,state"
        ).fetchall()
        usage = c.execute("SELECT * FROM provider_usage WHERE day=current_date").fetchall()
        control = c.execute(
            "SELECT provider_id,failures,open_until FROM provider_control"
        ).fetchall()
        quarantine = c.execute(
            "SELECT count(*) AS n FROM quarantine WHERE resolution IS NULL"
        ).fetchone()["n"]
        gateway = c.execute("SELECT * FROM gateway_state").fetchone()
        now = datetime.now(UTC)
        alerts = []
        for job in jobs:
            if (
                job["priority"] == 1
                and job["state"] == "QUEUED"
                and (now - job["oldest"]).total_seconds() > 30
            ):
                alerts.append(
                    {"code": "P1_STARVATION", "age_seconds": (now - job["oldest"]).total_seconds()}
                )
        for provider in control:
            if provider["open_until"] and provider["open_until"] > now:
                alerts.append({"code": "BREAKER_OPEN", "provider": provider["provider_id"]})
    return {
        "jobs": jobs,
        "providers": control,
        "usage": usage,
        "quarantine_count": quarantine,
        "alerts": alerts,
        "gateway": gateway,
    }


def metrics():
    s = status()
    lines = ["# TYPE ats_quarantine_count gauge", f"ats_quarantine_count {s['quarantine_count']}"]
    gateway = s.get("gateway")
    if gateway:
        lines.extend(
            [
                f"ats_gateway_connected {int(gateway['connected'])}",
                f"ats_gateway_messages_total {gateway['messages']}",
                f"ats_gateway_reconnects_total {gateway['reconnects']}",
                f"ats_gateway_dropped_total {gateway['dropped']}",
            ]
        )
    for j in s["jobs"]:
        lines.append(f'ats_jobs{{priority="{j["priority"]}",state="{j["state"]}"}} {j["count"]}')
    for u in s["usage"]:
        lines.append(f'ats_provider_calls_today{{provider="{u["provider_id"]}"}} {u["calls"]}')
    with connect() as c:
        queries = c.execute(
            "SELECT operation,percentile_cont(.5) WITHIN GROUP(ORDER BY latency_ms) AS p50,percentile_cont(.95) WITHIN GROUP(ORDER BY latency_ms) AS p95,avg(store_fraction) AS hit_ratio FROM request_metrics WHERE created_at>now()-interval '1 day' GROUP BY operation"
        ).fetchall()
    for q in queries:
        for stat in ("p50", "p95", "hit_ratio"):
            lines.append(f'ats_query_{stat}{{operation="{q["operation"]}"}} {q[stat]}')
    return "\n".join(lines) + "\n"


def observe(operation, elapsed, envelope):
    meta = envelope["meta"]
    with connect() as c:
        c.execute(
            "INSERT INTO request_metrics(operation,latency_ms,store_fraction,vendor_calls,coverage_status,request_id) VALUES(%s,%s,%s,%s,%s,%s)",
            (
                operation,
                elapsed * 1000,
                meta["served_from"]["store"],
                meta["served_from"]["vendor_calls"],
                meta["coverage"]["status"],
                meta.get("request_id"),
            ),
        )
