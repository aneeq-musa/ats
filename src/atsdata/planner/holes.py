from datetime import timedelta

from atsdata.domain.models import TimeRange


def minute_holes(calendar, window, rows):
    present = {b.ts for b in rows}
    expected = []
    for session in calendar.sessions(window.start.date(), window.end.date()):
        cursor = max(window.start, session.start)
        if cursor.second or cursor.microsecond:
            cursor = cursor.replace(second=0, microsecond=0) + timedelta(minutes=1)
        stop = min(window.end, session.end)
        while cursor < stop:
            if cursor not in present:
                expected.append(cursor)
            cursor += timedelta(minutes=1)
    holes: list[TimeRange] = []
    for ts in expected:
        if holes and holes[-1].end == ts:
            holes[-1].end = ts + timedelta(minutes=1)
        else:
            holes.append(TimeRange(start=ts, end=ts + timedelta(minutes=1)))
    return holes
