from datetime import UTC, datetime

import requests

from atsdata.domain.models import MalformedResponse, ProviderUnavailable, Unauthorized


class ReferenceHTTP:
    """No retry or logging of credential-bearing requests."""

    def __init__(self, user_agent: str, alpaca_key: str, alpaca_secret: str, figi_key: str = ""):
        self.user_agent = user_agent
        self.alpaca_headers = {"APCA-API-KEY-ID": alpaca_key, "APCA-API-SECRET-KEY": alpaca_secret}
        self.figi_key = figi_key

    @staticmethod
    def json(response):
        if response.status_code in (401, 403):
            raise Unauthorized()
        if response.status_code != 200:
            raise ProviderUnavailable()
        try:
            return response.json()
        except ValueError:
            raise MalformedResponse() from None

    def listings(self):
        if not self.user_agent or "@" not in self.user_agent:
            raise ValueError("SEC_USER_AGENT must identify project and contact email")
        return self.json(
            requests.get(
                "https://www.sec.gov/files/company_tickers_exchange.json",
                headers={"User-Agent": self.user_agent},
                timeout=30,
            )
        )

    def asset(self, symbol: str):
        return self.json(
            requests.get(
                f"https://paper-api.alpaca.markets/v2/assets/{symbol}",
                headers=self.alpaca_headers,
                timeout=30,
            )
        )

    def figi(self, symbol: str):
        headers = {"X-OPENFIGI-APIKEY": self.figi_key} if self.figi_key else {}
        return self.json(
            requests.post(
                "https://api.openfigi.com/v3/mapping",
                headers=headers,
                json=[{"idType": "TICKER", "idValue": symbol, "exchCode": "US"}],
                timeout=30,
            )
        )

    def observed_at(self):
        return datetime.now(UTC)
