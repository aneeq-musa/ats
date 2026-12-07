# Build brief: ATS data foundation (Section 1)

You are building the **data foundation** of a US-stocks trading system. The single source of truth is
`DATA_FOUNDATION_TECH_SPEC.md` (v4). Read it fully before writing code. This brief only says how to work.

## Scope

- **Build Phases 1 to 5** of spec §15, in order: skeleton and security master, historical bars, fundamentals/earnings/news/sentiment, real-time, tool surfaces and hardening.
- **Do not build Phase 6** (production providers). Licensing review is deferred by the owner; it is a hard gate before any outside user (§17 #1). Keep the `license_class` gate and `ENV=prod` refusal working.
- US stocks, ADRs and ETFs only. No crypto, futures or options.
- Regular session only. Drop pre-market and after-hours bars in the adapter (§4.5, §6.3 rule 8).
- Sentiment is vendor-only (Marketaux). Do **not** build or choose a scoring model (§11.5).
- **No web UI in this block** (spec §12.7 is deferred). The owner validates through the **MCP server** connected to Claude, plus the CLI. The MCP server is a first-class deliverable: every result must show its sources (spec §12.8): a plain-language header naming each contributing provider, the feed, the quality grade and, for cached results, the original fetch time; news items show `publisher via provider`; fallbacks are flagged. Also build the `get_snapshot` tool (spec §12.2 and §12.9): one bounded call returning everything for an instrument so Claude can draw a dashboard from it; no UI resource is built now.
- Deployment is Docker Compose with Postgres, app, worker and a single-replica gateway (§5.4). No Supabase.
- Seed universe is `config/universe.yaml` with 10 symbols (§9.5). It is not a limit: any ticker must work through hydrate-on-first-mention.

## Rules of work

1. **Evidence over memory.** Every vendor behaviour you rely on is either in spec §4 (marked measured or verified) or must be probed first. If you need a fact the spec marks `[DESIGN]`, "Not found" or "not tested", write a small probe, run it, and record the result in §4 of the spec before coding against it. Never fill a gap from general knowledge.
2. **Stop and ask the owner** (do not decide silently) when: a measurement contradicts the spec; a requirement needs a vendor not in §4; anything would cost money beyond the cents-level Databento metadata and bar calls already approved; scope, hosting or data-retention changes; a design choice in §17 or a `[DESIGN]` item would change user-visible behaviour.
3. **Do not re-derive** the measured facts. Start from these, all in the spec: Alpaca `end` is inclusive (§4.1); free SIP history needs `end` at least 15 minutes old (§4.1); Alpaca live free plan is 30 symbols in total and one connection per account (§4.1); Databento EQUS.MINI is not SIP-equivalent (§4.13.7); vendors' adjusted prices disagree, so store raw prices and compute adjustments (§6.4); a daily bar is not the aggregate of its minute bars (§11.8); a missing minute bar can be a halt (§7.3).
4. **Secrets.** Keys live in `phase0/.env` (gitignored). Copy what you need to the project `.env`. Never print, log, commit, or paste key values anywhere, and never put them in `.env.example`. The harness already redacts them in saved results; keep that behaviour in the app's logs.
5. **Ports and adapters.** `domain` imports nothing else; adapters import only `ports` and `domain`; enforce with `import-linter` (§5.3). Every provider declares its `feed`, `license_class`, limits, history start and cost model.
6. **Point-in-time.** Every record that can be revised has `event_time`, `available_at`, `ingested_at`; `as_of` must never leak later data (§6.5).
7. **No silent fixes.** Bad rows go to quarantine (§11.9). Holes follow the §7.3 procedure. Never forward-fill without an explicit parameter.
8. **Time.** UTC storage, bar timestamp is the bar start, left-closed (§6.3). Test DST and early closes.

## Definition of done per phase

- The phase's exit criteria in spec §15 pass.
- The relevant golden scenarios in §14.2 pass (#1 to #19 overall by the end of Phase 5; #19 is source attribution through a test MCP client). The README explains how the owner connects the MCP server to Claude.
- Each provider adapter passes the contract suite in §14.3 against **recorded real responses** (store fixtures from the Phase 0 evidence and new probes) and against the live vendor in a marked integration test.
- Lint, type checks and import-linter are clean.
- Commit once per phase, then send the owner a short report: what was built, test output, and anything you had to probe or could not verify. Do not start the next phase until the owner says go.

## Use what already exists

- `phase0/` is the verification harness. Keep it working as a regression check; re-run T-1, T-4, T-10, T-11 and T-13 after adapters exist and compare against §4.
- `phase0/bakeoff/reference_set.csv` lists cited events used by golden scenarios #9 to #17.
- `phase0/results/*.json` holds the raw evidence behind every number in §4; use it for fixtures.

## Known open items (do not block the build; surface them if you hit them)

T-2 needs a paid Alpaca plan. T-14 licensing is deferred. T-15 follow-ups (wider sample, EQUS.SUMMARY and Massive daily vs SIP, a verified source for single-stock halts, Marketaux sentiment history depth, FMP price depth, Finnhub rate-limit window) are listed in Phase 0 of the spec. The Postgres `btree_gist` ledger constraint must be proven on the pinned image in Phase 1.
