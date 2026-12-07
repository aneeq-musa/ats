# Phase 0 verification harness

Runs the tests in spec section 4.9 (T-1 to T-15). It records what vendors **actually return**; it asserts no vendor fact.

## Setup

```bash
cd phase0
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env      # then paste keys into .env (gitignored). Never paste keys into chat.
python run.py --list
```

## Run

```bash
python run.py                       # every test whose env vars are set; the rest are SKIPPED
python run.py --tests T-11,T-10     # specific tests
```

Results land in `results/<timestamp>.json` (full evidence, secrets redacted) and `.md` (summary table).
Read the JSON evidence and copy the findings into spec section 4. A `PASS` on a probe test means the probe ran,
not that the vendor is good.

## Status of each test

| Test | Needs | Status |
|---|---|---|
| T-1 Alpaca bars, recency rule, throughput | Alpaca keys | **run 2026-11-12: PASS** |
| T-3 Alpaca news | Alpaca keys | **run 2026-11-12: PASS** |
| T-4 Alpaca corporate actions + SPCX in assets | Alpaca keys | **run 2026-11-12: PASS** (finding: history starts ~2016) |
| T-5 Massive | `MASSIVE_API_KEY` | **run 2026-11-12** (reports FAIL: free key gets 403 on minute bars; that is the finding) |
| T-6 Databento cost (free metadata calls) | `DATABENTO_API_KEY`, then `DATABENTO_DATASET` | **run 2026-11-12: PASS** |
| T-7 Finnhub | `FINNHUB_API_KEY` | **run 2026-11-12: PASS** |
| T-8 FMP | `FMP_API_KEY` | **run 2026-11-12: PASS** |
| T-9 Tiingo / EODHD / Marketaux | tokens | **run 2026-11-12** (Marketaux not run: no token) |
| T-10 SEC point-in-time + SPCX | `SEC_USER_AGENT` | **run 2026-11-12: PASS** |
| **T-11 calendar vs NYSE 2026** | nothing | **run 2026-11-12: PASS** (see below) |
| T-12 Parquet benchmark | Alpaca keys (real data) | **run 2026-11-12: PASS** (31.57 bytes/row; layouts indistinguishable at this scale) |
| T-13 Alpaca WebSocket | Alpaca keys, run during US market hours | **run 2026-11-12 13:23 ET: PASS** (30-symbol cap shared across channels; 1 connection/account) |
| T-14 licensing answers | people | template written: `../docs/licensing/questions.md` |
| T-15 accuracy bake-off | T-1, T-5, T-6 first | **round 1 run 2026-11-12** (`bakeoff/run_bakeoff.py`; results in spec 4.13.7) |

**T-11 result (2026-11-12):** `exchange_calendars` 4.13.2, calendars `XNYS` and `XNAS` both loaded; 251 sessions in 2026;
holidays and early closes match the NYSE 2026 list exactly; normal session 390 minutes, early session 210.

## Recommended order

1. T-11 (done), then T-10 (set `SEC_USER_AGENT`; the SEC throttled an anonymous request during research).
2. Alpaca: T-1, T-3, T-4. Then T-12 on the same keys.
3. T-13 during US market hours (09:30-16:00 ET), otherwise message counts will be zero.
4. T-5, T-7, T-8, T-9, T-6 as accounts get created. Databento's `get_cost` calls are free; do **not** spend the $125 credits until the T-15 bake-off.

## Honest limits

* The harness has never been run against a real vendor. Expect to fix small request-format issues on the first run;
  every failure is recorded in the evidence, not hidden.
* Request parameters for FMP (T-8) and the WebSocket auth/subscribe messages (T-13) are probes, not verified formats.
* T-12 sizes from synthetic data are meaningless; use real Alpaca data.
