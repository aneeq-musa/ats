"""The only public application façade. Infrastructure is injected at composition time."""

import hashlib
import json
from datetime import UTC, date, datetime, timedelta
from typing import Any

from atsdata.domain.calculations import adjust, aggregate, subtract
from atsdata.domain.models import CoverageKey, HistoryNotAvailable, TimeRange
from atsdata.planner.holes import minute_holes
from atsdata.planner.windows import canonical_timeframe, monthly_chunks, parse_time, trading_windows


class DataService:
    live: Any
    ticks: Any
    tick_cache: Any
    dataset_config: dict
    halts: list = []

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
        result = self.resolver.resolve(query, as_of)
        if result["status"] != "resolved":
            return None, result
        return result["instrument"], result

    def instrument_calendar(self, instrument):
        if hasattr(self.calendar, 'for_exchange'):
            return self.calendar.for_exchange(instrument.get('primary_exchange'))
        return self.calendar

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
            json.dumps(
                [
                    data,
                    [
                        {k: v for k, v in source.items() if k not in ("served_from", "is_fallback")}
                        for source in provenance
                    ],
                ],
                sort_keys=True,
                default=str,
            ).encode()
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
        source_kind="HISTORICAL",
        **extra,
    ):
        return dict(
            provider=provider,
            dataset=dataset,
            feed=feed,
            source_kind=source_kind,
            fetched_at=fetched_at,
            served_from=served_from,
            quality_grade=quality,
            **extra,
        )

    def resolve_instrument(self, query, as_of=None, limit=20):
        started = datetime.now(UTC)
        calls_before = self.transport.calls if self.transport else 0
        _, result = self.instrument(
            query, parse_time(as_of, "UTC") if isinstance(as_of, str) else as_of
        )
        candidates = result["candidates"][:limit]
        p = [
            self.provenance(i["source"], "reference", fetched_at=i["fetched_at"])
            for i in candidates
        ]
        for candidate in candidates:
            p.extend(
                self.provenance(r["provider"], "reference", fetched_at=r["fetched_at"])
                for r in candidate.get("reference_provenance", [])
            )
        if self.transport and self.transport.calls > calls_before:
            for source in p:
                if source["fetched_at"] and parse_time(source["fetched_at"], "UTC") >= started:
                    source["served_from"] = "VENDOR_NOW"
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
        calendar = self.instrument_calendar(i)
        now = datetime.now(UTC) - timedelta(minutes=20)
        start = max(
            date(2016, 1, 4),
            date.fromisoformat(i["listing_date"]) if i.get("listing_date") else date(2016, 1, 4),
        )
        closed = [
            s
            for s in calendar.sessions((now - timedelta(days=14)).date(), now.date())
            if s.end <= now
        ]
        daily_end = closed[-1].end.isoformat() if closed else now.date().isoformat()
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
                        "end": daily_end,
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
            # Initial minute history deliberately starts no earlier than 2023-01-03;
            # daily history and corporate actions retain their own earlier boundary.
            minute_start = max(start, date(2023, 1, 3))
            for chunk in reversed(
                list(monthly_chunks(parse_time(minute_start.isoformat(), i["timezone"]), now))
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

    def _fetch(self, i, key, window, provider_explicit=False):
        calendar = self.instrument_calendar(i)
        def perform():
            # Recheck under shared single-flight lock after another caller might have filled it.
            if not self.ledger.missing(key, window.start, window.end):
                return
            recent_partial = [
                r
                for r in self.ledger.summary(i["instrument_id"])
                if r["status"] == "PARTIAL"
                and r["feed"] == key.feed
                and r["timeframe"] == key.timeframe
                and r["start"] < window.end
                and r["end"] > window.start
                and (datetime.now(UTC) - r["fetched_at"]).total_seconds() < 86400
            ]
            if recent_partial:
                return
            provider = (self.bars.for_feed(key.feed, key.provider_id, provider_explicit)
                        if hasattr(self.bars, "choose_provider") else
                        self.bars.for_feed(key.feed) if hasattr(self.bars, "for_feed") else self.bars)
            provider_options = {}
            if hasattr(provider, "providers") and hasattr(self, "provider_mappings"):
                from atsdata.service.provider_identity import provider_identifier

                provider_options["provider_symbols"] = {
                    name: provider_identifier(self, i, name) for name in provider.providers
                }
            if hasattr(provider, 'providers'):
                provider_options['calendar'] = calendar
            elif hasattr(provider, 'calendar'):
                from copy import copy
                provider = copy(provider)
                provider.calendar = calendar
            rows = provider.fetch_bars(
                i["ticker"], i["instrument_id"], key.timeframe, window.start, window.end,
                **provider_options,
            )
            if key.timeframe == "1m" and minute_holes(calendar, window, rows):
                repeated = provider.fetch_bars(
                    i["ticker"], i["instrument_id"], key.timeframe, window.start, window.end,
                    **provider_options,
                )
                rows = list({r.ts: r for r in [*rows, *repeated]}.values())
            for row in rows:
                if i.get("regular_way_date") and row.session_date < date.fromisoformat(
                    i["regular_way_date"]
                ):
                    row.flags.append("WHEN_ISSUED")
            now = datetime.now(UTC)
            recent = [
                s
                for s in calendar.sessions((now - timedelta(days=14)).date(), now.date())
                if s.end <= now
            ]
            cut = recent[-1].start if recent else now
            volatile = now + timedelta(minutes=30) if window.end > cut else None
            if volatile and window.start < cut < window.end:
                self.store.write(
                    key,
                    TimeRange(start=window.start, end=cut),
                    [r for r in rows if r.ts < cut],
                    provider.id,
                )
                self.store.write(
                    key,
                    TimeRange(start=cut, end=window.end),
                    [r for r in rows if r.ts >= cut],
                    provider.id,
                    volatile_until=volatile,
                )
            else:
                self.store.write(
                    key,
                    window,
                    rows,
                    provider.id,
                    volatile_until=volatile,
                    status="COMPLETE" if rows else "PARTIAL",
                    empty_reason=None if rows else "UNEXPLAINED",
                )
            if key.timeframe == "1m":
                for hole in minute_holes(calendar, window, rows):
                    verified = any(
                        parse_time(h["start"], "UTC") <= hole.start
                        and parse_time(h["end"], "UTC") >= hole.end
                        for h in self.halts
                    )
                    self.store.write(
                        key,
                        hole,
                        [],
                        provider.id,
                        empty_reason="HALT" if verified else "UNEXPLAINED",
                        status="COMPLETE" if verified else "PARTIAL",
                        volatile_until=datetime.now(UTC) + timedelta(days=30),
                    )
            if getattr(provider, "is_fallback", False):
                self.ledger.annotate(key, window, "FALLBACK")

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
        provider=None,
        max_wait_ms=2000,
        include_when_issued=False,
        min_quality=None,
        fill=None,
        **kwargs,
    ):
        i, result = self.instrument(instrument, parse_time(as_of, timezone) if as_of else None)
        if not i:
            return self.envelope(result, status="UNAVAILABLE")
        calendar = self.instrument_calendar(i)
        a, b = parse_time(start, timezone), parse_time(end, timezone)
        if b <= a:
            raise ValueError("end must follow start")
        if fill is not None:
            raise ValueError("forward filling is not implemented; no rows have been filled")
        tf = canonical_timeframe(timeframe)
        selected_provider = provider or (self.bars.choose_provider(feed)
                                         if hasattr(self.bars, "choose_provider") else self.bars.id)
        if not selected_provider:
            return self.envelope([], i, status="UNAVAILABLE", warnings=[{
                "code": "FEED_UNAVAILABLE", "message": "No enabled provider supports the requested feed."}])
        if (hasattr(self.bars, "supports_provider") and
                not self.bars.supports_provider(feed, selected_provider)):
            return self.envelope([], i, status="UNAVAILABLE", warnings=[{
                "code": "FEED_UNAVAILABLE", "message": "The requested provider does not support this feed."}])
        key = CoverageKey(instrument_id=i["instrument_id"], dataset="bars", timeframe=tf,
                          feed=feed, provider_id=selected_provider)
        explicit_choice = kwargs.get("provider_explicit", provider is not None)
        effective_end = b
        suspended = [
            e["effective_from"]
            for e in i.get("status_history", [])
            if e["status"] in ("SUSPENDED", "DELISTED")
        ]
        if suspended:
            effective_end = min(b, parse_time(min(suspended), i["timezone"]))
        windows = trading_windows(
            calendar,
            a,
            effective_end,
            tf,
            date.fromisoformat(i["listing_date"])
            if i.get("listing_date") and not include_when_issued
            else None,
        )

        def missing_windows():
            summaries = self.ledger.summary(i["instrument_id"])
            covered = [
                TimeRange(start=s["start"], end=s["end"])
                for s in summaries
                if s["dataset"] == "bars"
                and s["timeframe"] == tf
                and s["feed"] == feed
                and s["provider_id"] == selected_provider
                and s["status"] in ("COMPLETE", "EMPTY_CONFIRMED")
                and (not s["volatile_until"] or s["volatile_until"] > datetime.now(UTC))
            ]
            return [gap for w in windows for gap in subtract(w, covered)]

        missing = missing_windows()
        warnings = []
        jobs = []
        calls_before = self.transport.calls if self.transport else 0
        if missing and not (
            self.bars.supports_feed(feed)
            if hasattr(self.bars, "supports_feed")
            else feed in ("SIP", "IEX") or feed == self.bars.feed
        ):
            warnings.append(
                {
                    "code": "FEED_UNAVAILABLE",
                    "message": f"Requested {feed}; configured provider supplies {self.bars.feed}. No substitution.",
                }
            )
        elif missing:
            history = self.bars.limits().get("history_start")
            eligible = (
                [
                    TimeRange(start=max(g.start, parse_time(history, timezone)), end=g.end)
                    for g in missing
                    if not history or g.end > parse_time(history, timezone)
                ]
                if history
                else missing
            )
            if not eligible:
                return self.envelope(
                    [],
                    i,
                    status="UNAVAILABLE",
                    warnings=[
                        {
                            "code": "HISTORY_NOT_AVAILABLE",
                            "message": "Requested range precedes measured provider history",
                        }
                    ],
                    missing=[g.model_dump(mode="json") for g in missing],
                )
            # One bounded daily call; session-range intraday request bounded by month.
            span = TimeRange(start=eligible[0].start, end=eligible[-1].end)
            cooling = [
                r
                for r in self.ledger.summary(i["instrument_id"])
                if r["status"] == "PARTIAL"
                and r["feed"] == feed
                and r["provider_id"] == selected_provider
                and r["timeframe"] == tf
                and (datetime.now(UTC) - r["fetched_at"]).total_seconds() < 86400
            ]
            if all(
                any(r["start"] <= g.start and r["end"] >= g.end for r in cooling) for g in eligible
            ):
                warnings.append(
                    {
                        "code": "HOLE_UNCONFIRMED",
                        "message": "Unexplained holes await a compatible second source; retry cooldown prevents loops",
                    }
                )
            elif kwargs.get("_background") or (
                max_wait_ms >= 30000
                and (tf == "1d" or (span.end - span.start).total_seconds() <= 6 * 86400)
            ):
                try:
                    self._fetch(i, key, span, explicit_choice)
                except HistoryNotAvailable:
                    warnings.append(
                        {
                            "code": "HISTORY_NOT_AVAILABLE",
                            "message": "Outside measured provider history or SIP delay boundary",
                        }
                    )
            else:
                for chunk in ([span] if tf == "1d" else monthly_chunks(span.start, span.end)):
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
                                "provider": selected_provider,
                                "provider_explicit": explicit_choice,
                            },
                        )
                    )
        missing = missing_windows()
        pit = parse_time(as_of, timezone) if as_of else None
        rows = self.store.read(key, a, effective_end, pit)
        rows = [r for r in rows if include_when_issued or "WHEN_ISSUED" not in r.flags]
        if adjustment != "RAW":
            action_rows = [
                r["payload"] for r in self.records.read(i["instrument_id"], "corp_actions", pit)
            ]
            if not action_rows:
                known = self.records.fetch_status(i["instrument_id"], "corp_actions")
                observed = self.records.read(i["instrument_id"], "corp_actions")
                if pit and observed:
                    return self.envelope(
                        [],
                        i,
                        status="LIMITED",
                        warnings=[
                            {
                                "code": "ACTION_PIT_HISTORY_UNAVAILABLE",
                                "message": "Action publication times were not captured by requested as_of; cannot label the raw series adjusted",
                            }
                        ],
                    )
                if not known:
                    job = self.queue.enqueue(
                        "actions",
                        1,
                        f"actions:{i['instrument_id']}",
                        {
                            "instrument": i["instrument_id"],
                            "start": "2016-01-04",
                            "end": datetime.now(UTC).date().isoformat(),
                        },
                    )
                    return self.envelope(
                        [],
                        i,
                        status="PENDING",
                        jobs=[job],
                        warnings=[
                            {
                                "code": "ADJUSTMENT_ACTIONS_PENDING",
                                "message": "Corporate-action coverage must be fetched before adjusted bars can be returned",
                            }
                        ],
                    )
            all_daily = self.store.read(
                key.model_copy(update={"timeframe": "1d"}), datetime(2016, 1, 4, tzinfo=UTC), b
            )
            previous = {}
            spun = {}
            for action in action_rows:
                ex = date.fromisoformat(action["ex_date"])
                preceding = calendar.sessions(ex - timedelta(days=14), ex - timedelta(days=1))
                prior = [
                    r
                    for r in all_daily
                    if preceding
                    and r.session_date
                    == preceding[-1]
                    .start.astimezone(__import__("zoneinfo").ZoneInfo(i["timezone"]))
                    .date()
                ]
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
        rows = aggregate(rows, timeframe, calendar.bounds)
        pit_limited = bool(pit and not rows and self.store.read(key, a, b))
        if pit_limited:
            warnings.append(
                {
                    "code": "BAR_PIT_VERSIONS_UNAVAILABLE",
                    "message": "Bar revisions were first captured after requested as_of; earlier vendor versions cannot be reconstructed",
                }
            )
        summaries = [
            s
            for s in self.ledger.summary(i["instrument_id"])
            if s["dataset"] == "bars"
            and s["timeframe"] == tf
            and s["feed"] == feed
            and s["provider_id"] == selected_provider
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
                volume_scope=next(
                    (r.volume_scope for r in rows if r.source == s["provider_id"]), "UNKNOWN"
                ),
            )
            for s in summaries
        ]
        kinds = {r.source_kind for r in rows}
        if len(kinds) > 1:
            warnings.append(
                {
                    "code": "MIXED_SOURCE_KIND",
                    "message": "Window contains historical and provisional live aggregates; feed remains unchanged",
                }
            )
        for source in provenance:
            matching = {
                r.source_kind
                for r in rows
                if r.source == source["provider"]
                and parse_time(source["range_or_count"][0], "UTC")
                <= r.ts
                < parse_time(source["range_or_count"][1], "UTC")
            }
            source["source_kind"] = (
                next(iter(matching))
                if len(matching) == 1
                else "MIXED"
                if matching
                else "HISTORICAL"
            )
            source["is_fallback"] = any(
                s["provider_id"] == source["provider"] and s.get("note") == "FALLBACK"
                for s in summaries
            )
        if any(p["is_fallback"] for p in provenance):
            warnings.append(
                {
                    "code": "PROVIDER_FALLBACK",
                    "message": "Primary unavailable or incompatible; fallback provider and feed are shown",
                }
            )
        ranks = {
            "UNVERIFIED": 0,
            "DISPUTED": 0,
            "SINGLE_SOURCE": 1,
            "CROSS_VERIFIED": 2,
            "REFERENCE_VERIFIED": 3,
        }
        if min_quality and any(
            ranks.get(p["quality_grade"], 0) < ranks.get(min_quality, 99) for p in provenance
        ):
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
            status="LIMITED"
            if pit_limited
            else "PENDING"
            if jobs
            else "PARTIAL"
            if missing
            else "COMPLETE",
            missing=[w.model_dump(mode="json") for w in missing],
            jobs=jobs,
            request={
                "start": a.isoformat(),
                "end": b.isoformat(),
                "timezone": timezone,
                "timeframe": timeframe,
                "provider": selected_provider,
                "adjustment": adjustment,
                "as_of": as_of,
                "adjustment_notes": "raw; split old/new; dividend 1-D/prior raw close; spin-off when-issued close",
            },
        )
        out["meta"]["served_from"]["vendor_calls"] = (
            (self.transport.calls - calls_before) if self.transport else 0
        )
        out["meta"]["freshness"] = {
            "latest_data_at": rows[-1].ts.isoformat() if rows else None,
            "volatile": any(s["volatile_until"] is not None for s in summaries),
        }
        out["meta"]["coverage"]["available"] = [
            [s["start"].isoformat(), s["end"].isoformat()] for s in summaries
        ]
        return out

    def get_corporate_actions(self, instrument, start=None, end=None, as_of=None, **kwargs):
        return self.dataset(instrument, "corp_actions", start=start, end=end, as_of=as_of)

    def dataset(self, instrument, dataset, start=None, end=None, as_of=None, **kwargs):
        i, result = self.instrument(instrument, parse_time(as_of, "UTC") if as_of else None)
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
        if hasattr(self, "provider_mappings"):
            data["provider_mappings"] = [
                {key: value.isoformat() if isinstance(value, (date, datetime)) else value
                 for key, value in mapping.items()}
                for mapping in self.provider_mappings.for_instrument(i["instrument_id"])
            ]
        if dataset in (None, "bars"):
            bar_bounds: dict[str, dict] = {}
            for bounds in self.store.oldest_bars(i["instrument_id"]):
                bar_bounds.setdefault("bars_" + bounds["timeframe"], {})[bounds["feed"]] = {
                    "oldest_bar_at": bounds["oldest_bar_at"].isoformat(),
                }
            data["bar_bounds"] = bar_bounds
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
                    "provider": row["provider_id"],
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
        for r in self.records.summary(i["instrument_id"]):
            if r["dataset"] == "fundamentals_raw":
                continue
            data["datasets"].setdefault(r["dataset"], []).append(
                {
                    "from": r["first"].isoformat(),
                    "to": r["last"].isoformat(),
                    "rows": r["rows"],
                    "status": "LIMITED"
                    if r["dataset"] in ("news", "sentiment", "earnings")
                    else "COMPLETE",
                    "provider": r["provider_id"],
                    "fresh_as_of": r["fetched_at"].isoformat(),
                }
            )
            p.append(
                self.provenance(
                    r["provider_id"], r["dataset"], fetched_at=r["fetched_at"].isoformat()
                )
            )
        for name in (
            "fundamentals",
            "earnings",
            "news",
            "sentiment",
            "corp_actions",
            "bars_1d",
            "bars_1m",
        ):
            data["datasets"].setdefault(
                name,
                {
                    "status": "NOT_APPLICABLE"
                    if i["instrument_type"] == "ETF" and name in ("fundamentals", "earnings")
                    else "PENDING"
                },
            )
        diagnostics = self.records.read(i["instrument_id"], "fundamentals_raw")
        if diagnostics:
            last = diagnostics[-1]["payload"]
            data["fundamental_mapping"] = {
                k: last[k] for k in ("unjoined_count", "unmapped_tag_count")
            }
        grades: dict[str, dict[str, int]] = {}
        for row in entries:
            key = row["dataset"] + "_" + row["timeframe"] + "/" + row["feed"]
            grades.setdefault(key, {})[row["quality_grade"]] = (
                grades.setdefault(key, {}).get(row["quality_grade"], 0) + row["row_count"]
            )
        data["quality_shares"] = {
            key: {
                grade: count / sum(counts.values()) if sum(counts.values()) else 0
                for grade, count in counts.items()
            }
            for key, counts in grades.items()
        }
        data["hydration_jobs"] = self.queue.for_instrument(i["instrument_id"])
        data["limits"] = [
            "Live IEX is a single exchange; Marketaux free sentiment depth is unverified; Finnhub estimates LATEST_ONLY"
        ]
        return self.envelope(data, i, provenance=p, status="LIMITED")

    def get_overview(self, instrument, **kwargs):
        reference = self.get_reference(instrument)
        if reference["data"].get("status") != "resolved":
            return reference
        jobs = self.hydrate(instrument, depth="minimal")
        status = self.data_status(instrument)
        sections = {
            "reference": reference,
            "coverage": status,
            "hydration": jobs,
            "fundamentals": self.get_fundamentals(instrument),
            "earnings": self.get_earnings(instrument),
            "news": self.get_news(instrument, limit=5),
            "sentiment": self.get_sentiment(instrument),
        }
        from atsdata.domain.models import ProviderError

        try:
            sections["quote"] = self.get_quote(instrument)
        except ProviderError:
            sections["quote"] = self.envelope(
                [],
                status="UNAVAILABLE",
                warnings=[{"code": "QUOTE_UNAVAILABLE", "message": "Quote provider unavailable"}],
            )
        provenance = [p for section in sections.values() for p in section["meta"]["provenance"]]
        warnings = [w for section in sections.values() for w in section["meta"]["warnings"]]
        return self.envelope(
            sections,
            reference["meta"]["instrument"],
            provenance=provenance,
            warnings=warnings,
            status="PENDING",
        )

    def get_fundamentals(self, instrument, as_of=None, concepts=None, period=None, **kwargs):
        out = self._content(instrument, "fundamentals", as_of=as_of)
        if not isinstance(out["data"], list) or not out["data"]:
            return out
        facts = out["data"]
        if period:
            if period not in ("annual", "quarterly"):
                raise ValueError("period must be annual or quarterly")

            def selected(f):
                if not f.get("period_start"):
                    return f["form"].startswith("10-K" if period == "annual" else "10-Q")
                duration = (
                    date.fromisoformat(f["period_end"]) - date.fromisoformat(f["period_start"])
                ).days + 1
                return 330 <= duration <= 400 if period == "annual" else 60 <= duration <= 110

            facts = [f for f in facts if selected(f)]
        from atsdata.domain.fundamentals import derived

        values = (
            derived(out["data"]) if concepts and any(c.endswith("_ttm") for c in concepts) else {}
        )
        if concepts and "pe_ttm" in concepts:
            eps = values.get("eps_diluted_ttm")
            i = out["meta"]["instrument"]
            pit = parse_time(as_of, "UTC") if as_of else datetime.now(UTC)
            key = CoverageKey(
                instrument_id=i["instrument_id"], dataset="bars", timeframe="1d", feed="SIP"
            )
            prices = [
                p
                for p in self.store.read(key, pit - timedelta(days=14), pit, pit)
                if p.available_at <= pit
            ]
            actions = self.records.read(i["instrument_id"], "corp_actions", pit)
            known = self.records.fetch_status(i["instrument_id"], "corp_actions")
            splits = eps and any(
                r["payload"].get("action_type") in ("SPLIT", "REVERSE_SPLIT")
                and r["payload"]["ex_date"] >= eps["period_start"]
                for r in actions
            )
            if eps and eps["value"] > 0 and prices and known and not splits:
                price = prices[-1]
                values["pe_ttm"] = dict(
                    eps,
                    concept="pe_ttm",
                    value=price.close / eps["value"],
                    unit="ratio",
                    source_inputs=sorted(set(eps["source_inputs"] + [price.source])),
                    derivation="Cached PIT SIP close / split-consistent positive EPS TTM",
                )
                out["meta"]["provenance"].append(
                    self.provenance(price.source, "bars", "SIP", price.ingested_at.isoformat())
                )
        if concepts:
            out["data"] = [f for f in facts if f["concept"] in concepts] + [
                values[c] for c in concepts if c in values
            ]
            missing = [c for c in concepts if not any(f["concept"] == c for f in out["data"])]
            if missing:
                out["meta"]["coverage"]["status"] = "LIMITED"
                out["meta"]["warnings"].append(
                    {
                        "code": "CONCEPT_UNAVAILABLE",
                        "message": "Missing mapped facts, contiguous quarters, PIT price or split-consistent EPS: "
                        + ", ".join(missing),
                    }
                )
            if any(c in values for c in concepts):
                fetched = max(
                    (p["fetched_at"] for p in out["meta"]["provenance"] if p.get("fetched_at")),
                    default=None,
                )
                out["meta"]["provenance"].append(
                    self.provenance(
                        "ats_derived", "fundamentals", fetched_at=fetched, source_kind="DERIVED"
                    )
                )
        else:
            out["data"] = facts
        out["meta"]["data_version"] = hashlib.sha256(
            json.dumps(
                [out["data"], out["meta"]["provenance"]], sort_keys=True, default=str
            ).encode()
        ).hexdigest()[:24]
        return out

    def get_earnings(self, instrument, start=None, end=None, as_of=None, **kwargs):
        return self._content(instrument, "earnings", start=start, end=end, as_of=as_of)

    def get_news(
        self,
        instrument,
        start=None,
        end=None,
        as_of=None,
        limit=50,
        min_relevance=0.0,
        scope="company",
        **kwargs,
    ):
        from atsdata.domain.news import VERSION, classify_article

        threshold = 0.0 if min_relevance is None else min_relevance
        if not 0 <= threshold <= 1 or scope not in ("company", "context", "all"):
            raise ValueError("Invalid news scope or relevance threshold")
        out = self._content(instrument, "news", start=start, end=end, as_of=as_of)
        i = out["meta"]["instrument"]
        if not i:
            return out
        peers = []
        pit = parse_time(as_of, "UTC") if as_of else None
        for peer in self.resolver.repository.news_peers():
            if pit:
                resolved = self.resolver.resolve(peer.instrument_id, pit)
                if resolved["status"] == "resolved":
                    peers.append(resolved["instrument"])
            else:
                peers.append(peer.model_dump(mode="json"))
        import html
        import re

        seen: dict[str, dict] = {}
        url_aliases: dict[str, str] = {}
        headline_aliases: dict[tuple[str, str], str] = {}
        for row in sorted(out["data"], key=lambda r: r.get("published_at", ""), reverse=True):
            classified = classify_article(row, i, peers)
            title = " ".join(re.findall(r"\w+", html.unescape(row.get("headline", "")).casefold()))
            signature = (row.get("published_at", "")[:10], title)
            key = url_aliases.get(row["natural_key"], row["natural_key"])
            if key not in seen and len(title) >= 20:
                key = headline_aliases.get(signature, key)
            url_aliases[row["natural_key"]] = key
            if len(title) >= 20:
                headline_aliases[signature] = key
            if key in seen:
                old = seen[key]
                urls = list(dict.fromkeys(old.get("alternate_urls", [old["url"]]) + [row["url"]]))
                providers = list(
                    dict.fromkeys(
                        old.get("contributing_providers", [old["provider"]]) + [row["provider"]]
                    )
                )
                if classified["relevance"] > old["relevance"]:
                    seen[key] = classified
                seen[key]["contributing_providers"] = providers
                seen[key]["alternate_urls"] = urls
            else:
                seen[key] = classified
        rows = list(seen.values())
        verified = [r for r in rows if r["category"] != "unrelated"]
        scoped = [r for r in verified if scope == "all" or r["category"] == scope]
        selected = [r for r in scoped if r["relevance"] >= threshold]
        out["data"] = sorted(selected, key=lambda r: r.get("published_at", ""), reverse=True)[
            : min(limit, 100)
        ]
        out["meta"]["news_filter"] = {
            "scope": scope,
            "min_relevance": threshold,
            "method": VERSION,
            "evaluated_articles": len(rows),
            "company_articles": sum(r["category"] == "company" for r in rows),
            "context_articles": sum(r["category"] == "context" for r in rows),
            "excluded_unverified": len(rows) - len(verified),
            "excluded_below_threshold": sum(r["relevance"] < threshold for r in scoped),
            "matching_articles": len(selected),
            "returned_articles": len(out["data"]),
        }
        out["meta"]["warnings"].append(
            {
                "code": "METADATA_RELEVANCE_ONLY",
                "message": "Deterministic headline/summary and verified-sector evidence; rank is not sentiment or probability. No full-body analysis; unsupported associations excluded. Context peers are not asserted to be competitors.",
            }
        )
        if rows:
            out["meta"]["coverage"]["status"] = "LIMITED"
        out["meta"]["data_version"] = hashlib.sha256(
            json.dumps(
                [out["data"], out["meta"]["news_filter"]], sort_keys=True, default=str
            ).encode()
        ).hexdigest()[:24]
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
        i, result = self.instrument(
            instrument, parse_time(params["as_of"], "UTC") if params.get("as_of") else None
        )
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
            start = parse_time(params["start"], i["timezone"]) if params.get("start") else None
            end = parse_time(params["end"], i["timezone"]) if params.get("end") else None
            fetched = self.records.fetch_status(i["instrument_id"], dataset, start, end)
            if fetched:
                out["meta"]["coverage"]["status"] = (
                    "LIMITED" if fetched["status"] == "LIMITED" else "UNAVAILABLE"
                )
                out["meta"]["provenance"] = [
                    self.provenance(provider, dataset, fetched_at=fetched["fetched_at"].isoformat())
                    for provider in fetched["provider_ids"]
                ]
                out["meta"]["warnings"].append(
                    {
                        "code": "NO_DATA_AS_OF",
                        "message": "This window was fetched; no eligible records are available for the requested filters/as_of",
                    }
                )
                return out
            window_key = json.dumps([params.get("start"), params.get("end")])
            job = self.queue.enqueue(
                "content",
                2,
                f"content:{i['instrument_id']}:{dataset}:{window_key}",
                {
                    "instrument": i["instrument_id"],
                    "dataset": dataset,
                    "start": params.get("start"),
                    "end": params.get("end"),
                },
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

    def subscribe(self, instruments, channels=None, consumer="local", lease_id=None, **kwargs):
        if not hasattr(self, "live"):
            return self.envelope({"status": "UNAVAILABLE"}, status="UNAVAILABLE")
        refs = []
        for query in instruments:
            i, _ = self.instrument(query)
            if i:
                refs.append(i)
        import uuid

        lease_id = lease_id or uuid.uuid4().hex
        owner = consumer + ":" + lease_id
        result = self.live.subscribe(
            owner,
            refs,
            channels or ["trades"],
            self.config["providers"]["alpaca"]["limits"]["ws_symbols"],
        )
        envelope = self.envelope(
            result,
            provenance=[
                self.provenance(
                    "alpaca",
                    "live",
                    "IEX",
                    datetime.now(UTC).isoformat(),
                    "VENDOR_NOW",
                    source_kind="SUBSCRIPTION_REQUEST",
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

        envelope["data"]["lease_id"] = lease_id
        from atsdata.service.subscription import Subscription

        return Subscription(
            envelope,
            lambda ready: self.live.events(
                owner,
                refs,
                channels or ["trades"],
                self.config["providers"]["alpaca"]["limits"]["ws_symbols"],
                ready,
            ),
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
        out = self.envelope(
            quote,
            i,
            provenance=[
                self.provenance(
                    "alpaca",
                    "quotes",
                    "IEX",
                    fetched.isoformat(),
                    served,
                    source_kind="LIVE_SNAPSHOT",
                )
            ],
            warnings=[
                {"code": "IEX_ONLY_VOLUME", "message": "IEX exchange quote; not consolidated NBBO"}
            ],
        )

        out["meta"]["freshness"] = {
            "latest_data_at": quote["ts"],
            "age_ms": quote["age_ms"],
            "volatile": True,
        }
        if quote["age_ms"] > 2000:
            out["meta"]["warnings"].append(
                {
                    "code": "STALE_QUOTE",
                    "message": "Latest IEX quote is more than two seconds old; see age_ms",
                }
            )
        return out

    def get_ticks(
        self,
        instrument,
        kind,
        start,
        end,
        limit=1000,
        timezone="America/New_York",
        page_token=None,
        **kwargs,
    ):
        i, result = self.instrument(instrument)
        if not i:
            return self.envelope(result, status="UNAVAILABLE")
        a, b = parse_time(start, timezone), parse_time(end, timezone)
        if b <= a:
            raise ValueError("positive window required")
        limits = self.dataset_config
        if (b - a).total_seconds() > limits["max_tick_window_seconds"] or limit > limits[
            "max_tick_rows"
        ]:
            return self.envelope(
                [],
                i,
                status="LIMITED",
                warnings=[
                    {
                        "code": "WINDOW_TOO_LARGE",
                        "message": f"Narrow window to {limits['max_tick_window_seconds']} seconds and at most {limits['max_tick_rows']} rows, or request bars",
                    }
                ],
            )
        key = self.tick_cache.key(i["instrument_id"], kind, a, b, limit, page_token)
        cached = self.tick_cache.get(key)
        if cached:
            rows, next_token, fetched = cached
            served = "STORE"
        else:
            rows, next_token = self.ticks.fetch(
                i["ticker"], i["instrument_id"], kind, a, b, limit, page_token
            )
            fetched = self.tick_cache.put(key, i["instrument_id"], kind, a, b, rows, next_token)
            served = "VENDOR_NOW"
        out = self.envelope(
            rows,
            i,
            provenance=[
                self.provenance("alpaca", "ticks_" + kind, "SIP", fetched.isoformat(), served)
            ],
            status="PARTIAL" if next_token else "COMPLETE",
        )
        out["meta"]["page"]["next"] = next_token
        return out

    def get_snapshot(self, instrument, bars_days=365, min_relevance=0.0, **kwargs):
        if not 1 <= bars_days <= 3650:
            raise ValueError("bars_days must be between 1 and 3650")
        i, result = self.instrument(instrument)
        if not i:
            return self.envelope(result, status="UNAVAILABLE")
        end = datetime.now(UTC).date()
        start = end - timedelta(days=bars_days)
        sections = {
            "reference": self.get_reference(instrument),
            "daily_bars": self.get_bars(instrument, "1d", start.isoformat(), end.isoformat()),
            "news": self.get_news(instrument, limit=10, min_relevance=min_relevance),
            "news_context": self.get_news(
                instrument, limit=5, scope="context", min_relevance=min_relevance
            ),
            "fundamentals": self.get_fundamentals(instrument),
            "earnings": self.get_earnings(instrument),
            "corporate_actions": self.get_corporate_actions(
                instrument, start=start.isoformat(), end=end.isoformat()
            ),
            "sentiment": self.get_sentiment(instrument),
            "coverage": self.data_status(instrument),
        }
        # Dashboard projection keeps a year of candles inline without repeating row provenance.
        sections["daily_bars"]["data"] = [
            {
                k: r[k]
                for k in (
                    "ts",
                    "session_date",
                    "open",
                    "high",
                    "low",
                    "close",
                    "volume",
                    "flags",
                    "is_partial",
                )
            }
            for r in sections["daily_bars"]["data"]
        ]
        if isinstance(sections["fundamentals"]["data"], list):
            latest: dict[tuple, dict] = {}
            for row in sorted(
                sections["fundamentals"]["data"],
                key=lambda r: (r.get("period_end", ""), r.get("available_at", "")),
                reverse=True,
            ):
                latest.setdefault((row["concept"], row["unit"]), row)
            sections["fundamentals"]["data"] = list(latest.values())
        sections["news"]["data"] = sections["news"]["data"][:10]
        if isinstance(sections["earnings"]["data"], list):
            sections["earnings"]["data"] = sorted(
                sections["earnings"]["data"], key=lambda r: r["event_time"], reverse=True
            )[:4]
        # Each section retains its own provenance and explicit missing/partial status.
        p = [source for section in sections.values() for source in section["meta"]["provenance"]]
        warnings = [w for section in sections.values() for w in section["meta"]["warnings"]]
        return self.envelope(
            sections,
            i,
            provenance=p,
            warnings=warnings,
            status="PARTIAL"
            if any(
                s["meta"]["coverage"]["status"] not in ("COMPLETE", "LIMITED", "NOT_APPLICABLE")
                for s in sections.values()
            )
            else "LIMITED"
            if any(s["meta"]["coverage"]["status"] == "LIMITED" for s in sections.values())
            else "COMPLETE",
        )

    def job_status(self, job_id, **kwargs):
        row = self.queue.status(job_id)
        return self.envelope(row, status="COMPLETE" if row else "UNAVAILABLE")
