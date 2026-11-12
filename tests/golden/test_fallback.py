from atsdata.providers.router import BarsRouter
from atsdata.providers.tiingo import TiingoBars


def test_08_forced_fallback_and_config_only_swap(service):
    original = service.bars
    config = service.config
    config["providers"]["alpaca"]["enabled"] = False
    service.bars = BarsRouter(
        {
            "alpaca": original,
            "tiingo": TiingoBars(
                service.transport, service.calendar, config["providers"]["tiingo"]
            ),
        },
        config,
    )
    out = service.get_bars(
        "AAPL", "1d", "2026-11-05", "2026-11-06", feed="UNKNOWN", max_wait_ms=30000
    )
    assert out["data"][0]["close"] == 344.17
    assert out["meta"]["provenance"][0]["provider"] == "tiingo"
    assert out["meta"]["provenance"][0]["is_fallback"]
    assert any(w["code"] == "PROVIDER_FALLBACK" for w in out["meta"]["warnings"])
    # A config-only primary switch changes the source; feed semantics remain explicit.
    config["routing"]["bars"]["primary"] = "tiingo"
    config["routing"]["bars"]["fallback"] = []
    service.bars = BarsRouter(service.bars.providers, config)
    second = service.get_bars(
        "AAPL", "1d", "2026-11-06", "2026-11-07", feed="UNKNOWN", max_wait_ms=30000
    )
    assert second["data"][0]["source"] == "tiingo"
    assert not second["meta"]["provenance"][0]["is_fallback"]
