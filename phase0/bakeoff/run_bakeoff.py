"""T-15 accuracy bake-off, round 1.

Compares what each vendor returns against events whose facts come from primary documents
(see reference_set.csv). It asserts nothing about which vendor is right: it records each
vendor's answer next to the primary-source fact so a human can judge.

Run from phase0/:  .venv/bin/python bakeoff/run_bakeoff.py
Output: results/bakeoff-<timestamp>.json (secrets are never written).
"""
from __future__ import annotations

import datetime as dt
import json
import os
import sys
import time
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
for line in (Path(__file__).resolve().parent.parent / ".env").read_text().splitlines():
    line = line.strip()
    if line and not line.startswith("#") and "=" in line:
        k, v = line.split("=", 1)
        os.environ.setdefault(k, v.strip().strip('"'))

import requests  # noqa: E402

from common import alpaca_bars, alpaca_headers  # noqa: E402

ET = ZoneInfo("America/New_York")
ALPACA_DATA = "https://data.alpaca.markets"
OUT: dict = {"run_at_utc": dt.datetime.now(dt.timezone.utc).isoformat()}


def get(url, **kw):
    r = requests.get(url, timeout=60, **kw)
    try:
        body = r.json()
    except Exception:
        body = r.text[:300]
    return r.status_code, body


def alpaca_ca(symbol, start, end):
    st, body = get(f"{ALPACA_DATA}/v1/corporate-actions", headers=alpaca_headers(),
                   params=dict(symbols=symbol, start=start, end=end, limit=100))
    return {"status": st, "body": body if st == 200 else str(body)[:200]}


def alpaca_daily(symbol, start, end, adjustment):
    r = alpaca_bars(symbol, "1Day", f"{start}T00:00:00Z", f"{end}T23:59:59Z", feed="sip", adjustment=adjustment)
    if not r["ok"]:
        return {"status": r.get("status"), "body": str(r.get("body"))[:200]}
    return {"rows": [(x["t"][:10], x["o"], x["h"], x["l"], x["c"], x["v"]) for x in r["rows"]]}


def tiingo(sym, start, end):
    st, body = get(f"https://api.tiingo.com/tiingo/daily/{sym}/prices",
                   params=dict(startDate=start, endDate=end, token=os.environ.get("TIINGO_TOKEN", "")))
    if st != 200:
        return {"status": st, "body": str(body)[:200]}
    return {"rows": [(x["date"][:10], x["close"], x["adjClose"], x["volume"], x["divCash"], x["splitFactor"]) for x in body],
            "columns": "date, close, adjClose, volume, divCash, splitFactor"}


def eodhd(sym, start, end):
    st, body = get(f"https://eodhd.com/api/eod/{sym}.US",
                   params={"from": start, "to": end, "api_token": os.environ.get("EODHD_TOKEN", ""), "fmt": "json"})
    if st != 200:
        return {"status": st, "body": str(body)[:200]}
    return {"rows": [(x["date"], x["close"], x["adjusted_close"], x["volume"]) for x in body],
            "columns": "date, close, adjusted_close, volume"}


def fmp(sym, start, end, path):
    st, body = get(f"https://financialmodelingprep.com/stable/{path}",
                   params=dict(symbol=sym, **{"from": start, "to": end}, apikey=os.environ.get("FMP_API_KEY", "")))
    if st != 200 or not isinstance(body, list):
        return {"status": st, "body": str(body)[:200]}
    return {"rows": [(x.get("date"), x.get("open"), x.get("high"), x.get("low"), x.get("close"), x.get("volume")) for x in body][::-1]}


def massive_daily(sym, start, end, adjusted):
    st, body = get(f"https://api.massive.com/v2/aggs/ticker/{sym}/range/1/day/{start}/{end}",
                   params=dict(adjusted=str(adjusted).lower(), apiKey=os.environ.get("MASSIVE_API_KEY", "")))
    if st != 200:
        return {"status": st, "body": str(body)[:160]}
    return {"rows": [(dt.datetime.fromtimestamp(x["t"] / 1000, dt.timezone.utc).strftime("%Y-%m-%d"), x["o"], x["h"], x["l"], x["c"], x["v"])
                     for x in body.get("results", [])]}


def vendors_daily(sym, start, end, include_massive=False):
    d = {
        "alpaca_raw": alpaca_daily(sym, start, end, "raw"),
        "alpaca_split": alpaca_daily(sym, start, end, "split"),
        "alpaca_all": alpaca_daily(sym, start, end, "all"),
        "tiingo": tiingo(sym, start, end),
        "eodhd": eodhd(sym, start, end),
        "fmp_full": fmp(sym, start, end, "historical-price-eod/full"),
        "fmp_non_split_adjusted": fmp(sym, start, end, "historical-price-eod/non-split-adjusted"),
    }
    if include_massive:
        time.sleep(13)
        d["massive_raw"] = massive_daily(sym, start, end, False)
    return d


# ---- Events (facts in reference_set.csv, each with a primary source) --------------------------------
OUT["GE_reverse_split_2021-08-02"] = {
    "primary_fact": "1-for-8 reverse split; Certificate of Amendment effective 2021-07-30 (after close); split-adjusted trading begins 2021-08-02 (GE 8-K dated 2021-07-30)",
    "alpaca_corporate_actions": alpaca_ca("GE", "2021-07-01", "2021-08-31"),
    "daily": vendors_daily("GE", "2021-07-28", "2021-08-04"),
}
OUT["COST_special_dividend_2023-12"] = {
    "primary_fact": "$15 special cash dividend; declared 2023-12-13; record 2023-12-28; payable 2024-01-12 (Costco 8-K). Ex-date NOT stated in the filing.",
    "alpaca_corporate_actions": alpaca_ca("COST", "2023-12-01", "2024-01-31"),
    "daily": vendors_daily("COST", "2023-12-22", "2023-12-29"),
}
OUT["GEHC_spinoff_2023-01"] = {
    "primary_fact": "Spin-off 1 GEHC per 3 GE; record 2022-12-16; distribution expected 2023-01-03 5pm ET; regular-way GEHC trading expected 2023-01-04 (GE HealthCare 8-K)",
    "alpaca_corporate_actions_GE": alpaca_ca("GE", "2022-12-01", "2023-01-31"),
    "alpaca_corporate_actions_GEHC": alpaca_ca("GEHC", "2022-12-01", "2023-01-31"),
    "GE_daily": vendors_daily("GE", "2022-12-28", "2023-01-06"),
    "GEHC_daily_alpaca_raw": alpaca_daily("GEHC", "2022-12-28", "2023-01-10", "raw"),
    "GEHC_daily_tiingo": tiingo("GEHC", "2022-12-28", "2023-01-10"),
}
OUT["META_ticker_change_2022-06-09"] = {
    "primary_fact": "Class A ticker FB -> META on Nasdaq before open 2022-06-09 (Meta 8-K dated 2022-05-31)",
    "alpaca_corporate_actions_META": alpaca_ca("META", "2022-05-01", "2022-07-01"),
    "alpaca_corporate_actions_FB": alpaca_ca("FB", "2022-05-01", "2022-07-01"),
    "META_daily_alpaca_raw_before_change": alpaca_daily("META", "2022-06-06", "2022-06-10", "raw"),
    "FB_daily_alpaca_raw_before_change": alpaca_daily("FB", "2022-06-06", "2022-06-10", "raw"),
    "META_daily_tiingo": tiingo("META", "2022-06-06", "2022-06-10"),
    "FB_daily_tiingo": tiingo("FB", "2022-06-06", "2022-06-10"),
    "META_daily_eodhd": eodhd("META", "2022-06-06", "2022-06-10"),
    "FB_daily_eodhd": eodhd("FB", "2022-06-06", "2022-06-10"),
}
OUT["BBBY_delisting_2023-05-03"] = {
    "primary_fact": "Nasdaq delisting notice 2023-04-24 (rules 5101, 5110(b), IM-5101-1); trading suspended at the opening of business 2023-05-03; company will not appeal (BBBY 8-K dated 2023-04-25)",
    "alpaca_corporate_actions": alpaca_ca("BBBY", "2023-04-01", "2023-06-30"),
    "daily_alpaca_raw": alpaca_daily("BBBY", "2023-04-24", "2023-05-10", "raw"),
    "daily_tiingo": tiingo("BBBY", "2023-04-24", "2023-05-10"),
    "daily_eodhd": eodhd("BBBY", "2023-04-24", "2023-05-10"),
}

# Halt: SPY minute bars between the 2020-03-09 trigger (09:34:13) and the reopening auction (09:49:13)
spy = alpaca_bars("SPY", "1Min", "2020-03-09T13:30:00Z", "2020-03-09T13:56:00Z", feed="sip")
OUT["MWCB_halt_2020-03-09"] = {
    "primary_fact": "Level 1 halt triggered 09:34:13 ET; reopening auctions began 09:49:13 ET (SRO MWCB Working Group report, SEC file 34-92428-ex3, p.5)",
    "alpaca_spy_1min_0930_0956_ET": [(x["t"], x["v"], x.get("n")) for x in spy["rows"]] if spy["ok"] else str(spy.get("body"))[:200],
}

# DST week: first regular-session bar (UTC) around the 2026 spring change (2026-03-08, second Sunday of March)
dst = {}
for day in ("2026-03-05", "2026-03-06", "2026-03-09", "2026-03-10", "2026-10-30", "2026-11-02"):
    r = alpaca_bars("SPY", "1Min", f"{day}T12:00:00Z", f"{day}T21:30:00Z", feed="sip")
    if r["ok"] and r["rows"]:
        reg = [x for x in r["rows"] if dt.datetime.fromisoformat(x["t"].replace("Z", "+00:00")).astimezone(ET).time() >= dt.time(9, 30)]
        first, last = reg[0]["t"], reg[-1]["t"]
        dst[day] = {"first_regular_bar_utc": first, "last_bar_utc_in_window": last,
                    "first_in_ET": dt.datetime.fromisoformat(first.replace("Z", "+00:00")).astimezone(ET).strftime("%H:%M")}
    else:
        dst[day] = str(r.get("body"))[:150]
OUT["DST_2026"] = {"primary_fact": "US DST starts 2 a.m. on the second Sunday of March (2026-03-08) and ends 2 a.m. on the first Sunday of November (2026-11-01) (15 U.S.C. 260a)", "alpaca_first_regular_bar": dst}

# Consolidated-volume cross-check against Databento on a day after its dataset starts
try:
    import databento as db
    c = db.Historical(os.environ["DATABENTO_API_KEY"])
    d = {}
    for ds in ("EQUS.MINI",):
        for sym, day in (("AAPL", "2026-11-05"), ("COST", "2023-12-27")):
            end = (dt.date.fromisoformat(day) + dt.timedelta(days=1)).isoformat()
            cost = c.metadata.get_cost(dataset=ds, symbols=[sym], schema="ohlcv-1d", start=day, end=end)
            df = c.timeseries.get_range(dataset=ds, symbols=[sym], schema="ohlcv-1d", start=day, end=end).to_df()
            d[f"{ds} {sym} {day}"] = {"cost_usd": cost, "rows": json.loads(df.reset_index().to_json(orient="records", date_format="iso"))}
    OUT["databento_daily"] = d
except Exception as e:  # keep the run going; record the failure
    OUT["databento_daily"] = f"ERR {str(e)[:300]}"

OUT["alpaca_daily_same_days"] = {
    "AAPL 2026-11-05": alpaca_daily("AAPL", "2026-11-05", "2026-11-05", "raw"),
    "COST 2023-12-27": alpaca_daily("COST", "2023-12-27", "2023-12-27", "raw"),
}

out = Path(__file__).resolve().parent.parent / "results" / f"bakeoff-{dt.datetime.now().strftime('%Y%m%d-%H%M%S')}.json"
out.parent.mkdir(exist_ok=True)
out.write_text(json.dumps(OUT, indent=1, default=str))
print("written", out)
