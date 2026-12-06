# Proposed: instrument identity and independent data providers

Status: **partly implemented; historical design and local AAPL test notes follow**. Since the initial AAPL link, approved instruments have been added through the Data Center and unapproved registry entries have been cleaned up locally. The original AAPL observations below describe that earlier test, not a guarantee about another installation's current IDs. The provider-aware bar path and the explicit link were tested on a disposable database and a restored copy. This does not authorize merging records based only on a ticker. For current onboarding and post-merge steps, see [upgrade and fresh-start handoff](UPGRADE-AND-FRESH-START.md).

## Goal

Identify a security independently of its data sources. A chart selects one explicit price series, for example `(instrument_id, alpaca, AAPL, bars, SIP, 1m, RAW)`. News and fundamentals select their own providers for the same underlying security or issuer: for example Marketaux news for AAPL and SEC fundamentals for its issuer. Changing the chart's price provider or feed must not change the identity used to retrieve news.

## What exists and what is missing

`instruments` contains instrument IDs; `instrument_identifier` stores some vendor symbols and validity dates. `records` associates content with an instrument and provider; the news worker can store articles from multiple providers under that instrument. `data_coverage` records a provider, timeframe and feed. The chart requests SIP and a timeframe.

Ticker resolution can still return multiple instrument IDs when no reviewed link exists; the chart cannot select a candidate by ID. Fetchers use verified provider mappings when available and otherwise fall back to the general ticker. The bar coverage key and reads now select by provider, but the file manifest does not store a separate provider column. A provider recorded as the source of an instrument description is not necessarily the provider of its data.

## Proposed changes

1. **Identity and mappings.** Maintain a durable security/listing identity, with separately modeled issuer identity where company-level data applies to multiple securities. Add provider mappings with provider, provider symbol or stable asset ID, mapping type, validity period, verification evidence and mapping status. Preserve truly different listings, share classes and ticker reuse. Unverified or conflicting mappings remain ambiguous; never infer equivalence solely from ticker or issuer CIK.
2. **Requests and storage.** Select a specific instrument and provider mapping for each acquisition. Make provider, feed, timeframe, adjustment and dataset explicit in bar requests, jobs, coverage keys, overlap constraints, file manifests, file reads, deduplication and provenance. Scope symbol resolution by provider and validity time. Avoid silently mixing providers or relabeling a fallback; a fallback requires a compatible policy and visible provenance. Existing APIs need an explicit backward-compatibility policy and a clear ambiguous/unavailable result.
3. **Independent content.** Associate news to the appropriate canonical security and/or issuer, keep article provider and publisher attribution and publication/availability times, and preserve all contributing providers when deduplicating syndications. Fundamentals use the appropriate issuer identifier and retain source and point-in-time evidence. Neither selection depends on the chart's feed or bar provider.
4. **GUI and jobs.** Display ambiguous candidates and allow explicit selection; carry the selected instrument and series through chart navigation, refreshes and jobs. Keep news-provider filtering independent from the selected bar series. Scheduled work must use verified mappings and report skipped or ambiguous instruments rather than silently claiming success.
5. **Safe migration.** Inventory references in instruments, identifiers, content, coverage, Parquet manifests and file contents, jobs, subscriptions and related tables. Verify candidate identity with authoritative evidence, select a durable canonical ID, preserve old IDs as explicit aliases with provenance, and plan conflict handling for overlapping coverage, record revisions and provider-specific bars. Back up and test the complete migration and rollback on an isolated copy. Do not delete or rewrite production data until reconciliation and restore checks pass. Avoid treating CIK as proof that two share classes or listings are the same security.

### Implementation and current limits

- `instrument_provider_mapping` stores provider-specific identifiers and verification evidence, with validity periods. Provider capabilities are advertised by `config/providers.yaml`. The bar router and news/fundamentals ingestion consult verified mappings when available; without one, they currently retain the legacy general-ticker/CIK behavior. That fallback is not verified identity.
- `instrument_identity_alias` and `link_empty_sec_alias` implement an explicit reviewed link for a narrowly scoped, empty SEC alias. The link refuses aliases with associated data or jobs and keeps both instrument rows and the existing canonical ID. It does not migrate OHLCV, link other duplicates automatically, or independently prove the supplied evidence. Alias links are applied during historical resolution too; point-in-time identity evidence needs further work.
- `scripts/audit_instrument_identity.py AAPL` inventories stored references without changing the database. Ledger totals and file rows are reported separately; neither is a verified unique-bar count.
- Bar coverage constraints and reads include provider identity. Existing Parquet files are retained: reads filter the recorded `source` column before deduplicating. The manifest still summarizes files by instrument/feed/timeframe and its file-row totals do not establish unique bars per provider. An explicit API `provider` is not silently substituted. When no provider is specified, routing selects an enabled compatible provider before a fetch; automatic failover on a later provider error is not implemented.
- The existing research GUI uses the configured price route and SIP; it does not yet offer an interactive provider/feed selector. Other providers require their own configured and implemented adapters and reviewed symbol mappings. A provider capability listing alone does not prove entitlement, coverage or a valid mapping.
- The AAPL link was applied using the owner-directed review of the existing AAPL/XNAS records; SEC CIK and Alpaca asset identifiers are retained as separate mappings. The two physical instrument records remain visible in ATS-dashboard, which identifies the SEC record as linked to the original bar-bearing ID. Existing news was preserved. Other duplicate tickers were not reconciled.
- Before activation, a database dump was saved at `data/backups/ats-provider-preactivation.dump` with writers stopped. This dump does not include Parquet files; preserve it together with the existing Parquet data. Restore the database and files into an isolated environment first; a complete production rollback was not rehearsed.

## AAPL review example

As observed on December 4, 2026, two AAPL instrument records exist. The Alpaca-sourced ID `01M84QW26AHD0KCRK1Z429E7D1` holds the existing bars and content, including Alpaca and Marketaux news; the SEC-sourced ID `01M8SC74YB0NM8M1Z4TX51AT1H` has CIK `320193`. Both report XNAS. This is evidence for a review, not independent proof that they can be merged. Do not create a new ID for existing bars or discard their historical references. Counts and relationships can change and must be rechecked at migration time.

## Acceptance checks

- A verified AAPL mapping resolves unambiguously without merging unrelated ticker reuse or share classes; old references remain traceable.
- Explicit Alpaca SIP and IEX requests stay separate; two providers with the same feed and timestamp retain independently selectable bars and provenance.
- Changing the price series leaves the independently sourced news set unchanged; multiple providers and duplicate-article attribution survive.
- Historical symbol validity, revisions, point-in-time records, coverage gaps, failures and fallback disclosures remain correct.
- Run migration and rollback tests on an isolated database and copied Parquet files, with no production downloads, subscriptions or trading. Compare known AAPL data before and after.
