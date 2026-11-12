from datetime import date

import exchange_calendars as xcals

from atsdata.domain.models import TimeRange


class ExchangeCalendar:
    def __init__(self, code: str = "XNYS"):
        self.calendar = xcals.get_calendar(code, start="1990-01-01", end="2035-12-31")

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
