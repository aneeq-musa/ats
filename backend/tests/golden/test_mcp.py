import asyncio
from datetime import UTC, datetime

import anyio
from mcp import ClientSession
from mcp.shared.message import SessionMessage
from test_content import recorded

from atsdata.providers.content import AlpacaNews, Finnhub, Marketaux
from atsdata.providers.router import BarsRouter
from atsdata.providers.sec_edgar import Edgar
from atsdata.providers.tiingo import TiingoBars
from atsdata.tools.bounds import Bounds
from atsdata.tools.dispatcher import Dispatcher
from atsdata.tools.mcp_server import create_mcp


def seed_content(service):
    i, _ = service.instrument("AAPL")
    start = datetime(2026, 11, 1, tzinfo=UTC)
    end = datetime(2026, 11, 12, tzinfo=UTC)
    for adapter in (AlpacaNews(recorded), Finnhub(recorded)):
        service.records.save(
            i["instrument_id"], "news", adapter.id, adapter.news("AAPL", start, end)
        )
    news, scores = Marketaux(recorded).fetch("AAPL", start, end)
    service.records.save(i["instrument_id"], "news", "marketaux", news)
    service.records.save(i["instrument_id"], "sentiment", "marketaux", scores)
    edgar = Edgar(recorded, {"revenue": ["Revenues"]})
    facts, filings, _, _ = edgar.fundamentals("320193")
    service.records.save(i["instrument_id"], "fundamentals", "sec_edgar", facts[:5])
    service.records.save(i["instrument_id"], "earnings", "sec_edgar", edgar.earnings(filings)[:4])
    service.records.save(
        i["instrument_id"],
        "corp_actions",
        "alpaca",
        service.actions.fetch("AAPL", start.date(), end.date()),
    )


def test_19_actual_mcp_client_sources_all_tools_and_fallback(service, tmp_path):
    seed_content(service)
    dispatcher = Dispatcher(
        service, Bounds(tmp_path, "synthetic-test-signing-key", service.dataset_config)
    )
    server = create_mcp(dispatcher)

    async def check():
        client_send, server_receive = anyio.create_memory_object_stream[SessionMessage](10)
        server_send, client_receive = anyio.create_memory_object_stream[SessionMessage](10)
        async with anyio.create_task_group() as group:
            group.start_soon(
                server.run, server_receive, server_send, server.create_initialization_options()
            )
            async with ClientSession(client_receive, client_send) as client:
                await client.initialize()
                tools = await client.list_tools()
                assert len(tools.tools) == 16
                cases = {
                    "get_bars": {
                        "instrument": "AAPL",
                        "timeframe": "1m",
                        "start": "2024-04-01T09:30",
                        "end": "2024-04-01T09:51",
                        "max_wait_ms": 30000,
                    },
                    "get_ticks": {
                        "instrument": "AAPL",
                        "kind": "trades",
                        "start": "2024-04-01T09:30",
                        "end": "2024-04-01T09:30:01",
                        "limit": 2,
                    },
                    "get_news": {"instrument": "AAPL"},
                    "get_fundamentals": {"instrument": "AAPL"},
                    "get_earnings": {"instrument": "AAPL"},
                    "get_corporate_actions": {"instrument": "AAPL"},
                    "get_sentiment": {"instrument": "AAPL"},
                    "get_overview": {"instrument": "AAPL"},
                    "data_status": {"instrument": "AAPL"},
                    "get_snapshot": {"instrument": "AAPL", "bars_days": 30},
                    "get_reference": {"instrument": "AAPL"},
                    "get_quote": {"instrument": "AAPL"},
                    "resolve_instrument": {"query": "AAPL"},
                    "hydrate": {"instrument": "AAPL", "depth": "minimal"},
                }
                for name, args in cases.items():
                    result = await client.call_tool(name, args)
                    assert not result.is_error, (name, result)
                    structured = result.structured_content
                    header = result.content[0].text
                    assert header.startswith("Sources:")
                    for source in structured["meta"]["provenance"]:
                        label = service.config["providers"][source["provider"]]["label"]
                        assert (
                            label in header
                            and source["feed"] in header
                            and source["quality_grade"] in header
                        )
                        if source["served_from"] == "STORE":
                            assert source["fetched_at"] in header
                    if name == "get_news":
                        assert " via " in header
                hydrated = await client.call_tool(
                    "hydrate", {"instrument": "AAPL", "depth": "minimal"}
                )
                job_id = hydrated.structured_content["data"]["job_ids"][0]
                assert not (await client.call_tool("job_status", {"job_id": job_id})).is_error
                assert not (
                    await client.call_tool(
                        "subscribe", {"instruments": ["AAPL"], "channels": ["trades"]}
                    )
                ).is_error
                cached = await client.call_tool("get_bars", cases["get_bars"])
                assert "originally fetched" in cached.content[0].text
                service.config["providers"]["alpaca"]["enabled"] = False
                service.bars = BarsRouter(
                    {
                        "alpaca": service.bars,
                        "tiingo": TiingoBars(
                            service.transport,
                            service.calendar,
                            service.config["providers"]["tiingo"],
                        ),
                    },
                    service.config,
                )
                fallback = await client.call_tool(
                    "get_bars",
                    {
                        "instrument": "AAPL",
                        "timeframe": "1d",
                        "start": "2026-11-05",
                        "end": "2026-11-06",
                        "feed": "UNKNOWN",
                        "max_wait_ms": 30000,
                    },
                )
                assert not fallback.is_error
                assert (
                    "Tiingo" in fallback.content[0].text
                    and "is_fallback=true" in fallback.content[0].text
                )
                assert any(
                    w["code"] == "PROVIDER_FALLBACK"
                    for w in fallback.structured_content["meta"]["warnings"]
                )
            group.cancel_scope.cancel()

    asyncio.run(check())
