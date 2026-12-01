# ATS-dashboard

A local, read-only instrument inventory, independent of the existing ATS terminal. It uses the existing Postgres database directly and does not invoke ATS endpoints, workers, providers, or market-data downloads. It has an Instrument tab; additional tabs can be added to `index.html` and read-only endpoints to `server.py`.

## Open and refresh

Requirements: Python 3 (standard library only), Docker Compose, and this repository's existing `postgres` Compose service running. From the repository root in PowerShell:

```powershell
python ATS-dashboard/server.py
```

Open <http://127.0.0.1:8765> in a browser. Keep the terminal running; stop the dashboard with Ctrl+C. To select another port, use `python ATS-dashboard/server.py --port 8766`. Press **Refresh data** or reload the page to query the database again. An assistant such as Codex or Claude can run the same command and open the local address. The dashboard does not start Docker or any ATS services. If the database is unavailable, it displays an error; start only the services you intend to run using the normal ATS instructions.

The server listens only on loopback. It runs a fixed SQL query through `docker compose exec` and `psql`, in a read-only transaction with a 30-second statement timeout. It expects the repository's standard Compose service, database and user names (`postgres`, `ats`, `ats`). It does not accept SQL or database credentials through the browser. It does not alter the database or start market-data downloads, subscriptions or trading.

## Interpretation

One row represents one `instruments.instrument_id`; equal tickers are not merged. Identity source comes from the instrument record. Providers, datasets, timeframes, feeds, status and quality come from associated `data_coverage` rows, or from stored `records` where indicated. An empty association means no entries were found in these tables, not proof that data does not exist elsewhere. Unknown values are shown as such.

The 1-minute numbers sum `data_coverage.row_count` within each displayed provider/feed/status/quality group. These are ledger-reported row counts, not independently deduplicated unique bars or Parquet row counts. Group boundaries are the earliest start and latest exclusive end across ledger intervals, not proof of continuous coverage. Status and quality are ATS's reported values, not new checks performed by this dashboard. Stored-record counts include revisions. The dashboard does not inspect Parquet files or verify file integrity.
