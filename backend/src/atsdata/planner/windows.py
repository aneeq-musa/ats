from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from atsdata.domain.models import TimeRange


def parse_time(value: str | datetime, timezone: str) -> datetime:
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if value.tzinfo is None:
        value = value.replace(tzinfo=ZoneInfo(timezone))
    return value.astimezone(UTC)


def canonical_timeframe(timeframe: str):
    return "1d" if timeframe in ("1d", "1w", "1M") else "1m"


def trading_windows(
    calendar, start: datetime, end: datetime, timeframe: str, listing_date: date | None = None
):
    if listing_date:
        start = max(
            start,
            datetime.combine(listing_date, time.min, ZoneInfo("America/New_York")).astimezone(UTC),
        )
    if start >= end:
        return []
    intraday = timeframe != '1d' and hasattr(calendar, 'intraday_sessions')
    sessions = (calendar.intraday_sessions if intraday else calendar.sessions)(
        start.astimezone(ZoneInfo("America/New_York")).date(),
        end.astimezone(ZoneInfo("America/New_York")).date() + (timedelta(days=1) if intraday else timedelta()),
    )
    output = []
    for s in sessions:
        if timeframe == "1d":
            if start <= s.start < end:
                output.append(TimeRange(start=s.start, end=s.end))
        elif max(s.start, start) < min(s.end, end):
            output.append(TimeRange(start=max(s.start, start), end=min(s.end, end)))
    return output


def monthly_chunks(start: datetime, end: datetime):
    while start < end:
        month = (start.replace(day=28) + timedelta(days=4)).replace(
            day=1, hour=0, minute=0, second=0, microsecond=0
        )
        stop = min(month, end)
        yield TimeRange(start=start, end=stop)
        start = stop
