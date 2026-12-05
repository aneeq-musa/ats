#!/usr/bin/env python3
"""Phase 0 verification runner.

    python run.py --list
    python run.py                 # run every test whose env vars are set; skip the rest
    python run.py --tests T-11,T-1

Keys are read ONLY from environment variables (or a local phase0/.env file, never committed).
Results go to phase0/results/<timestamp>.json and .md with secrets redacted.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import traceback
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))

from common import REGISTRY, Result, env, redact  # noqa: E402

# import test modules so they register themselves
import t01_alpaca, t05_vendors, t10_sec, t11_calendar, t12_parquet, t13_ws, t14_manual  # noqa: E402,F401


def load_dotenv(path: Path) -> None:
    import os
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def sort_key(tid: str) -> int:
    return int(tid.split("-")[1])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--tests", help="comma separated, e.g. T-11,T-1")
    args = ap.parse_args()
    load_dotenv(HERE / ".env")

    if args.list:
        for tid in sorted(REGISTRY, key=sort_key):
            title, needs, _ = REGISTRY[tid]
            print(f"{tid:5} {title}   needs: {', '.join(needs) or 'nothing'}")
        return 0

    wanted = sorted(args.tests.split(","), key=sort_key) if args.tests else sorted(REGISTRY, key=sort_key)
    results: list[Result] = []
    for tid in wanted:
        if tid not in REGISTRY:
            print(f"unknown test {tid}")
            return 2
        title, needs, fn = REGISTRY[tid]
        missing = [n for n in needs if not env(n)]
        if missing:
            res = Result(tid, title, "SKIP", f"missing env: {', '.join(missing)}")
        else:
            print(f"running {tid} ...", flush=True)
            try:
                res = fn({})
            except Exception as e:  # keep going; record the failure
                res = Result(tid, title, "ERROR", f"{type(e).__name__}: {e}",
                             {"traceback": traceback.format_exc()[-1500:]})
        res.title = title
        results.append(res)
        print(f"{tid:5} {res.status:7} {res.summary[:110]}")

    out = HERE / "results"
    out.mkdir(exist_ok=True)
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    data = redact([r.__dict__ for r in results])
    (out / f"{stamp}.json").write_text(json.dumps(data, indent=2, default=str))
    md = [f"# Phase 0 results {stamp}\n", "| Test | Status | Summary |", "|---|---|---|"]
    md += [f"| {r['test_id']} {r['title']} | {r['status']} | {r['summary']} |" for r in data]
    md.append("\nFull evidence is in the JSON file next to this report.")
    (out / f"{stamp}.md").write_text("\n".join(md))
    print(f"\nwritten: results/{stamp}.json and .md")
    return 1 if any(r.status in ("FAIL", "ERROR") for r in results) else 0


if __name__ == "__main__":
    sys.exit(main())
