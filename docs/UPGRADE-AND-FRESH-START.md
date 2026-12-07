# Data Center upgrade and fresh-start handoff

This guide is for someone merging `data-validation` into their own ATS `main` and choosing to rebuild the instrument registry. It applies to their local installation; the Git merge does not transfer the author's database, Parquet data, credentials, local backups, or repair archive. Do not copy `.env` or database dumps into Git.

## What changed

- The local Data Center offers Instruments, Connections & jobs, and Latest data. Instruments are explicitly reviewed and confirmed before being added; search alone does not add them. One security has one approved instrument ID, with provider identifiers and feed-specific data associated with it. Existing duplicate IDs are not automatically merged.
- Alpaca discovery is enriched with available FMP and SEC information. A newly confirmed instrument queues native SIP history: one-minute bars from the later of January 3, 2023 or its known listing date, plus daily bars from the later of January 4, 2016 or its known listing date. Content and reference jobs are also queued. Provider availability, quotas, listing dates, and job success affect results; this is not a guarantee of complete history.
- Approved Alpaca asset mappings drive scheduled instruments and delayed SIP subscriptions. The branch adds extended-hours backfill, persistent hourly SIP recovery with overlap, Basic-tier rate controls, and Data Center job visibility. The gateway receives delayed SIP; IEX is a separate feed. The recovery work and remaining live tests are detailed in [Alpaca market-data recovery](ALPACA-MARKET-DATA-RECOVERY.md).
- Validation uses supported exchange calendars and reports candidate gaps and unusual moves. Isolated one-minute gaps are suppressed when the surrounding context establishes they are isolated; a request-boundary warning may remain. Counts and first/last dates do not prove unique bars or complete coverage.

## Before updating

1. Review and merge the branch using your normal Git process. Keep your existing private `.env`; configure your own Alpaca and optional provider credentials. Never share the keys in commands, screenshots, logs, or Git.
2. Stop writers from the repository root, including any separate scripts or clients that write to ATS. After this branch is checked out, the Compose services can be stopped with:

   ```powershell
   docker compose stop frontend app worker gateway delayed-sip
   ```

   Leave or start Postgres: `docker compose up -d postgres`. If a service was never created, check `docker compose ps --all` and make sure no writer remains running. Do not bring the worker or gateways back up during cleanup.
3. Back up **both** the Postgres database and the complete `data/parquet` directory to a safe location outside the checkout. Verify that the copies exist and can be restored before deleting anything. With the standard Compose database, one way to make the database dump is:

   ```powershell
   New-Item -ItemType Directory -Force data/backups | Out-Null
   docker compose exec -T postgres pg_dump -U ats -d ats -Fc -f /tmp/ats-before-upgrade.dump
   docker compose cp postgres:/tmp/ats-before-upgrade.dump data/backups/ats-before-upgrade.dump
   ```

   Copy the dump and `data/parquet` to independent backup storage. A database dump alone does not contain the bar files. Do not remove Docker volumes or the Parquet directory as a shortcut.

## Remove old ticker IDs

The intended fresh start is to remove each old ticker **and every old instrument ID** before re-adding the chosen securities. Start the local Data Center from the repository root in a separate terminal:

```powershell
python ATS-dashboard/server.py
```

Open <http://127.0.0.1:8765>, select **Instrument**, expand each ticker and inspect every ID. With all writers stopped, use **Delete this ID** and confirm for each enabled button. Verify the IDs are gone and refresh the page.

**Current limitation:** this button deletes only an unreferenced instrument and its own identifier rows. It is disabled when linked bars, stored records, coverage, jobs, provider mappings, subscriptions, aliases, or other references exist; stopping services does not remove those references. It does not delete historical OHLCV, news, fundamentals, or bar files. There is no complete guarded cascade-cleanup workflow in this branch. For any disabled ID, stop here for that ID and have an administrator review and execute a separately approved, backup-backed cleanup of its dependent database records and files; then return to the Data Center and delete the now-unreferenced ID. Do not assume the cleanup happened, run an ad hoc blanket delete, or re-add that symbol while an old ID remains. Preserve any data you need before cleanup.

## Rebuild and add the intended instruments

1. Once cleanup is complete, rebuild and start the intended services:

   ```powershell
   docker compose up -d --build app worker gateway delayed-sip frontend
   ```

   Starting workers and gateways can resume queued jobs and provider connections. Review old queued jobs before starting them; cancel unwanted work through an appropriate reviewed administrative procedure. Do not assume a branch merge clears the queue.
2. In the Data Center search, type at least two characters. Review the Alpaca candidate and available FMP/SEC details, then confirm **Add to database and start jobs**. Repeat only for securities you want. The confirmation queues history and content work; provider requests and quotas apply. A search or preview alone must not create an instrument.
3. Refresh **Instrument** and check there is one intended ID per security, with the appropriate provider associations. Review **Connections & jobs** for gateway status, scheduled recovery, failures, deferred work, and quota use; inspect downstream jobs rather than treating an enqueuing job as proof of completed downloads. **Latest data** shows saved observations, not a guarantee of a live quote.
4. Review each instrument's data validation and coverage after jobs finish. Investigate multi-minute gaps and unusual moves; they are candidates for review, not proof of bad data. Counts can be ledger-reported and are not independently verified unique bars. Run the live-session and restart tests listed in the recovery plan before relying on automatic recovery.

The local Data Center runs at <http://127.0.0.1:8765>; the research terminal normally runs at <http://127.0.0.1:3000>. See [ATS-dashboard usage](../ATS-dashboard/README.md) for details. A future assistant can use this document and the repository guides without access to the original chat.
