"""T-10: SEC EDGAR. SPCX in the ticker file; point-in-time algorithm on AAPL.

Rules from the SEC fair-access page (spec section 4.3): declared User-Agent with contact info,
max 10 requests/second. This test makes 4 requests with a pause between them.
Set SEC_USER_AGENT to "<company or project name> <contact email>" before running.
"""
from __future__ import annotations

import collections
import time

from common import Result, env, http, register, snippet

AAPL_CIK10 = "0000320193"


def _get(url: str, ua: str):
    time.sleep(0.5)  # well under the 10 req/s limit
    return http("GET", url, headers={"User-Agent": ua, "Accept-Encoding": "gzip, deflate"})


@register("T-10", "SEC: SPCX in ticker file; point-in-time facts via earliest filed + accession join",
          needs=("SEC_USER_AGENT",))
def run(ctx) -> Result:
    ua = env("SEC_USER_AGENT")
    ev: dict = {}
    problems: list[str] = []

    r = _get("https://www.sec.gov/files/company_tickers_exchange.json", ua)
    ev["tickers_status"] = r.status_code
    if r.status_code != 200:
        ev["tickers_body"] = snippet(r)
        return Result("T-10", "sec", "FAIL", "ticker file not retrievable (throttled? check SEC_USER_AGENT)", ev)
    j = r.json()
    fields = j.get("fields")
    rows = j["data"]
    ev["tickers_fields"] = fields
    ev["tickers_rows"] = len(rows)
    by_ticker = {row[2]: row for row in rows}
    ev["AAPL"] = by_ticker.get("AAPL")
    ev["SPCX"] = by_ticker.get("SPCX")
    ev["exchanges_seen"] = dict(collections.Counter(row[3] for row in rows).most_common(10))

    concept = _get(f"https://data.sec.gov/api/xbrl/companyconcept/CIK{AAPL_CIK10}/us-gaap/Revenues.json", ua)
    subs = _get(f"https://data.sec.gov/submissions/CIK{AAPL_CIK10}.json", ua)
    ev["concept_status"], ev["submissions_status"] = concept.status_code, subs.status_code
    if concept.status_code != 200 or subs.status_code != 200:
        return Result("T-10", "sec", "FAIL", "XBRL or submissions endpoint failed", ev)

    facts = concept.json()["units"]["USD"]
    recent = subs.json()["filings"]["recent"]
    accept = dict(zip(recent["accessionNumber"], recent["acceptanceDateTime"]))
    ev["fact_fields"] = sorted(facts[0].keys())
    ev["filed_example"] = facts[0].get("filed")
    ev["filed_has_time_component"] = "T" in str(facts[0].get("filed", ""))

    # point-in-time rule: for each (period start, end) use the EARLIEST filed fact; later ones are restatements
    groups: dict[tuple, list[dict]] = collections.defaultdict(list)
    for f in facts:
        if f.get("form") in ("10-K", "10-Q") and f.get("start") and f.get("end"):
            groups[(f["start"], f["end"])].append(f)
    pit = []
    restated = 0
    for key, fs in groups.items():
        fs.sort(key=lambda f: f["filed"])
        first = fs[0]
        if len({f["val"] for f in fs}) > 1:
            restated += 1
        pit.append({"period": key, "val": first["val"], "form": first["form"], "filed": first["filed"],
                    "accn": first["accn"], "acceptanceDateTime": accept.get(first["accn"])})
    joined = sum(1 for p in pit if p["acceptanceDateTime"])
    ev["pit_periods"] = len(pit)
    ev["pit_periods_with_acceptance_time_in_recent_list"] = joined
    ev["periods_with_conflicting_values_across_filings"] = restated
    ev["pit_sample_latest_5"] = sorted(pit, key=lambda p: p["filed"])[-5:]
    ev["note_on_unjoined"] = ("Older filings live in the extra files under filings.files; "
                              "the production client must follow those links to join them.")
    if not pit:
        problems.append("no 10-K/10-Q periods built")
    if joined == 0:
        problems.append("no accession could be joined to an acceptance time")
    if problems:
        return Result("T-10", "sec", "FAIL", "; ".join(problems), ev)
    status = "PASS" if ev["SPCX"] else "WARN"
    summary = "PIT algorithm works on AAPL." + ("" if ev["SPCX"] else " SPCX is NOT in the SEC ticker file yet: check again later and record the date.")
    return Result("T-10", "sec", status, summary, ev)
