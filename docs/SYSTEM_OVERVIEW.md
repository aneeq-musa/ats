# ATS data foundation: what exists today

Reviewed 12 November 2026 against the implementation and the owner's Apple dashboard PDF.

The backend supports multiple US stocks, ADRs and ETFs. The Apple dashboard is one static presentation of returned data. It does not demonstrate automatic live updates or exhaustive coverage of every security.

## Capabilities and boundaries

| Category | Current implementation | Important boundary |
| --- | --- | --- |
| Reference and context | Permanent identities, symbols, exchange, CIK/FIGI, listing dates, sector/industry, description and selected historical identifiers | Provider-dependent; ambiguity and unsupported names are explicit |
| Fundamentals | SEC reported history; seven mapped core concepts; selected deterministic TTM/ratio requests | Not every SEC tag or company-specific financial metric is normalized; snapshot shows latest core facts |
| Earnings | SEC filing-based release evidence; Finnhub actuals, estimates and schedules | Estimates are latest-only observed snapshots; historical surprise is not a pre-release consensus backtest |
| News | Ticker-filtered requests to Alpaca, Finnhub and Marketaux; metadata and URL deduplication | Broad vendor associations remain; no implemented primary-subject relevance filter; min_relevance currently has no effect |
| Sentiment | Marketaux score for the requested entity in an article | Sparse coverage, vendor-only, not a complete company sentiment index; article subject may be another company |
| Events | Splits, cash/special dividends, selected spin-off/when-issued history, earnings evidence and conservative suspension handling | Not a comprehensive macro or all-company event calendar; several special cases use verified reference configuration |
| Historical market data | Raw SIP daily/minute bars from measured provider history, aggregates, adjustments; bounded historical trade/quote windows | Free SIP data must be at least 15 minutes old; regular-session bar scope, listing dates and known gaps apply; full ten-year minute wall time remains unmeasured |
| Latest quote | get_quote, using the live cache or vendor REST | IEX only, not consolidated NBBO; age/staleness is reported |
| Live trades and quotes | Single IEX WebSocket gateway, renewable subscriptions, SDK iterator/callback and REST SSE | Separate from snapshot; conservative cap of 30 channel-symbol slots; peak real-feed stress remains unverified |
| Claude dashboard | get_snapshot supplies bounded data for Claude to present | PDF/chart is a fixed view; get_snapshot does not include live quote or open a live display subscription |

## Other stocks

The ten-symbol seed universe controls scheduled maintenance; it is not a whitelist. A first mention resolves the instrument and queues/fetches missing data. Further calls reuse the store. Coverage and latency depend on the provider, security type and listing history. Ambiguous names require a share class/ticker. Unknown/private/unsupported entities do not receive invented market prices. ETFs can have bars/news/actions while company fundamentals and earnings are not applicable.

Example: ask Claude to call get_snapshot with {"instrument":"MSFT","bars_days":365}, state pending sections and refresh once their jobs complete. The same applies to a resolvable supported stock outside the seed universe. Automatic scheduled refresh currently covers the configured seed symbols, not every stock ever queried.

## Why the Apple news looks broad

The adapters send AAPL through Alpaca's symbols filter, Finnhub's company-news symbol parameter and Marketaux's symbols parameter. Responses are saved under the requested instrument. The service merges URLs and sorts newest first, without ranking how much the story is actually about Apple. The normalized article currently drops raw vendor symbol/entity relevance metadata. The exposed min_relevance parameter is accepted but unused.

Therefore a vendor-returned AAPL-associated article can be mainly about Nvidia, Snap or Duolingo. The PDF alone does not establish whether each story mentions Apple in its full body, and the system does not store those full bodies. Marketaux sentiment does check the entity symbol against the requested ticker, so an AAPL score is not simply Nvidia's score; it can still come from an article whose main subject is Nvidia.

A cleaner future feed would retain vendor entity evidence and distinguish direct company news, sector/competitor context, and unverified relevance. Such filtering is not implemented in this explanation-only follow-up. No private sentiment model is proposed.

## How to explain the setup

"Claude is the presentation layer. Our local service identifies the stock, reads stored data and queues missing data from configured vendors. Workers normalize it, track coverage and save it for reuse. A separate gateway handles explicit live IEX trade and quote subscriptions. Each result carries sources and limitations."

Share the [architecture diagram as a PDF](../output/pdf/system-architecture.pdf) or [PNG](../output/system-architecture.png).

```mermaid
flowchart TD
    User[You ask about a supported ticker] --> Claude[Claude Desktop]
    Claude --> MCP[App: MCP tools and shared data service]
    MCP --> Store[Postgres metadata/content and Parquet bars]
    MCP -->|Missing data| Jobs[Postgres job queue]
    Jobs --> Worker[Worker and scheduler]
    Vendors[SEC, OpenFIGI, FMP, Alpaca, Finnhub, Marketaux; Tiingo fallback] --> Worker
    Worker -->|Validated data and coverage| Store
    Store -->|Cached data with sources and warnings| MCP
    MCP -->|Bounded snapshot| Claude
    Claude --> Dashboard[Fixed dashboard or PDF]
    IEX[Alpaca IEX live trades and quotes] --> Gateway[Singleton gateway]
    Gateway -->|Latest quotes| Store
    Gateway -->|Events via Postgres| Clients[Explicit SDK or REST SSE subscriptions]
```

Production licensing remains deferred. The system is an internal development data foundation, without trade execution.
