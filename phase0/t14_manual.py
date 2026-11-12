"""T-14 (written licensing answers) and T-15 (accuracy bake-off) cannot be automated.
This module writes the templates once so the work is trackable. It never overwrites existing files.
"""
from __future__ import annotations

from pathlib import Path

from common import Result, register

ROOT = Path(__file__).resolve().parent.parent
LIC = ROOT / "docs" / "licensing" / "questions.md"
BAKE = Path(__file__).parent / "bakeoff" / "reference_set.csv"

LIC_TEXT = """# Vendor licensing questions (spec section 4.11, test T-14)

Send these in writing to each shortlisted vendor. Store the vendor's written reply next to this file as
`<vendor>-<date>.md` or PDF. Do not build user-facing features on a vendor until its answers are on file.

Vendors with terms NOT yet retrieved: Alpaca, Finnhub, FMP, Marketaux. Also read OpenFIGI's Terms of Service.

1. Is our plan individual/personal, internal, or commercial/display?
2. May data be displayed to our end users inside our product? May it be redistributed?
3. Are exchange fees passed through, and do professional vs non-professional users differ?
4. Do stored/cached and derived data (bars, indicators, sentiment scores) remain usable after the subscription ends?
5. Is sending the data to an AI model, or using it to train one, allowed?

| Vendor | Date asked | Answered | Plan the answer applies to | Display to end users | Cached/derived after cancel | AI use | File |
|---|---|---|---|---|---|---|---|
"""

BAKE_TEXT = """category,symbol,event_or_window,expected_fact,source_of_truth_url,status
split,AAPL,2020-08-31,first split-adjusted trading day; ratio 4:1; record date 2020-08-24,https://www.apple.com/newsroom/2020/07/apple-reports-third-quarter-results/,verified
new_listing,SPCX,2026-06-12,first trading day on Nasdaq; IPO price 135 USD; first-day close 161 USD,https://en.wikipedia.org/wiki/Initial_public_offering_of_SpaceX,verified-secondary
early_close,,2026-11-27,market closes 13:00 ET,https://www.nyse.com/markets/hours-calendars,verified
early_close,,2026-12-24,market closes 13:00 ET,https://www.nyse.com/markets/hours-calendars,verified
reverse_split,TODO,TODO,choose a real case and cite an issuer filing,TODO,todo
special_dividend,TODO,TODO,choose a real case and cite an issuer filing,TODO,todo
spin_off,TODO,TODO,choose a real case and cite an issuer filing,TODO,todo
ticker_change,TODO,TODO,choose a real case and cite an issuer filing,TODO,todo
delisting,TODO,TODO,choose a real case and cite an exchange notice,TODO,todo
halt,TODO,TODO,choose a real case and cite an exchange halt notice,TODO,todo
dst_week,,TODO,choose the week around a US daylight-saving change,TODO,todo
"""


def _write_once(path: Path, text: str) -> bool:
    if path.exists():
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return True


@register("T-14", "Written licensing answers (manual)")
def t14(ctx) -> Result:
    created = _write_once(LIC, LIC_TEXT)
    return Result("T-14", "licensing", "MANUAL", f"Fill in {LIC} (created={created}).", {"file": str(LIC)})


@register("T-15", "Accuracy bake-off reference set (manual + later automation)")
def t15(ctx) -> Result:
    created = _write_once(BAKE, BAKE_TEXT)
    return Result("T-15", "bakeoff", "MANUAL",
                  f"Complete the TODO rows in {BAKE} with real, cited events (created={created}). "
                  "Only the rows marked verified come from sources read in this project.",
                  {"file": str(BAKE)})
