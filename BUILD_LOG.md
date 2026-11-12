# Build log

## 2026-11-12 — Phase 1 in progress

Read BUILD_BRIEF.md and the complete v4 technical specification. The owner's explicit instruction to continue between phases overrides the approval pause in the brief. No UI or Phase 6 is being built.

Python 3.12 selected; testing postgres:17.7-bookworm. T-11 re-run: PASS on the existing harness. Free bounded SEC and Alpaca probes confirm SPCX in the SEC registry and active Class A in Alpaca; recordings are under tests/fixtures. No credentials saved in fixtures. Network and Docker require sandbox escalation; both are available after automatic review.

Phase 1 verification: lint, mypy and import-linter clean; calendar, pinned-image migration, two-worker queue, and real-response security-master tests pass. OpenFIGI QQQ/SPY/SPCX mapping format was probed before implementing it and recorded in spec §4.14. Still unverified: a current real private-company registry entry (unknown entities return not_found, never a fabricated ticker); full live SEC seeding latency; nightly reference change refresh. The private-company branch requires affirmative registry evidence and will not infer private status from absence.
