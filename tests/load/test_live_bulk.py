import asyncio
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

from atsdata.domain.models import CoverageKey, TimeRange
from atsdata.realtime.bus import EventBus
from atsdata.realtime.reconciler import reconcile


def test_live_ticks_and_interactive_reads_during_six_symbol_backfill(service):
    service.get_bars("AAPL", "1d", "2023-01-01", "2025-01-01", max_wait_ms=30000)
    latencies = []

    def bulk():
        for symbol in ["GE", "META", "COST", "GEHC", "SPY", "AAPL"]:
            service.get_bars(symbol, "1d", "2023-01-01", "2024-01-01", max_wait_ms=30000)

    def interactive():
        for _ in range(10):
            started = time.monotonic()
            out = service.get_bars("AAPL", "1d", "2024-01-01", "2024-04-01")
            latencies.append(time.monotonic() - started)
            assert out["data"]

    async def traffic():
        bus = EventBus(100)
        q = bus.subscribe("ticks.AAPL")
        with ThreadPoolExecutor(2) as pool:
            bulk_task = pool.submit(bulk)
            read_task = pool.submit(interactive)
            for n in range(100):
                started = time.monotonic()
                await bus.publish("ticks.AAPL", {"sequence": n})
                assert (await q.get())["sequence"] == n
                assert time.monotonic() - started < 0.1
                await asyncio.sleep(0.001)
            await asyncio.to_thread(bulk_task.result)
            await asyncio.to_thread(read_task.result)
        assert bus.dropped == 0

    asyncio.run(traffic())
    assert max(latencies) < 2  # Local recorded-workload SLO, not a vendor latency promise.


def test_reconciler_revisions_and_metric(service):
    i, _ = service.instrument("AAPL")
    start = datetime(2024, 4, 1, 13, 30, tzinfo=UTC)
    end = start + timedelta(minutes=1)
    provider = service.bars.for_feed("IEX")
    expected = provider.fetch_bars("AAPL", i["instrument_id"], "1m", start, end)
    old = expected[0].model_copy(
        update={
            "close": expected[0].close + 0.01,
            "high": expected[0].high + 0.01,
            "source_kind": "LIVE_AGG",
        }
    )
    key = CoverageKey(instrument_id=i["instrument_id"], dataset="bars", timeframe="1m", feed="IEX")
    service.store.write(key, TimeRange(start=start, end=end), [old], "alpaca")
    delta = reconcile(service, i["instrument_id"], start, end, "IEX")
    assert delta["compared"] == 1 and delta["max_close_bps"] > 0
    final = service.store.read(key, start, end)[0]
    assert final.revision > old.revision and final.source_kind == "HISTORICAL"
