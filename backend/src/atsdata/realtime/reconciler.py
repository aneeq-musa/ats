from atsdata.domain.models import CoverageKey, TimeRange


def reconcile(service, instrument, start, end, feed="IEX"):
    i, _ = service.instrument(instrument)
    key = CoverageKey(instrument_id=i["instrument_id"], dataset="bars", timeframe="1m", feed=feed)
    old = service.store.read(key, start, end)
    # Fetch the same feed only: SIP never overwrites IEX within a series.
    adapter = service.bars
    original = adapter.feed
    try:
        adapter.feed = feed
        final = adapter.fetch_bars(i["ticker"], i["instrument_id"], "1m", start, end)
    finally:
        adapter.feed = original
    earlier = {b.ts: b for b in old}
    deltas = [abs(b.close / earlier[b.ts].close - 1) * 10000 for b in final if b.ts in earlier]
    service.store.write(key, TimeRange(start=start, end=end), final, adapter.id)
    return {"max_close_bps": max(deltas, default=0), "compared": len(deltas), "feed": feed}


def patch_disconnect(service, instruments, start, end):
    if end <= start:
        return []
    jobs = []
    for i in instruments:
        jobs.append(
            service.queue.enqueue(
                "bars",
                1,
                f"patch:{i['instrument_id']}:{start.isoformat()}:{end.isoformat()}",
                {
                    "instrument": i["instrument_id"],
                    "timeframe": "1m",
                    "start": start.isoformat(),
                    "end": end.isoformat(),
                    "feed": "IEX",
                },
            )
        )
    return jobs
