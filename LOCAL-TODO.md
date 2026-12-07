# Local ATS to-do and issue tracker

This is a working note tracked on the data-validation branch. Before changing code or configuration, use an appropriate Git branch. Never commit `.env` or credentials.

## Planned datacenter ticker management

- [ ] Make the datacenter the administrative entry point for adding and removing tickers and managing OHLCV history; other ATS components should use approved instruments. Define safe removal and data-retention behavior before implementation.
- [ ] On initial discovery, query SEC EDGAR and FMP, present the returned identity and profile information for administrator confirmation, and add the instrument only after confirmation. Handle unavailable, missing, conflicting, or ambiguous results explicitly; an issuer CIK alone does not prove a specific listing or share class.
- [ ] Use FMP at initial discovery and reuse the stored profile for routine requests. Plan periodic and manual refresh with visible last-success and error status; choose the refresh interval with the other changes rather than continuously querying.
- [ ] Provide a historical-data management pane with default jobs for three years of 1-minute bars and all available 1-day history. Show the selected provider, feed, effective availability, progress, errors and coverage limitations before and after submission; allow administrator review before starting downloads.
- [ ] Reconcile provider-specific instrument mappings with the approved identity and prevent ticker entry in other components from silently adding an instrument.
- [ ] Extend the first-phase per-ID delete to remove that ID's associated OHLCV files, news, fundamentals and other owned data before deleting the instrument. Coordinate maintenance, scheduled-universe removal, shared identities and jobs, safe file handling and recovery, and test against an isolated database and file store. The current delete intentionally blocks any such references.

## News source investigation

- [ ] Evaluate [The Fly MCP](https://mcp.thefly.com/) for ATS news. Verify free-account news entitlement, coverage, delay, quotas, permitted dashboard use and whether it can provide NVDA and the configured watchlist. Do not assume free access provides real-time delivery.
- [ ] Compare The Fly, Alpaca, Finnhub and other available providers on multiple breaking stories. Record source publication time, provider time, first observed time in ATS, feed, article URL and actual delay. The November 23 NVIDIA reinstatement is one useful case, but historical publication timestamps do not establish when a provider first delivered a story.
- [ ] Investigate official X API access for Walter Bloomberg, Kobeissi Letter and FirstSquawk, including pricing, polling or streaming access, rate limits and display rights. X app post notifications are a separate manual option; automated access may incur charges.
- [ ] Review ATS's hourly news scheduler, default 20-minute end-time lag and on-demand cache behavior against the desired latency. Ensure missing secondary providers do not prevent useful primary-provider results, and preserve clear partial-failure and provenance information.
- [ ] Recheck the Finnhub key securely: the key was added locally, but a read-only request returned HTTP 401; the existing ATS containers had not loaded it. Never place keys in this note or chat.

## Issues found during setup and validation

- [ ] **Windows bootstrap:** `scripts/bootstrap.py` calls `os.getuid()` and `os.getgid()`, unavailable in standard Windows Python. This was established by code inspection; the script was not run on Windows. Local setup was initialized manually.
- [ ] **SEC configuration and resolution:** with an empty `SEC_USER_AGENT`, a fresh AAPL `get_bars` request raised `ValueError: SEC_USER_AGENT requires project and contact email`. SEC requires identification rather than an API key. Local ticker records for AAPL, NVDA, MSFT, TSLA, AMZN and SPY were seeded from Alpaca as a workaround; this is not an upstream fix.
- [ ] **Dashboard error detail:** the initially empty dashboard displayed `Market data unavailable` / `INVALID_REQUEST`. The exact cause was not established, and the message did not identify any missing configuration.
- [ ] **Scheduled news and partial ingestion:** three hourly `refresh_news` jobs failed. AAPL and NVDA individual news jobs failed with `Unauthorized` after Alpaca articles had been stored; the precise failing provider was not independently established. The AAPL MCP news tool later returned five Alpaca articles with `LIMITED` coverage. Inspect error attribution and recovery.
- [ ] **Historical data:** daily and 1-minute SIP jobs for the six dashboard symbols were queued from January 3, 2023 to November 23, 2026. AAPL's initial daily job returned `ProviderUnavailable` and was requeued; subsequent completion and per-symbol coverage have not yet been verified. Check the actual queue and ledger rather than assuming completeness.
- [ ] **Python test suite:** isolated `pytest -m 'not live'` returned 82 passed, 1 failed and 10 deselected. `tests/golden/test_phase2.py::test_06_private_selected_from_fresh_registry` raised `StopIteration` because the supplied private registry entry expired November 13, 2026. Verify current evidence before updating any registry entry; do not simply extend expiry.
- [ ] **Frontend tests and catalog:** `npm test` returned 10 passed and 1 failed because `tests/pine.test.mjs` cannot find `frontend/data/indicators.json` in the fresh checkout. Runtime impact of the missing default indicator catalog has not been independently verified. Production frontend build passed.
- [ ] **Alpaca streaming:** the live stream authentication/reconnection contract raised `Unauthorized` while the ATS gateway was temporarily stopped and no local leases were active. REST market-data and news tests passed. Capture the actual stream response and investigate entitlements and other connections; cause unknown. Gateway was restarted.

## Checks completed

- MCP HTTP handshake succeeded, 16 tools were listed, and AAPL news was returned with limited coverage.
- Ruff, mypy and both import-linter contracts passed.
- Isolated live Alpaca bars, news and ticks contract tests passed; live OpenFIGI content test passed. Other provider live tests were not run because credentials or SEC identification were missing. Recheck current configuration before testing.

## QA observations — December 1, 2026

- [ ] After restart at approximately 12:03 p.m. ET, the scheduler created news, daily, reference and prior-close catch-up jobs; all four failed with `ValueError`. Error details were not preserved in the inspected logs, so the exact cause is unknown. The current SEC user agent contains `@`; do not assume its earlier missing state caused these failures. Inspect a safely reproduced error and verify catch-up after correction.
- [ ] SOXL appears in the instrument registry and the browser sidebar, but not in `config/universe.yaml`; its inclusion in scheduled universe maintenance was not observed. Its historical data jobs were still running, with `INCOMPLETE_CHUNK` failures and many partial coverage intervals; review specific windows and gap classifications before claiming complete history.
- [ ] The November 23, 2026 10:00 ET NVDA SIP bar had stored volume 6,393,042 vs Alpaca 6,392,892; the stored OHLC matched. A full session comparison found 18 NVDA, 2 AAPL and 2 SPY differing OHLCV bars for November 23 through 12:19 ET. Determine whether corrections or versions explain the differences; do not silently overwrite historical data.
- [ ] November 23 full-session comparison had only 170 stored minutes for each of AAPL, MSFT, NVDA, TSLA, AMZN and SPY versus 390 from Alpaca. The original historical request ended around 12:19 ET that day; later coverage was not established. Investigate catch-up and requested-window boundaries.
- [ ] META, SPCX, COST and KO are in the configured universe but were absent from the instrument registry during this check. Validate resolution and data before concluding availability.
- [ ] MCP returned AAPL fundamentals as `PENDING` with no rows. Dashboard AAPL news showed November 18–20 headlines with `LIMITED` coverage on December 1. Investigate freshness and pending/failed provider jobs.
- [ ] Dashboard is a historical chart; confirm any future real-time implementation has explicit IEX feed, freshness, reconnection and reconciliation behavior. A short `/v1/stream` test received an AAPL IEX event on December 1, but this does not validate the historical chart as live.

QA samples: all 390 SIP minute bars on November 20 matched Alpaca OHLCV for AAPL, MSFT, NVDA, TSLA, AMZN and SPY. All 390 SOXL bars on November 30 matched Alpaca. These are sample sessions, not full-history validation. MCP HTTP initialized and listed 16 tools; reference, quote and news returned, while fundamentals were pending. No application code or provider configuration was changed for this QA.

### Later check, December 1

- [ ] AAPL, AMZN, MSFT, NVDA, SPY and TSLA each now have separate Alpaca- and SEC-sourced registry records. MCP calls for AAPL news, fundamentals and quote returned ambiguous/unavailable. Review identity merging without deleting records or historical data. Earlier manual Alpaca seeding was a local workaround; its interaction with later SEC enrichment needs investigation.
- [ ] The 13:00 ET scheduled news refresh job completed, but the resulting META, SPCX, COST and KO news jobs failed with `UNAUTHORIZED`; identify which provider failed. SOXL's IEX quote stream returned an event, but its historical backfill remained incomplete.
