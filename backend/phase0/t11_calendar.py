"""T-11: exchange_calendars XNYS and XNAS must match the NYSE 2026 holidays and early closes.

Expected values are copied from the NYSE hours-and-calendars page read on 2026-11-12
(spec section 4.5). No network access is needed.
"""
from __future__ import annotations

import datetime as dt

from common import Result, register

EXPECTED_HOLIDAYS_2026 = {
    "2026-01-01", "2026-01-19", "2026-02-16", "2026-04-03", "2026-05-25",
    "2026-06-19", "2026-07-03", "2026-09-07", "2026-11-26", "2026-12-25",
}
EXPECTED_EARLY_CLOSES_2026 = {"2026-11-27", "2026-12-24"}  # 1:00 p.m. ET


@register("T-11", "exchange_calendars matches NYSE 2026 holidays and early closes")
def run(ctx) -> Result:
    import exchange_calendars as xcals
    import pandas as pd

    evidence: dict = {"library_version": xcals.__version__}
    problems: list[str] = []
    for code in ("XNYS", "XNAS"):
        try:
            cal = xcals.get_calendar(code)
        except Exception as e:  # calendar missing is itself a finding
            problems.append(f"{code}: cannot load calendar ({e})")
            evidence[code] = {"loaded": False}
            continue
        start, end = pd.Timestamp("2026-01-01"), pd.Timestamp("2026-12-31")
        sessions = cal.sessions_in_range(start, end)
        session_dates = {d.strftime("%Y-%m-%d") for d in sessions}
        weekdays = {d.strftime("%Y-%m-%d") for d in pd.date_range(start, end, freq="B")}
        holidays = weekdays - session_dates
        early = {d.strftime("%Y-%m-%d") for d in cal.early_closes if start <= d <= end}

        # session length checks (minutes in the regular session)
        def minutes(day: str) -> int:
            o = cal.session_open(day)
            c = cal.session_close(day)
            return int((c - o).total_seconds() // 60)

        normal_day, early_day = "2026-03-02", "2026-11-27"
        evidence[code] = {
            "loaded": True,
            "session_count_2026": len(session_dates),
            "holidays_found": sorted(holidays),
            "early_closes_found": sorted(early),
            "minutes_normal_day": minutes(normal_day) if normal_day in session_dates else None,
            "minutes_early_day": minutes(early_day) if early_day in session_dates else None,
        }
        if holidays != EXPECTED_HOLIDAYS_2026:
            problems.append(f"{code}: holiday mismatch. missing={sorted(EXPECTED_HOLIDAYS_2026 - holidays)} "
                            f"unexpected={sorted(holidays - EXPECTED_HOLIDAYS_2026)}")
        if early != EXPECTED_EARLY_CLOSES_2026:
            problems.append(f"{code}: early-close mismatch. found={sorted(early)} expected={sorted(EXPECTED_EARLY_CLOSES_2026)}")
        if evidence[code]["minutes_normal_day"] != 390:
            problems.append(f"{code}: normal session is {evidence[code]['minutes_normal_day']} minutes, expected 390")
        if evidence[code]["minutes_early_day"] != 210:
            problems.append(f"{code}: early session is {evidence[code]['minutes_early_day']} minutes, expected 210 (09:30-13:00)")

    if problems:
        return Result("T-11", "calendar", "FAIL", "; ".join(problems), evidence)
    return Result("T-11", "calendar", "PASS",
                  "XNYS and XNAS match the NYSE 2026 holidays, early closes and session lengths.", evidence)
