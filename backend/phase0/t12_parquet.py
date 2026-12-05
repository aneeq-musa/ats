"""T-12: Parquet layout benchmark with DuckDB, on REAL minute bars from Alpaca.

Measures (no thresholds are assumed; the owner sets the latency target):
  * bytes per row with zstd compression
  * row groups and file sizes per layout
  * p50/p95 latency of the golden queries for two layouts
  * how many rows a file needs to reach DuckDB's documented 100 MB lower guideline

Layout A: one file per (symbol, year).
Layout B: one base file per year sorted by (symbol, ts), row groups of 100,000 rows.

`--synthetic` (env P0_SYNTHETIC=1) only exercises the harness. Synthetic data compresses differently,
so its bytes-per-row figures are NOT valid evidence.
"""
from __future__ import annotations

import datetime as dt
import random
import shutil
import statistics
import time
from pathlib import Path

from common import Result, alpaca_bars, env, register

SYMBOLS = (env("P0_BENCH_SYMBOLS") or "AAPL,MSFT,SPY,TSLA,NVDA").split(",")
YEAR = int(env("P0_BENCH_YEAR") or 2023)
OUT = Path(__file__).parent / "results" / "t12_data"


def _load_real():
    rows = []
    for sym in SYMBOLS:
        res = alpaca_bars(sym, "1Min", f"{YEAR}-01-01T00:00:00Z", f"{YEAR + 1}-01-01T00:00:00Z", feed="sip")
        if not res["ok"]:
            raise RuntimeError(f"{sym}: {res.get('status')} {res.get('body')}")
        for r in res["rows"]:
            rows.append((sym, r["t"], r["o"], r["h"], r["l"], r["c"], r["v"], r.get("n"), r.get("vw")))
    return rows


def _load_synthetic():
    rnd = random.Random(1)
    rows = []
    for sym in SYMBOLS:
        px = 100.0
        t = dt.datetime(YEAR, 1, 3, 14, 30, tzinfo=dt.timezone.utc)
        for _ in range(100_000):
            px *= 1 + rnd.gauss(0, 0.0005)
            rows.append((sym, t.strftime("%Y-%m-%dT%H:%M:%SZ"), px, px * 1.001, px * 0.999, px, rnd.randint(100, 50000), rnd.randint(1, 500), px))
            t += dt.timedelta(minutes=1)
    return rows


def _table(rows):
    import pyarrow as pa
    cols = list(zip(*rows))
    return pa.table({
        "symbol": pa.array(cols[0], pa.string()),
        "ts": pa.array([dt.datetime.fromisoformat(x.replace("Z", "+00:00")) for x in cols[1]], pa.timestamp("us", "UTC")),
        "open": pa.array(cols[2], pa.float64()), "high": pa.array(cols[3], pa.float64()),
        "low": pa.array(cols[4], pa.float64()), "close": pa.array(cols[5], pa.float64()),
        "volume": pa.array(cols[6], pa.int64()), "trade_count": pa.array(cols[7], pa.int32()),
        "vwap": pa.array(cols[8], pa.float64()),
    })


def _time(con, sql, repeats=20):
    samples = []
    for _ in range(repeats):
        t = time.perf_counter()
        con.execute(sql).fetchall()
        samples.append((time.perf_counter() - t) * 1000)
    samples.sort()
    return {"p50_ms": round(statistics.median(samples), 2), "p95_ms": round(samples[int(0.95 * (len(samples) - 1))], 2)}


@register("T-12", "Parquet layout benchmark (DuckDB) on real minute bars", needs=())
def run(ctx) -> Result:
    import duckdb
    import pyarrow.compute as pc
    import pyarrow.parquet as pq

    synthetic = env("P0_SYNTHETIC") == "1"
    if not synthetic and not (env("ALPACA_KEY_ID") and env("ALPACA_SECRET_KEY")):
        return Result("T-12", "parquet", "SKIP", "Needs ALPACA_KEY_ID/ALPACA_SECRET_KEY for real data (or P0_SYNTHETIC=1 to test the harness only).", {})
    rows = _load_synthetic() if synthetic else _load_real()
    tbl = _table(rows)
    shutil.rmtree(OUT, ignore_errors=True)
    (OUT / "A").mkdir(parents=True)
    (OUT / "B").mkdir(parents=True)

    # Layout A
    for sym in SYMBOLS:
        sub = tbl.filter(pc.equal(tbl["symbol"].cast("string"), sym))
        pq.write_table(sub, OUT / "A" / f"{sym}_{YEAR}.parquet", compression="zstd", row_group_size=100_000)
    # Layout B
    srt = tbl.sort_by([("symbol", "ascending"), ("ts", "ascending")])
    pq.write_table(srt, OUT / "B" / f"base_{YEAR}.parquet", compression="zstd", row_group_size=100_000)

    def describe(folder):
        files = sorted((OUT / folder).glob("*.parquet"))
        total = sum(f.stat().st_size for f in files)
        groups = sum(pq.ParquetFile(f).num_row_groups for f in files)
        return {"files": len(files), "total_bytes": total, "row_groups": groups,
                "bytes_per_row": round(total / tbl.num_rows, 2),
                "rows_needed_for_100MB_file": int(100e6 / (total / tbl.num_rows))}

    ev: dict = {"synthetic": synthetic, "symbols": SYMBOLS, "year": YEAR, "total_rows": tbl.num_rows,
                "layout_A": describe("A"), "layout_B": describe("B")}
    if synthetic:
        ev["WARNING"] = "synthetic data: sizes are not valid evidence"

    sym, day = SYMBOLS[0], f"{YEAR}-06-15"
    queries = {
        "Q1 one symbol, 21-minute window": (f"WHERE symbol='{sym}' AND ts >= TIMESTAMPTZ '{day} 13:31:00+00' AND ts < TIMESTAMPTZ '{day} 13:52:00+00'"),
        "Q2 one symbol, one month": (f"WHERE symbol='{sym}' AND ts >= TIMESTAMPTZ '{YEAR}-03-01 00:00:00+00' AND ts < TIMESTAMPTZ '{YEAR}-04-01 00:00:00+00'"),
        "Q3 one symbol, full year": f"WHERE symbol='{sym}'",
        "Q4 all symbols, one day": f"WHERE ts >= TIMESTAMPTZ '{day} 00:00:00+00' AND ts < TIMESTAMPTZ '{day} 23:59:59+00'",
    }
    con = duckdb.connect()
    lat: dict = {}
    for qname, where in queries.items():
        lat[qname] = {}
        for layout, src in (("A", f"read_parquet('{OUT}/A/*.parquet')"), ("B", f"read_parquet('{OUT}/B/*.parquet')")):
            lat[qname][layout] = _time(con, f"SELECT count(*), min(low), max(high), sum(volume) FROM {src} {where}")
    ev["latency"] = lat
    ev["interpretation_for_owner"] = (
        "Pick the layout and set the latency target. If bytes-per-row shows that a year of a few symbols is far below "
        "100 MB (rows_needed_for_100MB_file), DuckDB's file-size guideline cannot be met by small files, which supports "
        "compaction (spec layout B) at production scale. Do not extrapolate latency beyond the measured scale.")
    return Result("T-12", "parquet", "WARN" if synthetic else "PASS",
                  "Harness check only (synthetic data)." if synthetic else "Benchmark complete. Record numbers in spec section 7.", ev)
