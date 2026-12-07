"""Exercise Docker stdio and HTTP MCP transports without printing credentials."""

import asyncio
from pathlib import Path

import httpx2
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamable_http_client

from atsdata.runtime import load_environment


async def main():
    import os

    load_environment()
    root = Path(__file__).resolve().parents[2]
    params = StdioServerParameters(
        command="/usr/local/bin/docker",
        args=[
            "compose",
            "-f",
            str(root / "docker-compose.yml"),
            "exec",
            "-T",
            "app",
            "python",
            "-m",
            "atsdata.tools.mcp_server",
        ],
        cwd=root,
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as client:
            initialized = await client.initialize()
            tools = await client.list_tools()
            assert len(tools.tools) == 16
            result = await client.call_tool("get_reference", {"instrument": "AAPL"})
            assert not result.is_error
            print("Docker stdio MCP: PASS; tools=16; protocol=" + initialized.protocol_version)
            print(result.content[0].text[:400])
    async with httpx2.AsyncClient(
        headers={"Authorization": "Bearer " + os.environ["ATS_API_KEY"]}
    ) as http:
        async with streamable_http_client("http://127.0.0.1:8000/mcp", http_client=http) as (
            read,
            write,
            *_,
        ):
            async with ClientSession(read, write) as client:
                await client.initialize()
                assert len((await client.list_tools()).tools) == 16
                result = await client.call_tool(
                    "get_bars",
                    {
                        "instrument": "AAPL",
                        "timeframe": "1m",
                        "start": "2024-04-01T09:30",
                        "end": "2024-04-01T09:51",
                        "max_wait_ms": 30000,
                    },
                )
                assert not result.is_error and len(result.structured_content["data"]) == 21
                print("Docker HTTP MCP: PASS; AAPL minute rows=21")
                print(result.content[0].text[:400])
                snapshot = await client.call_tool("get_snapshot", {"instrument": "AAPL"})
                assert not snapshot.is_error
                body = snapshot.structured_content
                assert body["data"]["reference"]["data"]["status"] == "resolved"
                daily = body["data"]["daily_bars"]
                # Large snapshots keep only part of the year inline; the total says what exists.
                inline = daily["meta"].get("inline", {})
                assert inline.get("total_rows", len(daily["data"])) > 200
                assert body["data"]["fundamentals"]["data"]
                assert body["data"]["news"]["data"]
                assert "news_context" in body["data"]
                assert all(row["category"] == "company" for row in body["data"]["news"]["data"])
                assert all(
                    row["category"] == "context" for row in body["data"]["news_context"]["data"]
                )
                strict = await client.call_tool(
                    "get_news", {"instrument": "AAPL", "min_relevance": 0.94}
                )
                assert not strict.is_error
                assert all(row["relevance"] >= 0.94 for row in strict.structured_content["data"])
                context = await client.call_tool(
                    "get_news", {"instrument": "AAPL", "scope": "context"}
                )
                assert not context.is_error
                assert all(
                    row["category"] == "context" for row in context.structured_content["data"]
                )
                print(
                    "Docker HTTP MCP news relevance: PASS; company="
                    + str(len(body["data"]["news"]["data"]))
                    + "; context="
                    + str(len(body["data"]["news_context"]["data"]))
                )
                from atsdata.tools.presentation import serialize

                assert len(serialize(body).encode()) < 100000
                print(
                    "Docker HTTP MCP snapshot: PASS; inline daily rows="
                    + str(len(body["data"]["daily_bars"]["data"]))
                    + "; bytes="
                    + str(len(serialize(body).encode()))
                    + "; coverage="
                    + body["meta"]["coverage"]["status"]
                )
                status = await client.call_tool("data_status", {"instrument": "AAPL"})
                assert not status.is_error
                assert status.structured_content["data"]["datasets"]
                assert len(serialize(status.structured_content).encode()) < 100000
                print(
                    "Docker HTTP MCP status: PASS; bytes="
                    + str(len(serialize(status.structured_content).encode()))
                )


if __name__ == "__main__":
    asyncio.run(main())
