import os
import time
from concurrent.futures import ProcessPoolExecutor
from datetime import date

from atsdata.runtime import create_service


def handle(service, job):
    p = job["payload"]
    if job["kind"] in ("bars", "daily"):
        tf = p.pop("timeframe", "1d")
        out = service.get_bars(**p, timeframe=tf, max_wait_ms=30000)
        if out["meta"]["coverage"]["status"] != "COMPLETE":
            raise RuntimeError("INCOMPLETE_CHUNK")
    elif job["kind"] == "actions":
        i, _ = service.instrument(p["instrument"])
        rows = service.actions.fetch(
            i["ticker"], date.fromisoformat(p["start"][:10]), date.fromisoformat(p["end"][:10])
        )
        service.records.save(i["instrument_id"], "corp_actions", "alpaca", rows)
    elif job["kind"] == "content":
        from atsdata.workers.content import ingest

        ingest(service, p["instrument"], p["dataset"])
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
        try:
            handle(service, job)
            service.queue.finish(job["id"])
        except Exception as e:
            # Never persist exception messages: HTTP exceptions may contain credential URLs.
            service.queue.fail(job["id"], type(e).__name__, min(2 ** job["attempts"], 60))


def main():
    with ProcessPoolExecutor(3) as pool:
        list(pool.map(run_pool, [[0], [1], [2, 3]]))


if __name__ == "__main__":
    main()
