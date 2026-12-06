# Alpaca Basic market-data recovery

Status: implementation in progress; this document is the target design, not a claim that all components are active.

## Implementation status

- Active: dated SIP session windows and extended-hours acceptance; approved-registry-driven scheduling; Basic-tier rate controls; 240 initial extended-hours backfill chunks completed; a delayed-SIP gateway connected with five confirmed subscriptions; and hourly SIP recovery with persistent checkpoints and a five-minute overlap. Five initial recovery jobs completed after a quota reset. Backfill totals are provider-reported, not verified unique-bar counts; the next live market session and an outage exercise are required to verify stream events and automatic restart recovery.
- Still required: complete integration and reconciliation of persisted stream data; periodic and end-of-session validation; safe IEX retention; complete MCP and Data Center recovery controls; and end-to-end restart and coverage tests. Parent-job completion does not establish complete historical coverage.
- The ATS system consumer's daily cross-provider request budget is 2,000. Alpaca remains limited to a configured 180 requests per minute and 30 streaming symbols; provider-specific daily and background thresholds remain separate. New credentials do not reset ATS usage counters.
- On 2026-12-06 an unsafe scheduled SEC reference search created 777 unapproved instrument records and related news jobs. Those jobs were cancelled, the unintended records and news were archived in `registry_repair_archive`, and the five approved instruments were preserved. A local pre-repair database dump is in `data/backups/ats-before-registry-repair-20261206.dump`. Background instrument discovery is blocked; schedules and delayed-SIP subscriptions require an approved Alpaca asset mapping.
- The same unsafe refresh triggered 231 queued one-minute jobs entirely before the agreed 2023-01-03 boundary. They were cancelled; hydration now applies the boundary while leaving daily history and corporate actions on their separate earlier range.

## Scope and limits

- Alpaca Trading API Basic: real-time IEX, delayed consolidated SIP, 200 historical requests/minute and 30 equity stream symbols. ATS retains a 180/minute safety ceiling. Account stream entitlements and provider limits must be verified at runtime; do not purchase subscriptions.
- Before 2026-12-06, US equities use exchange-calendar trading days with premarket, regular, and after-hours SIP. From the evening of 2026-12-06, add exchange overnight 21:00–04:00 Eastern for the next trading day and the 20:00–21:00 exchange pause. Preserve holidays, weekends, early closes, and DST. Overnight ATS/BOATS remains a distinct optional feed, not merged into SIP.
- Retain SIP. IEX retention target is two trading sessions; cleanup must preserve manifests, revision history and active readers and be separately tested before activation.

## Collection and recovery

1. On onboarding, collect 1-minute SIP from the later of 2023-01-03 and listing date, and available native daily SIP history, including appropriate extended sessions.
2. Maintain one shared upstream owner per entitled stream. IEX is real time; delayed SIP is not real time. Consume native bars and updates; preserve feed, event and receive times and correction provenance.
3. Decouple reception from persistence with bounded queues. Record drops and reconnects; do not silently discard durable data. Keep MCP outside the fast path.
4. On startup and after stable reconnection, restore subscriptions, resume current events, and enqueue recovery from durable per-stream checkpoints. Refetch an overlap, compare revisions and backfill missing windows oldest first. Checkpoint only after all pages of a chunk are durably saved and its result recorded. Failed or partial chunks remain visible and retryable; no window may be skipped merely because a later timestamp exists.
5. Reconcile the same feed against subsequent provider results, preserve changed bars and quality evidence, and run periodic and end-of-session validation. Ignore an isolated missing one-minute slot; flag runs of two or more for review. A gap is a candidate, not proof of a missing trade. This exception applies to regular and extended sessions and does not establish that a trade occurred.
6. Enforce cross-process request reservations, Basic limits, Retry-After and provider reset headers. Prioritize recovery and current data while avoiding duplicate requests. Distinguish provider limit from ATS's own consumer and daily budgets.
7. Data Center and MCP report scheduled jobs, next and last run, downstream outcomes, feed freshness, reconnects, missing windows, rate pressure and recovery progress. Unknown or stale data must not appear healthy.

## Acceptance before activation

Test session boundaries across DST, weekends, holidays, early closes, and the Dec 6 cutover; provider pagination and duplicate timestamps; interrupted chunk and process restart; oldest-gap-first recovery with overlap and revisions; invalid/empty/partial results; request and stream limits; corrected bar updates; gateway reconnect and slow consumers; IEX retention; Data Center job status; and current/new ticker onboarding. Run integration tests against disposable databases and local test data, never a fixture that truncates the live database. Do not call a provider-confirmed bar independently verified without a second source.

Sources: https://docs.alpaca.markets/us/docs/about-market-data-api , https://docs.alpaca.markets/us/docs/real-time-stock-pricing-data , https://docs.alpaca.markets/us/docs/nms-exchanges-235-overnight-dec-6-2026-faq , https://www.nyse.com/trade/hours-calendars
