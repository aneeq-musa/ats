from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid")
    cursor: str | None = None


class InstrumentRequest(Request):
    instrument: str = Field(
        description="Required instrument ticker or name, for example AAPL. Always supply this argument."
    )
    as_of: str | None = None


class CurrentInstrumentRequest(Request):
    instrument: str = Field(
        description="Required instrument ticker or name, for example AAPL. Always supply this argument."
    )


class ResolveRequest(Request):
    query: str
    as_of: str | None = None
    limit: int = Field(default=20, ge=1, le=20)


class BarsRequest(InstrumentRequest):
    export_format: Literal["parquet", "json"] = "parquet"
    timeframe: Literal["1m", "5m", "15m", "30m", "1h", "4h", "1d", "1w", "1M"]
    start: str
    end: str
    timezone: str = "America/New_York"
    adjustment: Literal["RAW", "SPLIT", "SPLIT_DIVIDEND"] = "RAW"
    feed: Literal["SIP", "IEX", "MULTI_VENUE_PARTIAL", "UNKNOWN"] = "SIP"
    provider: str | None = Field(default=None, description="Explicit bar provider; never silently replaced when specified.")
    max_wait_ms: int = Field(default=2000, ge=0, le=30000)
    include_when_issued: bool = False
    min_quality: str | None = None
    fill: Literal["ffill"] | None = None


class WindowRequest(InstrumentRequest):
    start: str | None = None
    end: str | None = None


class TicksRequest(InstrumentRequest):
    kind: Literal["trades", "quotes"]
    start: str
    end: str
    timezone: str = "America/New_York"
    limit: int = Field(default=1000, ge=1, le=5000)
    page_token: str | None = None


class NewsRequest(WindowRequest):
    limit: int = Field(default=50, ge=1, le=100)
    min_relevance: float = Field(
        default=0.0,
        ge=0,
        le=1,
        description="Minimum metadata relevance rank, 0-1; not sentiment or probability. Headline company mention 0.95 (name) / 0.90 (ticker), vendor-confirmed brand prefix 0.85, summary mention 0.60, verified sector context 0.40.",
    )
    scope: Literal["company", "context", "all"] = Field(
        default="company",
        description="company: direct headline stories; context: summary mentions and verified sector peers; all: both. Unverified associations are excluded.",
    )


class FundamentalsRequest(InstrumentRequest):
    concepts: list[str] | None = None
    period: Literal["annual", "quarterly"] | None = None


class SentimentRequest(WindowRequest):
    scorer: Literal["marketaux"] = "marketaux"
    granularity: str | None = None


class SnapshotRequest(CurrentInstrumentRequest):
    min_relevance: float = Field(
        default=0.0,
        ge=0,
        le=1,
        description="Minimum news relevance rank for both news and news_context sections.",
    )
    bars_days: int = Field(default=365, ge=1, le=3650)


class HydrateRequest(CurrentInstrumentRequest):
    depth: Literal["minimal", "standard", "deep"] = "standard"
    include: list[str] | None = None
    live: bool = False


class StatusRequest(Request):
    instrument: str | None = None
    dataset: str | None = None


class JobRequest(Request):
    job_id: int = Field(ge=1)


class SubscribeRequest(Request):
    lease_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{32}$")
    instruments: list[str] = Field(min_length=1, max_length=31)
    channels: list[Literal["trades", "quotes", "bars_1m"]] = Field(default=["trades"])


OPERATIONS: dict[str, type[BaseModel]] = {
    "resolve_instrument": ResolveRequest,
    "get_reference": InstrumentRequest,
    "get_bars": BarsRequest,
    "get_ticks": TicksRequest,
    "get_quote": CurrentInstrumentRequest,
    "get_fundamentals": FundamentalsRequest,
    "get_earnings": WindowRequest,
    "get_news": NewsRequest,
    "get_sentiment": SentimentRequest,
    "get_corporate_actions": WindowRequest,
    "get_overview": CurrentInstrumentRequest,
    "get_snapshot": SnapshotRequest,
    "hydrate": HydrateRequest,
    "data_status": StatusRequest,
    "job_status": JobRequest,
    "subscribe": SubscribeRequest,
}
INSTRUCTIONS = 'Always pass instrument when asking about a ticker (for example {"instrument":"AAPL"}); data_status without instrument only lists global providers. Use data_status first for unfamiliar instruments. Never invent coverage. Pass as_of for historical simulations. State every provider, feed, quality grade, freshness and warning in your answer; warnings are binding. get_snapshot has separate news (direct company headlines) and news_context (related mentions / verified sector peers); display them separately and do not call sector peers competitors without evidence. min_relevance is a 0-1 metadata rank, not sentiment or probability.'


def function_schemas():
    return [
        {
            "type": "function",
            "function": {
                "name": name,
                "description": f"{name}. {INSTRUCTIONS}",
                "parameters": model.model_json_schema(),
            },
        }
        for name, model in OPERATIONS.items()
    ]
