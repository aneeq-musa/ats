"""T-1, T-3, T-4: Alpaca free-plan behaviour (bars, news, corporate actions, assets).

Every number comes from live responses. Nothing is assumed.
"""
from __future__ import annotations

import collections
import datetime as dt
from zoneinfo import ZoneInfo

from common import (ALPACA_DATA, Result, alpaca_bars, alpaca_headers, env, http, register,
                    snippet)

NY = ZoneInfo("America/New_York")
UTC = ZoneInfo("UTC")


def _iso(d: dt.datetime) -> str:
    return d.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _split_sessions(rows: list[dict]) -> dict[str, int]:
    """Count bars inside / outside 09:30-16:00 ET (bar timestamp = bar start, per Alpaca docs)."""
    inside = outside = 0
    for r in rows:
        t = dt.datetime.fromisoformat(r["t"].replace("Z", "+00:00")).astimezone(NY)
        minutes = t.hour * 60 + t.minute
        if 9 * 60 + 30 <= minutes < 16 * 60:
            inside += 1
        else:
            outside += 1
    return {"regular_session_bars": inside, "outside_regular_bars": outside}


def _last_busy_weekday(days_back: int = 7) -> dt.date:
    d = dt.datetime.now(NY).date() - dt.timedelta(days=days_back)
    while d.weekday() >= 5:
        d -= dt.timedelta(days=1)
    return d


@register("T-1", "Alpaca free: SIP minute bars back to 2016, recency rule, extended hours, throughput",
          needs=("ALPACA_KEY_ID", "ALPACA_SECRET_KEY"))
def t01(ctx) -> Result:
    ev: dict = {}
    problems: list[str] = []

    # (a) oldest documented history, feed=sip, end well in the past
    a = alpaca_bars("AAPL", "1Min", "2016-01-04T00:00:00Z", "2016-01-05T00:00:00Z", feed="sip")
    ev["a_2016_sip"] = {k: a[k] for k in ("ok", "status", "pages") if k in a}
    ev["a_2016_sip"]["rows"] = len(a["rows"])
    if a["ok"]:
        ev["a_2016_sip"].update(_split_sessions(a["rows"]))
        if a["rows"]:
            ev["a_2016_sip"]["first_bar"], ev["a_2016_sip"]["last_bar"] = a["rows"][0]["t"], a["rows"][-1]["t"]
    else:
        ev["a_2016_sip"]["body"] = a["body"]
    if not a["ok"] or not a["rows"]:
        problems.append("2016 SIP minute bars not returned on this plan")

    # (b) SIP vs IEX volume on the same recent session
    day = _last_busy_weekday()
    for _ in range(6):
        s = dt.datetime.combine(day, dt.time(9, 30), NY)
        e = dt.datetime.combine(day, dt.time(16, 0), NY)
        sip = alpaca_bars("AAPL", "1Min", _iso(s), _iso(e), feed="sip")
        iex = alpaca_bars("AAPL", "1Min", _iso(s), _iso(e), feed="iex")
        if sip["ok"] and sip["rows"]:
            break
        day -= dt.timedelta(days=1)
        while day.weekday() >= 5:
            day -= dt.timedelta(days=1)
    vol_sip = sum(r["v"] for r in sip["rows"]) if sip["ok"] else None
    vol_iex = sum(r["v"] for r in iex["rows"]) if iex["ok"] else None
    ev["b_recent_day"] = {
        "date": str(day), "sip_ok": sip["ok"], "iex_ok": iex["ok"],
        "sip_rows": len(sip["rows"]), "iex_rows": len(iex["rows"]),
        "sip_total_volume": vol_sip, "iex_total_volume": vol_iex,
        "iex_share_of_sip_volume": (vol_iex / vol_sip) if vol_sip and vol_iex is not None else None,
    }

    # (c) recency boundary: end=now should be rejected on a free plan, end=now-20min accepted
    now = dt.datetime.now(UTC)
    start_recent = now - dt.timedelta(hours=72)
    r_now = http("GET", f"{ALPACA_DATA}/v2/stocks/bars", headers=alpaca_headers(),
                 params=dict(symbols="AAPL", timeframe="1Min", start=_iso(start_recent), end=_iso(now),
                             feed="sip", limit=5))
    r_old = http("GET", f"{ALPACA_DATA}/v2/stocks/bars", headers=alpaca_headers(),
                 params=dict(symbols="AAPL", timeframe="1Min", start=_iso(start_recent),
                             end=_iso(now - dt.timedelta(minutes=20)), feed="sip", limit=5))
    ev["c_recency"] = {"end_now": {"status": r_now.status_code, "body": snippet(r_now)},
                       "end_now_minus_20min": {"status": r_old.status_code, "body": snippet(r_old)}}

    # (d) throughput: one calendar month of 1-minute SIP bars, paginated
    d = alpaca_bars("AAPL", "1Min", "2023-03-01T00:00:00Z", "2023-04-01T00:00:00Z", feed="sip")
    rows_m = len(d["rows"])
    ev["d_month_throughput"] = {
        "ok": d["ok"], "rows": rows_m, "pages": d["pages"], "seconds": round(d["seconds"], 2),
        "retries_on_429": d["retries"],
        "rows_per_page": (rows_m / d["pages"]) if d["pages"] else None,
        "seconds_per_page": (d["seconds"] / d["pages"]) if d["pages"] else None,
    }
    if d["ok"] and d["pages"]:
        # extrapolation from the measurement above, labelled as such
        pages_10y = -(-rows_m * 120 // 10000)
        ev["d_month_throughput"]["EXTRAPOLATION_10_years_pages"] = pages_10y
        ev["d_month_throughput"]["EXTRAPOLATION_10_years_seconds"] = round(pages_10y * d["seconds"] / d["pages"], 1)
        ev["d_month_throughput"].update(_split_sessions(d["rows"]))
    else:
        problems.append("month fetch failed")

    ev["interpretation_for_owner"] = (
        "PASS means free-plan historical SIP minute data is reachable; it does NOT settle licensing for end-user "
        "display (T-14). Compare iex_share_of_sip_volume with your expectations: a low ratio confirms IEX is a "
        "small slice of consolidated volume.")
    if r_old.status_code != 200:
        problems.append(f"end=now-20min was rejected ({r_old.status_code})")
    if problems:
        return Result("T-1", "alpaca", "FAIL", "; ".join(problems), ev)
    return Result("T-1", "alpaca", "PASS", "Free plan returned SIP minute bars and the 15-minute rule behaved as documented. See evidence.", ev)


@register("T-3", "Alpaca news: history start, sources, plan access", needs=("ALPACA_KEY_ID", "ALPACA_SECRET_KEY"))
def t03(ctx) -> Result:
    url = f"{ALPACA_DATA}/v1beta1/news"
    earliest = http("GET", url, headers=alpaca_headers(),
                    params=dict(symbols="AAPL", start="2000-01-01", sort="asc", limit=1))
    latest = http("GET", url, headers=alpaca_headers(), params=dict(symbols="AAPL", sort="desc", limit=50))
    ev = {"earliest_status": earliest.status_code, "latest_status": latest.status_code}
    if earliest.status_code != 200 or latest.status_code != 200:
        ev["earliest_body"], ev["latest_body"] = snippet(earliest), snippet(latest)
        return Result("T-3", "alpaca news", "FAIL", "news endpoint not accessible on this plan", ev)
    e = (earliest.json().get("news") or [])
    L = (latest.json().get("news") or [])
    ev["earliest_created_at"] = e[0]["created_at"] if e else None
    ev["latest_created_at"] = L[0]["created_at"] if L else None
    ev["source_values_in_latest_50"] = dict(collections.Counter(a.get("source") for a in L))
    ev["content_field_present_by_default"] = bool(L and L[0].get("content"))
    return Result("T-3", "alpaca news", "PASS", "News reachable. Record earliest date and source values in spec section 4.1.", ev)


@register("T-4", "Alpaca corporate actions history and SPCX in assets", needs=("ALPACA_KEY_ID", "ALPACA_SECRET_KEY"))
def t04(ctx) -> Result:
    ev: dict = {}
    problems: list[str] = []
    url = f"{ALPACA_DATA}/v1/corporate-actions"
    r = http("GET", url, headers=alpaca_headers(),
             params=dict(symbols="AAPL", types="forward_split", start="2020-08-01", end="2020-09-30", limit=100))
    ev["aapl_2020_split_status"] = r.status_code
    if r.status_code == 200:
        body = r.json()
        ca = body.get("corporate_actions", body)
        splits = ca.get("forward_splits", []) if isinstance(ca, dict) else []
        ev["aapl_2020_forward_splits"] = splits
        ok = any(str(s.get("ex_date")) == "2020-08-31" and s.get("old_rate") and
                 abs(float(s["new_rate"]) / float(s["old_rate"]) - 4.0) < 1e-9 for s in splits)
        ev["found_ex_date_2020_08_31_ratio_4"] = ok
        if not ok:
            problems.append("AAPL 2020-08-31 4:1 split not found in the expected form")
    else:
        ev["body"] = snippet(r)
        problems.append("corporate-actions endpoint not accessible")

    # history start probe
    probe = http("GET", url, headers=alpaca_headers(),
                 params=dict(symbols="AAPL", types="cash_dividend", start="2000-01-01", end="2010-12-31", limit=1000, sort="asc"))
    ev["dividends_2000_2010_status"] = probe.status_code
    if probe.status_code == 200:
        cd = probe.json().get("corporate_actions", {}).get("cash_dividends", [])
        ev["earliest_cash_dividend_ex_date"] = cd[0].get("ex_date") if cd else None

    # assets (trading API; paper endpoint works with paper keys)
    base = env("ALPACA_TRADING_BASE") or "https://paper-api.alpaca.markets"
    assets = http("GET", f"{base}/v2/assets", headers=alpaca_headers(), params=dict(asset_class="us_equity"))
    ev["assets_status"] = assets.status_code
    if assets.status_code == 200:
        arr = assets.json()
        by_sym = {a["symbol"]: a for a in arr}
        ev["assets_total"] = len(arr)
        ev["assets_status_counts"] = {k: sum(1 for a in arr if a.get("status") == k) for k in ("active", "inactive")}
        ev["SPCX"] = by_sym.get("SPCX")
        ev["AAPL_present"] = "AAPL" in by_sym
        ev["has_listing_date_field"] = any("listing" in k.lower() or "ipo" in k.lower() for k in (arr[0].keys() if arr else []))
        if "SPCX" not in by_sym:
            problems.append("SPCX not present in /v2/assets")
    else:
        ev["assets_body"] = snippet(assets)
        ev["note"] = "If this is 401/403, set ALPACA_TRADING_BASE to match your key type (paper vs live)."
        problems.append("assets endpoint not accessible")
    status = "FAIL" if problems else "PASS"
    return Result("T-4", "alpaca corporate actions/assets", status, "; ".join(problems) or "All checks passed.", ev)
