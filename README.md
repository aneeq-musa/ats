# ATS data foundation

Internal, two-founder US stocks/ADRs/ETFs data service. Python 3.12, Postgres 17.7, Parquet/DuckDB. REST, MCP, Python SDK and CLI share the same façade and validated requests. The local Next.js research terminal uses the REST façade for charting and strategy research.

## Layout

| Folder or file | Contents |
| --- | --- |
| [`backend/`](backend/README.md) | Python data service, its tests, configuration, scripts and documents |
| [`frontend/`](frontend/README.md) | Next.js research terminal, its tests and documents |
| [`docs/`](docs/README.md) | Documents that concern both |
| `docker-compose.yml`, `.env` | How the services run together |
| `data/` | Local market data and backups, not in Git |

## Start with Docker

From this directory, with Docker running:

```sh
python3 backend/scripts/bootstrap.py
docker compose up --build -d
docker compose exec -T app ats get_overview '{"instrument":"Apple"}'
docker compose exec -T app ats data_status '{"instrument":"AAPL"}'
docker compose exec -T app ats get_bars '{"instrument":"AAPL","timeframe":"1d","start":"2023-01-01","end":"2025-01-01","max_wait_ms":30000}'
```

Bootstrap creates `.env` if necessary (from `backend/phase0/.env` or `.env.example`), creates a random local consumer key, and sets host UID/GID for the mounted Parquet directory. It never displays credentials. Keep `.env` private; do not use `docker compose config` in shared logs because that can expand secrets.

The API is at `http://127.0.0.1:8000`; `/health` is unauthenticated. REST and HTTP MCP require `Authorization: Bearer <ATS_API_KEY>`. The CLI reads the container environment, so no key belongs in a command or Claude configuration.

Open the [research terminal](http://127.0.0.1:3000) after Compose starts. See the [frontend guide](frontend/README.md) for intervals, strategy modules, and verification.

For the local Data Center, see the [ATS-dashboard guide](ATS-dashboard/README.md). Its inventory is read-only, while reviewed instrument addition and guarded deletion change the registry. Before merging this branch into another installation, follow the [upgrade and fresh-start handoff](docs/UPGRADE-AND-FRESH-START.md), including the backup and deletion limitations.

The [instrument and provider identity guide](docs/PROPOSED-INSTRUMENT-PROVIDER-IDENTITY.md) describes the locally activated AAPL link, provider-aware bar reads, and remaining limitations.

The services are `postgres`, `app`, `worker`, `frontend`, `gateway`, and `delayed-sip`. The worker runs separate P0/P1/P2/P3 processes and one scheduler. Postgres owns queue deduplication, shared rate reservations, budgets and gateway ownership. Bars live in `data/parquet`; Postgres uses the named `pgdata` volume. Do not scale either gateway.

Queries can return `PENDING` with job IDs. Use `data_status`/`job_status` while jobs fill data. Live vendor latency is not a promised SLA. Scheduled instruments require an approved Alpaca asset mapping; add instruments through the Data Center rather than relying on the legacy universe list. See the [recovery status and remaining work](docs/ALPACA-MARKET-DATA-RECOVERY.md).

## Connect to Claude Desktop

Start Compose first. In Claude Desktop's local MCP configuration (`~/Library/Application Support/Claude/claude_desktop_config.json` on macOS), merge this server into `mcpServers`:

```json
{
  "mcpServers": {
    "ats-data": {
      "command": "/usr/local/bin/docker",
      "args": [
        "compose",
        "--project-directory", "/Users/curatu/Documents/projects/ats",
        "-f", "/Users/curatu/Documents/projects/ats/docker-compose.yml",
        "exec", "-T", "app", "python", "-m", "atsdata.tools.mcp_server"
      ]
    }
  }
}
```

Adjust the absolute Docker/repository paths if you move the checkout. Fully quit and reopen Claude Desktop. Ask it to use `data_status` for Apple, then `get_snapshot` and to state all sources, feeds, quality grades and warnings. Repeat Apple, SpaceX and historical FB/META resolution as the manual acceptance check. The MCP server serves structured data. The separate Next.js terminal provides the local browser interface.

This stdio connection uses the existing app container's environment. Vendor keys stay out of Claude's configuration. HTTP MCP is also available at `/mcp` for authenticated clients. An actual SDK client exercised all 16 tools and both Docker transports; the negotiated Docker protocol was `2025-11-25`. Your actual Claude app rendering remains an owner check. The configuration approach follows the [official local-server guide](https://modelcontextprotocol.io/docs/2026-07-28/develop/connect-local-servers).

## Calls and sources

Every MCP result has a plain-language source header, serialized JSON and structured content. Every result retains original fetch times, feed, quality, warnings, and fallback attribution; news has `publisher via provider`. The CLI prints the same header as a footer.

```sh
docker compose exec -T app ats resolve_instrument '{"query":"FB","as_of":"2022-01-10"}'
docker compose exec -T app ats get_snapshot '{"instrument":"AAPL","bars_days":365}'
docker compose exec -T app ats get_fundamentals '{"instrument":"AAPL","as_of":"2024-04-01T00:00:00Z"}'
docker compose exec -T app ats get_news '{"instrument":"AAPL","start":"2019-06-03","end":"2019-06-10"}'
docker compose exec -T app ats get_ticks '{"instrument":"AAPL","kind":"trades","start":"2024-04-01T09:30:00","end":"2024-04-01T09:30:01","timezone":"America/New_York","limit":2}'
docker compose exec -T app ats subscribe '{"instruments":["AAPL"],"channels":["trades"]}'
```

The subscription is a five-minute renewable lease. `bars_1m` shares a trades slot; quotes consume another upstream channel slot. The 31st slot returns `LIVE_LIMIT_REACHED`. Live IEX data is a single exchange and is never labelled SIP. Tick requests are bounded to 60 seconds/5,000 rows, cached for 30 days with LRU eviction. For ticks, `meta.page.next_page_token` continues to the next vendor page after all rows of the current page have been read. A signed inline cursor pages through the current result, and the signed download contains the full vendor page.

Large tool results have a signed one-hour download URL (Parquet for bars, JSON otherwise), with metadata alongside. REST downloads require the consumer bearer key. Raw bar rows remain canonical; `get_snapshot` projects daily candles and latest core facts to keep dashboard results bounded. Every snapshot section retains its status and provenance.

Prices are stored raw. SPLIT adjusts only splits; SPLIT_DIVIDEND also applies cash dividends and the measured when-issued spin-off method. If the required actions/reference closes or PIT versions are unavailable, results fail or report a limitation rather than relabelling raw values. Daily Alpaca volume is `ALL_HOURS`; minute bars are regular-session only. A daily bar is never reconstructed from minutes by default.

## Python SDK and REST

Inside the configured environment:

```python
from atsdata.client import DataClient
client = DataClient()
result = client.get_bars(instrument="AAPL", timeframe="1d",
                         start="2023-01-01", end="2025-01-01")
```

REST has `POST /v1/<operation>` with the same request object, plus `/v1/schemas`, `/v1/ops/status`, `/metrics` and authenticated signed downloads. Consumer names/scopes/quotas and secret environment references are in `backend/config/consumers.yaml`.

## Function-calling clients

`ats schemas` or `GET /v1/schemas` emits Chat Completions-style function definitions generated from the same Pydantic models. Execute returned tool calls by POSTing their parsed arguments to `/v1/<name>`, then return the complete envelope and source header to your client. For a Responses-style schema, flatten each definition:

```python
response_tools = [{"type": "function", **tool["function"], "strict": False}
                  for tool in chat_tools]
```

This shape was checked against the [official OpenAI function-calling documentation](https://developers.openai.com/api/docs/guides/function-calling). No paid model request was made, so actual OpenAI client compatibility is **untested**. Choose a model/API you already have authorized; always preserve warnings and provenance in the answer.

## Verification and operations

See the [runbook](backend/docs/RUNBOOK.md), and the [build log](backend/docs/history/BUILD_LOG.md) and [final report](backend/docs/history/FINAL_REPORT.md) from the original build. Golden scenarios use real recorded payloads with real Postgres/Parquet; workload/fault injection is synthetic. Marked live contracts verify free endpoints separately.

For local development and tests, see the [backend guide](backend/README.md) and the [frontend guide](frontend/README.md).

Live stream tests need the gateway stopped to respect the one-connection limit. The fresh private-company case uses an expiring verified registry entry; re-verify current filings before refreshing it. Its status is never inferred from absence alone.

`ENV=prod` refuses PERSONAL or licensing-unverified providers. Licensing T-14 and Phase 6 remain deferred. No outside user or investor demo may receive this dev data before that gate is resolved.

Core derived queries support `revenue_ttm`, `net_income_ttm`, `operating_cash_flow_ttm`, `eps_diluted_ttm`, `net_margin_ttm` and guarded `pe_ttm` in `concepts`. TTM requires four explicitly reported contiguous quarters; cumulative periods are differenced only at reported boundaries. Missing quarters, missing PIT price or uncertain split/EPS basis produce `CONCEPT_UNAVAILABLE`, not a guessed number. Profile context uses the named FMP taxonomy and observation-time history.

Python `client.subscribe(instruments=["AAPL"], channels=["trades"])` returns a JSON-compatible lease that also supports `async for event in subscription` and `subscription.on_event(callback)`. REST streaming is `POST /v1/stream`. Canonical events carry provider/feed fields; individual live ticks are ephemeral rather than bulk-stored.

### Claude connection troubleshooting

A valid configuration can still produce a model call missing its required arguments. Ask explicitly: `get_snapshot({"instrument":"AAPL"})`. A `data_status` call without `instrument` intentionally returns the global provider configuration. Fully quit and restart Claude after server/schema changes so its Docker stdio process reconnects.

Snapshots preserve data inline and summarize bulky coverage/job history. `meta.download` contains full detail when summarized; `meta.inline` identifies any row truncation, separately from actual dataset coverage. A LIMITED snapshot can contain populated data: inspect each section's status and warnings. Instrument status summarizes completed jobs and retains failure previews. Historical `RuntimeError` bars jobs may reflect an incomplete chunk; new jobs report `INCOMPLETE_CHUNK`. Do not relabel unexplained holes as complete.

### Company news and related context

`get_news` merges canonical URLs and identical normalized headlines on the same publication day, retaining alternate URLs/providers. It defaults to `scope="company"`: explicit company/ticker headline matches. `scope="context"` returns secondary company mentions and evidenced sector/industry coverage; `scope="all"` returns both. Unknown vendor associations are excluded rather than silently treated as company news. A sector peer is not automatically a competitor.

```json
{"instrument":"AAPL","scope":"company","min_relevance":0.9,"limit":20}
{"instrument":"AAPL","scope":"context","min_relevance":0.4,"limit":20}
```

`get_snapshot` has separate `news` (up to 10 direct stories) and `news_context` (up to 5 context stories) sections. Its optional `min_relevance` applies to both. Ask Claude to render these as separate sections; restart Claude after this schema change. Existing cached stories are classified immediately; later normal refreshes retain additional vendor symbol/entity evidence.

Each article includes `category`, `relevance`, `relevance_reason`, `relevance_evidence` and `relevance_method`. Version `metadata-rules-v1` uses these ordinal ranks: company name in headline 0.95; explicit/safe ticker in headline 0.90; vendor-confirmed non-generic shortened company name 0.85; company mentioned only in summary 0.60; verified sector/industry context 0.40. `min_relevance` is inclusive, validated in [0,1], and applied before row limits/cursors. Scores are neither probabilities nor sentiment. Vendor Marketaux match scores remain separate and unnormalized.

This is conservative metadata routing, not full-body semantic analysis. Obscure brand aliases, non-English wording or stories with only an indirect relationship may be missed. A main story must have an explicit headline identity match; summary-only mentions stay in context. Peer context uses already-known reference data without fetching profiles for every article. Filter diagnostics report excluded and matching counts; zero matching stories does not trigger repeated ingestion. Original article versions and historical `as_of` filtering remain intact.
