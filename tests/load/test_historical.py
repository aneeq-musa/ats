import time
from concurrent.futures import ThreadPoolExecutor


def test_bulk_queue_does_not_block_interactive_cache(service):
    service.get_bars("AAPL", "1d", "2023-01-01", "2025-01-01", max_wait_ms=30000)

    def bulk():
        for n in range(100):
            service.queue.enqueue("bulk", 3, f"bulk-{n}", {})

    with ThreadPoolExecutor(2) as pool:
        future = pool.submit(bulk)
        start = time.monotonic()
        out = service.get_bars("AAPL", "1d", "2024-01-01", "2024-04-01")
        elapsed = time.monotonic() - start
        future.result()
    assert out["meta"]["served_from"]["vendor_calls"] == 0
    assert elapsed < 2
    service.queue.enqueue("interactive", 1, "urgent", {})
    assert service.queue.claim("interactive", [1])["kind"] == "interactive"
