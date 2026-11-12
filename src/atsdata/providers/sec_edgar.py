from datetime import UTC, datetime, time
from zoneinfo import ZoneInfo


class Edgar:
    id = "sec_edgar"

    def __init__(self, transport, concepts):
        self.transport = transport
        self.concepts = concepts

    def submissions(self, cik):
        root = self.transport(
            self.id, "GET", f"https://data.sec.gov/submissions/CIK{int(cik):010d}.json"
        )
        recent = root["filings"]["recent"]
        rows = self.filing_rows(recent)
        for old in root["filings"]["files"]:
            payload = self.transport(
                self.id, "GET", "https://data.sec.gov/submissions/" + old["name"]
            )
            rows.extend(self.filing_rows(payload))
        return rows

    @staticmethod
    def filing_rows(arrays):
        return [
            {key: values[i] for key, values in arrays.items() if isinstance(values, list)}
            for i in range(len(arrays.get("accessionNumber", [])))
        ]

    def fundamentals(self, cik):
        filings = self.submissions(cik)
        acceptance = {
            f["accessionNumber"]: f["acceptanceDateTime"]
            for f in filings
            if f.get("acceptanceDateTime")
        }
        payload = self.transport(
            self.id, "GET", f"https://data.sec.gov/api/xbrl/companyfacts/CIK{int(cik):010d}.json"
        )
        mapping = {tag: concept for concept, tags in self.concepts.items() for tag in tags}
        facts = []
        unjoined = []
        raw_unmapped = []
        for tag, entry in payload["facts"].get("us-gaap", {}).items():
            if tag not in mapping:
                raw_unmapped.append({"tag": tag, "units": entry.get("units", {})})
                continue
            for unit, rows in entry.get("units", {}).items():
                for r in rows:
                    if r.get("form") not in ("10-K", "10-Q", "10-K/A", "10-Q/A"):
                        continue
                    available = acceptance.get(r["accn"])
                    if not available:
                        unjoined.append(r)
                        continue
                    key = "|".join(
                        [
                            mapping[tag],
                            unit,
                            r.get("start", ""),
                            r["end"],
                            r.get("form", "").replace("/A", ""),
                        ]
                    )
                    facts.append(
                        dict(
                            concept=mapping[tag],
                            value=r["val"],
                            unit=unit,
                            period_start=r.get("start"),
                            period_end=r["end"],
                            fiscal_year=r.get("fy"),
                            fiscal_period=r.get("fp"),
                            form=r["form"],
                            accession=r["accn"],
                            taxonomy_tag=tag,
                            event_time=r["end"] + "T00:00:00+00:00",
                            available_at=available,
                            available_at_quality="SEC_ACCEPTANCE",
                            provider=self.id,
                            natural_key=key,
                        )
                    )
        # Persist all releases in knowledge-time order so subsequent filings are retained revisions.
        facts.sort(key=lambda r: (r["available_at"], r["accession"]))
        return facts, filings, unjoined, raw_unmapped

    def earnings(self, filings):
        output = []
        for f in filings:
            if (
                f.get("form") == "8-K"
                and "2.02" in f.get("items", "").split(",")
                and f.get("acceptanceDateTime")
            ):
                ts = f["acceptanceDateTime"]
                output.append(
                    dict(
                        natural_key=f["accessionNumber"],
                        accession=f["accessionNumber"],
                        actual_reported_at=ts,
                        timestamp_origin="SEC_ACCEPTANCE_UPPER_BOUND",
                        report_timing="UNKNOWN",
                        event_time=ts,
                        available_at=ts,
                        provider=self.id,
                    )
                )
        return output

    def delistings(self, cik, filings):
        import re
        from html.parser import HTMLParser

        class Text(HTMLParser):
            def __init__(self):
                super().__init__()
                self.parts = []

            def handle_data(self, data):
                self.parts.append(data)

        rows = []
        unparsed = []
        for filing in filings:
            if filing.get("form") != "8-K" or "3.01" not in filing.get("items", "").split(","):
                continue
            url = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{filing['accessionNumber'].replace('-', '')}/{filing['primaryDocument']}"
            html = self.transport(self.id, "GET", url, response_format="text")
            parser = Text()
            parser.feed(html)
            text = " ".join(" ".join(parser.parts).split())
            match = re.search(
                r"suspended at the opening of business on ([A-Za-z]+ \d{1,2}, \d{4})", text, re.I
            )
            if not match:
                unparsed.append({"accession": filing["accessionNumber"], "url": url})
                continue
            day = datetime.strptime(match.group(1), "%B %d, %Y").date()
            rows.append(
                {
                    "natural_key": filing["accessionNumber"] + ":suspension",
                    "action_type": "DELISTING",
                    "ex_date": day.isoformat(),
                    "instrument_status": "SUSPENDED",
                    "provider": self.id,
                    "source_ref": url,
                    "accession": filing["accessionNumber"],
                    "available_at": filing["acceptanceDateTime"],
                    "event_time": datetime.combine(
                        day,
                        time(9, 30),
                        ZoneInfo("America/New_York"),
                    )
                    .astimezone(UTC)
                    .isoformat(),
                    "available_at_quality": "SEC_ACCEPTANCE",
                }
            )
        return rows, unparsed
