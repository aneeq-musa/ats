from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import exchange_calendars as xcals

from atsdata.domain.models import TimeRange


class ExchangeCalendar:
    def __init__(self, code: str = "XNYS"):
        self.code = code
        self.calendar = xcals.get_calendar(code, start="1990-01-01", end="2035-12-31")

    def for_exchange(self, exchange: str):
        # Explicit aliases use the library's calendars; never guess unknown venues.
        supported = {'XNAS': 'XNAS', 'XNYS': 'XNYS', 'ARCX': 'ARCX',
                     'XASE': 'XASE', 'BATS': 'BATS', 'CMES': 'CMES', 'CME': 'CMES'}
        if exchange not in supported:
            raise ValueError(f'CALENDAR_UNAVAILABLE:{exchange or "UNKNOWN"}')
        return ExchangeCalendar(supported[exchange])

    def bounds(self, day: date) -> TimeRange | None:
        if not self.calendar.is_session(str(day)):
            return None
        return TimeRange(
            start=self.calendar.session_open(str(day)).to_pydatetime(),
            end=self.calendar.session_close(str(day)).to_pydatetime(),
        )

    def sessions(self, start: date, end: date) -> list[TimeRange]:
        return [
            TimeRange(
                start=self.calendar.session_open(d).to_pydatetime(),
                end=self.calendar.session_close(d).to_pydatetime(),
            )
            for d in self.calendar.sessions_in_range(str(start), str(end))
        ]

    def intraday_sessions(self, start: date, end: date) -> list[TimeRange]:
        """SIP eligible session windows, indexed by exchange trading date."""
        if self.code not in {'XNAS', 'XNYS', 'ARCX', 'XASE', 'BATS'}:
            raise ValueError(f'EXTENDED_CALENDAR_UNAVAILABLE:{self.code}')
        zone = ZoneInfo('America/New_York')
        cutover = date(2026, 12, 7)
        windows = []
        for core in self.sessions(start, end):
            day = core.start.astimezone(zone).date()
            def at(d, hour):
                return datetime.combine(d, time(hour), zone)
            if day >= cutover:
                prior = day - timedelta(days=1)
                windows.append(TimeRange(start=at(prior, 21), end=at(day, 4)))
            windows.append(TimeRange(start=at(day, 4), end=core.start))
            windows.append(core)
            early_close = core.end.astimezone(zone).time() < time(16)
            windows.append(TimeRange(start=core.end, end=at(day, 17 if early_close else 20)))
        return windows
