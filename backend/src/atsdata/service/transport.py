"""Composition boundary: retries/control live above vendor adapters."""

import os
import random
import time
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime

import requests

from atsdata.domain.models import MalformedResponse, ProviderUnavailable, RateLimited, Unauthorized


def retry_delay(value, fallback):
    """Accept standard numeric and HTTP-date Retry-After values."""
    try:
        return max(0.0, float(value))
    except (TypeError, ValueError):
        try:
            when = parsedate_to_datetime(value)
            if when.tzinfo is None:
                when = when.replace(tzinfo=UTC)
            return max(0.0, (when - datetime.now(UTC)).total_seconds())
        except (TypeError, ValueError, OverflowError):
            return float(fallback)


class Transport:
    def __init__(self, control, priority=1):
        self.control = control
        self.priority = priority
        self.calls = 0

    def __call__(self, provider, method, url, *, params=None, json=None, response_format="json"):
        headers = {}
        params = dict(params or {})
        if provider == "alpaca":
            headers = {
                "APCA-API-KEY-ID": os.environ.get("ALPACA_KEY_ID", ""),
                "APCA-API-SECRET-KEY": os.environ.get("ALPACA_SECRET_KEY", ""),
            }
        elif provider == "sec_edgar":
            ua = os.environ.get("SEC_USER_AGENT", "")
            if "@" not in ua:
                raise ValueError("SEC_USER_AGENT requires project and contact email")
            headers = {"User-Agent": ua}
        elif provider == "openfigi" and os.environ.get("OPENFIGI_API_KEY"):
            headers = {"X-OPENFIGI-APIKEY": os.environ["OPENFIGI_API_KEY"]}
        elif provider == "finnhub":
            params["token"] = os.environ.get("FINNHUB_API_KEY", "")
        elif provider == "fmp":
            params["apikey"] = os.environ.get("FMP_API_KEY", "")
        elif provider == "marketaux":
            params["api_token"] = os.environ.get("MARKETAUX_TOKEN", "")
        elif provider == "tiingo":
            headers = {"Authorization": "Token " + os.environ.get("TIINGO_TOKEN", "")}
        for attempt in range(3):
            self.control.reserve(provider, self.priority)
            self.calls += 1
            try:
                response = requests.request(
                    method, url, headers=headers, params=params, json=json, timeout=20
                )
            except requests.RequestException:
                self.control.failure(provider)
                if attempt == 2:
                    raise ProviderUnavailable() from None
                time.sleep(2**attempt + random.random())
                continue
            self.control.observed(provider, len(response.content), response.headers)
            if response.status_code == 404:
                from atsdata.domain.models import SymbolNotCovered

                raise SymbolNotCovered()
            if response.status_code in (401, 403):
                raise Unauthorized()
            if response.status_code == 429:
                delay = retry_delay(response.headers.get("Retry-After"), 2**attempt)
                self.control.failure(provider, delay)
                if attempt == 2:
                    raise RateLimited(delay)
                time.sleep(min(delay, 30))
                continue
            if response.status_code >= 500:
                self.control.failure(provider)
                if attempt == 2:
                    raise ProviderUnavailable()
                time.sleep(2**attempt + random.random())
                continue
            if response.status_code != 200:
                raise MalformedResponse(f"HTTP_{response.status_code}")
            if response_format == "text":
                self.control.success(provider)
                return response.text
            try:
                body = response.json()
            except ValueError:
                raise MalformedResponse() from None
            self.control.success(provider)
            return body
        raise ProviderUnavailable()
