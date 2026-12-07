"""Canonical records. This package has no application or infrastructure dependencies."""

from datetime import UTC, date, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field, field_validator


class Feed(StrEnum):
    SIP = "SIP"
    IEX = "IEX"
    MULTI_VENUE_PARTIAL = "MULTI_VENUE_PARTIAL"
    UNKNOWN = "UNKNOWN"


class Instrument(BaseModel):
    instrument_id: str
    issuer_id: str
    ticker: str | None
    name: str
    instrument_type: str = "COMMON_STOCK"
    asset_class: str = "US_EQUITY"
    status: str = "ACTIVE"
    primary_exchange: str
    timezone: str = "America/New_York"
    listing_date: date | None = None
    regular_way_date: date | None = None
    private_valid_until: datetime | None = None
    private_available_at: datetime | None = None
    status_history: list[dict] = Field(default_factory=list)
    cik: str | None = None
    country: str | None = None
    currency: str | None = None
    tick_size: float | None = None
    tick_size_source: str | None = None
    sector: str | None = None
    industry: str | None = None
    taxonomy: str | None = None
    description: str | None = None
    website: str | None = None
    logo_url: str | None = None
    context_history: list[dict] = Field(default_factory=list)
    source: str
    source_ref: str | None = None
    reference_provenance: list[dict] = Field(default_factory=list)
    fetched_at: datetime


class Identifier(BaseModel):
    instrument_id: str
    id_type: str
    id_value: str
    valid_from: date | None = None
    valid_to: date | None = None
    source: str


class Bar(BaseModel):
    instrument_id: str
    timeframe: str
    ts: datetime
    session_date: date
    open: float
    high: float
    low: float
    close: float
    volume: int
    vwap: float | None = None
    trade_count: int | None = None
    session: str = "REGULAR"
    feed: Feed
    source: str
    source_kind: str = "HISTORICAL"
    volume_scope: str = "REGULAR"
    revision: int = 1
    ingested_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    available_at: datetime
    event_time: datetime
    flags: list[str] = Field(default_factory=list)
    is_partial: bool = False
    has_gaps: bool = False

    @field_validator("ts", "ingested_at", "available_at", "event_time")
    @classmethod
    def utc(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("timestamp must be timezone-aware")
        return value.astimezone(UTC)


class TimeRange(BaseModel):
    start: datetime
    end: datetime

    def model_post_init(self, context: Any) -> None:
        if self.start.tzinfo is None or self.end.tzinfo is None or self.end <= self.start:
            raise ValueError("positive timezone-aware half-open range required")


class CoverageKey(BaseModel):
    instrument_id: str
    dataset: str
    timeframe: str = ""
    adjustment: str = "RAW"
    feed: str = "UNKNOWN"
    provider_id: str = "alpaca"


class ProviderError(Exception):
    code = "PROVIDER_ERROR"


class RateLimited(ProviderError):
    code = "RATE_LIMITED"

    def __init__(self, retry_after: float = 1):
        self.retry_after = retry_after
        super().__init__(self.code)


class QuotaExhausted(ProviderError):
    code = "QUOTA_EXHAUSTED"


class HistoryNotAvailable(ProviderError):
    code = "HISTORY_NOT_AVAILABLE"


class SymbolNotCovered(ProviderError):
    code = "SYMBOL_NOT_COVERED"


class Unauthorized(ProviderError):
    code = "UNAUTHORIZED"


class LicenseViolation(ProviderError):
    code = "LICENSE_VIOLATION"


class ProviderUnavailable(ProviderError):
    code = "PROVIDER_UNAVAILABLE"


class MalformedResponse(ProviderError):
    code = "MALFORMED_RESPONSE"


class PartialResponse(ProviderError):
    code = "PARTIAL_RESPONSE"


class IncompleteChunk(PartialResponse):
    code = "INCOMPLETE_CHUNK"
