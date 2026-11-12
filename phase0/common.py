"""Shared helpers for the Phase 0 verification harness.

Rules this harness follows:
* Keys come from environment variables only (never from code, never printed).
* Nothing here asserts a vendor fact. Each test records what the vendor actually returned.
* Results are written to phase0/results/ with all secrets redacted.
"""
from __future__ import annotations

import dataclasses
import json
import os
import re
import time
from typing import Any, Callable

import requests

REGISTRY: dict[str, tuple[str, tuple[str, ...], Callable]] = {}

# env var names that hold secrets (values are redacted from every saved result)
SECRET_ENV = (
    "ALPACA_KEY_ID", "ALPACA_SECRET_KEY", "MASSIVE_API_KEY", "DATABENTO_API_KEY",
    "FINNHUB_API_KEY", "FMP_API_KEY", "TIINGO_TOKEN", "EODHD_TOKEN", "MARKETAUX_TOKEN",
)
SECRET_PARAMS = {"apikey", "api_key", "apiKey", "token", "api_token"}


@dataclasses.dataclass
class Result:
    test_id: str
    title: str
    status: str  # PASS | WARN | FAIL | SKIP | MANUAL | ERROR
    summary: str = ""
    evidence: dict[str, Any] = dataclasses.field(default_factory=dict)


def register(test_id: str, title: str, needs: tuple[str, ...] = ()):
    """Register a test. `needs` lists env vars that must be set, otherwise the test is skipped."""
    def deco(fn: Callable):
        REGISTRY[test_id] = (title, needs, fn)
        return fn
    return deco


def env(name: str) -> str | None:
    v = os.environ.get(name)
    return v if v else None


def redact(obj: Any) -> Any:
    """Return a JSON-safe copy of obj with secret values removed."""
    text = json.dumps(obj, default=str)
    for name in SECRET_ENV:
        v = env(name)
        if v:
            text = text.replace(v, "***REDACTED***")
    return json.loads(text)


def rate_headers(resp: requests.Response) -> dict[str, str]:
    """Only rate-limit related headers (what we need to learn limits)."""
    return {k: v for k, v in resp.headers.items()
            if "ratelimit" in k.lower() or "rate-limit" in k.lower() or k.lower() == "retry-after"}


def http(method: str, url: str, *, headers: dict | None = None, params: dict | None = None,
         timeout: int = 60, retries: int = 3) -> requests.Response:
    """HTTP with polite 429 handling. Attaches .p0_retries and .p0_elapsed to the response."""
    attempt = 0
    t0 = time.time()
    while True:
        resp = requests.request(method, url, headers=headers, params=params, timeout=timeout)
        if resp.status_code == 429 and attempt < retries:
            wait = float(resp.headers.get("Retry-After", 2 ** attempt))
            time.sleep(min(wait, 30))
            attempt += 1
            continue
        resp.p0_retries = attempt  # type: ignore[attr-defined]
        resp.p0_elapsed = time.time() - t0  # type: ignore[attr-defined]
        return resp


def safe_params(params: dict | None) -> dict | None:
    if not params:
        return params
    return {k: ("***" if k in SECRET_PARAMS else v) for k, v in params.items()}


def snippet(resp: requests.Response, n: int = 300) -> str:
    return re.sub(r"\s+", " ", resp.text[:n])


# ----------------------------- Alpaca helpers (used by several tests) -----------------------------

ALPACA_DATA = "https://data.alpaca.markets"


def alpaca_headers() -> dict[str, str]:
    return {"APCA-API-KEY-ID": env("ALPACA_KEY_ID") or "", "APCA-API-SECRET-KEY": env("ALPACA_SECRET_KEY") or ""}


def alpaca_bars(symbol: str, timeframe: str, start: str, end: str, *, feed: str = "sip",
                adjustment: str = "raw", max_pages: int = 2000) -> dict[str, Any]:
    """Fetch bars with pagination. Returns rows plus what happened (never raises on HTTP errors)."""
    url = f"{ALPACA_DATA}/v2/stocks/bars"
    params: dict[str, Any] = dict(symbols=symbol, timeframe=timeframe, start=start, end=end,
                                  feed=feed, adjustment=adjustment, limit=10000, sort="asc")
    rows: list[dict] = []
    pages = 0
    retries = 0
    t0 = time.time()
    while pages < max_pages:
        resp = http("GET", url, headers=alpaca_headers(), params=params)
        retries += getattr(resp, "p0_retries", 0)
        pages += 1
        if resp.status_code != 200:
            return dict(ok=False, status=resp.status_code, body=snippet(resp), rows=rows, pages=pages,
                        retries=retries, seconds=time.time() - t0)
        j = resp.json()
        rows.extend((j.get("bars") or {}).get(symbol, []))
        token = j.get("next_page_token")
        if not token:
            break
        params["page_token"] = token
    return dict(ok=True, status=200, rows=rows, pages=pages, retries=retries, seconds=time.time() - t0)
