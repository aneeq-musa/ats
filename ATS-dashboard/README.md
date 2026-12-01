# ATS-dashboard

A local, read-only inventory and status dashboard, independent of the existing ATS terminal. It uses the existing Postgres database and Docker Compose service status directly; it does not invoke ATS endpoints, workers, providers, or market-data downloads. Additional tabs can be added to `index.html` and `app.js`, with read-only endpoints in `server.py`.

## Open and refresh

Requirements: Python 3 (standard library only), Docker Compose, and this repository's existing `postgres` Compose service running. From the repository root in PowerShell:

```powershell
python ATS-dashboard/server.py
```

Open <http://127.0.0.1:8765> in a browser. Keep the terminal running; stop the dashboard with Ctrl+C. To select another port, use `python ATS-dashboard/server.py --port 8766`. Press **Refresh data** or reload the page to query the database again. An assistant such as Codex or Claude can run the same command and open the local address. The dashboard does not start Docker or any ATS services. If the database is unavailable, it displays an error; start only the services you intend to run using the normal ATS instructions.

The server listens only on loopback. It runs a fixed SQL query through `docker compose exec` and `psql`, in a read-only transaction with a 30-second statement timeout. It expects the repository's standard Compose service, database and user names (`postgres`, `ats`, `ats`). It does not accept SQL or database credentials through the browser. It does not alter the database or start market-data downloads, subscriptions or trading.

## Interpretation

Dashboard timestamps are displayed in Eastern Time using the `America/Toronto` timezone, including daylight saving changes. Bar rows with the same instrument ID are enclosed in one border; shared tickers with different IDs remain separate.

One row represents one `instruments.instrument_id`; equal tickers are not merged. Identity source comes from the instrument record. Providers, datasets, timeframes, feeds, status and quality come from associated `data_coverage` rows, or from stored `records` where indicated. An empty association means no entries were found in these tables, not proof that data does not exist elsewhere. Unknown values are shown as such.

The 1-minute numbers sum `data_coverage.row_count` within each displayed provider/feed/status/quality group. These are ledger-reported row counts, not independently deduplicated unique bars or Parquet row counts. Group boundaries are the earliest start and latest exclusive end across ledger intervals, not proof of continuous coverage. Status and quality are ATS's reported values, not new checks performed by this dashboard. Stored-record counts include revisions. The dashboard does not inspect Parquet files or verify file integrity.

**Connections & jobs:** The IEX gateway indicator reflects ATS's recorded connection flag only when its update is at most 30 seconds old at refresh; it is not proof of stability, recent data, or active subscriptions. The gateway's last message may be a control message. SIP live health and other provider connection health are unknown because no equivalent live signal is recorded here. Provider activity dates are historical stored or ledger activity; an open circuit breaker is a warning, and a closed breaker is not proof of health. Container state alone is not a worker health check. Job totals include history. Refresh manually to update the snapshot.

The administrator overview summarizes selected observed issues, eligible and running jobs, and jobs currently marked FAILED that were updated in the last 24 hours. A lock older than five minutes is a review signal matching the queue's reaper threshold, not proof of a stuck worker. The overview is a snapshot, not an alerting service or a complete platform-health check. Last bar and file registration times come from the active manifest; historical freshness is not live connectivity, and the dashboard does not diagnose stale data or market-calendar exceptions. Provider usage comes from `provider_usage` for the Postgres `current_date`; configured daily budgets are read from `config/providers.yaml`, and lower priority-specific limits can apply. Missing usage is unknown.

The storage cards show current Postgres database size and free space on the host filesystem containing `data/parquet`; that free space is not a measurement of Docker's Postgres volume. They do not record growth history. Last verified backup and restore status remain unknown; no backup or restore is initiated by the dashboard.

**Bars:** Rows are grouped by instrument, provider, feed, timeframe and adjustment for ledger-associated bars. Active file manifest row totals and minimum/maximum timestamps are separately reported at instrument/feed/timeframe level; these totals can be repeated across provider or adjustment groups and do not establish unique bars, file availability, or completeness. The most recent ten non-COMPLETE ledger windows per group are displayed with their reported status and reason. They are not an exhaustive gap calculation; missing-bar counts are unknown. `verified_at` is shown only when recorded and is not proof that every interval was checked. No new quality checks are run.
