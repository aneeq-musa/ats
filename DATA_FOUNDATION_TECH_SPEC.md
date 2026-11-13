# ATS Data Foundation — Technical Specification (US Equities)

**Status:** Draft v3 · **Date:** 2026-11-12 · **Audience:** developers and AI coding agents who will build this module
**Source brief:** `High level flow.pdf`, Section 1 "Data foundation" (plus the architecture diagram)

> **Change log**
> - **v4 (2026-11-12): measured build-ready revision.** Phase 0 tests T-1, T-3, T-4, T-5, T-6, T-7, T-8, T-9, T-10, T-11, T-12 and T-13 were run on real keys, and T-15 round 1 compared vendors against seven events with primary-source citations (§4.13.7). Six design findings were folded into §6, §7.3, §11 and §14.2 (golden scenarios 9–18). Owner decisions are in §17: licensing review deferred, regular session only, ETFs included, Docker Compose deployment (§5.4), 10-symbol seed list, vendor sentiment only, MCP-first validation with a source shown on every answer (§12.8); the web console is deferred (§12.7). Corrections made along the way: the IEX volume share (§4.1) and the "consolidated" label on Databento's minute data (§4.13.7). Still open: T-2 (needs paid Alpaca), T-14 (deferred), and the T-15 follow-ups listed in Phase 0.
> - **v3 (2026-11-12): evidence audit.** Every external fact in the document was re-checked against a primary source (vendor docs, regulator pages, live API responses). Anything that could not be proven was **removed** or moved into a numbered **Phase 0 test** (§4.9). Corrections made: free Alpaca *historical* data can be consolidated SIP data (older than 15 minutes), not IEX-only; Finnhub's free tier has **no candles and no splits/dividends**; OpenFIGI's keyed limit is **250 requests/min**; Yahoo is rejected on licensing grounds; the 8-K timing rule and the XBRL `filed` field are described exactly as the sources state them. Estimates that were guesses (storage bytes per row, volume share of IEX, per-vendor rate limits) were deleted.
> - **v2:** accuracy framework added; **SpaceX corrected**: v1 wrongly said it was private (stale training knowledge, not searched). It trades as **SPCX** on Nasdaq since 2026-06-12.

> **How to read the evidence in this document**
> - **[V]** = read on a vendor's or regulator's own page, or observed in a live response, on 2026-11-12. Sources are listed in §4.10.
> - **Vendor claim** = a vendor describing its own product. Recorded as a claim, never as a fact.
> - **Not found** = the primary source was read and does not say. We do not guess.
> - **[DESIGN]** = a choice this specification makes. It is a decision, not a fact about the world.
> - **T-n** = a Phase 0 test (§4.9). A build step may not depend on a value that only exists as a test item until that test passes.
>
> Prices and limits change. They live in config (§13), never in code.

---

## 0. Summary and the storage question

### 0.1 What we are building

A **Data Foundation module** that is a reusable *tool*. Give it a stock ("Apple", "TSLA", "AAPL") and it can return, for that one instrument:

reference and context data · fundamentals · earnings · news · sentiment · real-time prices, trades and quotes · historical bars at any granularity and any date or time window.

Everything downstream (charting, research, backtesting, strategy runtime, risk, execution, the AI assistant) must call it through **one stable interface** and never talk to a vendor directly. That is how a vendor gets replaced later without rework.

### 0.2 The storage question: store everything, or query when needed?

**Neither extreme. Use a coverage-tracked, read-through local store ("lazy-fill cache with a ledger").**

| Option | Verdict | Why |
|---|---|---|
| Query the vendor on every request | ❌ | Burns free-tier quotas (verified examples: Alpha Vantage 25 requests/day, EODHD 20 calls/day, Marketaux 100/day, Tiingo 50/hour and 1,000/day, Alpaca 200 calls/min [V, §4.1]), is slow, hits vendor outages, and a backtest that reruns the same range 100 times pays 100 times. The brief also requires protecting live operation from long research downloads. |
| Bulk-download all history for all stocks up front | ❌ for intraday, ✅ for daily | Daily bars are one row per symbol per session, so a full-universe daily history is small. Minute bars are 390 rows per symbol per regular session (arithmetic from the 9:30–16:00 session [V, §4.5]), so universe-wide minute history is a large fetch (row counts in §7.6; bytes per row must be measured, T-12). The cost that matters is **fetch time and quota**, and most symbols will never be asked about. |
| **Read-through store with a coverage ledger** | ✅ **Chosen** | Store each fetched range locally in a columnar file. Record in a **ledger** exactly which `(instrument, dataset, timeframe, adjustment, time range)` we hold. A query is answered from the store. Only the *missing gaps* go to the vendor, then they are saved. Every repeat query is free and fast. |

The rules that make it work:

1. **Store the finest granularity once, derive the rest.** Keep **1-minute bars** and **daily bars** as canonical. Any other timeframe (5m, 15m, 1h, weekly, monthly) is *aggregated at query time* from those. "Apple 2024", "Jan–Mar 2024", "April 1–2", "April 1 09:31–09:51" are all slices of the same stored data. Nothing is fetched twice.
2. **Hydrate on first mention.** The first time a ticker is requested, a **hydration job** pulls the cheap, high-value data immediately (reference, full daily history, corporate actions, fundamentals, earnings, recent news). Minute history backfills in the background at lower priority. Callers get partial data plus an honest `coverage` report instead of waiting.
3. **Tick data (trades and quotes) is never bulk-stored.** One liquid stock produces millions of quotes a day. Fetch only the requested window and cache it with a TTL and eviction. Everything else is permanent.
4. **Closed ranges are immutable; the open edge is volatile.** A fully past session is stored once. The most recent session, and anything the vendor may restate, is re-fetched on a TTL.
5. **Store raw prices plus corporate actions.** Compute split- and dividend-adjusted series at query time. Never persist only a vendor's adjusted series, because it silently changes when new splits occur.

### 0.3 Provider direction in one table

Full evidence is in §4. Nothing here is a purchase recommendation: production vendor choice is decided by licensing answers (T-14) and the accuracy bake-off (T-15).

| Phase | Market data | Fundamentals / filings | Earnings | News and sentiment | Identifiers |
|---|---|---|---|---|---|
| **Dev (internal use only)** | **Alpaca free**: historical bars with `feed=sip` when `end` is ≥ 15 min old; live data is IEX-only, ≤ 30 symbols [V] | SEC EDGAR [V] | Actual release: SEC 8-K Item 2.02 [V]. Schedule/estimates: **undecided** (T-8) | Alpaca news, Marketaux free, Finnhub free company news [V] | SEC `company_tickers_exchange.json`, OpenFIGI [V] |
| **Production** | Primary + independent second vendor for cross-validation, chosen from Databento, Massive, Alpaca Algo Trader Plus by T-14/T-15 [V candidates] | EDGAR plus (optionally) a normalized vendor | Chosen via T-8/T-14 | Chosen via T-14 | Same, plus vendor symbology |

> ⚠️ **Accuracy.** No independent benchmark of vendor accuracy was found, and every vendor accuracy statement is a self-description (§4.13). So accuracy is **measured by us** (two-vendor reconciliation, reference checks, a Phase 0 bake-off), not assumed. Yahoo/yfinance is rejected on licensing grounds (§4.2). Free *live* data is IEX-only (a single exchange), so free live volume is not consolidated volume [V].

> ⚠️ **Licensing is the biggest hidden risk, not price.** Verified wording: Massive plans are "individual use only"; Tiingo is "internal use only" (Business $50/month = internal commercial use); Twelve Data individual plans are individual use only; EODHD separates personal from commercial/B2B plans; Yahoo's terms bar commercial reuse; Databento says most datasets are redistributable after 24 hours (per-dataset terms). Alpaca's, Finnhub's, FMP's and Marketaux's terms were **not retrieved** (T-14). The product is commercial, so before any user outside the dev team sees vendor data, get **written confirmation of display and redistribution rights** (§4.11). The architecture enforces this with a `license_class` flag per provider (§8.3).

---

## 1. Scope, assumptions, non-goals

### 1.1 In scope (this module)

- US-listed **stocks**: common stock and ADRs. The schema keeps an `instrument_type` enum so ETFs can be added later without migration.
- Datasets: **reference/context, fundamentals, earnings, news, sentiment, corporate actions, real-time (prices, trades, quotes), historical bars, historical trades/quotes (on-demand)**.
- Ingestion with validation, storage, the coverage ledger, the fetch planner, the real-time pipeline, and the query interface (library, REST, LLM tool schema, CLI).
- Operational basics owned by this module: provider health, rate limiting, budgets, job queue, freshness and readiness reporting.

### 1.2 Explicit non-goals (for now)

Crypto, futures, options, FX, non-US exchanges, broker connectivity, order execution, portfolio and risk logic, charting UI, backtester, strategy builder. The data module must be *consumable by* these, but must not contain them.

### 1.3 Assumptions (flag to the owner if wrong)

| # | Assumption | If wrong |
|---|---|---|
| A1 | Markets are **US equities, NYSE/Nasdaq/Cboe sessions, `America/New_York`**. Regular session 09:30–16:00 ET. | Your example "9:15 to 9:51" is the **NSE (India) open**. In the US 09:15 ET is *pre-market*. Every time-window query must carry an explicit timezone. The exchange calendar is a pluggable component (§6.3), so other venues can be added later. |
| A2 | Implementation language **Python 3.12**, because the quant and data ecosystem is Python-first. | Only the contracts in §6, §8, §12 matter. They are language-neutral. |
| A3 | **Postgres in Docker** (Supabase not needed, §5.4) for relational data, **Parquet on object storage or local disk + DuckDB** for bars. | `BarStore` is an interface (§7.4). TimescaleDB or ClickHouse can replace the Parquet implementation. |
| A4 | Single-region deployment with a small number of concurrent users and active tickers at MVP **[DESIGN assumption]**. | Set real thresholds for queue and storage changes from the load test in §14 (no threshold is assumed here). |
| A5 | Some entities users name have **no market data** (private companies) and some are **newly listed** with short history. Example of the latter: **SpaceX listed on Nasdaq as SPCX on 2026-06-12 [V]**, so on 2026-11-12 it has about five months of history, dual-class shares (Class A is the one that was sold to investors [V, §4.7]), and vendor symbol mappings that may lag (**unverified**, T-4/T-10). The resolver must never guess a ticker for a private company and must bound new listings at their listing date (§6.1). | n/a |

---

## 2. Requirements derived from the brief

The PDF's Data foundation section is short but carries hard constraints. Each becomes a traceable requirement (`R-n`) used in tests (§14).

| ID | Requirement (quoted or paraphrased from the brief) | Where addressed |
|---|---|---|
| R1 | "Historical research and live operation should access data through a **consistent product interface**." | §12 |
| R2 | "Do not try to support every instrument, timeframe and provider immediately." | §1, §15 phasing |
| R3 | "A working broker connection does not establish that a specific historical or live feed is usable." Data must not depend on a broker. | §8 (providers are data-only, brokers are separate) |
| R4 | "History and live data can have different meanings even when labels look alike." | §10.4 (bar provenance, reconciliation) |
| R5 | "**Separate long research downloads from time-sensitive operation** and test recovery under the intended workload." | §9.3 priority queues and isolated worker pools |
| R6 | "Historical context must contain **only information available at the time being studied**." | §6.5 point-in-time model, `as_of` parameter |
| R7 | "Make supported markets, coverage, timeliness, limitations and cost **understandable to the user**." | §12.4 `data_status`, §7.3 ledger |
| R8 | "A researcher or strategy can **tell whether the required data is available, appropriate and ready to use**." | §12.4 readiness report |
| R9 | "Select sources according to the intended strategy and workload." | §8.4 routing policy |
| R10 | Shared data services give "historical and **real-time access**" to every downstream block. | §10, §12 |

---

## 3. Lessons from QuantRocket

QuantRocket is a self-hosted, Docker-based platform driven from CLI and Jupyter (docs reviewed at [quantrocket.com/docs](https://www.quantrocket.com/docs/)). The facts below come from that documentation [V].

### 3.1 What to borrow

| QuantRocket idea | What it does | Our version |
|---|---|---|
| **Securities master with a permanent `sid`** (built on OpenFIGI identifiers) | One stable internal ID joins all data across vendors and survives ticker changes. | `instrument_id` plus a time-versioned `instrument_identifier` table (§6.2). |
| **Collect, then query**, as separate steps | Collection fills a database. Queries only read it. | Same split internally: planner and workers *collect*, the query path *reads*. |
| **Priority queue for collection** | Scheduled or live-adjacent collections run first. Bulk collections wait. Only one collection runs at a time per vendor connection. | Four priority classes with per-provider concurrency caps (§9.3). |
| **Sharding of large intraday databases** (by year, month, day, time, sid) | Keeps intraday data manageable. | Partition by `timeframe / instrument / year` (§7.2). |
| **History databases configured by bar size and universe; configs are immutable** | Changing a definition means a new database. Avoids silent semantic drift. | Schema versioning for stored bars. Changed semantics produce a new `schema_version`, never an in-place edit. |
| **Unified `get_prices`** over history, real-time aggregates and bundles | One query call regardless of where the data lives. | `get_bars` (§12.2). Its answer may come from history, live aggregates, or both stitched. |
| **Point-in-time fundamentals** | Fundamentals keyed to when they were knowable. | `available_at` on every fact (§6.5). |
| **Real-time tick DB → aggregate DB → WebSocket stream** | Ticks aggregate into bars and stream out to clients. | §10 pipeline. |
| **Encrypted credential store; single gateway for all services** | Central secrets, one entry point. | Secrets manager plus one API gateway (§13). |
| **Data Browser GUI** | Inspect securities, prices, fundamentals visually. | A minimal `data_status` page and CLI (§12.4). |

### 3.2 What to avoid (why QuantRocket is "almost impossible for a normal person")

| QuantRocket friction | Our answer |
|---|---|
| The user must **pre-declare** databases, bar sizes, universes and collection schedules before any query works. | **Zero-config hydration.** Ask for a ticker and the system works out what it needs. Power users can still pre-warm universes. |
| CLI and Docker Compose first. Intended users are quant developers. | Library, REST and LLM-tool first. CLI is a thin wrapper. |
| Tied to Interactive Brokers (IB Gateway restarts, 2FA, per-gateway rate limits) for most data. | Vendor-neutral, data-only adapters. No broker in the data path (R3). |
| Coverage is implicit. You find gaps when a query returns nothing. | **Coverage is a first-class, plain-language output** (§12.4). |
| Licensing and account-size limits are baked into its commercial model. | Not applicable, but we face the same issue through vendor licenses (§4.11). |

---

## 4. Provider research (verified facts only)

### 4.0 Evidence rules for this section

- **[V]** = read on the vendor's or regulator's own page, or observed in a live response, on **2026-11-12**. The source URL is in §4.10.
- **Vendor claim** = something a vendor says about its own product (for example accuracy, coverage, uptime). We record it as a claim, never as a fact.
- **Not found** = the primary source was read and does not state it. We do not guess.
- **Test T-n** = a check that must be run in Phase 0 (§4.9) because no primary source could settle it. Nothing in the build may depend on a value that is only a Test item until that test passes.
- No third-party blog, comparison site, or forum is used as a fact in this section. Forum posts appear only where explicitly labelled *anecdotal*.

Prices and limits change often. They live in `config/providers.yaml`, never in code.

### 4.1 Market data vendors

#### Alpaca [V]

| Topic | Verified fact |
|---|---|
| Live data, free plan | "Our free market data offering includes live data only from the IEX exchange." SIP data requires the Algo Trader Plus subscription ($99/month) |
| **Historical SIP on free plan** | "For historical queries, the `end` parameter must be at least 15 minutes old to query SIP data without a subscription." Violating it returns "subscription does not permit querying recent SIP data". **So free historical queries can return SIP (consolidated) data if older than 15 minutes.** The bars endpoint's default `feed` is `sip` |
| Limits | Free: 200 historical calls/min, WebSocket 30 symbols. Algo Trader Plus: 10,000 calls/min, unlimited WebSocket symbols. Historical data since 2016 on both |
| Bars API (`stockbars`) | `limit` default 1,000, **max 10,000**, counted across all symbols. `page_token` pagination. `adjustment`: `raw` (default), `split`, `dividend`, `spin-off`, `all`. `feed`: `sip` (default), `iex`, `otc`, `boats`. `timeframe`: `1-59Min`, `1-23Hour`, `1Day`, `1Week`, `1,2,3,4,6,12Month`. Results sorted by symbol first, then timestamp |
| Timestamp convention | "The timestamp of the bar is the left side of the interval"; minute bars are start-inclusive, end-exclusive; daily bars are truncated to the New York day |
| WebSocket | Channels: `trades`, `quotes`, `bars` (includes pre-market and after-hours trades), `dailyBars`, `updatedBars` (late-trade revisions), `statuses` (halts), `corrections`, `cancelErrors`, `lulds`, `imbalances`. Feeds: `v2/sip`, `v2/iex`, `v2/delayed_sip`, `v1beta1/boats`, `v1beta1/overnight` |
| News | `GET /v1beta1/news`; `limit` 1–50; `start`/`end`; `symbols`; `sort`; `include_content`; `page_token`. Fields: `id, headline, author, created_at, updated_at, summary, content, images, symbols, source, url`. Default window needs real-time access, otherwise ends 15 minutes ago. **Not found:** history start, plan restrictions, content provider |
| Corporate actions | `GET /v1/corporate-actions`; 16 types (forward/reverse/unit splits, cash/stock dividends, spin-off, redemption, name change, worthless removal, rights distribution, partial call, reorganization, capital gains distribution, cash/stock/stock-and-cash mergers). Fields include `ex_date`, `process_date`, `old_rate`/`new_rate` (splits), `rate` (dividends). `limit` 1–1,000. Alpaca states it has "no guarantees on the creation time of corporate actions". **Not found:** history start |
| Assets | `GET /v2/assets`; `status` active/inactive (all statuses included by default); includes `cusip`. **No listing-date field.** Not stated whether delisted securities appear |
| **WebSocket limits [V, measured 2026-11-12, free plan, `/v2/iex`]** | Subscribing to 31 symbols returned `{"T":"error","code":405,"msg":"symbol limit exceeded"}`; 30 symbols succeeded. The 30-symbol cap is **shared across channels**: after subscribing trades on 30 symbols, subscribing quotes on the same 30 returned 405. A **second simultaneous connection** authenticated with the same keys returned `{"code":406,"msg":"connection limit exceeded"}` (one connection per account). Reconnect after close: authenticated in 0.15 s. |
| **Live message rate [V, one sample]** | 30 symbols, trades only, 30 s window at 13:23 ET on a trading day: 387 trade messages (IEX feed). Message fields seen: `T,S,i,x,p,s,c,z,t` (t has nanosecond precision). Not a rate guarantee. |
| Not found | Commercial/display-to-end-users terms (see §4.11, deferred) |

**Measured on 2026-11-12 with a free paper-account key (harness tests T-1, T-3, T-4):**

| Finding | Evidence |
|---|---|
| Free key returns **SIP** minute bars back to 2016 | AAPL `1Min`, `feed=sip`, 2016-01-04: HTTP 200, 718 bars (390 regular-session + 328 outside the regular session; first bar 09:00Z = 04:00 ET) |
| **Extended-hours bars are included in history** | Same response; also March 2023: 17,445 bars vs 8,970 regular-session bars (**1.95×**) |
| The 15-minute recency rule behaves as documented | `end=now` → **HTTP 403** `{"message":"subscription does not permit querying recent SIP data"}`; `end=now−20 min` → HTTP 200 |
| IEX is a small slice of SIP volume (one symbol, one day) | **Corrected 2026-11-12.** AAPL 2026-11-05 regular session (09:30–16:00 ET, 390 minute bars): SIP volume **58,016,478** vs IEX **3,414,919** = **5.89%**. (The earlier figure "71,409,101 / 4.78%" in this row could not be reproduced and is withdrawn.) For the same day the SIP 1Day bar is 75,846,688 and the SIP minute bars summed over all hours are 75,843,492, so **the daily bar includes extended hours**. One stock, one day, **not** a market-wide share. On COST 2023-12-27 IEX was 27,263 of 1,582,530 (1.72%), so the share varies a lot by stock |
| `end` is **inclusive** of a bar starting at `end` **[V, measured 2026-11-12]** | AAPL 1Min, `start=2026-11-05T14:30:00Z`, `end=2026-11-05T14:35:00Z` returned 6 bars (14:30 through 14:35) on both `sip` and `iex`. With `end=14:34:30Z` the last bar was 14:34. Our canonical interval is start-inclusive, end-exclusive, so the adapter must request `end = (our_end − 1 bar)` or drop bars with `t >= our_end`. |
| Throughput | One month (March 2023, 17,445 rows): 2 pages, 0.61 s, 0 rate-limit retries. Extrapolated (not measured): ten years ≈ 210 pages ≈ 64 s |
| News history and sources | AAPL earliest article `2015-01-01T19:14:12Z`; in the latest 50, `source` was `benzinga` (28) and `fiscal.ai` (22); `content` absent by default; free key had access |
| Corporate action matches the issuer | AAPL forward split: `ex_date 2020-08-31`, `old_rate 1`, `new_rate 4`, `record_date 2020-08-24`, `payable_date 2020-08-28` (matches Apple's release, §4.8) |
| **Corporate-actions history starts around 2016** | KO cash dividends: none returned for 1990–2015, 20 for 2016–2020 (earliest `2016-03-11`); JNJ none for 1990–2005; AAPL splits 2000–2014: none. (I did not independently verify those issuers' pre-2016 dividend and split histories, so this reads as "Alpaca returns nothing before 2016", not as proof of the issuers' histories.) **Consequence: pre-2016 adjustment factors need another source** |
| `/v2/assets` | 33,565 us_equity assets: 14,413 active, **19,152 inactive** (inactive assets are included by default); fields include `exchange`, `status`, `tradable`; **no listing-date field** |
| **SPCX** | Present in `/v2/assets`: `Space Exploration Technologies Corp. Class A Common Stock`, NASDAQ, active, tradable |

#### Massive (formerly Polygon.io) [V]

| Topic | Verified fact |
|---|---|
| Rename | Polygon.io became Massive.com on 2025-10-30. `api.polygon.io` keeps working "for an extended period" with `api.massive.com` in parallel; the vendor says it will phase out the old endpoints "in the new year" with notice |
| Plans (names, data delay, history) | Basic: end-of-day, 2 years. Starter: 15-min delayed, 5 years. Developer: 15-min delayed, 10 years. Advanced and Business: real-time, all history. Aggregates "date back to September 10, 2003" |
| Prices seen on the pricing page | Stocks Advanced **$199/month** (individual use only); Financials & Ratios **$29/month** (individual use only); Benzinga news and analyst ratings **$99/month per dataset**. **Not found:** prices for Basic, Starter, Developer, Business |
| Aggregates API | `adjusted` default true (adjusted for **splits**; `false` returns as-printed). `limit` default 5,000, **max 50,000**. `from`/`to` inclusive (YYYY-MM-DD or ms). Timestamp `t` = **start** of the window. Times in ET. Bars may cover pre-market, regular and after-hours. **No bar is produced for an interval with no eligible trades.** Bars use "qualifying trades that meet specific conditions", **the conditions are not listed** |
| Endpoint families | Tickers, Aggregates (custom bars, daily market summary, previous day), Snapshots, Trades & Quotes, Corporate Actions (IPOs, splits, dividends, ticker events), Fundamentals (balance sheet, cash flow, income, ratios, short interest, short volume, float), News, Technical Indicators |
| Business tier | Intraday is "real-time FMV + EOD SIP", i.e. fair market value, not the full SIP tape |
| Licensing | Listed plans are "Individual use only"; business plans quoted separately |
| Vendor claims (unaudited) | SIP + direct exchange feeds, 55+ venues, 100% of US volume; survivorship-bias-free; corporate actions back to 2008; corrections retained; 99.99% uptime over 90 days |
| Not found | Rate limits per plan (the quickstart page states none); free-tier call limit |

#### Databento [V]

| Topic | Verified fact |
|---|---|
| Pricing model | Historical data metered by **uncompressed binary size**, rates published per GB in the data catalog. "Historical data starts from $0.40/GB". Only time-series data is billed; metadata and symbology are free. `Historical.metadata.get_cost` estimates cost before requesting. Batch downloads are billed once and re-downloadable for 30 days; **duplicate streaming requests are billed again** |
| Plans | Usage-based (pay as you go). **Standard $199/month**: live data, no license fees, L0 history 16+ years, 1 year of L1. **Plus $1,750/month** (annual contract; adds external distribution). **Unlimited $4,500/month** (annual contract). Usage-based live US equities not available. $125 free credits, expire after 6 months, one set per team |
| US equities | Vendor page says "history begins 2018"; **measured 2026-11-12 via `get_dataset_range` this is true only for individual-venue feeds** (XNAS.ITCH, XNYS.PILLAR, ARCX.PILLAR, XASE.PILLAR, BATS.PITCH, EDGX.PITCH: 2018-05-01). **Consolidated-style datasets start later:** EQUS.MINI and DBEQ.BASIC 2023-03-28; EQUS.SUMMARY and XNAS.BASIC 2024-07-01; IEXG.TOPS, XNYS.TRADES, MEMX.MEMOIR 2023-03-28. Security-master mappings from 2005 (CUSIP, FIGI, ISIN, CIK). Direct-feed sourced |
| Redistribution | "Most of our datasets can be redistributed internally or externally after 24 hours"; per-dataset terms are in the License manager |
| Vendor claims (unaudited) | Sources all US equities from direct proprietary feeds only (18 feeds, 60+ venues, no SIP); consolidated end-of-day OHLCV covers 100% of daily volume; adjustment factors back-adjust end-of-day prices |
| Not found | US-equities price per GB (requires `get_cost` or the batch tool); exact trade-condition rules for OHLCV bars; uptime or audit data |

**Measured on 2026-11-12 with a free-credit key (harness test T-6; `get_cost` / `get_billable_size` are free metadata calls):**

| Dataset (schema) | Range start | AAPL, one year (2024-07-02 → 2025-07-02) | AAPL, full range | Billable bytes (1 yr) | Effective $/GB |
|---|---|---|---|---|---|
| EQUS.MINI `ohlcv-1m` | 2023-03-28 | $0.0815 | $0.2718 | 7,293,216 | $11.18 |
| EQUS.MINI `ohlcv-1d` | 2023-03-28 | $0.00039 | $0.00143 | 14,000 | $27.94 |
| EQUS.SUMMARY `ohlcv-1d` (no `ohlcv-1m`: API returns 422) | 2024-07-01 | $0.00039 | $0.00093 | 14,000 | $27.94 |
| DBEQ.BASIC `ohlcv-1m` | 2023-03-28 | $0.3424 | $1.5555 | 10,504,872 | $32.60 |
| DBEQ.BASIC `ohlcv-1d` | 2023-03-28 | $0.00313 | $0.01245 | 42,000 | $74.51 |

Observations: (1) the headline "from $0.40/GB" is a floor; **effective rates here were $11–$75/GB** depending on dataset and schema. (2) Daily bars cost 14,000 bytes for one year on EQUS (250 rows × 56 bytes if one row per session) but **42,000 bytes on DBEQ.BASIC, three times as many rows**, which is consistent with DBEQ.BASIC returning separate rows per venue rather than one consolidated series; **confirm in T-15 before using it as a price source**. (3) Cost is for AAPL only, a liquid symbol; other symbols are not measured. (4) `get_cost` is Databento's estimate, not an invoice.

#### Tiingo [V]

| Topic | Verified fact |
|---|---|
| Plans | Starter $0: 50 requests/hour, 1,000/day, 500 unique symbols/month, 1 GB/month. Power $30/month ($300/year): 10,000/hour, 100,000/day, 110,497 symbols, 40 GB. **Business $50/month ($499/year) "for internal commercial use"**. Both individual plans are "Internal Use Only" |
| Data | EOD price history 30+ years. Fundamentals are an add-on (5 yrs on Starter, 15+ on Power). News: 3 months queryable history; up to 15 years for commercial clients on request |
| IEX | Historical intraday volume is "the number of shares traded on IEX only". Since 2025-02-01 the full TOPS feed requires a signed IEX market-data agreement. Tiingo recommends its 24x5 Consolidated feed as the successor to IEX Derived |
| Not found | Which plan includes IEX intraday; rate limit for intraday |

#### EODHD [V]

| Plan | Price | Verified contents |
|---|---|---|
| Sandbox (free) | $0 | 20 calls/day (+500 one-time bonus), 20 requests/min, 1 year EOD, 15-min delayed live, dividends and splits, news and sentiment. **Excludes** intraday, WebSocket, fundamentals, insider, corporate calendar, screener |
| EOD Historical | $19.99/mo | 100,000 calls/day, 1,000 requests/min, 30+ years EOD, news |
| EOD + Intraday | $29.99/mo | Adds intraday and technical indicators |
| Fundamentals | $59.99/mo | Adds fundamentals, insider transactions, corporate calendar. **No intraday** |
| ALL-IN-ONE | $99.99/mo | All core features |

"Personal Plans" vs "Commercial / B2B Plans" are separate; B2B terms are not stated on the page.

#### Twelve Data [V]

Basic (free): 8 API credits/min, 800/day, WebSocket trial symbols only. Grow $29/$49/$79, Pro $99/$149/$229, Ultra $329/$499/$999 per month by tier. Individual plans are "Individual use only" (personal, internal, non-commercial). Business "Enterprise" $1,099/month, external distribution allowed. **Not found:** US equities history depth, news. Not a primary candidate.

#### Alpha Vantage [V]

Free: 25 API requests/day. Premium: $49.99 (75/min) to $249.99 (1,200/min); premium removes daily limits. Not a primary candidate.

#### Finnhub [V, from the vendor's own OpenAPI file `finnhub.io/static/swagger.json`]

Each endpoint carries `freeTier` / `premium` flags in that file:

| Endpoint | Vendor flag |
|---|---|
| `/stock/candle` | **"Premium Access Required"**. Description: daily data adjusted for splits; intraday unadjusted; only 1 month of intraday per call |
| `/stock/split`, `/stock/dividend`, `/stock/dividend2` | **Premium required** |
| `/news-sentiment`, `/stock/social-sentiment`, `/stock/price-target` | **Premium required** |
| `/company-news` | Free: "1 year of historical news and new updates" (North American companies only) |
| `/calendar/earnings` | Free: "1 month of historical earnings and new updates". EPS and revenue are non-GAAP (adjusted) |
| `/stock/earnings` | Free: "Last 4 quarters" |
| `/quote`, `/stock/profile2`, `/stock/symbol`, `/stock/financials-reported`, `/calendar/ipo` | No premium flag in the file |

**Not found:** free-tier rate limit (not in the file; the rate-limit page returned no text), commercial terms, paid prices. **So Finnhub's free tier has no candles and no splits/dividends: it cannot serve as a price source.**

#### Financial Modeling Prep [V from FMP's own web pages]

The pricing page itself returned HTTP 403 to automated fetch; the following comes from FMP-domain pages returned in search results (not independent verification): Basic $0, **250 calls/day**, 5 years of history, US only, 5 quarters of statements, end-of-day, profile/reference, 150+ endpoints; some Basic endpoints restricted (e.g. historical market cap limited to one month). **Conflict inside FMP's own pages:** one says a rolling 30-day limit updating daily, another says reset every 24 hours with `429` on excess. **Not found:** paid prices, earnings-calendar availability on free, display/commercial terms. → T-8.

#### Marketaux [V]

| Plan | Price/mo (annual billing) | Requests/day | Articles per request |
|---|---|---|---|
| Free | $0 | **100** | **3** |
| Basic | $29 ($24) | 2,500 | 20 |
| Standard | $49 ($41) | 10,000 | 50 |
| Pro | $99 ($83) | 25,000 | 100 |
| Pro 50K | $199 ($166) | 50,000 | 100 |

Sentiment is "between -1 and +1"; an entity's `sentiment_score` is the average sentiment of its highlighted text. Result sets cap at 20,000 per query. News feeds and entity search are on all plans; entity stats and trending entities are "Standard and above". **Not found:** news history depth, terms of use (the Terms page was not opened).

#### 4.1.1 Measured on free keys, 2026-11-12 (harness T-5, T-7, T-8, T-9 plus a follow-up probe) [V]

Each row is a real response from our own free-tier keys. "Not tested" means exactly that.

| Vendor | Endpoint tested | Result |
|---|---|---|
| **Massive** | AAPL daily bars, 2026-11-01..11-12 | **200**, bars returned (e.g. close 355.63, `t`=1794373200000 ms, fields `o,h,l,c,v,vw,n`) |
| Massive | AAPL daily bars, 2024-04-01..04-10 and 2021-04-01..04-10 | **403** `NOT_AUTHORIZED`: "Your plan doesn't include this data timeframe" |
| Massive | AAPL minute bars (2024-04-02 and "today") | **403** same message. Free plan cannot get minute bars |
| Massive | rapid calls | Calls 1–5 got 403s (not throttled); the **6th call within about 1 s got 429**, with no rate-limit headers and no `Retry-After`. Consistent with a 5-calls/min free limit but **the number itself is not stated by the vendor in anything we read**. Where the free history cutoff lies between 2024-04 and 2026-11 is **not tested** |
| **Finnhub** | `/quote` | 200; headers `X-Ratelimit-Limit: 60`, remaining and reset returned |
| Finnhub | 60 rapid `/quote` calls | calls 1–59 got 200, **call 60 got 429** (headers show remaining 0), about 6 s after a handful of earlier calls in the same run. Consistent with the `X-Ratelimit-Limit: 60` header (60 per window; the window length was not measured) |
| Finnhub | `/stock/candle`, `/stock/split` | **403** "You don't have access to this resource" (confirms premium) |
| Finnhub | `/news-sentiment` | **403** (premium) |
| Finnhub | `/stock/earnings` AAPL | 200, **4 rows** (last 4 quarters, as documented) |
| Finnhub | `/calendar/earnings` (no symbol) 120-day window | 200, **1,500 rows, dates 2026-11-05..2026-11-12 only** (the 1,500 count may be a cap; not confirmed) |
| Finnhub | `/calendar/earnings` AAPL for all of 2025 and all of 2022 | 200 but **empty** (consistent with free = 1 month of history) |
| Finnhub | `/company-news` AAPL, a 3-year window | 200, 248 rows, **earliest 2026-11-08** (looks capped to recent items) |
| Finnhub | `/company-news` AAPL, weeks in 2025-06 and 2023-06 | 200 but **empty**. So company news older than ~17 months is **not available** on free; the vendor-stated 1-year window was not tested at its boundary |
| Finnhub | `/stock/profile2` SPCX | 200: name "Space Exploration Technologies Corp", exchange Nasdaq, **ipo 2026-06-12**, so Finnhub knows the new listing |
| Finnhub | `/stock/metric`, `/stock/financials-reported` AAPL | 200 both (contents not yet inspected) |
| **FMP** | `profile` SPCX | 200, `ipoDate` **2026-06-12** |
| FMP | EOD prices AAPL (stable) | 200; most recent row **2026-11-12 (today)**; a bulk request returned 2,723 rows starting 2016-01-04 (depth beyond that **not tested**) |
| FMP | income statement AAPL, `limit=5`, quarterly and annual | **200**, 5 periods (latest quarter 2026-09-26) |
| FMP | income statement quarterly, larger `limit` | **402** "values for 'limit' must be between 0 and 5 based on your current subscription" |
| FMP | earnings calendar, wide `from` | **402** "value set for 'from' is not available under your current subscription"; legacy v3 path **403** (only for subscribers before 2025-08-31) |
| **Tiingo** | IEX 5-min, EOD 2016 | **200 both**; **news 403** "You do not have permission to access the News API" |
| **EODHD** | EOD 2016 and last 30 days | **200**; header `X-RateLimit-Limit: 1200` (meaning of the 1,200 not confirmed) |
| EODHD | intraday 5m, fundamentals | **403** "Only EOD data allowed for free users" |
| **Marketaux** | news AAPL, free key | **200**; 3 articles returned (matches the documented 3/request); `found` = 128,265 AAPL articles; headers `x-ratelimit-limit: 30`, remaining 29 (unit of the 30 not stated; the pricing page says 100 requests/day); each entity carries `sentiment_score` and `highlights` |

**What this changes:** (1) Finnhub free cannot supply earnings history (4 quarters) or sentiment. (2) FMP free supplies 5 statement periods and EOD prices, nothing deeper. (3) Massive free is daily-only with a limited window. (4) Tiingo free has no news. So **no free vendor supplies deep earnings estimates, historical consensus, or sentiment**. For the MVP the deep, point-in-time source for fundamentals and actual earnings is **SEC EDGAR** (T-10), and in-house sentiment is computed from stored news text (§4.12).

### 4.2 Yahoo Finance / yfinance (rejected)

Evidence, all [V]:
- yfinance's own README: "not affiliated, endorsed, or vetted by Yahoo", "intended for research and educational purposes", and "the Yahoo! finance API is intended for personal use only."
- Yahoo's general Terms of Service, Section 2(e): "you may not access or reuse the Services, or any portion thereof, for any commercial purpose." Section 2(d)(ix) prohibits access "using any automated means, devices, programs, algorithms or methodologies." Section 2(h) prohibits reproducing or distributing content.
- Caveat: these are Yahoo's general terms. Whether a separate Finance data license exists was **not found**. Either way Yahoo has published no commercial data license for us to rely on.

**Decision: Yahoo/yfinance is rejected as a data source for this product on licensing grounds, which are sufficient by themselves.** Data-accuracy complaints about Yahoo exist in forum posts (missing dividends, unadjusted rights issues, spurious jumps); these are *anecdotal* and are not what the decision rests on. It may be used only as a developer's local sanity probe, behind `license_class=PERSONAL`, never ingested into the store.

### 4.3 Fundamentals, earnings, reference: SEC EDGAR [V]

| Topic | Verified fact |
|---|---|
| Access rules | Maximum **10 requests/second**; the SEC "reserves the right to limit request rates". Declare a `User-Agent` with a company name and administrative contact email. "The SEC does not allow botnets or automated tools to crawl the site." No technical support. No API key or authentication. CORS not supported. **Observed 2026-11-12:** an automated fetch of `company_tickers_exchange.json` returned a "Request Rate Threshold Exceeded" page, so throttling is real and our client must declare a `User-Agent` and stay well under the limit |
| APIs | `data.sec.gov/submissions/CIK##########.json`; `.../api/xbrl/companyconcept/CIK##########/us-gaap/<Tag>.json`; `.../companyfacts/CIK##########.json`; `.../frames/us-gaap/<Tag>/<unit>/<period>.json` |
| Bulk | `companyfacts.zip` and `submissions.zip`, recompiled nightly at about 3:00 a.m. ET |
| Latency | JSON updates as filings are disseminated: typically under 1 second (submissions) and under 1 minute (XBRL APIs); longer at peak filing times |
| **XBRL fact fields (observed live, Apple `Revenues`)** | `start, end, val, accn, fy, fp, form, filed, frame`. **`filed` is a date only (e.g. `2018-11-05`), with no time.** The same fact reappears in later filings (the FY2016 values returned carry accession `0000320193-18-000145`, a 2018 10-K), so a point-in-time series must take the **earliest** `filed` per (concept, period) and keep later values as restatements |
| **Submissions fields (observed live, Apple)** | `filings.recent` arrays include `accessionNumber, filingDate, reportDate, acceptanceDateTime, form, items, isXBRL, primaryDocument`. **`acceptanceDateTime` has a time, in UTC** (e.g. `2026-11-02T21:30:23.000Z`). `items` lists 8-K items (e.g. `2.02,9.01`). Older filings are in extra files listed under `filings.files` |
| `company_tickers_exchange.json` | JSON object with a `data` array of rows `[cik, name, ticker, exchange]` (e.g. `[320193, "Apple Inc.", "AAPL", "Nasdaq"]`). Exchange names include `TXSE` and `CBOE` |
| Form 8-K rules (SEC form text) | A report is due "within four business days after occurrence of the event". Item 2.02 is "Results of Operations and Financial Condition". Information furnished under Item 2.02 or 7.01 "shall not be deemed to be 'filed'". |

**Measured on 2026-11-12 (harness test T-10, declared User-Agent, 4 requests):** `company_tickers_exchange.json` has 10,414 rows (fields `cik, name, ticker, exchange`; exchanges: Nasdaq 4,356, NYSE 3,262, OTC 2,568, null 172, CBOE 44, TXSE 12). **SPCX is present** (CIK 1181412, Nasdaq). For AAPL's `us-gaap:Revenues` concept the earliest-`filed` rule produced 11 periods, **all 11 joined to an `acceptanceDateTime`** through `accn` (e.g. `0000320193-18-000145` accepted `2018-11-05T13:01:40.000Z`); no period had conflicting values across filings. **The `Revenues` series ends with the filing of 2018-11-05; Apple's later revenue is under `us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax` (120 facts, filed 2019-01-30 to 2026-11-03).** The concept dictionary must therefore map several XBRL tags to one concept.

**Consequences for the design (inference from the facts above):**
1. For point-in-time fundamentals, the exact acceptance time of a 10-K/10-Q is **not** in the XBRL fact, only the date. Join each fact's `accn` to the submissions record to get `acceptanceDateTime`.
2. The four-business-day rule means an 8-K's acceptance time is an **upper bound** on when results became public, not necessarily the release moment. A press-release timestamp, if available from a news source, can be earlier. `available_at` for earnings is therefore `min(earliest known public timestamp)`, with the 8-K acceptance as the guaranteed ceiling.

### 4.4 Identifiers: OpenFIGI [V]

Free and open to the public; `X-OPENFIGI-APIKEY` header. Mapping (`POST /v3/mapping`): **25 requests/min without a key, 250/min with a key**; **10 jobs per request without, 100 with**; excess jobs are rejected with 413. Search/filter: 5/min without, 20/min with. Max 15,000 results per mapping job. The page states no usage license; its Terms of Service link was not read (→ T-14).

### 4.5 Exchange calendar and session facts [V]

| Fact | Source value |
|---|---|
| NYSE core session | 9:30 a.m. to 4:00 p.m. ET |
| NYSE Arca Equities | Early session 4:00 a.m.–9:30 a.m.; late session 4:00 p.m.–8:00 p.m. ET |
| NYSE Tapes B & C early session | 7:00 a.m.–9:30 a.m. ET |
| NYSE Tape A | Orders can be entered from 6:30 a.m. ET, queued for the 9:30 opening auction; no late session listed |
| Nasdaq | System hours 4:00 a.m.–8:00 p.m.; market hours 9:30 a.m.–4:00 p.m. ET |
| Nasdaq Texas | System hours 7:00 a.m.–7:00 p.m.; market hours 9:30 a.m.–4:00 p.m. |
| 2026 NYSE holidays | Jan 1, Jan 19, Feb 16, Apr 3 (Good Friday), May 25, Jun 19, Jul 3 (Independence Day observed), Sep 7, Nov 26, Dec 25 |
| 2026 early closes (1:00 p.m. ET) | Fri Nov 27, 2026 and Thu Dec 24, 2026 |

**Owner decision 2026-11-12: the MVP does NOT ingest, store, or serve pre-market or after-hours bars.** Regular session only (09:30–16:00 ET; 13:00 close on early-close days). The adapter drops any bar outside the regular session returned by the vendor (Alpaca returns extended-hours bars by default, T-1). The `session` column and the PRE/POST definitions below stay in the schema so extended hours can be added later without a migration; the MVP writes `REGULAR` only. Effect measured in T-1: March 2023 had 17,445 bars including extended hours vs 8,970 regular, so storage and fetch volume drop by about half.

**Therefore "pre-market" and "post-market" are not one universal definition; they differ by venue.** If extended hours are added later, the product defines `PRE = 04:00–09:30 ET` and `POST = 16:00–20:00 ET`, which match Nasdaq system hours and NYSE Arca (a **design decision**, configurable, §6.3).

Library: `exchange_calendars` 4.13.2, released 2026-03-10, Apache-2.0, Python ≥3.10, one listed maintainer; XNYS listed; **XNAS not listed on the PyPI page and early-close handling not described there** (→ T-11 compares its output to the NYSE 2026 list above).

### 4.6 Storage-technology facts [V]

- **DuckDB (Parquet):** ideal individual Parquet file "between 100 MB and 10 GB"; "DuckDB works best on Parquet files with row groups of 100K–1M rows"; at 2,048 rows per row group the benchmark query ran about 3.7× slower; groups of 60,000+ rows showed only about 5% difference; parallelism is across row groups, so a single giant row group is processed by one thread; aim for "at least as many total row groups across all files as there are CPU threads".
- **Supabase:** TimescaleDB is **deprecated on Postgres 17**, remains supported on Postgres 15, and only the Apache-2 edition is provided; Supabase recommends migrating hypertables to native partitioning with `pg_partman`.

### 4.7 SpaceX and new listings [V]

SpaceX priced its IPO on 2026-06-11 at **$135/share** (implied valuation $1.77 trillion), and began trading on **Nasdaq as SPCX on 2026-06-12**; first-day close $161. Investors bought **Class A (1 vote/share)**; insider **Class B has 10 votes/share**. Nasdaq-100 inclusion came 15 trading days after the IPO under a Nasdaq rule change; CRSP US Total Market added it after 5 trading days. Not added to the S&P 500. (Source is a Wikipedia article summarizing Reuters, BBC, NYT and Bloomberg; raise-size figures conflict between $75 billion and $86 billion in the same article, so the spec does not depend on them.) **Measured 2026-11-12: SPCX is present in the SEC ticker file (CIK 1181412) and in Alpaca `/v2/assets` (active, tradable, NASDAQ).** Databento and other vendors' symbology for SPCX are not yet checked.

### 4.8 Other items checked

- **Apple 4-for-1 split:** per Apple's Q3 2020 results release, record date **2020-08-24**, and "trading will begin on a split-adjusted basis on **August 31, 2020**". Apple's FAQ describes the split as August 28, 2020, the date shares were distributed. For tests, **2020-08-31 is the first split-adjusted trading day**. Nasdaq reports the 2020-08-28 close of $499.23 as $124.81 split-adjusted.
- **IEX:** the iex.io page reports average daily traded equities volume of $40.7 billion on IEX as of Q3 2026 (dollars). **IEX's percentage share of total US volume was not found.** The only measured ratios are two single stock-days (AAPL 2026-11-05: IEX 5.89% of regular-session SIP volume; COST 2023-12-27: 1.72%, §4.1 and §4.13.7), which are not a market-wide share.
- **QuantRocket:** every statement in §3 was read from its documentation page.
- **IEX Cloud:** reported retired 2024-08-31 by WatersTechnology; not a candidate and not relied on.
- **Sharadar / Nasdaq Data Link:** not evaluated (no primary page read). Not used.

### 4.9 Phase 0 test register (everything unproven becomes a test)

| ID | Question that no primary source settled | Pass condition |
|---|---|---|
| T-1 | Does free Alpaca return **SIP** minute bars back to 2016 with `end` ≥ 15 min old? Are pre/post-market bars included in history? | Fetch AAPL `1Min` 2016-01-04 onward with `feed=sip`; count rows vs the calendar; record pages, time, and whether extended-hours bars appear |
| T-2 | Alpaca free vs paid: are SIP bars identical? | Compare one month, field by field |
| T-3 | Alpaca news: history start, plan restriction, who supplies content | Request oldest possible window; read `source` values |
| T-4 | Alpaca corporate actions: history start, completeness; is SPCX in `/v2/assets`? | Query AAPL 2020 split; list assets for SPCX |
| T-5 | Massive: per-plan rate limits, free-tier limit, trade conditions excluded from bars, Business price | Trial account; read response headers; written vendor answer |
| T-6 | Databento: exact US-equities cost for full history; per-dataset license terms | `metadata.get_cost` for chosen symbols/schema; License manager screenshot |
| T-7 | Finnhub: free rate limit; commercial terms | Read response headers/limits page with a key; written answer |
| T-8 | FMP: limit reset window; earnings calendar on free; display terms | Call the earnings endpoint on a free key; read terms |
| T-9 | Tiingo IEX plan inclusion; EODHD and Marketaux commercial terms | Account check; written vendor answer |
| T-10 | SEC: SPCX present in `company_tickers_exchange.json`; point-in-time algorithm works | Declared `User-Agent`, ≤ 8 req/s; for AAPL, rebuild a quarterly series using earliest `filed` per period and verify against a filing |
| T-11 | `exchange_calendars` XNYS and XNAS match the NYSE 2026 holidays and early closes (§4.5) | Automated comparison; any mismatch blocks using the library |
| T-12 | Parquet layout meets DuckDB guidance at our scale | Benchmark layouts A and B (§7.2) on real minute data: bytes/row, file counts, p95 latency for the golden queries |
| T-13 | WebSocket: connection limit per account, behaviour at the 31st symbol on free, reconnect and gap behaviour | Live test during market hours |
| T-14 | Written licensing answers (§4.11) from each shortlisted vendor, plus OpenFIGI and Marketaux terms | Documents stored under `docs/licensing/` |
| T-15 | Accuracy bake-off (§4.13.4) | Deviation report published |

**Test results so far** (harness: `phase0/`; raw evidence in `phase0/results/`):

| Test | Result | Date | Evidence |
|---|---|---|---|
| T-1 | **PASS** | 2026-11-12 | Free key returns SIP minute bars to 2016 incl. extended hours; recency rule as documented; throughput measured (§4.1 Alpaca measured table). Open: `end` inclusivity |
| T-3 | **PASS** | 2026-11-12 | News reachable on free key; earliest AAPL article 2015-01-01; sources benzinga and fiscal.ai. **Follow-up (same day, `sort=asc/desc`, `limit=1`):** earliest article KO 2015-01-01, COST 2015-01-07, SPY 2015-01-02, BBBY 2015-01-02, **SPCX 2020-12-17 (before its 2026-06-12 listing, so pre-IPO articles are tagged with the ticker)**; latest article 2026-11-12 for AAPL/KO/COST/SPY/SPCX, **BBBY latest 2026-08-05 (news continues after delisting)**. One 2019 week for AAPL (2019-06-03..10) filled the 50-article page limit and the `source` field was an empty string on those articles (cause not determined), so the dedupe and quality rules (§11.5) must tolerate blank source names. Depth was measured per ticker for six tickers only |
| T-4 | **PASS, with a finding** | 2026-11-12 | AAPL split matches the issuer; SPCX in assets; **corporate-actions history effectively starts ~2016** (follow-up probes on KO, JNJ, AAPL) |
| T-6 | **PASS** (cost probes) | 2026-11-12 | Dataset list and ranges measured; **multi-venue datasets start 2023-03-28 / 2024-07-01, per-venue feeds 2018-05-01 (EQUS.MINI minute bars are NOT SIP-equivalent, §4.13.7)**; effective $/GB measured (§4.1 Databento measured table) |
| T-10 | **PASS** | 2026-11-12 | SPCX in SEC file; PIT join works; revenue tag changes in 2018/2019 so concepts must map several tags |
| T-11 | **PASS** | 2026-11-12 | `exchange_calendars` 4.13.2 `XNYS` and `XNAS` equal the NYSE 2026 holidays and early closes; 251 sessions; 390- and 210-minute sessions |
| T-12 | **PASS** | 2026-11-12 | Real data, 971,167 rows: 31.57 bytes/row; both layouts answer all golden queries in about 3–6 ms; no measurable difference at this scale (§7.2). Not tested: many files, concurrent writers, object storage |
| T-13 | **run 2026-11-12 13:23 ET: PASS** | see §4.1 Alpaca rows | 30-symbol cap shared across channels; 1 connection per account; 387 trades/30 s for 30 symbols |
| Databento SPCX (ad-hoc probe) | **run 2026-11-12** | | `symbology.resolve` finds SPCX (instrument_id 15024) and AAPL in EQUS.MINI and EQUS.SUMMARY from 2026-06-12; `get_cost` SPCX ohlcv-1m 2026-06-12→2026-11-10 = $0.0341, EQUS.SUMMARY ohlcv-1d = $0.00016 |
| T-5, T-7, T-8, T-9 | **run 2026-11-12** (Marketaux included) | | Results in §4.1.1. T-5 reports FAIL only because the free key gets 403 on minute bars, which is itself the finding |
| T-2 | not yet run | | Needs a paid Alpaca plan |
| T-15 round 1 | **run 2026-11-12** | | Seven cited events compared across vendors: §4.13.7 |
| T-14 | deferred (owner decision, §17 #1) | | Template written |

### 4.10 Sources (primary pages read on 2026-11-12)

- Alpaca: https://docs.alpaca.markets/docs/about-market-data-api · https://docs.alpaca.markets/us/docs/market-data-faq · https://docs.alpaca.markets/reference/stockbars · https://docs.alpaca.markets/docs/real-time-stock-pricing-data · https://docs.alpaca.markets/reference/news-3 · https://docs.alpaca.markets/reference/corporateactions-1 · https://docs.alpaca.markets/reference/get-v2-assets-1
- Massive: https://massive.com/pricing · https://massive.com/stocks · https://massive.com/docs/rest/stocks/overview · https://massive.com/docs/rest/stocks/aggregates/custom-bars · https://massive.com/docs/rest/quickstart · https://massive.com/blog/polygon-is-now-massive
- Databento: https://databento.com/equities · https://databento.com/pricing · https://databento.com/docs/api-historical/basics/metered-pricing
- Tiingo: https://www.tiingo.com/about/pricing · https://www.tiingo.com/documentation/iex
- EODHD: https://eodhd.com/pricing · Twelve Data: https://twelvedata.com/pricing.md · Alpha Vantage: https://www.alphavantage.co/premium/
- Finnhub OpenAPI file: https://finnhub.io/static/swagger.json
- FMP (FMP-domain pages): https://site.financialmodelingprep.com/pricing-plans · https://site.financialmodelingprep.com/faqs
- Marketaux: https://www.marketaux.com/pricing · https://www.marketaux.com/documentation
- Yahoo: https://legal.yahoo.com/us/en/yahoo/terms/otos/index.html · https://github.com/ranaroussi/yfinance
- SEC: https://www.sec.gov/os/accessing-edgar-data · https://www.sec.gov/search-filings/edgar-application-programming-interfaces · https://data.sec.gov/api/xbrl/companyconcept/CIK0000320193/us-gaap/Revenues.json · https://data.sec.gov/submissions/CIK0000320193.json · https://www.sec.gov/files/company_tickers_exchange.json · https://www.sec.gov/files/form8-k.pdf
- OpenFIGI: https://www.openfigi.com/api/documentation
- Exchanges: https://www.nyse.com/markets/hours-calendars · https://www.nasdaqtrader.com/content/TechnicalSupport/nasdaq_sys_hours.pdf
- Storage: https://duckdb.org/docs/2.0/guides/performance/file_formats.html · https://supabase.com/docs/guides/database/extensions/timescaledb · https://pypi.org/project/exchange-calendars/
- SpaceX: https://en.wikipedia.org/wiki/Initial_public_offering_of_SpaceX
- Apple split: https://www.apple.com/newsroom/2020/07/apple-reports-third-quarter-results/ · https://investor.apple.com/dividend-history/default.aspx
- QuantRocket: https://www.quantrocket.com/docs/
- IEX: https://www.iex.io/

### 4.11 Licensing checklist (resolve before any external user sees vendor data)

Verified license wording by vendor: Massive Advanced and Financials "individual use only" · Tiingo "internal use only" (Business $50/mo = internal commercial use) · Twelve Data individual plans "individual use only", Enterprise allows external distribution · EODHD separates Personal from Commercial/B2B · Databento: redistribution depends on dataset, most redistributable after 24 hours, external distribution listed under Plus · yfinance/Yahoo: not licensed (§4.2) · Alpaca, Finnhub, FMP, Marketaux: **terms not retrieved** (→ T-14).

Questions to put to each shortlisted vendor, in writing:
1. Is our plan individual/personal, internal, or commercial/display?
2. May data be **displayed to our end users** in our product? **Redistributed**?
3. Are **exchange fees** passed through for professional vs non-professional users? (Databento states usage-based license fees are passed through without markup.)
4. Do **stored/cached and derived data** (bars, indicators, sentiment) survive subscription end?
5. Is **sending data to an AI model / using it to train** allowed?

The provider registry records `license_class`, `license_notes`, `verified_on`; `ENV=prod` refuses unverified providers (§8.3).

### 4.12 Provider selection (what the verified facts support)

**Development stack ($0, internal use only until licensing is confirmed):**

| Dataset | Source | Why (verified) |
|---|---|---|
| Historical bars | **Alpaca free**, `feed=sip`, `end` ≥ 15 min old | Consolidated historical data is available on the free plan per Alpaca's FAQ; 200 calls/min, 10,000 bars/page, since 2016 |
| Live | Alpaca free WebSocket, IEX feed, ≤ 30 symbols | Only free live feed: single exchange, not consolidated |
| Fundamentals, filings, earnings actuals | SEC EDGAR | Primary source, free, point-in-time via accession join |
| Identifiers | SEC `company_tickers_exchange.json` + OpenFIGI | Both free; OpenFIGI 250 mappings/min with a free key |
| News | Alpaca news (50/page) + Marketaux free (100 req/day, 3 articles/request, sentiment −1..+1) + Finnhub free company news (1 year) | Only free sources whose limits are verified |
| Earnings dates and actuals (history) | SEC EDGAR 8-K Item 2.02 filings (dates from `acceptanceDateTime`) and XBRL actuals | Only deep, free, point-in-time source measured (T-10). Estimates and surprise history are **not** available free (§4.1.1) |
| Earnings upcoming/last 4 quarters with estimates | Finnhub free `/stock/earnings` (4 quarters) and `/calendar/earnings` (about 1 month, non-GAAP EPS) | Measured 2026-11-12 (§4.1.1). Label `LATEST_ONLY`; not usable for backtests |
| Sentiment | **Marketaux's own entity `sentiment_score`** (free key measured 2026-11-12, §4.1.1: 3 articles per request, 100 requests/day), stored as `scorer_id=marketaux`. **No in-house scoring model in this block** (owner decision 2026-11-12: model-based scoring belongs to a later component) | Finnhub and Tiingo sentiment/news are paywalled (403, §4.1.1); no free vendor sentiment history was found. How far back Marketaux sentiment goes on the free plan was **not measured** |
| Reference check for fundamentals | FMP free (5 statement periods) and Finnhub `financials-reported` | Cross-checks against EDGAR only; not a primary source |
| Corporate actions | Alpaca corporate-actions endpoint (T-4); cross-check against a second source | Finnhub splits/dividends are premium |

Not usable as a free price source: Finnhub (candles premium), Yahoo (licensing), Alpha Vantage (25 req/day), EODHD free (20 calls/day, 1 year).

**Production candidates** (selection decided by the bake-off T-15 and licensing T-14, not by this document):
- Primary price vendor: **Databento** (metered; multi-venue datasets from 2023-03-28 / 2024-07-01, per-venue feeds from 2018-05-01 [measured]; **its EQUS.MINI minute bars carried only about 5.5–6.1% of SIP regular-session volume and almost never matched SIP OHLC** in the §4.13.7 test, so Databento is not a SIP-equivalent price source on that dataset; EQUS.SUMMARY daily bars were not compared), **Massive Advanced/Business** (history to 2003), or **Alpaca Algo Trader Plus** ($99; history since 2016, and free-plan SIP history already measured in T-1).
- Second source for cross-validation: a different vendor from the primary (e.g. Tiingo EOD, EODHD EOD+Intraday, or one of the above).
- List prices verified this session: Databento Standard $199/mo; Massive Advanced $199/mo (individual use only); Alpaca Algo Trader Plus $99/mo; Tiingo Business $50/mo (internal use); EODHD $19.99–$99.99/mo; Marketaux $29–$199/mo. **None of these has confirmed rights to display data to our end users.**
- **Minute history before 2023-03-28 cannot come from Databento's EQUS datasets** (measured start dates above); building it from per-venue feeds from 2018-05-01 would require combining every venue. Alpaca SIP bars (since 2016, free plan, T-1) and Massive (to 2003 on higher plans) cover the earlier range.

**Swap triggers** (replace a development source when any is true): consolidated *live* data needed or more than 30 live symbols → paid feed; end users will see data → vendor with written display rights; quote/trade history at scale → metered vendor (Databento); earnings estimates needed → paid calendar/estimates vendor (chosen via T-8/T-14).

### 4.13 Accuracy

**Position:** no independent benchmark of vendor accuracy was found, and none of the vendor accuracy statements above have been audited. Accuracy is therefore **measured by the system and by the bake-off, not assumed.**

**4.13.1 What determines bar accuracy** (design reasoning, not vendor fact): source venue coverage (single exchange vs consolidated), which trade conditions are excluded from bars (**Massive does not publish its list; Databento's was not found**), corporate-action handling, survivorship, corrections, and timestamp convention.

**4.13.2 Two-source reconciliation.** Each stored daily range is verified against a second independent vendor; minute ranges are sampled plus all anomaly-flagged sessions. Tolerances are config (initial values are starting points to be tuned by T-15, not facts). Result stored in the ledger as `CROSS_VERIFIED`, `SINGLE_SOURCE` or `DISPUTED` with `max_deviation`. **Measured constraints (§4.13.7):** (a) the second source must be in the **same feed class**: reconciling SIP minute bars against EQUS.MINI or IEX bars would report a false `DISPUTED` on nearly every minute; (b) **price and volume are graded separately**: vendors' raw OHLC agreed closely on the checked days, while daily volume differed by 0%–20% (GEHC day one), so `CROSS_VERIFIED` is awarded on price agreement and volume deviation is only recorded in `max_deviation`; (c) compare **raw** prices, never vendor-adjusted ones (three vendors differed by up to 2.8% on the same adjusted close).

**4.13.3 Reference checks.** Corporate actions cross-checked between two vendors and, for large events, against the issuer's filings; official closing prices compared where a vendor exposes them (which vendors do is itself part of T-15); fundamentals compared to SEC XBRL, never the reverse.

**4.13.4 Bake-off protocol (T-15).** Reference set of about 50 symbols × about 30 sessions including: a split (use AAPL around 2020-08-31), a reverse split, a special dividend, a spin-off, a ticker change, a delisting, a recent IPO (SPCX), a halted stock, a half-day (2026-11-27 or 2026-12-24 once past), and a DST-transition week. Compare each candidate vendor with the others and with reference checks; publish a deviation report that `providers.yaml` cites.

**4.13.5 Quality is visible.** Responses carry `provenance[].quality_grade`; `get_bars` accepts `min_quality`; `data_status` reports the share of each dataset at each grade.

**4.13.6 Corrections.** Re-fetch a sample of old ranges periodically; changed values create a new `revision` instead of overwriting.

**4.13.7 Bake-off round 1 results (T-15, measured 2026-11-12; script `phase0/bakeoff/run_bakeoff.py`, evidence `phase0/results/bakeoff-*.json`).** Each event's facts come from a primary document (`phase0/bakeoff/reference_set.csv` lists the source of every row). No vendor is the arbiter of truth: where vendors disagree we record the disagreement. Free keys only; one symbol or a handful of days per event, so these are **spot checks, not accuracy rates**.

| Event (primary source) | What the primary source says | What the vendors returned |
|---|---|---|
| GE 1-for-8 reverse split (GE 8-K, 2021-07-30) | Certificate of Amendment effective 2021-07-30; split-adjusted trading begins 2021-08-02 | Alpaca `reverse_splits` ex_date **2021-08-02** ✓. Raw close 12.95 (07-30) → 100.60 (08-02). Alpaca `split` series 07-30 close 103.60 = 12.95 × 8 ✓, volume 8,115,158 = 64,921,265 / 8 ✓. Tiingo `splitFactor` 0.125 on 2021-08-02 ✓ |
| Costco $15 special dividend (Costco 8-K, 2023-12-13) | $15/share; record 2023-12-28; payable 2024-01-12; **ex-date not stated** | Alpaca `cash_dividends`: rate 15, `special: true`, record and payable match the 8-K, ex_date **2023-12-27**. Tiingo `divCash` 15.0 on 2023-12-27 agrees. Alpaca `split` adjustment leaves prices untouched (dividends are not split-adjusted) ✓ |
| GE HealthCare spin-off (GEHC 8-K, 2022-12-08) | 1 GEHC per 3 GE; record 2022-12-16; regular-way GEHC trading expected 2023-01-04 | Alpaca `spin_offs`: GE → GEHC, new_rate 0.33333 ✓, record 2022-12-16 ✓, ex_date **2023-01-04** ✓; a `name_changes` row GEHCV → GEHC on 2023-01-04 (the when-issued symbol). **Alpaca returns GEHC bars from 2022-12-28 (when-issued period); Tiingo's GEHC starts 2023-01-04.** GE raw close 84.98 (01-03) → 68.41 open on 01-04 |
| Meta ticker FB → META (Meta 8-K, 2022-05-31) | Trades as META on Nasdaq before open 2022-06-09; CUSIP unchanged | Alpaca `name_changes` FB → META, process_date 2022-06-09, same CUSIP ✓. **Alpaca returns the whole history under META (including dates when the ticker was FB); querying FB returns bars only through 2022-06-08.** Tiingo behaves the same way (META back-mapped, FB empty) |
| Bed Bath & Beyond delisting (BBBY 8-K, 2023-04-25) | Nasdaq notice 2023-04-24; trading suspended at the opening of business 2023-05-03; no appeal | Alpaca bars end **2023-05-02** ✓ (consistent). **Alpaca's corporate-actions feed has no record for BBBY in Apr–Jun 2023: a delisting is not a corporate action there.** Tiingo returned nothing for BBBY over this window (reason not determined; could be missing delisted data or a ticker-mapping gap) |
| Market-wide circuit breaker 2020-03-09 (SRO MWCB Working Group report filed with the SEC, p.5) | Level 1 halt triggered 09:34:13 ET; reopening auctions began 09:49:13 ET | Alpaca SIP SPY minute bars: present 09:30–09:34 ET (09:34 bar volume 172,094, a partial minute), **no bars 09:35–09:48**, resume 09:49 ✓. A legitimate 14-minute hole in minute data |
| Daylight saving time (15 U.S.C. §260a) | DST starts 2 a.m. second Sunday of March (2026-03-08), ends first Sunday of November (2026-11-01) | First regular-session bar (09:30 ET) in UTC: 14:30Z on 2026-03-05 and 03-06; **13:30Z on 03-09, 03-10 and 10-30; 14:30Z on 11-02** ✓. Store UTC; derive sessions from the calendar |

**Where vendors disagree (measured):**
- **Adjusted prices disagree.** Same day, same stock: GE 2021-07-28 adjusted close is 63.57 (Alpaca `all`), 63.79 (Tiingo `adjClose`) and 65.37 (FMP `full`), a 2.8% spread; GE 2022-12-28: 49.90 / 50.08 / 51.01 (2.2%). COST 2023-12-22: 645.66 / 645.86 (0.03%). The GE gaps follow a spin-off, so vendors treat spin-offs differently. FMP's free `non-split-adjusted` endpoint returned null prices (volume only). **Therefore we store raw prices plus the corporate-actions table and compute adjustments ourselves (§7), and the spin-off adjustment method becomes an explicit, documented choice.**
- **Volume differs between vendors, by up to about 20%.** GE 2021-07-30: Alpaca SIP 64,921,265 vs Tiingo 60,062,744 (−7.5%); FMP's non-split-adjusted volume 60,089,106 agrees with Tiingo within 0.05%. COST 2023-12-27: Alpaca 1,876,043, FMP 1,875,928, Tiingo 1,862,726 (−0.7%). **GEHC 2023-01-04: Alpaca 41,922,753 vs Tiingo 33,338,528 (−20.5%)**; unexplained. We cannot say which is correct (no official consolidated volume source was available to us).
- **Databento EQUS.MINI minute bars are not SIP-equivalent.** Regular-session minute bars, same windows. AAPL 2026-11-05: 390 bars each; volume Databento 3,533,975 vs SIP 58,016,478 (**6.09%**) vs Alpaca IEX 3,414,919 (5.89%); OHLC identical to SIP in **0 of 390** minutes. COST 2023-12-27: Databento 379 bars, SIP 384, IEX 91; volume 87,049 vs 1,582,530 (**5.50%**); OHLC identical to SIP in 6 of 373 common minutes. Databento's own dataset page says EQUS.MINI is sourced from the proprietary feeds of ATS and Reg NMS venues, that publisher_id does not identify the venue, and that OHLCV sums across the component venues; it does not compare itself to SIP volume. Cost of these two checks: $0.00048. EQUS.SUMMARY (the daily dataset the vendor describes as covering all volume) was not compared.
- **Vendor coverage of delisted names differs.** BBBY has Alpaca history through the suspension; Tiingo returned none for that window.

**Design consequences (all six are now written into the spec body: 1 → §6.1; 2 → §7.3 and §11.7; 3 → §11.2; 4 → §6.4; 5 → §6.3 rule 7 and §4.13.2; 6 → §11.8; each has golden scenarios in §14.2 #9–#18):**
1. Identity is not the ticker: key everything on `sid` and resolve ticker-at-date (FB/META, GEHCV/GEHC). A symbol query must say whether it means "the ticker as of the date" or "the security".
2. A missing minute bar is not always a gap: halts and illiquid names produce holes (14 straight minutes for SPY). Completeness checks use calendar plus halt and liquidity context, and the planner never re-fetches such holes endlessly.
3. Delistings and listing-status changes need their own source; Alpaca's corporate-actions feed does not carry them.
4. Spin-offs and special dividends need an explicit adjustment method, since three vendors disagree on the adjusted prices.
5. Never mix feeds in one series: SIP and IEX or EQUS.MINI differ in volume by a factor of about 17 (and by 58× on one stock-day).
6. A daily bar is not the aggregate of its minute bars. Measured on Alpaca SIP: the 1Day open/high/low equal the regular-session minute aggregates, the close is the official (auction) close and differs from the last minute close (AAPL 344.17 vs 344.33, COST 666.80 vs 667.00), and the volume is all-hours (AAPL 75,846,688 vs 58,016,478 regular-session). So `1d` is stored from the vendor with a `volume_scope` and is never rebuilt from `1m` (§11.8).

**Still open for T-15:** a comparison on a wider sample (more symbols and dates); EQUS.SUMMARY and Massive daily against SIP; a real ground truth for volume; a verified historical source for single-stock halts (only the 2020 market-wide halt is covered); reverse splits with cash-in-lieu. These are quality refinements: the build can start, and each is listed in Phase 0 as a follow-up test.

---

## 5. Architecture

### 5.1 Principles

1. **Ports and adapters (hexagonal).** The core knows only *capabilities* (`BarsProvider`, `NewsProvider`, ...). Vendors are adapters. A vendor name appears in the core only in config and in provenance metadata.
2. **One canonical schema per dataset.** Adapters translate in; consumers never see vendor field names.
3. **Read-through, ledger-driven.** Queries are planned against the coverage ledger. Only gaps are fetched.
4. **Point-in-time by construction.** Every record carries `event_time`, `available_at`, `ingested_at` (§6.5).
5. **Provenance on everything.** Every row or response states provider, feed, adjustment basis, fetched time.
6. **Workloads isolated.** Interactive, live and bulk work use separate queues, worker pools and rate-limit budgets (R5).
7. **Fail honest.** Partial data plus an explicit `coverage` and `warnings` list, never a silent empty result.
8. **Stateless API, durable state in Postgres, bars in Parquet.** The service can be scaled horizontally.

### 5.2 Component diagram

```
 Consumers (future):  Charting │ Research │ Backtester │ Strategy runtime │ AI assistant │ Journal
                                   │  (only through this boundary)
 ┌─────────────────────────────────▼───────────────────────────────────────────────┐
 │  TOOL SURFACE   Python SDK  │  REST (FastAPI)  │  LLM tool schemas / MCP │ CLI   │
 ├──────────────────────────────────────────────────────────────────────────────────┤
 │  DATA SERVICE (application layer)                                               │
 │   resolve_instrument · get_reference · get_bars · get_ticks · get_fundamentals  │
 │   get_earnings · get_news · get_sentiment · get_corporate_actions · get_quote   │
 │   subscribe · hydrate · data_status                                             │
 ├───────────────┬──────────────────────┬──────────────────────┬───────────────────┤
 │ QUERY ENGINE  │ FETCH PLANNER        │ REAL-TIME PIPELINE   │ NORMALIZE &       │
 │ (as_of, adj., │ (gap calc, chunking, │ (stream gateway →    │ VALIDATE          │
 │  aggregation, │  single-flight,      │  tick buffer → 1m    │ (schema, QC rules,│
 │  stitching)   │  priority queue)     │  aggregator → bus)   │  quarantine)      │
 ├───────────────┴──────────┬───────────┴──────────────────────┴───────────────────┤
 │ STORES (behind interfaces)                                                      │
 │  Postgres: instruments, identifiers, ledger, corp actions, fundamentals,        │
 │            earnings, news, sentiment, jobs, provider usage                      │
 │  BarStore (Parquet + DuckDB): bars 1m / 1d    TickCache (Parquet, TTL)          │
 │  EventBus (in-proc → Redis Streams/NATS): live ticks, bars, status events       │
 ├──────────────────────────────────────────────────────────────────────────────────┤
 │  PROVIDER LAYER: Registry · Capability matrix · Router · Rate limiter ·         │
 │                  Budget · Circuit breaker · Adapters (Alpaca, SEC, FMP, …)      │
 └──────────────────────────────────────────────────────────────────────────────────┘
        ▲ Platform operations (scheduler, alerts, secrets, audit) cuts across all layers
```

### 5.3 Repository layout

```
ats-data/
  pyproject.toml
  config/
    providers.yaml          # capability matrix, priorities, license_class, budgets
    datasets.yaml           # TTLs, retention, timeframes, backfill depth
    exchanges.yaml          # calendars, timezones
  src/atsdata/
    domain/                 # pure models, no I/O
      instrument.py  bars.py  ticks.py  fundamentals.py  earnings.py
      news.py  sentiment.py  corporate_actions.py  coverage.py  envelope.py
      timeutil.py  calendar.py  adjustment.py  aggregate.py
    ports/                  # abstract interfaces (Protocols)
      providers.py  stores.py  queue.py  bus.py  clock.py
    providers/              # adapters; one folder per vendor
      registry.py  router.py  ratelimit.py  budget.py  errors.py
      alpaca/  sec_edgar/  openfigi/  fmp/  finnhub/  marketaux/  tiingo/  massive/  databento/
    stores/
      postgres/  (repositories + migrations)
      bars_parquet.py  tick_cache.py
    planner/                # gap calculation, chunking, hydration plans
    workers/                # job handlers, priority pools
    realtime/               # stream gateway, aggregator, reconciler
    service/                # DataService façade (the only public entry)
    api/                    # FastAPI routers, auth
    tools/                  # LLM tool schema generator, MCP server, CLI
    observability/          # metrics, structured logging, tracing  tests/
    unit/  contract/  integration/  pit/  load/  recovery/
    fixtures/               # recorded vendor responses (VCR cassettes)
```

**Dependency rule:** `domain` imports nothing from the other packages. `ports` imports `domain`. `service` imports `ports`/`domain`/`planner`. Adapters import `ports`/`domain` only. Enforce with `import-linter` in CI.

### 5.4 Deployment (MVP): Docker Compose

**Decision (owner delegated the choice on 2026-11-12; criteria: simple for two people, open source, every piece replaceable behind a port).** Everything runs from one `docker-compose.yml`:

| Service | What it is | Notes |
|---|---|---|
| `postgres` | the official PostgreSQL image, version 17 or newer (the exact tag is pinned in the compose file during Phase 1, after the migration test passes) | relational data, the coverage ledger, and the job queue; named volume `pgdata` |
| `app` | one Python image running the REST API and the MCP server (§12.5, §12.8); bound to 127.0.0.1 | DuckDB is a library inside this image, not a service; reads and writes Parquet |
| `worker` | the same image, different command | runs jobs by priority class (§9.3); worker pools per class are processes or scaled replicas of this service |
| `gateway` | the same image | holds the **single** live-stream connection (T-13: one connection per account), so it must always run as exactly one replica |

- **Volumes:** `pgdata` (Postgres) and `./data/parquet` (bind mount for bar files). Back-up is a copy of both.
- **Secrets:** `.env` outside git, passed as environment variables; never baked into an image.
- **Job queue:** a Postgres table using `FOR UPDATE SKIP LOCKED` **[DESIGN]**, so there is no Redis for the MVP; the in-process EventBus stays in-process (§5.2).
- **Supabase is not used.** Nothing in this design relies on a Supabase-specific feature, so hosted Postgres (Supabase or any other) can replace the `postgres` container by changing one connection string.
- **Scale path (not measured):** `BarStore` moves to S3-compatible object storage (a MinIO container or a cloud bucket) when the Parquet folder outgrows the disk; Postgres moves to a managed instance. T-12 measured local disk only, with five symbols.
- **Phase 1 must prove:** the `data_coverage` migration (§7.3) runs on the pinned image, and a queue test shows two workers never take the same job.

---

## 6. Domain model

### 6.1 Instrument identity (the "security master")

Stable internal identity, versioned external identifiers. This is the QuantRocket `sid` idea, built so tickers can change or be reused without corrupting history.

- `instrument_id`: ULID, permanent, never reused.
- Identifier types: `TICKER`, `FIGI` (share-class FIGI preferred), `CIK`, `ISIN`, `CUSIP`, `VENDOR:<name>`. Each has `valid_from` and `valid_to`.
- Examples to handle: FB→META ticker change; ticker reuse after delisting; dual share classes (GOOG/GOOGL); delisted names (needed for survivorship-bias-free backtests, so **never delete instruments**, only set `status`).
- `resolve_instrument(query, as_of=None)` accepts company name, ticker, FIGI, CIK, or ISIN. Returns a ranked candidate list with a confidence score and an unambiguous `instrument_id` when the match is clear. Ambiguity returns candidates and asks the caller to choose. It never guesses silently. Unlisted or private entities return `status="private_company"` or `"not_found"` with reference-only info if known. **Never rely on built-in knowledge of whether a company is listed: the registry (SEC tickers + vendor listings) decides, and `listing_status` is refreshed nightly.**
- **New listings (e.g. SpaceX / SPCX, listed 2026-06-12 [V]):** store `listing_date`; the planner never requests data before it and the coverage report says "listed 2026-06-12, history starts there" instead of showing a gap. Vendor symbol mapping may lag for new listings (**unverified**, test T-4/T-10 with SPCX). Index-driven events happened quickly for SPCX (Nasdaq-100 inclusion 15 trading days after the IPO, CRSP total market after 5 [V, §4.7]), so ingest index membership changes with dates. Dual-class companies **[DESIGN]**: model each *tradable* class as its own instrument and link classes via an `issuer_id`; only a listed class has market data. The SEC ticker file lists several exchanges (including `TXSE` and `CBOE` [V]), so `primary_exchange` must be stored explicitly.
- **Ticker-at-date and vendor symbols (measured, §4.13.7).** A ticker is an attribute of an instrument with a validity range, never its identity. Rules: (a) `resolve_instrument("FB", as_of=2022-01-10)` and `("META", as_of=2022-01-10)` return the **same** `instrument_id`; with no `as_of` a ticker means "as of today". (b) **Adapters request vendor history by the vendor's current symbol for the whole instrument**: Alpaca returns the full history (including the period when the ticker was FB) under `META`, while a query for `FB` stops at 2022-06-08; Tiingo returns META back-mapped and nothing for FB. The adapter keeps a `VENDOR:<name>` identifier per instrument and refreshes it from the vendor's corporate-actions `name_changes` (Alpaca returned `FB→META` with the same CUSIP, process date 2022-06-09). (c) **When-issued trading:** Alpaca returns GEHC bars from 2022-12-28 (symbol `GEHCV` until the `name_changes` row on 2023-01-04) while Tiingo starts GEHC on 2023-01-04. Store `regular_way_date` on the instrument (here 2023-01-04, from the issuer's 8-K); bars before it are stored with `flags=WHEN_ISSUED` and excluded from queries unless `include_when_issued=true` **[DESIGN]**.

### 6.2 Canonical enums

```
instrument_type: COMMON_STOCK | ADR | ETF | OTHER      # MVP serves COMMON_STOCK, ADR and ETF (owner decision 2026-11-12; ETF scope in §11.1)
instrument_status: ACTIVE | DELISTED | SUSPENDED | PRIVATE | UNKNOWN
timeframe (stored): 1m | 1d          timeframe (derived): 5m 15m 30m 1h 4h 1w 1M
adjustment: RAW | SPLIT | SPLIT_DIVIDEND
session: PRE | REGULAR | POST
feed: SIP | IEX | MULTI_VENUE_PARTIAL | UNKNOWN   # provenance of volume/price semantics
                                     # MULTI_VENUE_PARTIAL = vendor-built from a subset of venues, e.g. Databento EQUS.MINI (§4.13.7)
volume_scope (daily bars): ALL_HOURS | REGULAR | UNKNOWN   # Alpaca 1Day volume is ALL_HOURS (§11.8)
```

### 6.3 Time rules (these cause most data bugs, so they are normative)

1. **All stored timestamps are UTC** (`TIMESTAMP WITH TIME ZONE` / Arrow `timestamp[us, UTC]`).
2. **Bar timestamp = bar START (left-labelled, left-closed, right-open).** The 09:30 bar covers `[09:30:00, 09:31:00)`. State this in every provider adapter and translate if the vendor differs.
3. **Daily bars are keyed by `session_date`** (exchange-local date), not by a UTC instant.
4. **Query time windows must include a timezone** (IANA name or offset). If omitted for an intraday window, the default is the instrument's exchange timezone, and the response echoes the resolved window.
5. **Exchange calendar** supplies sessions, holidays and early closes. Candidate library: `exchange_calendars` (**must pass T-11 first**, §4.5). Session boundaries are a **[DESIGN]** definition aligned to Nasdaq system hours and NYSE Arca (§4.5): PRE 04:00–09:30, REGULAR 09:30–16:00, POST 16:00–20:00 ET, configurable because venues differ. It is behind a `Calendar` port.
6. Derived-bar alignment: intraday buckets align to the **session open** (09:30), not to wall-clock midnight. A 1h bar is 09:30–10:30, and the final bucket may be partial (15:30–16:00 for regular session). Mark `is_partial=true`.
7. **Feed rule (normative).** A bar range has exactly one `feed`. Feeds are never merged inside one series, and a request for `feed=SIP` is never satisfied from `IEX` or `MULTI_VENUE_PARTIAL` rows (measured: IEX carried 5.89% / 1.72% of SIP volume on two stock-days and Databento EQUS.MINI 6.09% / 5.50%; its OHLC matched SIP in 0/390 and 6/373 minutes, §4.13.7). Default historical feed is `SIP`; live default is `IEX` and is labelled as such.
8. **Regular session only in the MVP (owner decision, §4.5).** Adapters drop bars outside 09:30–16:00 ET (13:00 close on early-close days) before writing; the `session` column stays `REGULAR`.

### 6.4 Adjustments

- Persist **RAW** (unadjusted) OHLCV plus a `corporate_actions` table (splits, dividends, ticker events).
- Compute **SPLIT** and **SPLIT_DIVIDEND** factors at query time: cumulative back-adjustment factor per `session_date`, cached per `(instrument, version_of_corp_actions)`.
- If a vendor cannot supply raw bars, store what it gives with `adjustment=SPLIT` and `adjustment_asof=<fetched_at>`. Mark the ledger entry so it is **re-fetched** if a later split exists. Never mix adjusted and raw rows in the same ledger range.
- The response envelope always states which adjustment was applied, plus `adjustment_notes` naming the methods below.
- **Factor methods (each checked against measured vendor behaviour, §4.13.7; computed from raw prices):**
  - **SPLIT (splits and reverse splits only).** Prices before `ex_date` are multiplied by `old_rate / new_rate` and volume by `new_rate / old_rate`. Verified: GE 1-for-8 (old_rate 8, new_rate 1): Alpaca's split series 07-30 close 103.60 = 12.95 × 8 and volume 8,115,158 = 64,921,265 / 8. Splits are the only action on which Alpaca, Tiingo and the issuer's 8-K all agreed exactly.
  - **SPLIT_DIVIDEND (adds cash dividends, regular and special, and spin-offs).** Cash dividend `D`: prices before `ex_date` are multiplied by `1 − D / raw_close_of_previous_session`. Verified on COST's $15 special dividend (ex 2023-12-27, previous raw close 674.62): the formula gives 0.977765, Alpaca's `all` series implies 0.977765 and Tiingo's `adjClose` implies 0.977999.
  - **Spin-off [DESIGN, tuned to measurement].** Prices before `ex_date` are multiplied by `1 − new_rate × P_spun / raw_close_of_parent_previous_session`, where `P_spun` is the spun entity's **last close before `ex_date`** (when-issued if it exists) and its first regular-way close only if no when-issued price exists. Measured on GE/GEHC (new_rate 0.33333, GE raw close 84.98 on 2023-01-03, GEHC when-issued close 56.00): formula 0.78034; Alpaca's `all` series implies 0.77839 (−0.25% vs formula); Tiingo's split factor 1.281 implies 0.78064 (+0.04%). Using the first regular-way close (60.49) would give 0.76273, 2.0–2.3% away from the vendors, so it is not the default. Vendor adjusted prices for GE differ by up to 2.8% overall (§4.13.7) because vendors differ on spin-offs, so the golden test (§14.2 #13) allows ±0.5% against each vendor on the event-day factor and records the spread.
  - `SPLIT` excludes cash dividends and spin-offs, matching Alpaca's own `split` adjustment (verified: it left COST prices unchanged across the special dividend).

### 6.5 Point-in-time (PIT) model (satisfies R6)

Every record that can be revised or released later has three times:

| Field | Meaning | Example (Q3 earnings) |
|---|---|---|
| `event_time` | When the thing happened or what period it describes | Fiscal period end 2026-09-27 |
| `available_at` | When the public could first know it | 8-K filed 2026-10-30 16:05 ET |
| `ingested_at` | When *our system* stored it | 2026-10-30 21:00 UTC |

- Query parameter **`as_of`** (default: now) returns only rows with `available_at <= as_of`. Backtests pass the simulated clock. Live use passes nothing.
- Revisions (restated financials, corrected bars) are **appended as new versions**, not overwritten, so `as_of` queries reproduce history. For bars: store `revision`. The latest revision wins unless `as_of` is earlier than that revision's `ingested_at`.
- Earnings release timing matters: store `report_timing: BMO | AMC | DMH | UNKNOWN` and the exact timestamp if known (from 8-K), so a strategy never trades on results released after its decision time.
- Fundamentals `available_at` = the filing's `acceptanceDateTime` from the SEC submissions API, joined to each XBRL fact through its accession number `accn` (the XBRL fact carries only a `filed` **date**, no time [V, §4.3]). For vendor fundamentals without filing dates, use `period_end + conservative lag` and label `available_at_quality=ESTIMATED`.

---

## 7. Storage design

### 7.1 What goes where

| Data | Store | Why |
|---|---|---|
| Instruments, identifiers, corporate actions | Postgres | Small, relational, needs constraints and joins |
| Coverage ledger, jobs, provider usage | Postgres | Transactional, needs `SELECT … FOR UPDATE SKIP LOCKED` |
| Fundamentals facts, earnings, news metadata, sentiment | Postgres | Modest volume (millions of rows), relational filters, PIT indexes |
| **1m and 1d bars** | **Parquet + DuckDB** behind `BarStore` | Largest volume. Columnar compression, fast range and column scans, cheap object storage. DuckDB parallelises Parquet reads across row groups [V, §4.6]. |
| Trade/quote windows | Parquet `TickCache` with TTL | Huge, rarely re-read |
| Live ticks and bars in flight | In-process buffer + EventBus | Low latency |

**Why not TimescaleDB for bars?** **[DESIGN]** Parquet + DuckDB is chosen as the lower-operations default for read-heavy history, **but this is a design choice, not a measured result: no performance comparison was proven in this research. T-12 benchmarks it on real minute data** and the `BarStore` port allows replacing it (TimescaleDB, ClickHouse) without touching callers. One verified constraint: Supabase has **deprecated TimescaleDB on Postgres 17** and recommends native partitioning with `pg_partman` [V, §4.6], so a Supabase-hosted Postgres should not be the bar store assumption.

### 7.2 Parquet layout (BarStore)

**Constraint from DuckDB's documentation [V, §4.6]:** ideal Parquet files are 100 MB–10 GB; row groups of 100K–1M rows (2,048-row groups ran about 3.7× slower in DuckDB's benchmark); parallelism is across row groups, so total row groups across files should be at least the CPU thread count.

A one-minute symbol-year is only about 390 × (sessions per year) rows, one small row group, which is **below** that guidance. So the layout is a **[DESIGN] decision gated by benchmark T-12**, with two candidates:

```
Layout A (simple, small files):
  bars/timeframe=1m/instrument_id=<id>/year=<yyyy>/part-<rev>.parquet
Layout B (guidance-aligned, "delta + base"):
  bars/timeframe=1m/delta/<fetch_id>.parquet              # small, written per fetch, listed in the manifest
  bars/timeframe=1m/base/year=<yyyy>/bucket=<n>.parquet   # compacted, sorted by (instrument_id, ts),
                                                          # row groups 100K–1M rows, file size per DuckDB guidance
```

**Measured result (T-12, 2026-11-12, real Alpaca SIP bars: AAPL, MSFT, SPY, TSLA, NVDA, all of 2023, extended hours included, 971,167 rows, zstd, 100,000-row row groups, DuckDB):**

| | Layout A (5 files, one per symbol-year) | Layout B (1 sorted file) |
|---|---|---|
| Total size | 30,655,118 bytes | 31,075,564 bytes |
| **Bytes per row** | **31.57** | **32.00** |
| Row groups | 12 | 10 |
| Q1 one symbol, 21-minute window (p50 / p95) | 3.53 / 4.66 ms | 3.72 / 4.03 ms |
| Q2 one symbol, one month | 3.80 / 3.97 ms | 3.87 / 3.96 ms |
| Q3 one symbol, full year | 3.50 / 3.90 ms | 3.31 / 3.55 ms |
| Q4 all five symbols, one day | 4.64 / 5.01 ms | 5.21 / 5.65 ms |

**Reading of the result (inference, stated as such):** at this scale (≈1M rows, 5 symbols) the two layouts are indistinguishable: every query finished in about 3–6 ms and the differences are within noise. The benchmark therefore gives **no evidence that Layout B's compaction buys anything**, and it did not test the case DuckDB's file-size guidance is about (very large data, many files). Each symbol-year file is about 6.1 MB (30,655,118 ÷ 5), well under the documented 100 MB lower guideline, and still queried in milliseconds.

**Decision [DESIGN, revised]:** start with **Layout A** (one file per symbol-year, resolved through the manifest, no compaction). Add compaction (Layout B) only if a future test at larger scale shows degradation. Because readers always resolve files through the manifest, the layout can change later without changing callers. Not measured, so do not assume: behaviour with thousands of files, concurrent writers, or object-storage (network) reads.

- **Write path [DESIGN]:** validate → write the new file as `<name>.parquet.tmp` → atomic rename → insert the manifest row and the ledger entry **in one Postgres transaction**. Compaction writes a new base file, swaps manifest pointers in one transaction, then deletes old files. Only one compactor per `(timeframe, year, bucket)` at a time, enforced with a Postgres advisory lock. Duplicate keys are resolved by highest `revision`.
- **Manifest:** table `bar_files(file_id, timeframe, kind {DELTA|BASE}, year, path, row_count, min_instrument_id, max_instrument_id, min_ts, max_ts, checksum, created_at, superseded_by)`. Readers resolve files via the manifest, never by globbing, so a half-written file is never read.
- **Parquet schema (Arrow):**

```
ts            timestamp[us, UTC]   -- bar start (1d: session open instant)
session_date  date32               -- exchange-local date
open, high, low, close   float64   -- RAW prices (use decimal later if needed)
volume        int64
vwap          float64 nullable
trade_count   int32   nullable
session       dictionary<string>   -- PRE | REGULAR | POST
feed          dictionary<string>   -- SIP | IEX | UNKNOWN
source        dictionary<string>   -- provider id, e.g. alpaca
source_kind   dictionary<string>   -- HISTORICAL | LIVE_AGG
revision      int32
ingested_at   timestamp[us, UTC]
```

Key = `(instrument_id, timeframe, ts)`. Store `float64` for MVP. If exactness is required for backtest accounting, a `decimal(18,6)` migration is a `schema_version` bump (§3.1).

### 7.3 The coverage ledger (the heart of the design)

Answers: *"Do we already hold this? If not, which exact pieces are missing?"*

```sql
-- Required: the EXCLUDE constraint below mixes equality on text columns with range overlap (&&).
-- PostgreSQL ships btree_gist as a trusted module [V, postgresql.org/docs/current/btree-gist.html];
-- that doc page does not show this exact combination, so the Phase 1 migration test must prove it on the pinned image.
CREATE EXTENSION IF NOT EXISTS btree_gist;
CREATE TABLE data_coverage (
  id               BIGSERIAL PRIMARY KEY,
  instrument_id    TEXT        NOT NULL,
  dataset          TEXT        NOT NULL,   -- bars | ticks_trades | ticks_quotes | news | fundamentals | earnings | corp_actions | sentiment
  timeframe        TEXT        NOT NULL DEFAULT '',   -- 1m | 1d | '' for non-bar datasets
  adjustment       TEXT        NOT NULL DEFAULT 'RAW',
  feed             TEXT        NOT NULL DEFAULT 'UNKNOWN',
  covered          tstzrange   NOT NULL,   -- half-open [start, end)
  status           TEXT        NOT NULL,   -- COMPLETE | EMPTY_CONFIRMED | PARTIAL | FAILED
  provider_id      TEXT        NOT NULL,
  row_count        INTEGER     NOT NULL,
  fetched_at       TIMESTAMPTZ NOT NULL,
  volatile_until   TIMESTAMPTZ,            -- re-fetch after this time (open edge)
  revision         INTEGER     NOT NULL DEFAULT 1,
  note             TEXT,
  empty_reason     TEXT,                   -- only for EMPTY_CONFIRMED: HALT | NO_TRADES | PRE_LISTING | VENDOR_GAP | UNEXPLAINED
  quality_grade    TEXT        NOT NULL DEFAULT 'UNVERIFIED',  -- UNVERIFIED | SINGLE_SOURCE | CROSS_VERIFIED | DISPUTED | REFERENCE_VERIFIED (§4.13)
  verified_by      TEXT[],                  -- second-source provider ids that agreed within tolerance
  verified_at      TIMESTAMPTZ,
  max_deviation    JSONB,                   -- e.g. {"close_bps": 0.0, "volume_pct": 0.4}
  EXCLUDE USING gist (instrument_id WITH =, dataset WITH =, timeframe WITH =,
                      adjustment WITH =, feed WITH =, covered WITH &&)   -- no overlaps
);
CREATE INDEX ON data_coverage (instrument_id, dataset, timeframe);
```

Semantics:

- **COMPLETE:** fully fetched; row count may be zero only for non-trading periods (holiday).
- **EMPTY_CONFIRMED:** provider returned no data for a period where trading was expected. Recorded so we do **not refetch forever**. Carries `empty_reason` and a `note`, and is retried after a long TTL. **A missing minute bar is not an error by itself** (measured: SPY has no minute bars 09:35–09:48 ET on 2020-03-09, a 14-minute market-wide halt, §4.13.7). Rules: (1) a hole inside a session is first re-requested once; (2) if the provider still returns nothing, a second same-feed-class provider is asked; (3) if that agrees, the hole is `EMPTY_CONFIRMED` with `empty_reason=HALT` when a halt record covers it, `NO_TRADES` when the instrument is illiquid by the configured threshold, otherwise `UNEXPLAINED`; (4) `UNEXPLAINED` holes are surfaced in `data_status` and are never silently filled. No verified historical halt source exists yet (Alpaca's live `statuses` channel carries halts, §4.1; the 2020 market-wide halt times are in the SRO report): until one is measured, `HALT` can only be set from live capture or the market-wide list.
- **volatile_until:** set for any range touching the current or most recent session, or recent news. After that time the range is re-fetched.
- **Adjacent ranges are merged** by a maintenance job to keep the table small.
- **Gap calculation** = requested range minus the union of COMPLETE/EMPTY_CONFIRMED ranges that are not volatile-expired, then further subtracted by *non-session* time via the exchange calendar (we never request weekends or holidays).

### 7.4 Store interfaces (ports)

```python
class BarStore(Protocol):
    def read(self, instrument_id: str, timeframe: Timeframe, start: datetime, end: datetime,
             *, columns: Sequence[str] | None = None, sessions: set[Session] | None = None,
             as_of: datetime | None = None) -> pa.Table: ...
    def write(self, instrument_id: str, timeframe: Timeframe, rows: pa.Table,
              *, revision_policy: RevisionPolicy) -> WriteResult: ...
    def partitions(self, instrument_id: str, timeframe: Timeframe) -> list[PartitionInfo]: ...

class CoverageLedger(Protocol):
    def missing(self, key: CoverageKey, start: datetime, end: datetime) -> list[TimeRange]: ...
    def record(self, key: CoverageKey, covered: TimeRange, status: CoverageStatus, **meta) -> None: ...
    def summary(self, instrument_id: str) -> CoverageSummary: ...
```

Anything implementing these two protocols (Timescale, ClickHouse, Delta Lake) can replace the default without touching callers.

### 7.5 Retention and eviction

| Data | Retention |
|---|---|
| 1d bars, 1m bars, fundamentals, earnings, corp actions, instruments | Permanent |
| News metadata, sentiment | Permanent (small) |
| Trade/quote windows | TTL 30 days (config), LRU eviction when over `TICK_CACHE_MAX_GB`. Ledger entries removed on eviction. |
| Raw vendor payloads (debug) | 7–14 days |

### 7.6 Sizing estimates (author's arithmetic, validate in Phase 0)

- **Row counts (arithmetic):** one regular session is 9:30–16:00 = 390 one-minute bars [V, §4.5]. Rows per symbol = 390 × (number of sessions); sessions come from the exchange calendar (T-11), not from an assumed constant. **Measured (T-1, AAPL via Alpaca SIP):** historical 1-minute bars include extended hours; March 2023 had 17,445 bars vs 8,970 regular-session bars (**1.95×**), and 2016-01-04 had 718 bars vs 390. Plan row counts with extended hours included unless the product filters them out; the ratio for less-liquid symbols is not measured.
- **Fetch cost (arithmetic from verified limits):** Alpaca returns at most 10,000 bars per page and free historical access is limited to 200 calls/min [V, §4.1]. Pages needed = ceil(rows ÷ 10,000); minutes of calls = pages ÷ 200 (regular session only: ten years at 2,520 sessions = 982,800 rows = 99 pages; with extended hours about twice that). **Measured (T-1):** one month = 17,445 rows in 2 pages, 0.61 s, no 429 retries; extrapolated ten years ≈ 210 pages ≈ 64 s.
- **Bytes per row (measured, T-12):** 31.57 bytes/row (zstd, float64 OHLC + volume + trade count + vwap + symbol column) on 971,167 real rows for five very liquid symbols. One symbol-year of these symbols was about 6.1 MB (arithmetic: 30,655,118 ÷ 5). **Total storage for the whole universe is not estimated:** liquidity varies by symbol, only five liquid symbols and one year were measured, and the tracked universe size is not decided.
- **Daily bars:** one row per symbol per session; sessions × symbols is small relative to minute data, but the symbol count of the tracked universe is not asserted here (vendor-stated coverage figures are unaudited claims, §4.1).
- Trades/quotes: tens of millions of rows per liquid symbol-day. Never bulk-stored.

---

## 8. Provider layer

### 8.1 Capability ports

One protocol per capability so a vendor implements only what it supports and can be replaced per-capability.

```python
class ProviderBase(Protocol):
    id: str                          # "alpaca"
    license_class: LicenseClass      # PERSONAL | INTERNAL | COMMERCIAL_DISPLAY | REDISTRIBUTION
    def capabilities(self) -> set[Capability]: ...
    def health(self) -> HealthStatus: ...

class BarsProvider(ProviderBase, Protocol):
    def fetch_bars(self, ref: VendorRef, tf: Timeframe, start: datetime, end: datetime,
                   *, adjustment: Adjustment, sessions: set[Session]) -> Iterator[BarPage]: ...
    def limits(self) -> BarsLimits: ...   # max_bars_per_page, max_symbols_per_call, history_start, min_delay

class TicksProvider(ProviderBase, Protocol):
    def fetch_trades(self, ref, start, end) -> Iterator[TradePage]: ...
    def fetch_quotes(self, ref, start, end) -> Iterator[QuotePage]: ...

class StreamProvider(ProviderBase, Protocol):
    async def connect(self) -> None: ...
    async def subscribe(self, refs: list[VendorRef], channels: set[Channel]) -> None: ...
    async def unsubscribe(self, refs: list[VendorRef]) -> None: ...
    def events(self) -> AsyncIterator[StreamEvent]: ...
    def max_symbols(self) -> int | None: ...

class FundamentalsProvider(ProviderBase, Protocol): ...   # statements, ratios
class EarningsProvider(ProviderBase, Protocol): ...       # calendar, actuals, estimates, surprises
class NewsProvider(ProviderBase, Protocol): ...           # articles by symbol/time
class SentimentProvider(ProviderBase, Protocol): ...      # scores per article/entity/time
class ReferenceProvider(ProviderBase, Protocol): ...      # profile, listings, identifiers
class CorporateActionsProvider(ProviderBase, Protocol): ...
```

**Adapter obligations:** (1) map vendor symbols via `VendorRef` (the identifier row for `VENDOR:<id>`), (2) return canonical models only, (3) raise typed errors (§8.5), (4) never sleep or retry internally (the layer above owns rate limiting and retry), (5) report truthfully what was requested vs returned (page counts, truncation), (6) declare `history_start` and `limits()`, (7) ship a **contract-test fixture set** (§14.3).

### 8.2 Registry and capability matrix (`config/providers.yaml`)

```yaml
providers:
  alpaca:
    enabled: true
    license_class: INTERNAL          # set per verified contract
    license_verified_on: null        # must be set before PROD use
    credentials_ref: secrets/alpaca
    capabilities: [bars, ticks, stream, news, corporate_actions, reference]
    limits: {requests_per_min: 200, ws_symbols: 30}
    budget: {monthly_cost_usd: 0}
  sec_edgar:
    enabled: true
    license_class: COMMERCIAL_DISPLAY   # license terms to be confirmed with counsel (T-14)
    capabilities: [fundamentals, earnings_actuals, reference, filings]
    limits: {requests_per_sec: 8, user_agent: "<company name> <ops contact email>"   # SEC requires a declared UA with contact [V]}
routing:
  bars:         {primary: alpaca, fallback: [tiingo]}
  ticks:        {primary: alpaca}
  stream:       {primary: alpaca}
  fundamentals: {primary: sec_edgar, fallback: [fmp]}
  earnings:     {primary: sec_edgar}          # actual release times; schedule/estimates source undecided (T-8)
  news:         {primary: alpaca, secondary: [marketaux, finnhub], merge: dedupe_by_url}
  reference:    {primary: sec_edgar, enrich: [openfigi, alpaca]}
```

Routing is **data, not code**. Moving `bars.primary` from `alpaca` to `massive` is a config change plus a backfill job.

### 8.3 License gate

On startup and on every provider call, if `ENV=prod` and `provider.license_class in (PERSONAL)` or `license_verified_on is null` for user-facing paths, **refuse** and raise `LicenseViolation`. Dev may override with `ALLOW_UNLICENSED_PROVIDERS=true`. yfinance is registered with `license_class=PERSONAL` and is therefore never usable in prod.

### 8.4 Router, rate limiter, budget, circuit breaker

- **Router:** picks provider by (capability, requested range vs `history_start`, health, remaining budget). Falls back in order on `ProviderUnavailable`, `HistoryNotAvailable`, or open breaker. `source` is recorded per row.
- **Rate limiter:** token bucket per `(provider, credential)`, shared across **all workers and processes** through Postgres or Redis, so many workers never exceed the vendor limit. Honor `429`, `Retry-After`, and vendor headers. Keep a configurable safety margin below each vendor's stated maximum **[DESIGN]** (e.g. the SEC states a 10 req/s maximum [V], so the SEC client is configured lower).
- **Budget:** per-provider counters for calls, bytes, and cost; hard stop and alert at a configured fraction of the daily/monthly quota. Interactive requests may use a reserved slice so a bulk backfill cannot starve them.
- **Circuit breaker:** after N consecutive failures, open for a cool-down; the router skips the provider. Half-open probe restores.
- **Retries:** exponential backoff with jitter on transient errors only. Idempotent requests only.

### 8.5 Typed errors (consumers branch on these)

`RateLimited(retry_after)` · `QuotaExhausted(resets_at)` · `HistoryNotAvailable(earliest)` · `SymbolNotCovered` · `Unauthorized` · `LicenseViolation` · `ProviderUnavailable` · `MalformedResponse` · `PartialResponse(returned, expected)`

---

## 9. Fetch planner and job system

### 9.1 Read-through query flow (what happens on `get_bars`)

```
get_bars(AAPL, 1m, 2024-04-01T09:30 → 09:51 ET)
 1. resolve_instrument → instrument_id
 2. normalize window → UTC, clip to calendar sessions, determine stored timeframe (1m)
 3. ledger.missing(...) → gaps[]
 4. gaps empty? ──yes──▶ BarStore.read → aggregate → adjust → envelope  (no vendor call)
        │ no
 5. classify gap size:
      small (≤ SYNC_BUDGET calls & ≤ SYNC_TIMEOUT) → fetch synchronously at P1, write, re-read
      large → enqueue backfill job(s) at P2, return PARTIAL result now + job_id + coverage
 6. response always includes coverage { requested, available, missing, status, job_ids }
```

Single-flight: two simultaneous requests for the same missing range share one fetch job (key = `(instrument, dataset, tf, adj, feed, range)`), enforced with a Postgres unique key on in-flight jobs.

### 9.2 Chunking

A gap becomes vendor calls sized to the adapter's `limits()`:

- Respect `max_bars_per_page` and `max_symbols_per_call`. Batch multiple symbols per call **only** for daily hydration.
- Intraday chunk by calendar month or by page-token continuation. Daily: one call per symbol covers decades.
- Align each fetch to whole sessions so ledger entries are clean. Tail chunk is `volatile_until = now + TTL`.
- A fetch result is **validated, written, and ledger-recorded per chunk**, so a crash loses at most one chunk and the job resumes from the ledger (resume is automatic because the gap is recomputed).

### 9.3 Priority classes and isolation (R5)

| Class | Used for | Pool | Rate budget |
|---|---|---|---|
| **P0 Live** | Subscriptions, quote refresh, current-session bars | Dedicated worker + dedicated connection/credential if possible | Reserved share (≥30%) |
| **P1 Interactive fill** | Small gaps for a request a user or agent is waiting on | Interactive pool | Reserved share (≥30%) |
| **P2 Hydration** | First-touch ticker hydration, minute backfill | Background pool | Remainder |
| **P3 Bulk** | Universe daily backfill, nightly refresh, corp-action revalidation | Bulk pool, off-hours | Leftover only |

A lower class **never** blocks a higher one: higher classes preempt queue order and own reserved token-bucket slices. This mirrors QuantRocket's priority queue (§3.1) but with shared limits across classes.

**Queue implementation (MVP):** Postgres table with `SELECT … FOR UPDATE SKIP LOCKED`, `priority`, `run_after`, `attempts`, `dedupe_key`, `payload`, `state`. Behind a `JobQueue` port, so Redis/SQS/Temporal can replace it.

```sql
CREATE TABLE jobs (
  id BIGSERIAL PRIMARY KEY, kind TEXT NOT NULL, priority SMALLINT NOT NULL,
  dedupe_key TEXT UNIQUE, payload JSONB NOT NULL,
  state TEXT NOT NULL DEFAULT 'QUEUED',       -- QUEUED|RUNNING|DONE|FAILED|CANCELLED
  attempts INT NOT NULL DEFAULT 0, max_attempts INT NOT NULL DEFAULT 5,
  run_after TIMESTAMPTZ NOT NULL DEFAULT now(), locked_by TEXT, locked_at TIMESTAMPTZ,
  progress JSONB, error TEXT, created_at TIMESTAMPTZ DEFAULT now(), updated_at TIMESTAMPTZ DEFAULT now());
CREATE INDEX ON jobs (state, priority, run_after);
```

Stale `RUNNING` jobs (lock older than N minutes) are re-queued by a reaper.

### 9.4 Hydration plan for "Apple" (first-touch)

`hydrate(instrument_id, depth="standard")` creates ordered jobs:

| Step | Dataset | Priority | Notes |
|---|---|---|---|
| 1 | Resolve and enrich reference | P1 | SEC + OpenFIGI + vendor. Fast. |
| 2 | Corporate actions (full) | P1 | Needed before adjusted queries |
| 3 | Daily bars, max history | P1 | One call; unlocks most research |
| 4 | Fundamentals + filings index | P2 | EDGAR companyfacts |
| 5 | Earnings (history + next date) | P2 | |
| 6 | News (recent window) + sentiment | P2 | |
| 7 | Minute bars, newest year first, then older back to provider `history_start` | P2 | Newest-first so recent windows become available soonest |
| 8 | Live subscription (if requested) | P0 | Counted against `ws_symbols` |

`hydrate` returns immediately with a `HydrationStatus` (per-step state and ETA). `data_status` exposes progress (§12.4).

### 9.5 Eager universe backfill (daily only)

A nightly **P3** job maintains daily bars and corporate actions for the whole tracked universe. Prefer **bulk endpoints** (multi-symbol requests or whole-market daily summaries; Massive lists a Daily Market Summary endpoint [V, §4.1], and Alpaca bars accept a symbol list [V]; confirm per vendor in Phase 0) over per-symbol calls. Minute data is never universe-wide by default; a `pre_warm(universe, tf, from)` call exists for explicit warm-ups.

**The universe is a seed list, not a limit (owner decision 2026-11-12).** Any ticker or company name works through hydrate-on-first-mention (§9.4). `config/universe.yaml` only controls (a) which instruments get the nightly eager daily backfill and (b) which get live-stream slots (cap 30 on the free plan, T-13). **MVP default: 10 symbols — AAPL, MSFT, NVDA, TSLA, AMZN, META, SPCX, COST, KO, SPY** (covers a new listing, an ETF, a special dividend, a ticker change, and regular dividends). Editing the file needs no code change.

### 9.6 Freshness jobs

- After each close (+ configurable lag): refresh the latest session's 1m and 1d bars to the vendor's *final* values, replacing live-aggregated bars (§10.4).
- Daily: new filings (EDGAR submissions diff), earnings calendar, corporate actions for active symbols.
- Hourly (market hours): news for active symbols.
- Weekly: re-check ledger ranges flagged adjusted-by-vendor for new splits; re-validate a random sample of old ranges against the vendor to detect silent restatements.

---

## 10. Real-time pipeline

### 10.1 Flow

```
StreamProvider(WebSocket) → Stream Gateway → normalize → validate ─┬→ EventBus topic ticks.<instrument_id>
                                                                   ├→ 1m Aggregator → topic bars.1m.<instrument_id> → BarStore (LIVE_AGG)
                                                                   └→ Latest-quote cache (Redis/in-proc, TTL)
```

### 10.2 Gateway responsibilities

- One upstream connection per credential **[DESIGN]**. Measured on Alpaca free (T-13): **one connection per account (second auth gets 406)** and **30 symbols total across trades+quotes (31st gets 405)**. The gateway therefore **must multiplex** all internal subscribers over a single connection and **rank symbols** for the 30 slots (open positions and watchlist first; everything else is served by REST polling with the ledger). A paid plan's limits are unmeasured.
- **Subscription manager** with ref-counting: subscribe on first subscriber, unsubscribe on last, enforce `ws_symbols` (30 on Alpaca free [V]); excess requests return `LIVE_LIMIT_REACHED` plus fallback to polled snapshots.
- Heartbeat, auto-reconnect with backoff, **gap detection** on reconnect: record the disconnect interval and enqueue a P1 fetch to patch the missing bars/ticks from REST.
- Backpressure: bounded queues; drop-oldest policy for tick topics, never for bar topics.

### 10.3 Aggregator

Builds 1m bars from trades (or accepts vendor minute bars) using §6.3 rules. Emits an **in-progress bar** (`is_final=false`) at most once per second and a **final bar** at minute close + grace (e.g. 2 s) for late prints. Corrections and cancels adjust the open bar.

### 10.4 History vs live are different things (R4)

- Live aggregates carry `source_kind=LIVE_AGG` and the **feed** they came from. On the IEX feed (a single exchange [V]) volume is not consolidated.
- After the session, the **reconciler** fetches the vendor's historical 1m/1d bars for the day and **replaces** the live rows (bump `revision`), recording the max price/volume deltas as a data-quality metric.
- Consumers can request `source_kind` filter; the default returns the best available (final historical preferred over live).
- Document in the response `warnings` when a window mixes sources (e.g. `"09:30–15:12 historical, 15:12–now live-aggregated (IEX only)"`).

### 10.5 Consumer API for live data

`subscribe(instrument_ids, channels={"quotes","trades","bars_1m"}) -> Subscription` (async iterator and callback forms), plus `get_quote(instrument_id)` (latest quote with `as_of`/`age_ms` and `delayed` flag). The same canonical event types are used by replay in backtesting later, so a strategy can run unchanged against history or live.

---

## 11. Dataset specifications

Common envelope fields for all rows: `instrument_id, source, fetched_at/ingested_at, available_at, revision`.

### 11.1 Reference and context data

- `instrument`: `instrument_id, name, instrument_type, status, primary_exchange (MIC), country, currency, sector, industry (taxonomy named, e.g. SIC from SEC, GICS only if licensed), listing_date, delisting_date, shares_outstanding (with as-of), cik, description, website, logo_url`
- `instrument_identifier(instrument_id, id_type, id_value, valid_from, valid_to, source)`
- Also store **trading-calendar facts** (exchange, tz) and **index membership** (e.g. S&P 500 with dates) when a vendor supplies them.
- Seed from SEC `company_tickers_exchange.json` + OpenFIGI; refresh nightly; log every identifier change.
- Context fields are **time-versioned** (`valid_from`) so shares outstanding or sector classification can be queried `as_of`.
- **ETFs (owner decision 2026-11-12: include if cheap; it is).** Measured 2026-11-12 on SPY and QQQ: Alpaca bars work for SPY (T-1 DST test, T-12); Alpaca `/v2/assets/SPY` returns class `us_equity`, exchange `ARCA`, status `active`; Alpaca news for SPY returns articles; Alpaca corporate actions for SPY returned 4 `cash_dividends` in a 2025 query (e.g. ex_date 2024-12-20, rate 1.965548); OpenFIGI maps SPY and QQQ (`securityType: ETP`, while SPCX is `Common Stock`). **The SEC ticker file contains SPY but not QQQ**, so it is not an ETF registry: ETF reference data comes from Alpaca assets plus OpenFIGI. Finnhub `profile2` for SPY returned an empty object. Scope in the MVP: bars, ticks, news, corporate actions and reference are served for ETFs exactly as for stocks; **`get_fundamentals` and `get_earnings` return `status: NOT_APPLICABLE` for an ETF, not an error.** Not tested and out of MVP scope: fund holdings, NAV, expense ratio, creation/redemption data, and SEC XBRL for ETF trusts.

### 11.2 Corporate actions

`corporate_action(instrument_id, action_type {SPLIT, REVERSE_SPLIT, CASH_DIVIDEND, STOCK_DIVIDEND, SPINOFF, MERGER, TICKER_CHANGE, DELISTING}, ex_date, record_date, pay_date, ratio_from, ratio_to, amount, currency, source, available_at, revision)`
Cross-check two sources for splits (a wrong split ruins every adjusted series). Disagreements go to the quarantine queue (§11.9).
**Delistings and listing status come from a different source than corporate actions.** Measured: Alpaca's corporate-actions feed returned no record for BBBY's 2023 delisting, while the issuer's 8-K Item 3.01 states the Nasdaq notice date (2023-04-24), the rules cited, the suspension (at the opening of business 2023-05-03) and that it will not appeal. Rules **[DESIGN]**: (1) the SEC adapter reads 8-K Item 3.01 filings and writes `corporate_action(action_type=DELISTING, ...)` with `available_at` = the filing's `acceptanceDateTime`; (2) `instrument_status` becomes `SUSPENDED` from the stated suspension date and `DELISTED` only once a second signal exists (the vendor asset record turns inactive, T-4 lists inactive assets, or no bars arrive for a configured number of sessions); (3) the last bar date from the price vendor must not be later than the suspension date, else flag the instrument; (4) the instrument and its bars are **never deleted** (survivorship-bias-free history). Vendor coverage differs: Tiingo returned nothing for BBBY over 2023-04-24..05-10 (cause not determined), so a second-source check on a delisted name must tolerate "vendor has no history" without marking the first source wrong.

### 11.3 Fundamentals

- **Primary: SEC EDGAR companyfacts** → normalized `fundamental_fact(instrument_id, concept, value, unit, fiscal_year, fiscal_period, period_start, period_end, form (10-K/10-Q), accession, filed_at → available_at, taxonomy_tag, restated_flag, revision)`.
- **Normalization layer** maps raw XBRL tags (`us-gaap:Revenues` was observed in live data [V, §4.3]; the full tag list per concept is built from the data in T-10) to a **canonical concept dictionary** (`revenue`, `net_income`, `eps_diluted`, `total_assets`, `operating_cash_flow`, ...), kept in a versioned mapping file. Unmapped tags are retained raw and counted, so coverage gaps are visible.
- Derived: TTM, ratios (P/E, margins) computed at query time from facts **as of** the requested date and the price on that date, never stored as vendor "current" values that would leak the future.
- Fallback vendor (FMP etc.) fills statements in the same canonical schema with `available_at_quality=ESTIMATED` when filing dates are missing.
- EDGAR rule compliance [V, §4.3]: declared `User-Agent` with contact, request rate configured below the stated 10 req/s maximum, and the nightly bulk `companyfacts.zip` for universe-wide loads.

### 11.4 Earnings

`earnings_event(instrument_id, fiscal_period, scheduled_date, scheduled_timing {BMO|AMC|DMH|UNKNOWN}, actual_reported_at (from 8-K Item 2.02 acceptance time), eps_actual, eps_estimate_mean, eps_surprise, revenue_actual, revenue_estimate, estimate_count, source, available_at, revision)`
- **Actual release time:** 8-K Item 2.02 is "Results of Operations and Financial Condition" and an 8-K is due within four business days of the event [V, §4.3], so its `acceptanceDateTime` (UTC, from the submissions API [V]) is the guaranteed **upper bound** on when results were public, and an earlier press-release timestamp may exist. `available_at = min(known public timestamps)`, with the 8-K acceptance as the ceiling. Vendor schedules are forecasts.
- Estimates must be stored as **snapshots over time** (`estimate_asof`) for PIT-correct surprise analysis. If the free vendor only returns the latest estimate, record that limitation in `data_status`.
- Include `next_earnings_date` in the hydration result.

### 11.5 News and sentiment

```
news_article(article_id, instrument_ids[], headline, summary, url, canonical_url_hash, source_name,
             vendor, vendor_article_id, published_at (= available_at), language, ingested_at)
news_article_instrument(article_id, instrument_id, relevance)      -- many-to-many
sentiment_score(article_id, instrument_id, scorer_id, scorer_version, score [-1,1], label,
                confidence, computed_at)                            -- PK incl. scorer_id+version
sentiment_aggregate(instrument_id, window_start, window_end, scorer_id, mean_score, article_count)
```

- Dedupe by `canonical_url_hash` plus normalized-headline similarity when merging vendors.
- **[DESIGN] copyright rule:** store headline, URL, source, summary and tickers only; do not store or re-serve full article bodies unless the vendor's license allows it (confirm in T-14). Alpaca's news endpoint can return `content` ("might contain HTML, may be empty") [V]; do not request it by default.
- **Scope decision (owner, 2026-11-12): this block ingests, stores and serves vendor-provided sentiment only.** No scoring model is selected or built here. The `SentimentProvider` port and the `scorer_id`/`scorer_version` columns exist so a later component can add a scorer (for example an LLM scorer) by adding rows, never by changing this block. Vendor scores ingest as `scorer_id=marketaux`; rows are never overwritten. `get_sentiment` therefore reports `status: LIMITED` with `scorers: ["marketaux"]`, and the raw stored news text (headline, summary, URL) is what a later scorer would read. If a scorer is added later, pin its model ID and prompt in `scorer_version` and cache outputs for reproducibility (R6).
- Sentiment aggregates are computed at query time from `published_at <= as_of`.

### 11.6 Historical and real-time trades and quotes

`trade(instrument_id, ts, price, size, exchange, conditions[], trade_id, tape)` · `quote(instrument_id, ts, bid, bid_size, ask, ask_size, bid_exch, ask_exch, conditions[])`
Fetched **on demand by window**, written to `TickCache` with TTL (§7.5), recorded in the ledger as `ticks_*` with tight ranges. Size guard: refuse windows estimated above `MAX_TICK_ROWS` (return `WINDOW_TOO_LARGE` with a suggested narrower window or a bar-level alternative). Which vendors serve historical trades/quotes on which plan is **not established** (Alpaca's docs pages read did not cover the trades and quotes endpoints; T-1/T-2). `get_ticks` must surface any plan limitation in `warnings`.

### 11.7 Bars

Per §6–§7. QC checks at write time: `low ≤ min(open, close) ≤ max(open, close) ≤ high`, `volume ≥ 0`, price > 0, timestamp inside a known session (else flag `session=PRE/POST` or reject), no duplicate keys, gap detection vs calendar (missing minutes → the §7.3 hole procedure: re-request, second same-feed-class source, then `EMPTY_CONFIRMED` with an `empty_reason`; halts legitimately create holes), jump detection (|return| > threshold without a corporate action → flag). Failed rows go to **quarantine**, never silently written or dropped.

### 11.8 Aggregation rules (derive 5m/1h/1w/... from 1m/1d)

**A daily bar is not the aggregate of its minute bars (measured 2026-11-12, Alpaca SIP).** AAPL 2026-11-05: the 1Day bar open/high/low (353.89 / 355.38 / 342.06) equal the regular-session minute aggregates, but its close 344.17 differs from the last regular minute close 344.33 (a closing-auction price), and its volume 75,846,688 is the all-hours total while regular-session minute volume sums to 58,016,478. COST 2023-12-27: close 666.80 vs last minute close 667.00; volume 1,876,043 vs 1,582,530. GE 2021-08-02: all equal except volume (25,277,315 vs 23,850,749). Rules: (1) `1d` is stored from the vendor's daily bar, never rebuilt from `1m`; (2) every daily row carries `volume_scope` (Alpaca = `ALL_HOURS`); (3) a derived `1d` from minutes is allowed only when explicitly requested and is labelled `derived_from=1m`, `volume_scope=REGULAR`; (4) reconciliation between stored `1m` and `1d` uses open/high/low only, never close or volume; (5) the MVP's "regular session only" rule applies to minute bars; daily bars are whatever the vendor's definition is, disclosed through `volume_scope`.

`open = first(open)`, `high = max(high)`, `low = min(low)`, `close = last(close)`, `volume = sum(volume)`, `vwap = Σ(vwap·volume)/Σ(volume)`, `trade_count = sum`. Weekly/monthly from `1d` by exchange-local calendar week/month. Buckets with missing child bars are marked `is_partial` or `has_gaps`. Never forward-fill silently. Optional `fill=ffill` is an explicit parameter and is tagged in the response. Result cache: LRU keyed by `(instrument, tf, window, adjustment, ledger_version)`.

### 11.9 Quarantine

`quarantine(id, dataset, instrument_id, payload, reason, provider_id, created_at, resolution)`. Anything failing validation lands here; a report endpoint and metric expose counts. No downstream consumer ever sees quarantined rows.

---

## 12. The tool interface

### 12.1 Design rules

- **One service object (`DataService`), many thin transports** (Python SDK, REST, LLM tool schemas/MCP, CLI). Business logic lives only in `DataService`.
- **Every call accepts an instrument reference** (`"AAPL"`, `"Apple"`, FIGI, CIK, or `instrument_id`) and resolves it, so an LLM can pass what the user said.
- Every response uses the **envelope** (§12.3). Every list-returning call is paginated. Every time parameter is ISO-8601 with an offset or an explicit `timezone` field.
- **Idempotent and side-effect-light:** reads may trigger background hydration (`auto_hydrate=true` default) but never block beyond `max_wait_ms`.
- Versioned: `/v1/...`; tool schemas carry `schema_version`. Additive changes only within a major version.

### 12.2 Operations

| Operation | Purpose | Key parameters |
|---|---|---|
| `resolve_instrument(query, as_of?)` | Name/ticker/ID → instrument(s) | `query`, `limit` |
| `hydrate(instrument, depth?, include?, live?)` | "Fetch everything about this ticker" | `depth: minimal\|standard\|deep`, `include[]` |
| `get_overview(instrument)` | One-shot summary: reference, last price, key fundamentals, next earnings, latest news, sentiment, **coverage** | — |
| `get_reference(instrument, as_of?)` | Reference/context | |
| `get_bars(instrument, timeframe, start, end, adjustment?, sessions?, as_of?, fill?, max_wait_ms?)` | Historical bars at any timeframe/window | `timeframe` ∈ {1m,5m,15m,30m,1h,4h,1d,1w,1M} |
| `get_ticks(instrument, kind{trades,quotes}, start, end, limit?)` | Tick windows (on demand) | |
| `get_quote(instrument)` | Latest quote/trade snapshot | |
| `subscribe(instruments, channels)` | Live stream | |
| `get_fundamentals(instrument, concepts?, period?, as_of?)` | PIT fundamentals | |
| `get_earnings(instrument, start?, end?, as_of?)` | History + upcoming | |
| `get_news(instrument, start?, end?, limit?, min_relevance?)` | News metadata | |
| `get_snapshot(instrument, bars_days=365)` | **Everything at once for one instrument, for dashboards (§12.9):** reference, daily bars for the last `bars_days`, latest news (capped), key fundamentals, last four earnings, corporate actions in the window, sentiment, and coverage. One call, one bounded result, with the §12.8 source header and per-section provenance | |
| `get_sentiment(instrument, start?, end?, scorer?, granularity?)` | Scores/aggregates | |
| `get_corporate_actions(instrument, start?, end?)` | Splits/dividends/etc. | |
| `data_status(instrument?, dataset?)` | Coverage, freshness, limits, readiness (§12.4) | |
| `job_status(job_id)` | Track background work | |

### 12.3 Response envelope

```json
{
  "data": [ ... ],
  "meta": {
    "instrument": {"instrument_id": "01J…", "ticker": "AAPL", "name": "Apple Inc.", "exchange": "XNAS"},
    "request": {"timeframe": "1m", "start": "2024-04-01T13:30:00Z", "end": "2024-04-01T13:51:00Z",
                "timezone": "America/New_York", "adjustment": "SPLIT", "as_of": null},
    "served_from": {"store": 1.0, "vendor_calls": 0},
    "coverage": {"status": "COMPLETE", "available": [["2024-04-01T13:30:00Z","2024-04-01T13:51:00Z"]], "missing": [], "job_ids": []},
    "provenance": [{"provider": "alpaca", "feed": "IEX", "source_kind": "HISTORICAL", "fetched_at": "2026-11-12T15:02:11Z"}],
    "freshness": {"latest_data_at": "2024-04-01T13:50:00Z", "volatile": false},
    "warnings": [{"code": "IEX_ONLY_VOLUME", "message": "Volume reflects IEX only (a single exchange) and is not consolidated volume; not suitable for volume-based signals."}],
    "page": {"next": null}
  }
}
```

`coverage.status` ∈ `COMPLETE | PARTIAL | PENDING (job running) | UNAVAILABLE | LIMITED`. Warnings are machine-coded and human-readable. The AI assistant and UI render them directly (R7).

### 12.4 `data_status` (plain-language readiness, R7/R8)

```json
{
  "instrument": "AAPL",
  "readiness": "READY_WITH_LIMITS",
  "datasets": {
    "bars_1d":   {"from": "2016-01-04", "to": "2026-11-11", "status": "COMPLETE", "fresh_as_of": "2026-11-12T01:05Z"},
    "bars_1m":   {"from": "2024-01-02", "to": "2026-11-11", "status": "PARTIAL", "backfilling": {"job_id": 812, "eta_s": 540}},
    "fundamentals": {"from": "2009-06-30", "status": "COMPLETE", "pit": "FILED_DATE"},
    "earnings":  {"status": "COMPLETE", "next": "2027-01-29 AMC", "estimates": "LATEST_ONLY"},
    "news":      {"from": "2026-05-12", "status": "LIMITED", "reason": "Source history limit (illustrative example)"},
    "sentiment": {"status": "LIMITED", "scorers": ["marketaux"]},
    "live":      {"status": "AVAILABLE", "feed": "IEX", "delay": "real-time", "symbols_used": "3/30"}
  },
  "limits": ["Free IEX feed: volume and highs/lows are not consolidated."],
  "cost_today": {"alpaca": "0 USD, 412/10000 calls"}
}
```

`readiness` ∈ `READY | READY_WITH_LIMITS | HYDRATING | NOT_AVAILABLE`. A strategy or the assistant can gate on this instead of discovering gaps by failure.

### 12.5 LLM tool schemas

Generate function-calling JSON schemas **from the same Pydantic request models** the REST layer uses, so they cannot drift. Tool descriptions must tell the model: use `data_status` first for unfamiliar tickers, never invent coverage, pass `as_of` for historical simulations, treat `warnings` as binding. Provide an MCP server wrapper exposing the same operations (e.g. `data.get_bars`). Cap tool-response size (rows and bytes) and return `next` cursors, so large windows do not blow the model's context. For bars over a threshold, return a summary plus a signed download handle (Parquet/CSV), not inline rows.

### 12.6 Auth and quotas

API keys per consumer, scopes (`read`, `hydrate`, `live`, `admin`), per-key rate limits, and per-consumer vendor-call attribution so one runaway agent is visible and capped.

### 12.7 Developer console (DEFERRED: not built in this block)

**Owner decision 2026-11-12, revised later the same day: the web console is NOT part of this build.** The owner validates the system by connecting the MCP server (§12.5, §12.8) to an AI client such as Claude, and through the CLI. The design below is kept only so a console can be built later or folded into the dashboards component. **Do not implement it now.**

*Original purpose:* to let the two founders see and try the data foundation without writing API calls, and to make its honesty features (coverage, warnings, quality grades, feeds) visible. It is **not** a product UI and **not** the journal/dashboards component (§16). No trading, no editing, no accounts.

**Rules**
1. **Thin client.** Plain static HTML, CSS and JavaScript in `ui/`, served by the `app` container, calling only the public REST API (§12.2). It never reads Postgres or Parquet. `docker compose up` must be enough to run it: no separate frontend build step or Node toolchain is required. Any charting or JavaScript library is **vendored into the repo at an exact pinned version with its license file**, with no runtime CDN. Confirm the library's license permits this before adding it.
2. **Local only.** Binds to `127.0.0.1`. No login in dev. With `ENV=prod` the console is disabled unless API auth (§12.6) is on.
3. **Views** (tabs on one page are fine):
   - **Search:** ticker or company name → resolution result. Ambiguous names show candidates; `private_company` and `not_found` are shown plainly; the resolved ticker-as-of-date is echoed.
   - **Overview:** `get_overview` — reference, last price, next earnings, latest news, sentiment and coverage.
   - **Chart:** daily or minute bars; date and time range with a timezone selector (default is the exchange timezone, echoed); adjustment selector (`RAW`, `SPLIT`, `SPLIT_DIVIDEND`); visible badges for `feed`, `volume_scope` and `quality_grade`; corporate-action markers; holes shown with their `empty_reason` (for example the 2020-03-09 halt).
   - **News:** articles with source, time, tickers, link and vendor sentiment score if present; date window and `as_of`.
   - **Fundamentals and earnings:** tables with `available_at`; ETFs show the `NOT_APPLICABLE` message; `as_of` input.
   - **Corporate actions.**
   - **Live:** the seed-list symbols with last price, the feed label (`IEX`), connection state and message rate; `LIVE_LIMIT_REACHED` shown when the 30-symbol cap is hit.
   - **Data status:** coverage per dataset (`COMPLETE`, `PARTIAL`, `EMPTY_CONFIRMED` with reasons), quality grades, provider health, job queue by priority class, quarantine count.
4. **Never hide honesty fields.** Every view shows the response's `warnings`, `provenance`, `feed`, resolved time window and `quality_grade` (§12.3). Loading states show hydration progress from `data_status`.
5. **Acceptance (end of Phase 5):** in a real browser, run golden scenarios #1, #6, #11, #15 and #17 (§14.2) through the UI, save the screenshots in `docs/ui/`, and confirm no console errors at 1280 px desktop width. A mobile layout is not required.

**Out of scope:** user accounts, saved views, alerts, order entry, strategy or backtest screens, and any write operation.

### 12.8 Source attribution and how the MCP server presents it

**Owner requirement 2026-11-12: every answer must say where its data came from** (which service, which feed, how fresh), so the owner can follow what is happening when the tool is used from an AI chat.

**What is recorded (extends the `provenance` field in §12.3)**
1. **Per response:** one `provenance` entry for **every provider that contributed**, not only the first: `{provider, dataset, feed, source_kind, range_or_count, fetched_at, served_from}`, where `served_from` is `STORE` (we already held it; `provider` and `fetched_at` are those of the original fetch, so the age is visible) or `VENDOR_NOW` (fetched for this request). A result stitched from several providers over time lists each with its range. Fallbacks are marked (`is_fallback: true`, plus a warning) so a switch from the primary is never silent.
2. **Per item, where one result mixes sources:** each news article carries `provider` (the service we got it from, e.g. `alpaca`, `marketaux`) **and** `publisher` (the original source name, e.g. `benzinga`, which can be blank, §4.1 T-3 follow-up). Each fundamental fact carries `provider=sec_edgar` and its `accession`; each earnings row its source and timestamp origin; each corporate action its provider and which sources agreed (§11.2). Bars carry provenance by **range**, not by row, to keep results small.
3. **Quality and limits shown with the source:** `feed` (`SIP`, `IEX`, `MULTI_VENUE_PARTIAL`), `quality_grade`, `volume_scope` for daily bars, and any warning (for example `IEX_ONLY_VOLUME`).

**How the MCP server presents it**
1. Every tool result begins with a short plain-language **header** in the text content, then the data: for example `Sources: Alpaca (SIP feed), served from our store, originally fetched 2026-11-12 15:02 UTC · Quality: SINGLE_SOURCE · Warnings: none`. For news the header lists the providers and the item lines show `publisher via provider`. The full structured envelope follows in the same result. Use the SDK's structured-output feature if the MCP version in use supports it; verify against the MCP specification version at build time.
2. The MCP server `instructions` and every tool description tell the model to **state the sources, feed and warnings in its answer** and never to present data without them. This cannot force a client to display them, so the header is written to be quoted as it is.
3. The CLI prints the same header as a footer under its tables.
4. Provider names are stable ids from `providers.yaml` with a human label (`alpaca` → "Alpaca", `sec_edgar` → "SEC EDGAR").

**Acceptance:** a test MCP client calls every tool and asserts the header names each contributing provider, the feed and the age for `STORE` results (golden scenario #19, §14.2). The owner then repeats scenarios #1, #6 and #11 in Claude and confirms the sources appear in the chat.

### 12.9 Dashboards inside Claude (deferred; what is built now so it stays cheap)

**Owner request 2026-11-12:** see all the data for a ticker at once, as a dashboard in Claude. **Decision: the build does not include any UI.** It builds one enabler, the `get_snapshot` tool (§12.2), and records what is known about the two ways Claude can show UI, so nobody has to rediscover it.

What was found on 2026-11-12 (web search; **not tested with our server**):
1. **Claude can build the visual itself from tool results.** Ask Claude to "build a dashboard for Apple"; it calls `get_snapshot`, then writes an artifact (the panel on the right) from the returned data. That artifact is a snapshot of the data it received, and it needs nothing from our server except a well-shaped result. This is the route to try first.
2. **MCP Apps (official MCP extension):** a tool can point to a `ui://` resource that the host renders in a sandboxed iframe inside the conversation; hosts that do not support it fall back to the tool's text. The official MCP page lists Claude among supporting hosts, and third-party pages disagree on ChatGPT [modelcontextprotocol.io/extensions/apps]. It is an open extension, not an Anthropic-only feature, but each client decides whether to render it. Building it later means adding a `ui://` resource to the MCP server; check the client support at that time.
3. **Live artifacts that call MCP connectors** exist in Claude Code, but Anthropic's artifact documentation, as summarised by the search results, says a published page cannot call a local MCP server configured in Claude Code (local servers can feed data only while Claude builds the page). Our server runs locally in Docker, so a live-refreshing artifact is **unlikely to work** without hosting the MCP server remotely. Not tested.

**Requirements now:** `get_snapshot` returns bounded, consistently shaped JSON (field names stable, numbers as numbers, timestamps in UTC with the timezone stated) so a model can chart it without guessing; every section carries its provenance (§12.8); result size is capped with the §12.5 rules; if a section is missing or partial it says so instead of being omitted.

---

## 13. Operations (kept in-module; the Platform Operations section consumes these)

- **Config:** `providers.yaml`, `datasets.yaml`, environment overlay (`dev|staging|prod`). Prices and limits live here, not in code.
- **Secrets:** vendor keys in a secrets manager (any managed secrets store), never in the repo or logs. Redact in structured logs.
- **Observability** (metrics + structured logs + traces, correlated by `request_id` and `job_id`):
  - Query: p50/p95 latency by operation, store-hit ratio, vendor calls per request, partial-response rate.
  - Providers: calls, errors by type, `429` count, quota remaining, breaker state, cost.
  - Jobs: queue depth by priority, age of oldest queued job per class, retries, failures.
  - Data quality: quarantine count, live-vs-historical reconciliation deltas, ledger gaps in active symbols, freshness lag per dataset.
  - Live: WS connected state, reconnects, tick lag, dropped messages.
- **Alerts:** quota >80%, breaker open >5 min, freshness lag beyond SLA for active symbols, queue starvation (P1 oldest >30 s), reconciler delta above threshold, stream down during market hours.
- **Scheduling:** one scheduler (cron-like) owned by this module for §9.6 jobs; idempotent, with `scheduled_runs` table and a "missed run" catch-up on boot.
- **Recovery (R5, brief §6):** kill-at-any-point safe. Jobs resume from the ledger. Stream gateway reconnects and patches gaps. Document explicitly: *automatic*: job resume, reconnect, gap patch. *Operator action*: credential rotation, vendor plan change, quarantine review.
- **Backups:** Postgres PITR; Parquet bucket versioning plus a documented **restore drill** (rebuild ledger from the manifest + files; verify checksums). "Prove restore, not backup creation."
- **Audit:** log which consumer fetched what and which vendor calls it triggered.

---

## 14. Testing and acceptance

### 14.1 Test layers

| Layer | What |
|---|---|
| Unit | Aggregation, adjustment factors, calendar edge cases (early close, DST change days, holidays), gap math, interval merge, tz conversion, enum mapping |
| Contract (per provider) | Same suite run against each adapter with **recorded fixtures** (VCR), plus an opt-in live mode. Verifies canonical mapping, bar-timestamp convention, pagination, typed errors, `limits()` truthfulness |
| Property-based | Ledger invariants: no overlaps; `missing ∪ covered = requested`; aggregation(1m→1d) equals vendor daily within tolerance |
| Integration | Postgres + Parquet end-to-end: query → plan → fetch (fake provider) → write → re-query with zero vendor calls |
| **PIT leak tests** | For fundamentals, earnings, news, corp actions: with `as_of=T`, assert no row has `available_at > T`. Include a known restatement and a known late filing |
| Load / workload (R5) | Run the **intended workload**: bulk backfill of N symbols *while* live subscriptions and interactive queries run. Assert P0/P1 latency SLOs hold and rate limits are never exceeded |
| Recovery | Kill workers mid-chunk, drop WS mid-session, corrupt a temp file; assert resume, patching, no half-written reads |
| Swap test | Replace the bars provider with a second adapter via config only; golden queries must match within tolerance and `source` changes |
| Licensing gate | `ENV=prod` with a PERSONAL provider must refuse to start |
| **Accuracy (§4.13)** | Reconciliation job flags a seeded bad bar, a missing dividend, and a split mismatch; ranges below the minimum `quality_grade` are returned with a `DATA_QUALITY` warning (or refused when `min_quality` is set) |

### 14.2 Golden scenarios (must pass before "done")

1. Cold start: `get_overview("Apple")` returns reference immediately and `data_status` shows hydration progress; within the documented time, daily history is `COMPLETE`.
2. `get_bars(AAPL, 1d, 2023-01-01→2024-12-31)`, then `2024-01-01→2024-03-31`, then `2024-04-01→2024-04-02` at `1h`, then `2024-04-01 09:30–09:51 ET` at `1m`: **after the first hydration, zero additional vendor calls** for daily-derived slices, and one bounded fetch (then zero) for the minute window.
3. A window with a holiday and one with a half-day return correct bar counts and no refetch loops.
4. `get_bars(..., adjustment=SPLIT)` across AAPL's 2020-08-31 4:1 split matches an independent reference within tolerance. Verified dates [V, §4.8]: record date 2020-08-24, first split-adjusted trading day **2020-08-31**; Nasdaq reports the 2020-08-28 close of $499.23 as $124.81 split-adjusted.
5. `get_fundamentals(AAPL, as_of=<day before a 10-Q>)` excludes that 10-Q.
6. **"SpaceX" → resolves to SPCX (Nasdaq, listed 2026-06-12 [V])**. Bars begin at the listing date, `data_status` says "listed 2026-06-12, history starts there" (not a gap), Class A is the listed class; Class B is held by insiders and converts to Class A when sold to outsiders [V, §4.7]. Separately, a name that is *actually private at test time* (pick one from the registry when the test runs; do not hard-code, since private companies list) returns `status: private_company`, no bars, no fabricated ticker.
7. 31st simultaneous live subscription on the free tier returns `LIVE_LIMIT_REACHED`, not a silent drop.
8. Disable the primary provider; router falls back and warnings show the fallback feed.
9. **Reverse split (GE 2021-08-02, §4.13.7):** `adjustment=SPLIT` gives 07-30 close 103.60 and volume 8,115,158; `RAW` gives 12.95 and 64,921,265; the 8-K ratio and dates match the stored action.
10. **Special dividend (COST ex 2023-12-27):** `SPLIT` leaves prices unchanged; `SPLIT_DIVIDEND` applies factor 0.977765 on the 2023-12-26 close; the `special` flag is preserved.
11. **Ticker change (FB→META):** `resolve_instrument("FB", as_of=2022-01-10)` and `("META", as_of=2022-01-10)` return the same `instrument_id`; bars for 2022-06-06..06-10 are one continuous series with one price on 2022-06-09 (raw close 184.00).
12. **Spin-off and when-issued (GE/GEHC):** GEHC bars before 2023-01-04 are `WHEN_ISSUED` and hidden by default; `listing_date`/`regular_way_date` = 2023-01-04.
13. **Spin-off factor:** GE's 2023-01-03 factor is 0.78034 ±0.5% against Alpaca `all` and Tiingo; the spread is recorded.
14. **Delisting (BBBY):** status `SUSPENDED` from 2023-05-03 sourced from the 8-K Item 3.01 filing; last bar 2023-05-02; instrument retained.
15. **Halt hole (SPY 2020-03-09):** minute bars 09:35–09:48 ET are absent, stored as `EMPTY_CONFIRMED`, `empty_reason=HALT`, and `data_status` reports a 14-minute hole with the reason; no refetch loop.
16. **DST:** the 2026-03-09 09:30 ET bar is stored at 13:30Z; the 2026-03-06 and 2026-11-02 09:30 ET bars at 14:30Z.
17. **ETF:** `get_bars("SPY")` works; SPY dividends appear with ex-date and amount; `get_fundamentals("SPY")` and `get_earnings("SPY")` return `NOT_APPLICABLE`; `resolve_instrument("QQQ")` succeeds through OpenFIGI although QQQ is absent from the SEC ticker file.
19. **Source attribution through MCP:** a test MCP client calls each tool (bars, ticks, news, fundamentals, earnings, corporate actions, sentiment, overview, data_status). Each result's text header names every contributing provider, the feed, the quality grade and, for `STORE` results, the original fetch time; a news result shows `publisher via provider` per article; a forced fallback shows `is_fallback` and a warning (§12.8).
18. **Feed purity:** a `feed=SIP` request never returns `IEX` or `MULTI_VENUE_PARTIAL` rows; requesting minute bars from EQUS.MINI and labelling them `SIP` fails the adapter contract suite.

### 14.3 Definition of done for any new provider adapter

Passes the contract suite · declares `limits()` and `history_start` · registers `license_class` and `verified_on` · documented cost model · fixtures recorded · golden-query parity check against the incumbent · runbook note (what to do on quota exhaustion).

---

## 15. Build plan

Each phase ends with demonstrable acceptance criteria. Do not start the next phase until the current one passes. (R2: resist supporting everything at once.)

### Phase 0: Spike and decisions

- [ ] Open free accounts: Alpaca, FMP, Marketaux (and Finnhub if desired). Record **actual** limits observed (rate limit headers, history depth, free-plan endpoints).
- [ ] Run tests **T-1 to T-15** (§4.9) and record the result of each next to its row. A test that fails changes the plan before any code is written against it.
- [ ] ~~Send licensing questions (§4.11)~~ **Deferred by owner decision (2026-11-12); mandatory before any outside user or pitch (§17 #1).**
- [x] Infra decided: Docker Compose with Postgres, app, worker and gateway; Parquet on a mounted volume (§5.4). Still to pick during Phase 1: Python version and the exact Postgres image tag.
- [ ] Follow-up tests left open by T-15 round 1 (§4.13.7): more symbols and dates; EQUS.SUMMARY and Massive daily against SIP; a verified source for single-stock halts; reverse splits with cash-in-lieu; Marketaux sentiment history depth; FMP price history depth; Finnhub free rate-limit window. None blocks Phases 1–3.
- [ ] Measure: wall-clock to pull 10 years of 1m bars for one symbol on free Alpaca; compare with §7.6.
- [ ] **Accuracy bake-off (§4.13.4):** run candidate vendors against a reference set and publish the deviation report. Use Databento's $125 credits and a Massive paid trial or month. This replaces vendor claims with measured evidence and decides the primary and secondary vendor.
- **Exit:** every T-n has a recorded result; §4 is updated with measured values.

### Phase 1: Skeleton and security master

- [ ] Repo layout, CI (lint, types, import-linter), config loading, Postgres migrations, `docker-compose.yml` (§5.4) with the pinned Postgres image; the `data_coverage` migration (including `btree_gist`) must run on it, and a two-worker queue test must pass.
- [ ] `domain` models, `ports`, `Calendar` implementation, time utilities (with tests for DST and early closes).
- [ ] Instruments + identifiers, SEC/OpenFIGI seeding, `resolve_instrument`.
- **Exit:** "Apple", "AAPL", "Alphabet" (two classes), "FB" (historical), and "SpaceX" (→ SPCX, listed 2026-06-12, history bounded at listing) all resolve correctly; a still-private company fails honestly.

### Phase 2: Historical bars end to end

- [ ] Alpaca bars adapter + contract tests; rate limiter; budget; breaker.
- [ ] `BarStore` (Parquet+DuckDB), manifest, coverage ledger, planner, chunker, single-flight, job queue + workers (P1/P2).
- [ ] Aggregation, corporate actions (one source first), adjustment engine.
- [ ] `get_bars`, `data_status`, `hydrate` (daily + minute steps only).
- **Exit:** Golden scenarios 1–4, 6 pass, and the load test passes with synthetic live-load absent.

### Phase 3: Fundamentals, earnings, news, sentiment

- [ ] EDGAR adapter + concept mapping dictionary + PIT facts; earnings (8-K timestamps + one schedule source); news adapters + merge/dedupe; sentiment provider interface with the Marketaux vendor scorer only (no in-house scorer in this block, §11.5).
- [ ] `get_fundamentals/earnings/news/sentiment`, `get_overview`.
- **Exit:** Golden scenario 5 and PIT leak tests pass for all four datasets.

### Phase 4: Real-time

- [ ] Alpaca stream adapter, gateway, subscription manager, aggregator, event bus (in-proc first), reconciler, `subscribe`, `get_quote`.
- [ ] Live-vs-historical reconciliation job + metric.
- **Exit:** Scenarios 7 and gap-patch recovery test pass. Live and bulk workloads run together within SLOs.

### Phase 5: Tool surfaces and hardening

- [ ] REST API, auth, quotas, LLM tool schema generator + MCP wrapper, CLI, `data_status` page.
- [ ] **MCP server and CLI with source attribution (§12.5, §12.8):** every tool result carries the source header and per-provider provenance; the CLI prints the same as a footer. **No web console in this block (§12.7 is deferred).**
- [ ] A test MCP client exercises every tool (golden scenario #19). Document, in the README, how to connect the MCP server to Claude (and how to try an OpenAI-style function-calling client with the generated schemas, whose compatibility is untested until then).
- [ ] Observability dashboards and alerts; restore drill; recovery tests; swap test with a second bars provider.
- **Exit:** All tests in §14 pass; runbook written; a new engineer can follow `README` and reach a working AAPL query in under an hour.

### Phase 6: Production providers (when licensing is resolved)

- [ ] Enable paid consolidated feed adapter via config; reconcile against the development-stack bars; backfill; flip routing. Add `ticks` at scale if needed.

---

## 16. Contracts for future components

How later sections of the brief plug in **without changes to this module**:

| Future component | Uses | Requirement on this module |
|---|---|---|
| **Charting and replay** | `get_bars` (any timeframe), `subscribe`, `get_corporate_actions` for markers | Deterministic aggregation; replay iterator over stored events using the same canonical event types as live |
| **Indicator/feature library** | `get_bars` with `adjustment` and `as_of` | Stable column names and dtypes (schema-versioned) |
| **Research workbench / screener** | `get_fundamentals`, `get_overview`, universe daily bars | Bulk read path: DuckDB over Parquet for cross-sectional queries (planned extension: `get_panel(universe, fields, date)`) |
| **Backtester** | `get_bars`/`get_fundamentals`/`get_news` with **`as_of` = simulated clock** | PIT guarantees (§6.5); revisions retained; no lookahead; same data for the same `(request, as_of, ledger_version)`: **return and log a `data_version` token** so results can be reproduced |
| **Forward test / paper / live runtime** | `subscribe`, `get_quote`, `data_status` for pre-flight | Live and historical share symbols and event schema; `data_status.readiness` gate before activation |
| **Risk / portfolio / execution** | `get_quote`, corp-action events | Staleness (`age_ms`) always provided so risk can block on stale data |
| **Journal** | Data snapshots by `data_version` | Reproducible references to the data a decision saw |
| **AI assistant** | LLM tool schemas | Warnings, coverage, and `as_of` carried in every response; size caps |
| **Platform operations** | Metrics, health, audit, config | §13 hooks; no private state |

**Extensibility guardrails (so we do not repaint later):**
- `dataset` is a registered string, not a closed enum in storage: new datasets (e.g. short interest, insider trades, options, crypto) add an adapter + schema + ledger key without touching existing code. Options/crypto/futures remain out of scope but need no redesign.
- `instrument_type` and `asset_class` fields exist now.
- The Calendar port allows other exchanges and timezones.
- All vendors reached via ports; all routing in config.

---

## 17. Risks and open questions

| # | Risk / question | Mitigation or decision owner |
|---|---|---|
| 1 | **Vendor licensing for end-user display and redistribution** is unresolved for the likely free/cheap vendors | **Owner decision 2026-11-12: MVP/POC is used by the two founders only, so T-14 is deferred.** `ENV=dev` may use PERSONAL/INDIVIDUAL-use providers. **Hard gate before any outside user, investor demo with live data, or pitch:** complete T-14, switch to licensed providers, and run with `ENV=prod` (which refuses PERSONAL providers, §8.3). Do not remove the gate. |
| 2 | Free **live** data is IEX-only (not consolidated); backtests or signals on IEX volume mislead [V] | `feed` provenance on every row; warnings; paid SIP before any volume-sensitive strategy |
| 3 | Free-tier quotas (e.g. EODHD 20/day, Alpha Vantage 25/day, Marketaux 100/day) are too small for broad use | Treat as fallbacks only; ledger avoids repeat calls; budgets and alerts |
| 4 | Vendor terms and prices change (Polygon.io became Massive.com on 2025-10-30 and plans to phase out the old API host [V, §4.1]) | Capability matrix in config; adapters isolated; contract tests catch behavior drift |
| 5 | EDGAR XBRL concept mapping is laborious and company-specific | Start with a small core concept set (size chosen after T-10); surface unmapped counts; vendor fallback |
| 6 | PIT estimates (analyst consensus history) are rarely free | Label `LATEST_ONLY`; do not use for backtests until a PIT-capable source is bought |
| 7 | Listing status changes (private → public, e.g. SpaceX → SPCX on 2026-06-12) and new-listing mapping lag at vendors | Registry-driven `listing_status`, nightly refresh, never hard-code or assume; honest `private_company` for names still private; new-listing rules in §6.1 |
| 7b | **Data accuracy cannot be proven from vendor claims** (no independent benchmark found) | §4.13 framework: two-vendor reconciliation, reference checks, quality grade per range, Phase 0 bake-off |
| 8 | AI use of vendor data may be restricted by license | Checklist item 5 (§4.11); matters when a later component scores stored news with an LLM; re-check at the T-14 review |
| 9 | Parquet small-file explosion at scale | Compaction job; revisit `BarStore` backend when manifest size or query latency (measured in T-12) breaks the target |
| 10 | Time-zone confusion (e.g., the 9:15 example) | Mandatory timezone echo (§6.3) |

**Owner decisions, recorded 2026-11-12.** Where the owner delegated, Claude chose the default and the owner can change it.

| Decision | Outcome | Who decided | Where |
|---|---|---|---|
| Licensing review (T-14) | Deferred: two-person internal MVP; hard gate before any outside user or pitch | Owner | §17 #1 |
| Pre-market and after-hours bars | Not in MVP | Owner | §4.5 |
| ETFs | Included for bars, ticks, news, corporate actions, reference; fundamentals and earnings return `NOT_APPLICABLE` | Owner ("if not too much"), scope set by Claude after measuring | §11.1 |
| Hosting and storage | Docker Compose: Postgres, app, worker, gateway; Parquet on a mounted volume; no Supabase | Delegated to Claude | §5.4 |
| Starting symbols | Not a limit. Seed list of 10 for the nightly backfill and live slots; any symbol works on demand | Owner (10 as fallback), Claude chose the 10 | §9.5 |
| Sentiment scoring model | None in this block; vendor (Marketaux) sentiment only | Owner | §11.5 |
| Consolidated feed from day one | Historical SIP (free, measured); live IEX only (one connection, 30 symbols, labelled) | Claude, from measurement | §6.3 rule 7 |
| Front end | **None in this block.** The owner validates through the MCP server connected to an AI client, plus the CLI; dashboards belong to a later component. A console design is kept as deferred | Owner | §12.7, §12.8 |
| Source shown with every answer | Required: per-provider provenance, per-item publisher on news, and a plain-language source header in every MCP result | Owner | §12.8 |
| Target launch date vs license spend | Not needed for the MVP; revisit at the licensing review | — | — |

---

## 18. Sources

All sources are the primary pages listed in **§4.10**. No secondary source (comparison site, blog, forum) is used as a fact anywhere in this document.

### 4.14 Build evidence — 2026-11-12

- [V, new bounded reference recordings] SEC ticker registry again contains SPCX (CIK 1181412, Nasdaq); Alpaca paper asset endpoint again reports active, tradable Class A. Full responses: `tests/fixtures/sec_tickers.json`, `alpaca_spcx.json`.
- [V] OpenFIGI `/v3/mapping` accepts a US TICKER job and returns `data` with `figi`, `shareClassFIGI`, `ticker`, `name`, `securityType`: QQQ and SPY are ETP, SPCX Common Stock. Responses: `tests/fixtures/figi_*.json`. No assumption about a mapping's historical validity is made.
- [V] T-11 calendar regression passes again. Python 3.12 selected. Postgres `17.7-bookworm` image pulled (digest `sha256:86e0b703649d7a792bd9243ee28afc9d8f7c6b2b5638077c9d6882d4d472bbfd`); migration creates `btree_gist` and coverage exclusion constraint. Real database test rejects overlapping intervals and permits adjacent intervals; two concurrent workers claim 30 distinct jobs without duplicates.
- [V, build probes] Free raw SIP daily bars, a minute window and all seven historical event windows returned HTTP 200; raw responses in `tests/fixtures/bars_*.json`. Alpaca actions returned paginated-shape `corporate_actions` plus nullable `next_page_token`; recorded action fixtures preserve special dividends and spin-off fields. AAPL full daily history 2016-01-04 to 2026-11-11 fits one 10,000-row page. News, SEC submissions/companyfacts, Finnhub last-four earnings/calendar, Marketaux news/entities, and Tiingo daily raw fields were also recorded (all HTTP 200). These recordings validate wire shapes, not licensing or general history depth.
- [V, Phase 3 wire-shape probes] SEC archive `CIK0000320193-submissions-001.json` returns root-level parallel filing arrays (HTTP 200), allowing joins beyond `filings.recent`; Finnhub company-news returned HTTP 200 and recorded canonical-news input fields. Seven concepts in `config/concepts.yaml` have their exact tags present in the recorded companyfacts payload. Finnhub limit-window length and Marketaux sentiment depth remain unmeasured; conservative configured call budgets do not assert either vendor window.
- [V, Marketaux filter probe] `published_after`/`published_before` with ISO `+00:00` offsets are rejected with HTTP 400 `malformed_parameters`; UTC strings in `YYYY-MM-DDTHH:MM:SS` form are accepted (HTTP 200). Probe and recordings: `probes/marketaux_window.py`, `tests/fixtures/marketaux_window_*.json`. The first contract failure was an unmeasured implementation assumption, not a contradiction of an existing §4 measurement.
- [V, Phase 4 REST tick probes] Free Alpaca `/v2/stocks/AAPL/trades` and `/quotes` with `feed=sip`, 2024-04-01T13:30:00Z..13:30:01Z, `limit=2`, both HTTP 200 with `next_page_token`. Trades contain p/s/i/x/c/z/t; quotes bp/bs/bx/ap/as/ax/c/z/t, nanosecond timestamps. Latest quote with `feed=iex` is HTTP 200. This establishes only these endpoints/windows on this key, not deep tick history, throughput or trade-condition eligibility.
- [V, build stream probe] One authenticated IEX connection subscribed AAPL trades+quotes for eight seconds: subscription acknowledgement plus 93 quote messages (96 messages total including welcome/auth/subscription), no trade in that sample. Quote wire fields match the REST quote shape plus `T`/`S`; raw recording `tests/fixtures/alpaca_stream.json`. Trade normalization uses the actual T-13 trade samples copied with their evidence filename. No correction/cancel/status wire shape was measured in this probe; unsupported messages do not silently become canonical ticks.
- [V, BBBY PIT follow-up] SEC submissions for CIK 886158 identifies accession `0001193125-23-115523`, accepted `2023-04-25T21:16:59.000Z`; its primary 8-K was fetched HTTP 200 and states the suspension starts at the opening of business on May 3, 2023. Recorded index and original public filing: `tests/fixtures/sec_bbby_delisting_index.json`, `sec_bbby_delisting.html`. Historical reference seeding uses this cited filing even though the current ticker registry no longer lists BBBY.
- [V, current private-company reference] The SEC-hosted NextCure 8-K (CIK 1661059, accession `0001104659-26-125188`, accepted `2026-11-10T21:15:23.000Z`) and its Exhibit 99.1 describe **Avere Therapeutics, Inc. as privately held** and schedule the merger vote for 2026-12-09. Both were fetched on 2026-11-12; the current SEC ticker registry has no whole-word Avere issuer. Recordings: `sec_private_reference_8k.html`, `sec_private_reference_exhibit.html`, `sec_nextcure_submissions.json`. `config/private_registry.json` stores the verified reference with a one-day expiry, no ticker, and the filing URL; golden #6 chooses a fresh entry from this registry. This uses SEC, already in §4, not a new vendor. A substring-only first pass incorrectly matched **Travere**, which was fixed to a whole-word name check before accepting the measurement. Private status is never inferred from registry absence alone.
- [V, regression] T-1/T-4/T-10/T-11/T-13 re-run after adapters: all PASS (`phase0/results/20261112-153526.json`). Stream regression: 31 trades slots → 405, 30 succeed, adding quotes at capacity → 405, second auth → 406, reconnect 0.21s, 691 trades/30s (sample only). Different sample rate/reconnect timing does not revise the limits.
- [V, MCP compatibility] Official MCP 2026-07-28 tools specification (https://modelcontextprotocol.io/specification/2026-07-28/server/tools) supports `structuredContent` and recommends serialized JSON text for backward compatibility. Both are emitted, after the plain-language source header. The installed/pinned Python SDK is `mcp==2.3.0`; the actual ClientSession integration test negotiates the protocol and exercises all 16 tools including forced fallback. Claude local-server instructions were checked at https://modelcontextprotocol.io/docs/2026-07-28/develop/connect-local-servers. Owner confirmation inside Claude remains a manual acceptance item.
- [V, reference-completion probes] OpenFIGI accepts `ID_BB_GLOBAL` for the recorded QQQ FIGI and `ID_ISIN` for `US0378331005`, returning QQQ/AAPL respectively (single two-job request). FMP stable profiles for AAPL, QQQ, SPCX return IPO dates 1980-12-12, 1999-03-10, 2026-06-12 and ETF booleans false/true/false; Alpaca QQQ asset returns HTTP 200. SPCX SIP daily bars for its first session return HTTP 200 with first session 2026-06-12. Raw fixtures preserve these wire fields; no unmeasured older bar depth is inferred from an IPO date.
- [V, daily API boundary probe] AAPL `1Day`, 2024-04-01, `end=20:00Z`: `start=04:00Z` (New York midnight) returns one bar; `start=13:30Z` (session open) returns zero. This confirms the documented vendor midnight label needs a **query-boundary translation** as well as a canonical timestamp translation. The adapter now sends local midnight for daily starts, then projects timestamps to session open and filters the canonical half-open window. Raw recordings: `daily_boundary_midnight.json`, `daily_boundary_open.json`. This was an implementation gap, not a contradiction of §4.1's measured NY-day convention.
- [V, Docker transport and recovery proof] Actual Docker stdio and authenticated HTTP MCP clients list 16 tools; HTTP AAPL minute query returns 21 rows. Negotiated protocol: **2025-11-25**. The pinned Postgres PITR drill restored a base backup plus archived WAL to a timestamp before a second committed transaction; restored count 1 versus source count 2 (`docs/pitr-drill.json`). Local WAL archiving is configured; off-host backup resilience is not proven.
- [V, profile fields inspected] The recorded FMP AAPL profile includes `currency=USD`, `country=US`, sector Technology, industry Consumer Electronics, website, image URL and non-empty description. These fields are retained as first-observed, time-versioned context, never back-projected into an earlier as_of reference. Sector/industry taxonomy is labelled FMP rather than being described as licensed GICS.
- [V, local infrastructure proof] On the pinned Postgres instance, a real LISTEN/NOTIFY consumer receives a canonical event published by another connection, and releases its own renewable lease. The in-process bus remains in the gateway; the notification bridge is a transport across the existing Compose processes, not a new persistent tick store or service. Peak real-feed throughput is unmeasured.
- The negotiated MCP 2025-11-25 tools specification was also opened and checked (https://modelcontextprotocol.io/specification/2025-11-25/server/tools); its structured-content and JSON-text compatibility rules match the implementation.

Final Phase 5 deployment verification (2026-11-12): all four Compose services running, Postgres healthy; stdio and authenticated HTTP MCP list 16 tools, protocol 2025-11-25, HTTP returns 21 cached AAPL minute bars; measured daily-boundary query returns one AAPL daily bar; ENV=prod raises LicenseViolation. Evidence: docs/deployment-smoke.json. Actual Claude Desktop UI remains unverified.

[V, Claude Desktop follow-up] Owner config matches generated Docker stdio setup. Reproduced cached AAPL snapshot at 204,193 bytes; nested coverage/job metadata caused the old bounds fallback to empty all sections. Recursive compaction retains 251 inline candles with actual per-section status/provenance (84,711 bytes via Docker HTTP MCP). Missing instrument is correctly rejected by get_snapshot; global data_status remains intentionally optional. Cached-only failed-job windows 91/140/344 return PARTIAL and HOLE_UNCONFIRMED, with no vendor call; unknown holes remain unconfirmed. Regression evidence: tests/unit/test_bounds.py and scripts/smoke_mcp.py.

[V, recorded news evidence for owner-authorized relevance fix, 2026-11-12] probes/news_evidence.py inspects existing measured recordings: Alpaca news has symbols arrays; Finnhub company-news has a related string; Marketaux entities contain symbol/name/industry/match_score and highlights with highlighted_in, including title. Marketaux match_score values exceed 1, so they are not probabilities and must not be normalized or treated as sentiment. Preserve symbols and compact entity evidence, not full article bodies/highlight bodies. Existing recordings suffice; no new vendor endpoint, paid call or model is required.

Owner-authorized news behavior (2026-11-12): main news contains explicit headline matches to the selected company/ticker; separate news_context contains summary mentions or evidenced shared-sector coverage. Local deterministic relevance ranking is 0-1 (not sentiment or a calibrated probability), and min_relevance filters before limit/pagination. Unsupported associations are excluded with counts. Keep stored article versions and as_of filters; use observation-time reference context for sector relationships. Retain metadata provenance and explain each classification. The ten-symbol seed is not a news whitelist. This supersedes the previously documented unused min_relevance limitation.

[V, relevance deployment check] Actual Docker MCP serves distinct company/context sections, applies min_relevance, keeps 251 AAPL candles inline and passes the response cap (98,379 bytes). All 80 regression tests, including 19 goldens, pass; three modified news adapters pass live free endpoint contracts. Exact normalized headline/day deduplication retains URLs/providers and keeps different-day stories distinct. Full-name headline evidence outranks ticker evidence. Broader human-labeled relevance precision/recall is unmeasured; the ranking is deliberately not a semantic or sentiment model.
