# Operations runbook

## Startup and health

From the repository root, run `python3 backend/scripts/bootstrap.py`, then `docker compose up --build -d`. Credentials remain in `.env`; no command needs a key value in its arguments. The CLI runs with `docker compose exec -T app ats ...`.

Check `/health`, authenticated `/v1/ops/status` and `/metrics`. Inspect source headers and `data_status` before using a dataset. The worker owns four separate priority pools and one scheduler; the gateway has both a single Compose replica and a Postgres ownership lock. Do not run another upstream stream client while it is active.

The scheduler catches up the latest missed hourly/daily slot on boot through `scheduled_runs`. It schedules tracked-universe daily prices/actions, filings, reference and news refreshes. Minute history is lazy hydration, not universe-wide eager collection. Reconciliation preserves feed identity; IEX historical revisions never become SIP.

## Automatic recovery

- Jobs are claimed with SKIP LOCKED, deduplicated while in flight, and requeued after a stale five-minute lock. A chunk commits its manifest and ledger transaction together. The next attempt recomputes coverage.
- Files are written to temporary names, flushed and atomically renamed before publication. Reads use manifest paths. Orphans are invisible; checksums catch corruption.
- The gateway reconnects with bounded backoff, multiplexes leases, and enqueues same-feed P1 REST gap patches. Final aggregates are revised by historical reconciliation.
- Tick/quote windows expire after 30 days or LRU capacity pressure; their coverage is evicted too.
- Empty content fetches have a cooldown. Unexplained minute holes are PARTIAL/UNEXPLAINED, visible and rate-protected. The independently cited 2020 market-wide halt is HALT/EMPTY_CONFIRMED. No other historical halt is fabricated.

Live Python subscriptions support `async for` and callbacks. The in-process event bus remains the aggregation bus; a tested PostgreSQL LISTEN/NOTIFY transport bridges ephemeral canonical events to SDK and SSE consumers across processes. This adds no persistent tick dataset or extra service. SSE is `POST /v1/stream` with the subscribe schema. Renew a lease with its `lease_id`; an active iterator renews automatically and releases its own lease on close. Throughput of this bridge under a very busy real quote feed remains unmeasured.

## Operator actions

Credential rotation, vendor plan changes, failed jobs and quarantine review require an operator. Logs record safe error codes, request/job IDs and provider usage, with secret redaction. Never paste `.env`, expanded Compose configuration, HTTP auth headers or query-key URLs into logs/issues.

Quarantine rows are not served. Unknown live correction/cancel/status message shapes are quarantined as `UNVERIFIED_STREAM_MESSAGE`; aggregates remain provisional. SEC Item 3.01 filings whose suspension wording is outside the measured parser go to `ITEM_3_01_REVIEW_REQUIRED` rather than being classified by guesswork.

Quota exhaustion stops that provider; transient requests retry with backoff, and the breaker cools down before a half-open probe. Shared reservations preserve P0/P1 rate shares. Internal safety caps are not claims about unmeasured vendor windows. Tiingo free history is daily and labelled UNKNOWN; it cannot silently satisfy SIP. Licensing-unverified providers cannot start in `ENV=prod`.

The private reference registry expires after one day. Before refreshing an entry, inspect current SEC filings and the current ticker registry; do not simply extend its date. The included probe records a primary filing's explicit private-company statement. Unknown companies remain `not_found`; expired private references remain stale.

## Backup and restore

Both relational state and immutable Parquet files are required. Back up a consistent Postgres snapshot, a checksummed manifest bundle, and WAL needed for the chosen recovery target. Local Compose WAL archiving is enabled under the Postgres data volume's `wal_archive` directory. That is **local recovery**, not protection against losing the host/volume; copy backups and WAL to an independently managed destination before relying on disaster recovery. No cloud destination has been selected or purchased.

For a quiet snapshot, stop app/worker/gateway, leave Postgres up, and run:

```sh
docker compose stop app worker gateway
docker compose run --rm --no-deps app python -m atsdata.tools.maintenance backup-manifest /data/parquet/backups/manual
mkdir -p data/backups
docker compose exec -T postgres pg_dump -U ats -Fc -T bar_files -T data_coverage ats > data/backups/ats.dump
docker compose start app worker gateway
```

Copy the dump and manifest bundle together. PostgreSQL native physical base backups and archived WAL enable PITR. The disposable drill, run from `backend/`, is:

```sh
.venv/bin/python scripts/pitr_drill.py --source ats-postgres-test --user postgres --database ats
```

It runs only against the isolated test container, restores into a disposable pinned-image container, verifies one pre-target row and exclusion of the later transaction, then removes the restore container. `backend/docs/pitr-drill.json` records the successful run. It does not touch the Compose application database.

Restore logical snapshots into an **empty** scratch database first. Load the Postgres dump; run migrations; set DATABASE_URL and PARQUET_ROOT for the scratch target; run `python -m atsdata.tools.maintenance restore-manifest <bundle>`. The helper refuses a non-empty manifest, verifies file checksums, rebuilds coverage and revision counters, and copies files into the target root. Validate with `verify-files` and compare a known query before changing application connections. The integration restore drill does this rebuild against real Postgres/Parquet.

Keep archived WAL until it is no longer needed by a verified base backup/recovery window. No automatic pruning policy or off-host destination is configured; choosing those requires the owner's retention/hosting decision.

## Monitoring

`backend/config/alerts.yaml` and `backend/config/observability-dashboard.json` are importable monitoring artifacts; the MVP adds no monitoring UI or extra Compose service. Metrics cover query latency/hit ratio, queue states, daily provider calls, quarantine and gateway state. Alert delivery and the external dashboard rendering have not been configured or exercised. A bad price, missing dividend and split mismatch are covered by quality tests. Independent consolidated volume ground truth remains unavailable.

## Safety boundaries

This is internal development data. T-14 licensing review is mandatory before external users or pitches. There is no broker/execution integration, web console, custom sentiment scorer, Supabase, or Phase 6 provider activation.
