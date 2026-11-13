import hashlib
from datetime import UTC, datetime
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit


def canonical_url(url):
    p = urlsplit(url)
    query = urlencode([(k, v) for k, v in parse_qsl(p.query) if not k.lower().startswith("utm_")])
    return urlunsplit((p.scheme.lower(), p.netloc.lower(), p.path.rstrip("/"), query, ""))


def article(provider, row):
    url = canonical_url(row["url"])
    ts = row["published_at"]
    return dict(
        natural_key=hashlib.sha256(url.encode()).hexdigest(),
        url=url,
        headline=row["headline"],
        summary=row.get("summary", ""),
        publisher=row.get("publisher", ""),
        provider=provider,
        vendor_article_id=str(row["id"]),
        published_at=ts,
        event_time=ts,
        available_at=row.get("available_at", datetime.now(UTC).isoformat()),
        available_at_quality="VENDOR_VERSION_TIME" if row.get("available_at") else "OBSERVED",
        language=row.get("language", "en"),
        related_symbols=sorted(set(row.get("related_symbols", []))),
        entities=row.get("entities", []),
    )


class AlpacaNews:
    id = "alpaca"

    def __init__(self, transport):
        self.transport = transport

    def news(self, symbol, start, end):
        params = dict(
            symbols=symbol,
            start=start.isoformat(),
            end=end.isoformat(),
            limit=50,
            include_content="false",
        )
        rows = []
        seen = set()
        while True:
            body = self.transport(
                self.id, "GET", "https://data.alpaca.markets/v1beta1/news", params=params
            )
            for raw in body.get("news", []):
                rows.append(
                    article(
                        self.id,
                        dict(
                            id=raw["id"],
                            url=raw["url"],
                            headline=raw["headline"],
                            summary=raw.get("summary", ""),
                            publisher=raw.get("source", ""),
                            published_at=raw["created_at"],
                            available_at=raw.get("updated_at", raw["created_at"]),
                            related_symbols=raw.get("symbols", []),
                        ),
                    )
                )
            token = body.get("next_page_token")
            if not token:
                return rows
            if token in seen:
                raise ValueError("repeated news token")
            seen.add(token)
            params["page_token"] = token


class Finnhub:
    id = "finnhub"

    def __init__(self, transport):
        self.transport = transport

    def earnings(self, symbol, start, end):
        now = datetime.now(UTC).isoformat()
        history = self.transport(
            self.id, "GET", "https://finnhub.io/api/v1/stock/earnings", params={"symbol": symbol}
        )
        schedule = self.transport(
            self.id,
            "GET",
            "https://finnhub.io/api/v1/calendar/earnings",
            params={
                "symbol": symbol,
                "from": start.date().isoformat(),
                "to": end.date().isoformat(),
            },
        )
        output = []
        for row in history:
            output.append(
                dict(
                    row,
                    natural_key="actual:" + row["period"],
                    event_time=row["period"] + "T00:00:00+00:00",
                    available_at=now,
                    provider=self.id,
                    estimate_asof=now,
                    estimates="LATEST_ONLY",
                    basis="NON_GAAP",
                )
            )
        for row in schedule.get("earningsCalendar", []):
            output.append(
                dict(
                    row,
                    natural_key="schedule:" + row["date"],
                    event_time=row["date"] + "T00:00:00+00:00",
                    available_at=now,
                    provider=self.id,
                    estimate_asof=now,
                    estimates="LATEST_ONLY",
                    basis="NON_GAAP",
                )
            )
        return output

    def news(self, symbol, start, end):
        payload = self.transport(
            self.id,
            "GET",
            "https://finnhub.io/api/v1/company-news",
            params={
                "symbol": symbol,
                "from": start.date().isoformat(),
                "to": end.date().isoformat(),
            },
        )
        return [
            article(
                self.id,
                dict(
                    id=r["id"],
                    url=r["url"],
                    headline=r["headline"],
                    summary=r.get("summary", ""),
                    publisher=r.get("source", ""),
                    published_at=datetime.fromtimestamp(r["datetime"], UTC).isoformat(),
                    related_symbols=[
                        v.strip() for v in r.get("related", "").split(",") if v.strip()
                    ],
                ),
            )
            for r in payload
        ]


class Marketaux:
    id = "marketaux"

    def __init__(self, transport):
        self.transport = transport

    def fetch(self, symbol, start, end):
        # Deliberately bounded to one free-plan page; history/completeness not measured.
        body = self.transport(
            self.id,
            "GET",
            "https://api.marketaux.com/v1/news/all",
            params={
                "symbols": symbol,
                "limit": 3,
                "published_after": start.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S"),
                "published_before": end.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S"),
            },
        )
        news = []
        scores = []
        for r in body.get("data", []):
            row = article(
                self.id,
                dict(
                    id=r["uuid"],
                    url=r["url"],
                    headline=r["title"],
                    summary=r.get("description", ""),
                    publisher=r.get("source", ""),
                    published_at=r["published_at"],
                    language=r.get("language", "en"),
                    related_symbols=[e["symbol"] for e in r.get("entities", []) if e.get("symbol")],
                    entities=[
                        {k: e.get(k) for k in ("symbol", "name", "industry", "match_score")}
                        for e in r.get("entities", [])
                        if e.get("symbol")
                    ],
                ),
            )
            news.append(row)
            for entity in r.get("entities", []):
                if entity.get("symbol") != symbol or entity.get("sentiment_score") is None:
                    continue
                score = float(entity["sentiment_score"])
                if not -1 <= score <= 1:
                    raise ValueError("sentiment out of bounds")
                scores.append(
                    dict(
                        natural_key=row["natural_key"],
                        article_id=row["natural_key"],
                        scorer_id="marketaux",
                        scorer_version="vendor-unspecified",
                        score=score,
                        provider=self.id,
                        event_time=row["published_at"],
                        available_at=datetime.now(UTC).isoformat(),
                        available_at_quality="OBSERVED",
                        computed_at=datetime.now(UTC).isoformat(),
                    )
                )
        return news, scores
