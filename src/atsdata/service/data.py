"""The only public application façade. Infrastructure is injected at composition time."""

import hashlib
import json
from datetime import UTC, date, datetime, timedelta
from typing import Any

from atsdata.domain.calculations import adjust, aggregate, subtract
from atsdata.domain.models import CoverageKey, HistoryNotAvailable, TimeRange
from atsdata.planner.windows import canonical_timeframe, monthly_chunks, parse_time, trading_windows


class DataService:
    def __init__(
        self,
        resolver,
        calendar,
        ledger,
        store,
        queue,
        records,
        bars,
        actions,
        config,
        transport=None,
        enrich=None,
        singleflight=None,
    ):
        self.resolver = resolver
        self.calendar = calendar
        self.ledger = ledger
        self.store = store
        self.queue = queue
        self.records = records
        self.bars = bars
        self.actions = actions
        self.config = config
        self.transport = transport
        self.enrich = enrich
        self.singleflight = singleflight

    def instrument(self, query, as_of=None):
        result = self.resolver.resolve(
            query, as_of.date() if isinstance(as_of, datetime) else as_of
        )
        if result["status"] == "not_found" and self.enrich:
            self.enrich(query)
            result = self.resolver.resolve(
                query, as_of.date() if isinstance(as_of, datetime) else as_of
            )
        if result["status"] != "resolved":
            return None, result
        return result["instrument"], result

    def envelope(
        self,
        data,
        instrument=None,
        *,
        provenance=None,
        warnings=None,
        status="COMPLETE",
        request=None,
        missing=None,
        jobs=None,
    ):
        provenance = provenance or []
        calls = sum(p.get("served_from") == "VENDOR_NOW" for p in provenance)
        token = hashlib.sha256(
            json.dumps([data, provenance], sort_keys=True, default=str).encode()
        ).hexdigest()[:24]
        return {
            "data": data,
            "meta": {
                "instrument": instrument,
                "request": request or {},
                "served_from": {"store": 1.0 if not calls else 0.0, "vendor_calls": calls},
                "coverage": {
                    "status": status,
                    "available": [],
                    "missing": missing or [],
                    "job_ids": jobs or [],
                },
                "provenance": provenance,
                "freshness": {"volatile": False},
                "warnings": warnings or [],
                "page": {"next": None},
                "data_version": token,
                "timezone": "UTC",
            },
        }

    def provenance(
        self,
        provider,
        dataset,
        feed="UNKNOWN",
        fetched_at=None,
        served_from="STORE",
        quality="SINGLE_SOURCE",
        **extra,
    ):
        return dict(
            provider=provider,
            dataset=dataset,
            feed=feed,
            source_kind="HISTORICAL",
            fetched_at=fetched_at,
            served_from=served_from,
            quality_grade=quality,
            **extra,
        )

    def resolve_instrument(self, query, as_of=None, limit=20):
        _, result = self.instrument(
            query, parse_time(as_of, "UTC") if isinstance(as_of, str) else as_of
        )
        candidates = result["candidates"][:limit]
        p = [
            self.provenance(i["source"], "reference", fetched_at=i["fetched_at"])
            for i in candidates
        ]
        return self.envelope(
            result,
            result.get("instrument"),
            provenance=p,
            status="COMPLETE" if candidates else "UNAVAILABLE",
        )

    def get_reference(self, instrument, as_of=None, **kwargs):
        return self.resolve_instrument(instrument, as_of)

    def hydrate(self, instrument, depth="standard", include=None, live=False, **kwargs):
        i, result = self.instrument(instrument)
        if not i:
            return self.envelope(result, status="UNAVAILABLE")
        now = datetime.now(UTC) - timedelta(minutes=20)
        start = max(
            date(2016, 1, 4),
            date.fromisoformat(i["listing_date"]) if i.get("listing_date") else date(2016, 1, 4),
        )
        jobs = []
        for kind, priority in [("actions", 1), ("daily", 1)]:
            jobs.append(
                self.queue.enqueue(
                    kind,
                    priority,
                    f"{kind}:{i['instrument_id']}",
                    {
                        "instrument": i["instrument_id"],
                        "start": start.isoformat(),
                        "end": now.date().isoformat(),
                    },
                )
            )
        if depth != "minimal":
            for dataset in ("fundamentals", "earnings", "news", "sentiment"):
                if include and dataset not in include:
                    continue
                jobs.append(
                    self.queue.enqueue(
                        "content",
                        2,
                        f"content:{i['instrument_id']}:{dataset}",
                        {"instrument": i["instrument_id"], "dataset": dataset},
                    )
                )
            for chunk in reversed(
                list(monthly_chunks(parse_time(start.isoformat(), i["timezone"]), now))
            ):
                jobs.append(
                    self.queue.enqueue(
                        "bars",
                        2,
                        f"minute:{i['instrument_id']}:{chunk.start.isoformat()}",
                        {
                            "instrument": i["instrument_id"],
                            "timeframe": "1m",
                            "start": chunk.start.isoformat(),
                            "end": chunk.end.isoformat(),
                        },
                    )
                )
        return self.envelope({"status": "PENDING", "job_ids": jobs}, i, status="PENDING", jobs=jobs)

    def _fetch(self, i, key, window):
        def perform():
            # Recheck under shared single-flight lock after another caller might have filled it.
            if not self.ledger.missing(key, window.start, window.end):
                return
            provider = self.bars.for_feed(key.feed) if hasattr(self.bars, "for_feed") else self.bars
            rows = provider.fetch_bars(
                i["ticker"], i["instrument_id"], key.timeframe, window.start, window.end
            )
            for row in rows:
                if i.get("regular_way_date") and row.session_date < date.fromisoformat(
                    i["regular_way_date"]
                ):
                    row.flags.append("WHEN_ISSUED")
            volatile = (
                datetime.now(UTC) + timedelta(minutes=30)
                if window.end > datetime.now(UTC) - timedelta(days=2)
                else None
            )
            self.store.write(key, window, rows, provider.id, volatile_until=volatile)

        if self.singleflight:
            with self.singleflight("|".join(map(str, [key.model_dump(), window.model_dump()]))):
                perform()
        else:
            perform()

    def get_bars(
        self,
        instrument,
        timeframe,
        start,
        end,
        adjustment="RAW",
        as_of=None,
        timezone="America/New_York",
        feed="SIP",
        max_wait_ms=2000,
        include_when_issued=False,
        min_quality=None,
        fill=None,
        **kwargs,
    ):
        i, result = self.instrument(instrument)
        if not i:
            return self.envelope(result, status="UNAVAILABLE")
        a, b = parse_time(start, timezone), parse_time(end, timezone)
        if b <= a:
            raise ValueError("end must follow start")
        if fill is not None:
            raise ValueError("forward filling is not implemented; no rows have been filled")
        tf = canonical_timeframe(timeframe)
        key = CoverageKey(instrument_id=i["instrument_id"], dataset="bars", timeframe=tf, feed=feed)
        windows = trading_windows(
            self.calendar,
            a,
            b,
            tf,
            date.fromisoformat(i["listing_date"]) if i.get("listing_date") else None,
        )

        def missing_windows():
            summaries = self.ledger.summary(i["instrument_id"])
            covered = [
                TimeRange(start=s["start"], end=s["end"])
                for s in summaries
                if s["dataset"] == "bars"
                and s["timeframe"] == tf
                and s["feed"] == feed
                and s["status"] in ("COMPLETE", "EMPTY_CONFIRMED")
                and (not s["volatile_until"] or s["volatile_until"] > datetime.now(UTC))
            ]
            return [gap for w in windows for gap in subtract(w, covered)]

        missing = missing_windows()
        warnings = []
        jobs = []
        calls_before = self.transport.calls if self.transport else 0
        if feed not in ("SIP", "IEX") and feed != self.bars.feed and missing:
            warnings.append(
                {
                    "code": "FEED_UNAVAILABLE",
                    "message": f"Requested {feed}; configured provider supplies {self.bars.feed}. No substitution.",
                }
            )
        elif missing:
            # One bounded daily call; session-range intraday request bounded by month.
            span = TimeRange(start=missing[0].start, end=missing[-1].end)
            if max_wait_ms >= 30000 and (tf == "1d" or (span.end - span.start).days <= 31):
                try:
                    self._fetch(i, key, span)
                except HistoryNotAvailable:
                    warnings.append(
                        {
                            "code": "HISTORY_NOT_AVAILABLE",
                            "message": "Outside measured provider history or SIP delay boundary",
                        }
                    )
            else:
                for chunk in monthly_chunks(span.start, span.end):
                    jobs.append(
                        self.queue.enqueue(
                            "bars",
                            1,
                            f"bars:{key.model_dump_json()}:{chunk.model_dump_json()}",
                            {
                                "instrument": i["instrument_id"],
                                "timeframe": tf,
                                "start": chunk.start.isoformat(),
                                "end": chunk.end.isoformat(),
                                "feed": feed,
                            },
                        )
                    )
        missing = missing_windows()
        pit = parse_time(as_of, timezone) if as_of else None
        rows = self.store.read(key, a, b, pit)
        rows = [r for r in rows if include_when_issued or "WHEN_ISSUED" not in r.flags]
        if adjustment != "RAW":
            action_rows = [
                r["payload"] for r in self.records.read(i["instrument_id"], "corp_actions", pit)
            ]
            all_daily = self.store.read(
                key.model_copy(update={"timeframe": "1d"}), datetime(2016, 1, 4, tzinfo=UTC), b
            )
            previous = {}
            spun = {}
            for action in action_rows:
                ex = date.fromisoformat(action["ex_date"])
                prior = [r for r in all_daily if r.session_date < ex]
                if prior:
                    previous[ex] = prior[-1].close
                if action["action_type"] == "SPINOFF" and action.get("new_symbol"):
                    child, _ = self.instrument(action["new_symbol"])
                    if child:
                        child_rows = self.store.read(
                            key.model_copy(
                                update={"instrument_id": child["instrument_id"], "timeframe": "1d"}
                            ),
                            datetime(2016, 1, 4, tzinfo=UTC),
                            parse_time(ex.isoformat(), timezone),
                            pit,
                        )
                        if child_rows:
                            spun[ex] = child_rows[-1].close
            rows = adjust(rows, action_rows, adjustment, previous, spun)
        rows = aggregate(rows, timeframe, self.calendar.bounds)
        summaries = [
            s
            for s in self.ledger.summary(i["instrument_id"])
            if s["dataset"] == "bars"
            and s["timeframe"] == tf
            and s["feed"] == feed
            and s["start"] < b
            and s["end"] > a
        ]
        provenance = [
            self.provenance(
                s["provider_id"],
                "bars",
                feed,
                s["fetched_at"].isoformat(),
                "VENDOR_NOW"
                if s["fetched_at"] >= datetime.now(UTC) - timedelta(seconds=3)
                and self.transport
                and self.transport.calls > calls_before
                else "STORE",
                s["quality_grade"],
                range_or_count=[s["start"].isoformat(), s["end"].isoformat()],
                volume_scope="ALL_HOURS" if tf == "1d" else "REGULAR",
            )
            for s in summaries
        ]
        if min_quality and any(p["quality_grade"] != min_quality for p in provenance):
            warnings.append(
                {"code": "DATA_QUALITY", "message": f"Requested {min_quality} is not established"}
            )
            rows = []
        if feed == "IEX":
            warnings.append(
                {
                    "code": "IEX_ONLY_VOLUME",
                    "message": "Single exchange; volume is not consolidated",
                }
            )
        if missing:
            warnings.append(
                {
                    "code": "INCOMPLETE_COVERAGE",
                    "message": "Missing ranges are reported; no data was filled",
                }
            )
        out = self.envelope(
            [r.model_dump(mode="json") for r in rows],
            i,
            provenance=provenance,
            warnings=warnings,
            status="PENDING" if jobs else "PARTIAL" if missing else "COMPLETE",
            missing=[w.model_dump(mode="json") for w in missing],
            jobs=jobs,
            request={
                "start": a.isoformat(),
                "end": b.isoformat(),
                "timezone": timezone,
                "timeframe": timeframe,
                "adjustment": adjustment,
                "as_of": as_of,
                "adjustment_notes": "raw; split old/new; dividend 1-D/prior raw close; spin-off when-issued close",
            },
        )
        out["meta"]["served_from"]["vendor_calls"] = (
            (self.transport.calls - calls_before) if self.transport else 0
        )
        out["meta"]["coverage"]["available"] = [
            [s["start"].isoformat(), s["end"].isoformat()] for s in summaries
        ]
        return out

    def get_corporate_actions(self, instrument, start=None, end=None, as_of=None, **kwargs):
        return self.dataset(instrument, "corp_actions", start=start, end=end, as_of=as_of)

    def dataset(self, instrument, dataset, start=None, end=None, as_of=None, **kwargs):
        i, result = self.instrument(instrument)
        if not i:
            return self.envelope(result, status="UNAVAILABLE")
        pit = parse_time(as_of, "UTC") if as_of else None
        records = self.records.read(i["instrument_id"], dataset, pit)
        if start:
            records = [r for r in records if r["event_time"] >= parse_time(start, i["timezone"])]
        if end:
            records = [r for r in records if r["event_time"] < parse_time(end, i["timezone"])]
        p = [
            self.provenance(r["provider_id"], dataset, fetched_at=r["ingested_at"].isoformat())
            for r in records
        ]
        # Preserve unique original fetches without repeating a source for every row.
        unique = {json.dumps(x, sort_keys=True): x for x in p}
        return self.envelope(
            [r["payload"] for r in records],
            i,
            provenance=list(unique.values()),
            status="COMPLETE" if records else "UNAVAILABLE",
        )

    def data_status(self, instrument=None, dataset=None, **kwargs):
        if instrument is None:
            return self.envelope({"providers": self.config["providers"]})
        i, result = self.instrument(instrument)
        if not i:
            return self.envelope(result, status="UNAVAILABLE")
        entries = self.ledger.summary(i["instrument_id"])
        entries = [r for r in entries if dataset is None or r["dataset"] == dataset]
        data: dict[str, Any] = {
            "readiness": "READY_WITH_LIMITS" if entries else "HYDRATING",
            "datasets": {},
            "holes": [],
            "listing_note": f"listed {i['listing_date']}, history starts there"
            if i.get("listing_date")
            else None,
        }
        p = []
        for row in entries:
            name = row["dataset"] + "_" + row["timeframe"] if row["timeframe"] else row["dataset"]
            data["datasets"].setdefault(name, []).append(
                {
                    "from": row["start"].isoformat(),
                    "to": row["end"].isoformat(),
                    "status": row["status"],
                    "quality_grade": row["quality_grade"],
                    "feed": row["feed"],
                }
            )
            if row["empty_reason"]:
                data["holes"].append(
                    {
                        "from": row["start"].isoformat(),
                        "to": row["end"].isoformat(),
                        "reason": row["empty_reason"],
                        "minutes": (row["end"] - row["start"]).total_seconds() / 60,
                    }
                )
            p.append(
                self.provenance(
                    row["provider_id"],
                    row["dataset"],
                    row["feed"],
                    row["fetched_at"].isoformat(),
                    quality=row["quality_grade"],
                )
            )
        return self.envelope(data, i, provenance=p, status="LIMITED")

    def get_overview(self, instrument, **kwargs):
        reference = self.get_reference(instrument)
        if reference["meta"]["coverage"]["status"] == "UNAVAILABLE":
            return reference
        jobs = self.hydrate(instrument, depth="minimal")
        status = self.data_status(instrument)
        return self.envelope(
            {"reference": reference, "coverage": status, "hydration": jobs},
            reference["meta"]["instrument"],
            provenance=reference["meta"]["provenance"] + status["meta"]["provenance"],
            status="PENDING",
        )

    def get_fundamentals(self, instrument, as_of=None, concepts=None, period=None, **kwargs):
        return self._content(
            instrument, "fundamentals", as_of=as_of, concepts=concepts, period=period
        )

    def get_earnings(self, instrument, start=None, end=None, as_of=None, **kwargs):
        return self._content(instrument, "earnings", start=start, end=end, as_of=as_of)

    def get_news(
        self, instrument, start=None, end=None, as_of=None, limit=50, min_relevance=None, **kwargs
    ):
        out = self._content(instrument, "news", start=start, end=end, as_of=as_of)
        # Retain all contributing providers on duplicate items.
        seen: dict[str, dict] = {}
        for row in sorted(out["data"], key=lambda r: r.get("published_at", ""), reverse=True):
            key = row["natural_key"]
            if key in seen:
                seen[key].setdefault("contributing_providers", [seen[key]["provider"]]).append(
                    row["provider"]
                )
            else:
                seen[key] = row
        out["data"] = list(seen.values())[: min(limit, 100)]
        return out

    def get_sentiment(
        self,
        instrument,
        start=None,
        end=None,
        as_of=None,
        scorer="marketaux",
        granularity=None,
        **kwargs,
    ):
        if scorer != "marketaux":
            raise ValueError("only marketaux vendor sentiment is configured")
        out = self._content(instrument, "sentiment", start=start, end=end, as_of=as_of)
        out["meta"]["coverage"]["status"] = "LIMITED"
        out["meta"]["warnings"].append(
            {
                "code": "VENDOR_SENTIMENT_ONLY",
                "message": "Marketaux only; free history depth unverified; at most 3 articles per fetch",
            }
        )
        return out

    def _content(self, instrument, dataset, **params):
        i, result = self.instrument(instrument)
        if not i:
            return self.envelope(
                [],
                status="UNAVAILABLE",
                warnings=[{"code": result["status"], "message": "Instrument did not resolve"}],
            )
        if dataset in ("fundamentals", "earnings") and i["instrument_type"] == "ETF":
            return self.envelope(
                {"status": "NOT_APPLICABLE"},
                i,
                status="LIMITED",
                provenance=[self.provenance(i["source"], "reference", fetched_at=i["fetched_at"])],
            )
        out = self.dataset(instrument, dataset, **params)
        if dataset == "fundamentals" and params.get("concepts"):
            out["data"] = [r for r in out["data"] if r["concept"] in params["concepts"]]
        if not out["data"]:
            job = self.queue.enqueue(
                "content",
                2,
                f"content:{i['instrument_id']}:{dataset}",
                {"instrument": i["instrument_id"], "dataset": dataset},
            )
            out["meta"]["coverage"].update(status="PENDING", job_ids=[job])
        if dataset == "earnings":
            out["meta"]["warnings"].append(
                {
                    "code": "LATEST_ONLY_ESTIMATES",
                    "message": "Finnhub estimates are observed snapshots; SEC release timestamps are acceptance upper bounds",
                }
            )
        return out

    def subscribe(self, instruments, channels=None, consumer="local", **kwargs):
        if not hasattr(self, "live"):
            return self.envelope({"status": "UNAVAILABLE"}, status="UNAVAILABLE")
        refs = []
        for query in instruments:
            i, _ = self.instrument(query)
            if i:
                refs.append(i)
        result = self.live.subscribe(
            consumer,
            refs,
            channels or ["trades"],
            self.config["providers"]["alpaca"]["limits"]["ws_symbols"],
        )
        return self.envelope(
            result,
            provenance=[
                self.provenance(
                    "alpaca", "live", "IEX", datetime.now(UTC).isoformat(), "VENDOR_NOW"
                )
            ],
            warnings=[
                {
                    "code": "IEX_ONLY_VOLUME",
                    "message": "IEX exchange only; renew the five-minute lease to remain subscribed",
                }
            ],
            status="LIMITED" if result["status"] == "LIVE_LIMIT_REACHED" else "COMPLETE",
        )

    def get_quote(self, instrument, **kwargs):
        i, result = self.instrument(instrument)
        if not i:
            return self.envelope(result, status="UNAVAILABLE")
        cached = self.live.quote(i["instrument_id"]) if hasattr(self, "live") else None
        now = datetime.now(UTC)
        if cached and (now - cached["updated_at"]).total_seconds() < 2:
            quote = cached["payload"]
            fetched = cached["updated_at"]
            served = "STORE"
        else:
            if not hasattr(self, "quote_fetch"):
                return self.envelope([], i, status="UNAVAILABLE")
            quote = self.quote_fetch(i)
            fetched = now
            served = "VENDOR_NOW"
            if hasattr(self, "live"):
                self.live.save_quote(i["instrument_id"], quote)
        quote["age_ms"] = max(0, (now - datetime.fromisoformat(quote["ts"])).total_seconds() * 1000)
        quote["delayed"] = False
        return self.envelope(
            quote,
            i,
            provenance=[self.provenance("alpaca", "quotes", "IEX", fetched.isoformat(), served)],
            warnings=[
                {"code": "IEX_ONLY_VOLUME", "message": "IEX exchange quote; not consolidated NBBO"}
            ],
        )
