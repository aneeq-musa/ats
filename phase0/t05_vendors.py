"""T-5 Massive, T-6 Databento, T-7 Finnhub, T-8 FMP, T-9 Tiingo/EODHD/Marketaux.

These tests PROBE. They record exactly what each vendor returns (status codes, rate-limit headers,
earliest dates, article counts). Pass/fail only says whether the probe could run; the findings go
into the spec (section 4) by a human after reading the evidence.
"""
from __future__ import annotations

import datetime as dt
import time

from common import Result, env, http, rate_headers, register, safe_params, snippet


def _probe(name: str, url: str, *, params=None, headers=None) -> dict:
    r = http("GET", url, params=params, headers=headers, retries=0)
    out = {"endpoint": name, "status": r.status_code, "seconds": round(r.p0_elapsed, 2),
           "rate_headers": rate_headers(r)}
    if r.status_code == 200:
        try:
            out["json_type"] = type(r.json()).__name__
        except ValueError:
            out["json_type"] = "not-json"
    else:
        out["body"] = snippet(r)
    return out, r


# ------------------------------------------------------------------ T-5 Massive
@register("T-5", "Massive: rate limits, plan access, bar content", needs=("MASSIVE_API_KEY",))
def t05(ctx) -> Result:
    base = "https://api.massive.com"
    key = {"apiKey": env("MASSIVE_API_KEY")}
    ev: dict = {}
    o, r = _probe("minute bars AAPL 2024-04-02 (adjusted=false)",
                  f"{base}/v2/aggs/ticker/AAPL/range/1/minute/2024-04-02/2024-04-02",
                  params={**key, "adjusted": "false", "limit": 50000, "sort": "asc"})
    ev["minute_bars"] = o
    if r.status_code == 200:
        j = r.json()
        res = j.get("results", [])
        ev["minute_bars"].update({"resultsCount": j.get("resultsCount"), "queryCount": j.get("queryCount"),
                                  "rows": len(res), "first_t_ms": res[0]["t"] if res else None,
                                  "last_t_ms": res[-1]["t"] if res else None, "fields": sorted(res[0].keys()) if res else None})
    o2, _ = _probe("minute bars today (recency / delay)",
                   f"{base}/v2/aggs/ticker/AAPL/range/1/minute/{dt.date.today()}/{dt.date.today()}",
                   params={**key, "limit": 5})
    ev["today_bars"] = o2
    # burst to find a rate limit (30 quick daily-bar calls)
    codes = []
    first_429 = None
    t0 = time.time()
    for i in range(30):
        rr = http("GET", f"{base}/v2/aggs/ticker/AAPL/range/1/day/2024-04-01/2024-04-05", params=key, retries=0)
        codes.append(rr.status_code)
        if rr.status_code == 429 and first_429 is None:
            first_429 = {"call_index": i + 1, "retry_after": rr.headers.get("Retry-After"), "headers": rate_headers(rr)}
            break
    ev["burst"] = {"calls_made": len(codes), "seconds": round(time.time() - t0, 2),
                   "status_counts": {str(c): codes.count(c) for c in set(codes)}, "first_429": first_429}
    status = "PASS" if r.status_code == 200 else "FAIL"
    return Result("T-5", "massive", status, "Probe complete. Read evidence for plan access and rate limit.", ev)


# ------------------------------------------------------------------ T-6 Databento
@register("T-6", "Databento: dataset list, history range, exact cost via get_cost", needs=("DATABENTO_API_KEY",))
def t06(ctx) -> Result:
    try:
        import databento as db
    except ImportError:
        return Result("T-6", "databento", "SKIP", "pip install databento", {})
    client = db.Historical(env("DATABENTO_API_KEY"))
    ev: dict = {"datasets": client.metadata.list_datasets()}
    ds = env("DATABENTO_DATASET")
    if not ds:
        return Result("T-6", "databento", "WARN",
                      "Dataset list saved. Pick the US equities dataset(s) from it and re-run with DATABENTO_DATASET=<name> "
                      "(optionally DATABENTO_SYMBOL, default AAPL).", ev)
    sym = env("DATABENTO_SYMBOL") or "AAPL"
    rng = client.metadata.get_dataset_range(dataset=ds)
    ev["dataset_range"] = rng
    costs = {}
    for schema in ("ohlcv-1m", "ohlcv-1d"):
        try:
            start = str(rng["start"])[:10]
            end = str(rng["end"])[:10]
            # one-year window clamped to the dataset's real start (a fixed date fails on newer datasets)
            y_start = max(start, "2024-07-02")
            y_end = f"{int(y_start[:4]) + 1}{y_start[4:]}"
            full_cost = client.metadata.get_cost(dataset=ds, symbols=[sym], schema=schema, start=start, end=end)
            year_cost = client.metadata.get_cost(dataset=ds, symbols=[sym], schema=schema, start=y_start, end=y_end)
            year_bytes = client.metadata.get_billable_size(dataset=ds, symbols=[sym], schema=schema, start=y_start, end=y_end)
            costs[schema] = {
                "full_range": [start, end], "full_range_usd": full_cost,
                "one_year": [y_start, y_end], "one_year_usd": year_cost, "billable_bytes_one_year": year_bytes,
                "effective_usd_per_GB": (year_cost / (year_bytes / 1e9)) if year_bytes else None,
            }
        except Exception as e:  # record, do not hide
            costs[schema] = {"error": str(e)[:300]}
    ev["costs"] = costs
    ev["note"] = "get_cost and get_billable_size are free metadata calls per Databento's docs."
    return Result("T-6", "databento", "PASS", f"Cost probe for {sym} on {ds} complete.", ev)


# ------------------------------------------------------------------ T-7 Finnhub
@register("T-7", "Finnhub: free-tier endpoint access, history limits, rate limit", needs=("FINNHUB_API_KEY",))
def t07(ctx) -> Result:
    base = "https://finnhub.io/api/v1"
    tok = {"token": env("FINNHUB_API_KEY")}
    today = dt.date.today()
    ago = lambda d: str(today - dt.timedelta(days=d))
    ts = lambda d: int((dt.datetime.now() - dt.timedelta(days=d)).timestamp())
    ev: dict = {"probes": []}
    probes = [
        ("quote", f"{base}/quote", {"symbol": "AAPL"}),
        ("stock/candle (vendor flags premium)", f"{base}/stock/candle", {"symbol": "AAPL", "resolution": "D", "from": ts(30), "to": ts(0)}),
        ("stock/split (vendor flags premium)", f"{base}/stock/split", {"symbol": "AAPL", "from": "2020-01-01", "to": "2021-01-01"}),
        ("calendar/earnings 120 days (free = 1 month history)", f"{base}/calendar/earnings", {"from": ago(120), "to": str(today)}),
        ("stock/earnings (free = last 4 quarters)", f"{base}/stock/earnings", {"symbol": "AAPL"}),
        ("company-news 3 years (free = 1 year)", f"{base}/company-news", {"symbol": "AAPL", "from": ago(1095), "to": str(today)}),
    ]
    for name, url, p in probes:
        o, r = _probe(name, url, params={**p, **tok})
        if r.status_code == 200:
            j = r.json()
            if name.startswith("calendar/earnings"):
                dates = sorted(x["date"] for x in j.get("earningsCalendar", []))
                o.update(rows=len(dates), earliest=dates[0] if dates else None, latest=dates[-1] if dates else None)
            elif name.startswith("stock/earnings"):
                o["rows"] = len(j)
            elif name.startswith("company-news"):
                dts = sorted(dt.datetime.fromtimestamp(x["datetime"]).date().isoformat() for x in j) if isinstance(j, list) else []
                o.update(rows=len(dts), earliest=dts[0] if dts else None)
        ev["probes"].append(o)
    # burst: find the per-minute limit
    codes, first_429, t0 = [], None, time.time()
    for i in range(70):
        rr = http("GET", f"{base}/quote", params={"symbol": "AAPL", **tok}, retries=0)
        codes.append(rr.status_code)
        if rr.status_code == 429:
            first_429 = {"call_index": i + 1, "headers": rate_headers(rr)}
            break
    ev["burst_quote"] = {"calls_made": len(codes), "seconds": round(time.time() - t0, 2),
                         "status_counts": {str(c): codes.count(c) for c in set(codes)}, "first_429": first_429}
    return Result("T-7", "finnhub", "PASS", "Probe complete. Compare statuses with the vendor premium flags in spec 4.1.", ev)


# ------------------------------------------------------------------ T-8 FMP
@register("T-8", "FMP: which endpoints answer on the free key, history depth", needs=("FMP_API_KEY",))
def t08(ctx) -> Result:
    key = {"apikey": env("FMP_API_KEY")}
    base = "https://financialmodelingprep.com"
    # Candidate paths: current and legacy forms. These are probe candidates, not verified paths.
    cands = [
        ("earnings calendar (stable)", f"{base}/stable/earnings-calendar", {"from": "2026-10-01", "to": "2026-11-30"}),
        ("earnings calendar (legacy v3)", f"{base}/api/v3/earning_calendar", {"from": "2026-10-01", "to": "2026-11-30"}),
        ("EOD prices (stable)", f"{base}/stable/historical-price-eod/full", {"symbol": "AAPL", "from": "2016-01-04", "to": "2026-11-01"}),
        ("income statement quarterly (stable)", f"{base}/stable/income-statement", {"symbol": "AAPL", "period": "quarter", "limit": 40}),
        ("profile (stable)", f"{base}/stable/profile", {"symbol": "AAPL"}),
    ]
    ev: dict = {"probes": []}
    for name, url, p in cands:
        o, r = _probe(name, url, params={**p, **key})
        if r.status_code == 200:
            j = r.json()
            rows = j if isinstance(j, list) else j.get("historical", [])
            o["rows"] = len(rows)
            dates = sorted(str(x.get("date")) for x in rows if isinstance(x, dict) and x.get("date"))
            if dates:
                o["earliest"], o["latest"] = dates[0], dates[-1]
        ev["probes"].append(o)
    ev["note"] = ("To learn the daily-limit reset window (rolling 30-day vs 24-hour), re-run on two consecutive days "
                  "and read the 429 behaviour; this harness does not burn the daily quota.")
    return Result("T-8", "fmp", "PASS", "Probe complete. A 402/403 status marks a plan restriction.", ev)


# ------------------------------------------------------------------ T-9 Tiingo / EODHD / Marketaux
@register("T-9", "Tiingo IEX/EOD/news, EODHD free limits, Marketaux free articles per request",
          needs=())
def t09(ctx) -> Result:
    ev: dict = {"probes": []}
    ran = 0
    if env("TIINGO_TOKEN"):
        ran += 1
        h = {"Content-Type": "application/json", "Authorization": f"Token {env('TIINGO_TOKEN')}"}
        for name, url, p in [
            ("tiingo IEX 5min", "https://api.tiingo.com/iex/AAPL/prices", {"startDate": "2024-04-01", "resampleFreq": "5min", "columns": "open,high,low,close,volume"}),
            ("tiingo EOD 2016", "https://api.tiingo.com/tiingo/daily/AAPL/prices", {"startDate": "2016-01-04", "endDate": "2016-01-08"}),
            ("tiingo news", "https://api.tiingo.com/tiingo/news", {"tickers": "aapl", "limit": 5}),
        ]:
            o, _ = _probe(name, url, params=p, headers=h)
            ev["probes"].append(o)
    if env("EODHD_TOKEN"):
        ran += 1
        tok = {"api_token": env("EODHD_TOKEN"), "fmt": "json"}
        for name, url, p in [
            ("eodhd EOD 2016", "https://eodhd.com/api/eod/AAPL.US", {"from": "2016-01-04", "to": "2016-01-08"}),
            ("eodhd EOD last 30d", "https://eodhd.com/api/eod/AAPL.US", {"from": str(dt.date.today() - dt.timedelta(days=30))}),
            ("eodhd intraday 5m", "https://eodhd.com/api/intraday/AAPL.US", {"interval": "5m"}),
            ("eodhd fundamentals", "https://eodhd.com/api/fundamentals/AAPL.US", {}),
        ]:
            o, _ = _probe(name, url, params={**p, **tok})
            ev["probes"].append(o)
    if env("MARKETAUX_TOKEN"):
        ran += 1
        o, r = _probe("marketaux news AAPL", "https://api.marketaux.com/v1/news/all",
                      params={"symbols": "AAPL", "filter_entities": "true", "limit": 50, "api_token": env("MARKETAUX_TOKEN")})
        if r.status_code == 200:
            j = r.json()
            o["meta"] = j.get("meta")
            o["articles_returned"] = len(j.get("data", []))
            ents = [e for a in j.get("data", []) for e in a.get("entities", [])]
            o["entity_fields"] = sorted(ents[0].keys()) if ents else None
        ev["probes"].append(o)
    if not ran:
        return Result("T-9", "tiingo/eodhd/marketaux", "SKIP", "Set at least one of TIINGO_TOKEN, EODHD_TOKEN, MARKETAUX_TOKEN.", {})
    ev["manual_part"] = "Commercial/display terms for EODHD and Marketaux are covered by T-14 (written answers)."
    return Result("T-9", "tiingo/eodhd/marketaux", "PASS", "Probe complete. Statuses show which plan features the free keys include.", ev)
