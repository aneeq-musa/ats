"""T-13: Alpaca WebSocket probe (run during US market hours for meaningful message counts).

Records, without assuming the answers:
  * what the server says when you subscribe to 31 symbols on a free plan (limit is documented as 30)
  * what happens on a second simultaneous connection (connection limit per account is not documented)
  * whether a reconnect works immediately
The message protocol (auth/subscribe JSON actions) is the one Alpaca documents for its streams; if the
server rejects it, the raw reply is saved as evidence.
"""
from __future__ import annotations

import asyncio
import json
import time

from common import Result, env, register

URL = "wss://stream.data.alpaca.markets/v2/iex"
SYMBOLS = ("AAPL MSFT NVDA AMZN GOOGL META TSLA AVGO JPM V UNH XOM WMT MA PG JNJ HD COST ABBV BAC KO NFLX CRM "
           "AMD PEP ADBE TMO LIN MCD CSCO ACN").split()  # 31 symbols


async def _connect(ws_mod, label: str, ev: dict):
    ws = await ws_mod.connect(URL, open_timeout=15)
    ev[f"{label}_welcome"] = json.loads(await asyncio.wait_for(ws.recv(), 10))
    await ws.send(json.dumps({"action": "auth", "key": env("ALPACA_KEY_ID"), "secret": env("ALPACA_SECRET_KEY")}))
    ev[f"{label}_auth_reply"] = json.loads(await asyncio.wait_for(ws.recv(), 10))
    return ws


async def _main() -> dict:
    import websockets
    ev: dict = {"symbols_requested": len(SYMBOLS)}
    ws1 = await _connect(websockets, "conn1", ev)
    await ws1.send(json.dumps({"action": "subscribe", "trades": SYMBOLS}))
    ev["subscribe_31_reply"] = json.loads(await asyncio.wait_for(ws1.recv(), 10))

    # second simultaneous connection: judged by the AUTH reply, not by the TCP welcome
    try:
        ws2 = await _connect(websockets, "conn2", ev)
        await ws2.close()
        ok = any(m.get("msg") == "authenticated" for m in ev["conn2_auth_reply"])
        ev["second_connection"] = "authenticated" if ok else f"auth rejected: {ev['conn2_auth_reply']}"
    except Exception as e:
        ev["second_connection"] = f"rejected or errored: {str(e)[:200]}"

    # subscribe to exactly 30 symbols (trades), then see whether quotes on the same 30 count against the limit
    await ws1.send(json.dumps({"action": "subscribe", "trades": SYMBOLS[:30]}))
    ev["subscribe_30_trades_reply"] = json.loads(await asyncio.wait_for(ws1.recv(), 10))
    await ws1.send(json.dumps({"action": "subscribe", "quotes": SYMBOLS[:30]}))
    ev["subscribe_30_quotes_reply"] = json.loads(await asyncio.wait_for(ws1.recv(), 10))

    # listen 30 seconds; record counts per type, a few raw samples, and receive lag vs the message timestamp
    import datetime as dt
    counts: dict[str, int] = {}
    samples: list = []
    lags: list = []
    t_end = time.time() + 30
    while time.time() < t_end:
        try:
            msgs = json.loads(await asyncio.wait_for(ws1.recv(), 5))
        except asyncio.TimeoutError:
            continue
        now = dt.datetime.now(dt.timezone.utc)
        for m in msgs:
            counts[m.get("T", "?")] = counts.get(m.get("T", "?"), 0) + 1
            if len(samples) < 6 and m.get("T") in ("t", "q"):
                samples.append(m)
            if m.get("T") in ("t", "q") and m.get("t"):
                try:
                    ts = dt.datetime.fromisoformat(m["t"].replace("Z", "+00:00"))
                    lags.append((now - ts).total_seconds() * 1000)
                except ValueError:
                    pass
    ev["message_counts_30s"] = counts
    ev["raw_samples"] = samples
    if lags:
        lags.sort()
        ev["receive_lag_ms"] = {"n": len(lags), "p50": round(lags[len(lags) // 2]), "max": round(lags[-1]),
                                "note": "includes local clock skew; not exchange-to-client latency"}
    await ws1.close()

    # immediate reconnect
    t0 = time.time()
    try:
        ws3 = await _connect(websockets, "reconnect", ev)
        ev["reconnect_seconds"] = round(time.time() - t0, 2)
        await ws3.close()
    except Exception as e:
        ev["reconnect"] = f"failed: {str(e)[:200]}"
    return ev


@register("T-13", "Alpaca WebSocket: 31-symbol behaviour, second connection, reconnect",
          needs=("ALPACA_KEY_ID", "ALPACA_SECRET_KEY"))
def run(ctx) -> Result:
    try:
        import websockets  # noqa: F401
    except ImportError:
        return Result("T-13", "ws", "SKIP", "pip install websockets", {})
    ev = asyncio.run(_main())
    return Result("T-13", "ws", "PASS",
                  "Probe complete. Read subscribe_31_reply and second_connection; run again during market hours if message counts are zero.", ev)
