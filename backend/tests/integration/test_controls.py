import time
from concurrent.futures import ThreadPoolExecutor

from atsdata.stores.postgres.control import ProviderControl
from atsdata.stores.postgres.db import connect


def test_shared_rate_reservations_and_budget():
    import pytest

    from atsdata.domain.models import QuotaExhausted

    config = {
        "providers": {
            "synthetic": {
                "enabled": True,
                "license_class": "INTERNAL",
                "license_verified_on": None,
                "limits": {"requests_per_min": 600},
                "budget": {"daily_calls": 5},
            }
        }
    }
    with connect() as c:
        c.execute("DELETE FROM provider_lanes WHERE provider_id='synthetic'")
        c.execute("DELETE FROM provider_control WHERE provider_id='synthetic'")
        c.execute("DELETE FROM provider_usage WHERE provider_id='synthetic'")
    control = ProviderControl(config)

    def reserve(_):
        control.reserve("synthetic", 1)
        return time.monotonic()

    with ThreadPoolExecutor(2) as pool:
        times = sorted(pool.map(reserve, range(4)))
    assert all(b - a >= 0.30 for a, b in zip(times, times[1:]))
    control.reserve("synthetic", 1)
    with pytest.raises(QuotaExhausted):
        control.reserve("synthetic", 1)


def test_stale_running_job_reaped(service):
    job = service.queue.enqueue("test", 1, "recovery", {})
    assert service.queue.claim("crashed", [1])["id"] == job
    with connect() as c:
        c.execute("UPDATE jobs SET locked_at=now()-interval '6 minutes' WHERE id=%s", (job,))
    service.queue.reap()
    assert service.queue.claim("replacement", [1])["id"] == job
