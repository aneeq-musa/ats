import os
import time
import threading
from concurrent.futures import ProcessPoolExecutor
from datetime import date

from atsdata.runtime import create_service


def handle(service, job):
    from atsdata.ports.context import request_context

    payload = dict(job["payload"])
    context = payload.pop("_context", {})
    context["job_id"] = job["id"]
    token = request_context.set(context)
    try:
        return _handle(service, dict(job, payload=payload))
    finally:
        request_context.reset(token)


def _handle(service, job):
    p = job["payload"]
    if job["kind"] in ("bars", "daily"):
        tf = p.pop("timeframe", "1d")
        out = service.get_bars(**p, timeframe=tf, max_wait_ms=30000, _background=True)
        if out["meta"]["coverage"]["status"] != "COMPLETE":
            from atsdata.domain.models import IncompleteChunk

            raise IncompleteChunk()
    elif job["kind"] == "actions":
        i, _ = service.instrument(p["instrument"])
        rows = service.actions.fetch(
            i["ticker"], date.fromisoformat(p["start"][:10]), date.fromisoformat(p["end"][:10])
        )
        service.records.save(i["instrument_id"], "corp_actions", "alpaca", rows)
        from atsdata.planner.windows import parse_time

        service.records.mark_fetch(
            i["instrument_id"],
            "corp_actions",
            parse_time(p["start"], "UTC"),
            parse_time(p["end"], "UTC"),
            ["alpaca"],
            len(rows),
        )
    elif job["kind"] == "content":
        from atsdata.workers.content import ingest

        ingest(service, p["instrument"], p["dataset"], p.get("start"), p.get("end"))
    elif job["kind"] == "asset_reference":
        from atsdata.workers.asset_reference import refresh_asset_reference

        refresh_asset_reference(service, p['instrument'])
    elif job["kind"] == "extended_backfill":
        from atsdata.workers.extended_backfill import run
        service.queue.set_progress(job['id'],run(service,p))
    elif job["kind"] == "sip_recovery":
        from atsdata.workers.sip_recovery import run
        service.queue.set_progress(job['id'],run(service,p['instrument']))
    elif job["kind"] == "schedule_sip_recovery":
        for sid in p['symbols']:
            service.queue.enqueue('sip_recovery',1,'sip-recovery:'+sid,{'instrument':sid})
    elif job["kind"] == "reconcile":
        from atsdata.planner.windows import parse_time
        from atsdata.realtime.reconciler import reconcile
        from atsdata.stores.postgres.db import connect

        report = reconcile(
            service,
            p["instrument"],
            parse_time(p["start"], "UTC"),
            parse_time(p["end"], "UTC"),
            p.get("feed", "IEX"),
        )
        with connect() as c:
            c.execute(
                "INSERT INTO reconciliation_metrics(instrument_id,feed,max_close_bps,compared) VALUES(%s,%s,%s,%s)",
                (p["instrument"], report["feed"], report["max_close_bps"], report["compared"]),
            )
    elif job["kind"] == "hydrate":
        service.hydrate(p["instrument"])
    elif job["kind"] == "quality_scan":
        from atsdata.workers.quality import run

        run(service, p.get("symbols"))
    elif job["kind"].startswith("refresh_"):
        from atsdata.workers.content import refresh

        refresh(service, job["kind"], p["symbols"])
    else:
        raise ValueError("UNKNOWN_JOB_KIND")


def run_pool(priorities):
    service = create_service(min(priorities))
    worker = f"{os.getpid()}:{priorities}"
    while True:
        service.queue.reap()
        job = service.queue.claim(worker, priorities)
        if not job:
            time.sleep(0.25)
            continue
        heartbeat_stop=threading.Event()
        def heartbeat():
            while not heartbeat_stop.wait(60):
                try:
                    service.queue.heartbeat(job['id'],worker)
                except Exception:
                    pass  # A failed heartbeat is observable via the job's stale lock.
        heartbeat_thread=threading.Thread(target=heartbeat,daemon=True)
        heartbeat_thread.start()
        try:
            handle(service, job)
            service.queue.finish(job["id"])
            import logging

            logging.getLogger(__name__).info(
                "job.completed",
                extra={
                    "job_id": job["id"],
                    "request_id": job["payload"].get("_context", {}).get("request_id"),
                },
            )
        except Exception as e:
            # Never persist exception messages: HTTP exceptions may contain credential URLs.
            from atsdata.domain.models import (
                PartialResponse,
                ProviderError,
                ProviderUnavailable,
                QuotaExhausted,
                RateLimited,
            )

            transient = isinstance(
                e, (RateLimited, ProviderUnavailable, OSError, TimeoutError, PartialResponse)
            )
            if isinstance(e, QuotaExhausted):
                service.queue.defer_quota(job['id'])
            else:
                service.queue.fail(
                    job["id"],
                    e.code if isinstance(e, ProviderError) else type(e).__name__,
                    min(2 ** job["attempts"], 60),
                    terminal=not transient,
                )
            import logging

            logging.getLogger(__name__).warning(
                "job.failed.%s",
                type(e).__name__,
                extra={
                    "job_id": job["id"],
                    "request_id": job["payload"].get("_context", {}).get("request_id"),
                },
            )
        finally:
            heartbeat_stop.set()


def main():
    from atsdata.workers.scheduler import run_scheduler

    with ProcessPoolExecutor(5) as pool:
        futures = [pool.submit(run_pool, priorities) for priorities in [[0], [1], [2], [3]]]
        futures.append(pool.submit(run_scheduler))
        for future in futures:
            future.result()


if __name__ == "__main__":
    main()
