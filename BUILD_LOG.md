# Build log

## 2026-11-12 — Phase 1 in progress

Read BUILD_BRIEF.md and the complete v4 technical specification. The owner's explicit instruction to continue between phases overrides the approval pause in the brief. No UI or Phase 6 is being built.

Python 3.12 selected; testing postgres:17.7-bookworm. T-11 re-run: PASS on the existing harness. Free bounded SEC and Alpaca probes confirm SPCX in the SEC registry and active Class A in Alpaca; recordings are under tests/fixtures. No credentials saved in fixtures. Network and Docker require sandbox escalation; both are available after automatic review.

Phase 1 verification: lint, mypy and import-linter clean; calendar, pinned-image migration, two-worker queue, and real-response security-master tests pass. OpenFIGI QQQ/SPY/SPCX mapping format was probed before implementing it and recorded in spec §4.14. Still unverified: a current real private-company registry entry (unknown entities return not_found, never a fabricated ticker); full live SEC seeding latency; nightly reference change refresh. The private-company branch requires affirmative registry evidence and will not infer private status from absence.

## Phase 2

Implemented raw SIP Alpaca bars/actions adapters, typed HTTP errors and outer retries, shared Postgres call pacing/quota/breaker, production licensing refusal, session-aware planner, durable single-flight/priority jobs, atomic Parquet+manifest+coverage publication, revision-aware DuckDB reads, quarantine, aggregation and query-time adjustments. The façade exposes hydration, reference/overview, bars, corporate actions and coverage. Worker pools isolate interactive and bulk jobs.

Verification: **14 passed, 1 live test deselected** (8.80s); ruff, mypy and import-linter clean. Recorded real-response contracts cover inclusive end translation and pagination; tests cover golden 1–4 and 6's verified listing/unknown-name paths, partition algebra, queue priority under bulk load, orphan temp invisibility and checksum corruption. Fixed an open-edge daily hydration bug and replaced per-session ledger connections with one summary read. Still unverified/incomplete: private-company real registry case, full 1h span in golden #2, half-day fetched row count (calendar duration verified), second-source hole confirmation, reserved rate shares under real concurrent load, historical action publication timestamps (conservatively first-observed), production-scale Parquet performance. Golden tests are recorded-response tests, not claims of a current vendor SLA.

Phase 2 live contract: initial attempt reused a deliberately corrupted recovery-test manifest; isolated it to exercise the adapter/transport directly. Re-run **PASS**, 21 SIP minute bars from the live free endpoint. The Phase 2 commit was amended before Phase 3 to include this correction.

## Phase 3

Implemented SEC fundamentals with seven measured concept mappings, all archive-index accession joins, retained restatements, unmapped/raw diagnostics, and Item 2.02 earnings release upper bounds. Added Finnhub observed earnings/estimate snapshots, Alpaca/Finnhub/Marketaux metadata-only news, URL dedupe and Marketaux-only vendor sentiment. Hydration queues content jobs; ETF fundamentals/earnings return NOT_APPLICABLE. Revised Alpaca news uses its updated_at as availability, preventing revised summaries leaking before their update.

Verification: recorded suite **18 passed, 6 live deselected**; all five live content/reference adapter contracts **passed** after probing Marketaux date filters. Its ISO-offset filter failed; a new probe proved UTC without offset is accepted, and spec §4.14 records this before relying on it. Ruff, mypy and import-linter clean. PIT regression retains older values for fundamentals, earnings, news, sentiment and actions; the day-before-filing golden case excludes the later filing. Unverified: private-company affirmative registry, Marketaux sentiment history depth, full SEC mapping across issuers, inference of exact public earnings release before the acceptance ceiling, historical consensus (LATEST_ONLY), and vendor-side article revisions without a reported update time.

## Phase 4

Implemented authenticated Alpaca IEX stream adapter, database-multiplexed expiring subscriptions with refcounts and a shared channel-slot cap, gateway singleton lock/reconnect, durable P1 same-feed gap-patch jobs, canonical nanosecond-preserving ticks, latest-quote cache/REST fallback, provisional one-minute aggregation, bounded event bus, and same-feed historical reconciliation with revision bump and close-deviation metric. The gateway is the sole upstream owner; live aggregates never become SIP.

Verification: **22 regression tests passed** plus **2 concurrent-workload/reconciliation tests passed**; the marked real stream auth/subscribe/reconnect contract **passed**. Workload: six recorded symbol backfills alongside ten interactive cache reads and 100 in-process live events; P1 reads <2s, event delivery <100ms, zero dropped events. These are local workload thresholds, not vendor guarantees. Static checks clean. Not verified: a real disconnect during an active busy feed while the full Docker stack is under load, vendor correction/cancel/status wire shapes (not silently interpreted), true exchange latency, bar condition eligibility. Lease-based subscriptions require renewal every five minutes. Historical tick and latest-quote endpoints were probed free, with raw fixtures and limits recorded in spec §4.14.
