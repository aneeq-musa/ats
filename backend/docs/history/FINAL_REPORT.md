# Data foundation build report — 2026-11-12

Phases 1–5 are implemented in order with a local commit per phase. The final verification counts are recorded below after the final run. This is an internal development stack; licensing and Phase 6 remain gated.

## What works

- Permanent instrument identities, issuer/class linkage, historical identifiers, SEC/OpenFIGI lookup, FMP listing-date enrichment, ETFs, and fresh primary-verified private references without invented tickers. Ticker reuse does not overwrite a different issuer.
- Regular-session raw SIP history through Alpaca; Parquet/DuckDB storage; transactional manifest/coverage, shared single-flight, priority jobs, rate reservations, budgets, breaker, and explicit partial/unavailable results. Daily midnight query translation and canonical session-open labels are both handled.
- Query-time split/dividend/spin-off adjustments; special flags, when-issued visibility, FB/META continuity, retained BBBY suspension history, known market-wide halt handling, DST and early closes.
- SEC accession-joined PIT facts and retained revisions, Item 2.02 earnings, conservative Item 3.01 suspension parsing, observed Finnhub estimates, metadata-only merged news, and Marketaux-only sentiment. Unmapped facts and unparsed status notices are retained for review.
- A singleton IEX gateway, channel-slot limits, renewable leases, canonical events, provisional aggregation, reconnect patch jobs, historical revision/reconciliation, latest quotes, SDK async/callback subscriptions and an SSE transport. Tick windows have TTL/LRU storage.
- Sixteen MCP tools, bounded snapshot, REST, validated function schemas, Python SDK and CLI. MCP and CLI show all contributing sources, feed, quality, original cache times, publishers and fallbacks. Auth, scopes, quotas, audit, metrics, checksummed restore and local Postgres PITR are in place.

## Verification

**80 regression tests passed** (55.54s), covering all **19 golden scenarios**; **10 marked live contracts passed** (20.13s). Reports: `docs/test-results.xml`, `docs/live-test-results.xml`. Upstream pandas deprecation and DuckDB Arrow-copy warnings remain; no test failures.

Static checks: ruff, mypy and import-linter pass. The two architecture contracts prohibit core/infrastructure imports in domain and prohibit adapter dependencies on application/transports. Docker images build on Python 3.12.12 and Postgres 17.7. The exact migration constraint and concurrent queue behavior were proven on that Postgres image.

Actual Docker MCP clients passed stdio and authenticated HTTP handshakes, listed all 16 tools, and returned 21 AAPL minute bars. The negotiated protocol was **2025-11-25**. The pinned-image PITR drill restored a base backup plus WAL to a point before the later transaction: restored 1 row, source 2. The manifest restore drill also reconstructs coverage and verifies Parquet checksums.

The main golden suite uses recorded real vendor payloads with real Postgres/Parquet. Fault and workload tests use synthetic traffic/failures. Marked live contracts separately exercise the free vendor endpoints; the table does not claim all scenarios ran end to end live.

| # | Golden scenario | Result and evidence |
|---|---|---|
| 1 | Cold Apple hydration | PASS — reference/progress immediately; queued actions/daily fill; daily cache complete |
| 2 | Daily slices, hourly and minute reuse | PASS — daily-derived slices use no new calls; one bounded intraday fill, then reuse |
| 3 | Holiday and half-day | PASS — no holiday loop; recorded half-day gives 210 regular minutes and no repeat call |
| 4 | AAPL 4:1 split | PASS — 499.23 / 4 = 124.8075, within cited reference tolerance |
| 5 | Day before a 10-Q | PASS — selected real 10-Q accession excluded by acceptance-time cutoff |
| 6 | SPCX and a currently private entity | PASS — SPCX starts 2026-06-12; fresh registry-selected private reference has no ticker/bars |
| 7 | 31st live slot | PASS — LIVE_LIMIT_REACHED; channel/shared-refcount behavior covered |
| 8 | Forced fallback | PASS — explicit UNKNOWN-feed Tiingo fallback is attributed and warned; SIP never downgrades |
| 9 | GE reverse split | PASS — raw 12.95 / 64,921,265 becomes 103.60 / 8,115,158 |
| 10 | COST special dividend | PASS — special flag retained; SPLIT unchanged; total adjustment factor 0.977765 |
| 11 | FB/META continuity | PASS — same identity; one 2022-06-09 raw close of 184.00 |
| 12 | GEHC when-issued | PASS — hidden by default, visible and flagged on explicit inclusion |
| 13 | GE spin-off | PASS — engine uses the 56.00 when-issued close; 0.78034 within 0.5% of measured references |
| 14 | BBBY suspension | PASS — SEC source/acceptance, 2023-05-03 status, last bar May 2, identity retained |
| 15 | SPY halt hole | PASS — 14 minutes HALT/EMPTY_CONFIRMED; repeat does not refetch |
| 16 | DST | PASS — 13:30Z on March 9; 14:30Z on March 6 and November 2 |
| 17 | ETFs | PASS — SPY bars/dividends, NOT_APPLICABLE fundamentals/earnings, QQQ OpenFIGI resolution |
| 18 | Feed purity | PASS — incompatible feed rows cannot satisfy SIP; no synthetic consolidation |
| 19 | MCP source attribution | PASS — actual ClientSession calls all tools, cache-age/publisher checks and forced fallback |

## Start and connect

```sh
python3 scripts/bootstrap.py
docker compose up --build -d
docker compose exec -T app ats get_overview '{"instrument":"Apple"}'
```

Use the absolute-path `docker compose exec -T app python -m atsdata.tools.mcp_server` configuration in [README.md](../../../README.md) to connect Claude Desktop. It needs no vendor key in Claude's JSON. Restart Claude and repeat Apple, SPCX and FB/META while checking sources. Owner confirmation in the actual Claude app is still outstanding.

## Everything still unverified or limited

1. **Licensing/T-14** is deferred. ENV=prod refusal remains enforced. **T-2** requires a paid Alpaca plan; no plan was purchased and no paid model API call was made.
2. T-15 follow-ups remain: wider symbol/date sample; EQUS.SUMMARY and Massive daily versus SIP; true consolidated volume ground truth; historical single-stock halts; reverse splits involving cash-in-lieu; Marketaux sentiment depth; FMP price depth; Finnhub's rate-window length. Safety caps are configured limits, not inferred vendor facts.
3. The full ten-year minute fetch wall time was not measured. Storage performance beyond the Phase 0 sample, thousands of files, object storage and very high concurrent writers remains unmeasured. Compaction is deliberately absent.
4. Busy real-feed/bulk concurrency and an actual forced market-hours disconnect under full Compose load remain unverified. Local synthetic concurrency and real auth/reconnect contracts pass. The PostgreSQL notification bridge is functionally tested, not benchmarked on a peak quote tape.
5. Vendor correction/cancel/status wire shapes beyond captured messages are unverified and quarantined. Live all-print aggregates are provisional; historical same-feed reconciliation is the correction path. No independent SIP secondary is configured, so unexplained holes remain PARTIAL rather than falsely confirmed.
6. SEC normalization covers seven measured core concepts. Broader issuer/tag coverage, TTM/ratio calculations across more issuers and richer context are not independently validated. Deterministic TTM/margin calculations are tested, with guarded P/E and explicit unavailable results when prerequisites are missing. Unmapped tags/unjoined accessions are retained; generic Item 3.01 wording beyond the measured suspension phrase requires review.
7. Exact public earnings-release times earlier than the SEC acceptance ceiling are not generally established. Finnhub estimates are LATEST_ONLY observed snapshots, not deep historical consensus. Marketaux scores and unversioned vendor content use conservative observation times; no private sentiment model is present.
8. Historical bar revisions before first capture cannot be reconstructed. Such as_of queries are LIMITED instead of falsely complete. Some historical corporate-action publication timestamps are unknown and conservatively observed; adjustment prerequisites/PIT limitations are explicit. Independent adjustment/volume validation remains limited to the measured bake-off references.
9. The private-company reference expires after one day and requires current SEC re-verification. Unknown entities are not automatically classified as private. Arbitrary ticker reuse beyond known mappings needs affirmative identity evidence and may remain ambiguous.
10. Claude's own display/artifact behavior and OpenAI-style client execution remain untested. Generated schemas and MCP protocol behavior are tested; no UI or MCP App resource is built.
11. Off-host backup/WAL copies, retention/pruning policy, alert delivery and external monitoring dashboard rendering are not configured or proven. Local PITR and manifest restore pass. No hosting/storage vendor was added.
12. Production-scale tick history, professional data rights, paid consolidated live feeds and all Phase 6 provider choices remain out of this build.

See [RUNBOOK.md](../RUNBOOK.md) for recovery, maintenance, quotas and operational actions, and [BUILD_LOG.md](BUILD_LOG.md) for the phase-by-phase evidence trail.

## Claude Desktop follow-up

The owner configuration was valid; missing instrument was a model call omission. A fully hydrated AAPL snapshot exposed a bounds bug that replaced populated sections with empty placeholders. Fixed and deployed: 251 daily candles and other sections remain inline, metadata/job history is summarized with full-detail exports, LIMITED propagates to the snapshot, and byte trimming preserves pagination. Four additional regressions pass. Cached-only analysis of jobs 91/140/344 confirms PARTIAL windows with unresolved holes; historical failures remain, and future incomplete jobs report INCOMPLETE_CHUNK instead of generic RuntimeError. No missing bars were fabricated or relabeled.

News relevance follow-up: the previously unused min_relevance gap is fixed. News now defaults to direct company headlines and snapshots include a separate news_context section. Vendor symbols/entities are retained; deterministic evidence ranks are filterable before limits, with per-row reasons, diagnostics and PIT regression coverage. Unsupported associations are excluded. This remains metadata-only routing: full-body semantic relevance, obscure aliases and broad independent labeling accuracy are unverified. Shared-sector context is not a claim of competitive relationship. Marketaux sentiment is unchanged.

News fix validation: all 80 regression tests pass, including the 19 golden scenarios; all three modified news adapters pass their marked live contracts (14.47s). Actual Docker stdio/HTTP MCP checks pass. Default AAPL snapshot returns 10 company stories, 5 context stories and 251 daily candles, 98,379 serialized bytes. Live payload shapes are verified; independent human-labeled relevance precision/recall across many issuers/languages remains unmeasured.
