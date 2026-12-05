from datetime import date, datetime
from typing import Any, Protocol

from atsdata.domain.models import Bar, CoverageKey, Identifier, Instrument, TimeRange


class Calendar(Protocol):
    def sessions(self, start: date, end: date) -> list[TimeRange]: ...
    def bounds(self, day: date) -> TimeRange | None: ...


class ReferenceProvider(Protocol):
    id: str

    def listings(self) -> list[dict[str, Any]]: ...


class InstrumentRepository(Protocol):
    def save(self, instrument: Instrument, identifiers: list[Identifier]) -> None: ...
    def search(self, query: str, as_of: date | None = None) -> list[Instrument]: ...
    def news_peers(self) -> list[Instrument]: ...


class BarsProvider(Protocol):
    id: str
    feed: str

    def limits(self) -> dict[str, Any]: ...
    def fetch_bars(
        self, symbol: str, instrument_id: str, timeframe: str, start: datetime, end: datetime
    ) -> list[Bar]: ...


class CoverageLedger(Protocol):
    def missing(self, key: CoverageKey, start: datetime, end: datetime) -> list[TimeRange]: ...
    def summary(self, instrument_id: str) -> list[dict[str, Any]]: ...


class BarStore(Protocol):
    def read(
        self, key: CoverageKey, start: datetime, end: datetime, as_of: datetime | None = None
    ) -> list[Bar]: ...


class JobQueue(Protocol):
    def enqueue(self, kind: str, priority: int, dedupe_key: str, payload: dict) -> int: ...
    def claim(self, worker: str, priorities: list[int]) -> dict | None: ...


class NewsProvider(Protocol):
    id: str

    def news(self, symbol: str, start: datetime, end: datetime) -> list[dict]: ...


class SentimentProvider(Protocol):
    id: str

    def sentiment(self, symbol: str, start: datetime, end: datetime) -> list[dict]: ...
