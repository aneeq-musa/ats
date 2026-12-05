import base64
import hashlib
import hmac
import json
import time
from pathlib import Path
from uuid import uuid4

import pyarrow as pa
import pyarrow.parquet as pq

from atsdata.tools.presentation import serialize


class Bounds:
    def __init__(self, root, key, config):
        self.root = Path(root) / "exports"
        self.root.mkdir(parents=True, exist_ok=True)
        self.key = key.encode()
        self.config = config

    def sign(self, payload):
        raw = base64.urlsafe_b64encode(serialize(payload).encode()).decode().rstrip("=")
        sig = hmac.new(self.key, raw.encode(), hashlib.sha256).hexdigest()
        return raw + "." + sig

    def verify(self, token):
        raw, sig = token.rsplit(".", 1)
        if not hmac.compare_digest(
            sig, hmac.new(self.key, raw.encode(), hashlib.sha256).hexdigest()
        ):
            raise ValueError("INVALID_HANDLE")
        data = json.loads(base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)))
        if data["expires"] < time.time():
            raise ValueError("EXPIRED_HANDLE")
        return data

    def apply(self, envelope, operation, arguments):
        data = envelope["data"]
        if operation == "get_ticks":
            # Inline cursors paginate this vendor page. Its successor is a separate token.
            envelope["meta"]["page"]["next_page_token"] = envelope["meta"]["page"].get("next")
        cursor = arguments.get("cursor")
        args = {k: v for k, v in arguments.items() if k != "cursor"}
        request_hash = hashlib.sha256(serialize([operation, args]).encode()).hexdigest()
        offset = 0
        if cursor:
            decoded = self.verify(cursor)
            if decoded.get("request") != request_hash:
                raise ValueError("CURSOR_REQUEST_MISMATCH")
            offset = decoded["offset"]
        maximum = min(
            self.config["max_inline_rows"], args.get("limit", self.config["max_inline_rows"])
        )
        full = data
        if isinstance(data, list):
            envelope["data"] = data[offset : offset + maximum]
            if offset + maximum < len(data):
                envelope["meta"]["page"]["next"] = self.sign(
                    {
                        "expires": time.time() + 3600,
                        "request": request_hash,
                        "offset": offset + maximum,
                    }
                )
        # Reserve room for text+structured duplication in MCP.
        limit = (self.config["max_response_bytes"] - 50000) // 2
        oversized = len(serialize(envelope).encode()) > limit or (
            operation == "data_status" and bool(args.get("instrument"))
        )
        large_list = isinstance(full, list) and len(full) > maximum
        if oversized or large_list:
            export_id = uuid4().hex
            if (
                operation == "get_bars"
                and args.get("export_format") != "json"
                and isinstance(full, list)
                and full
            ):
                name = export_id + ".parquet"
                pq.write_table(pa.Table.from_pylist(full), self.root / name, compression="zstd")
            else:
                name = export_id + ".json"
                (self.root / name).write_text(serialize({"data": full, "meta": envelope["meta"]}))
            metadata_name = export_id + ".metadata.json"
            (self.root / metadata_name).write_text(serialize(envelope["meta"]))
            metadata_token = self.sign({"expires": time.time() + 3600, "file": metadata_name})
            token = self.sign({"expires": time.time() + 3600, "file": name})
            envelope["meta"]["download"] = {
                "url": "/v1/download/" + token,
                "metadata_url": "/v1/download/" + metadata_token,
                "expires_in_seconds": 3600,
                "rows": len(full) if isinstance(full, list) else None,
            }
        if oversized or large_list:
            self._compact_metadata(envelope)
        if oversized and operation in ("data_status", "get_snapshot", "get_overview"):
            status = envelope if operation == "data_status" else envelope["data"].get("coverage")
            if status and isinstance(status.get("data"), dict):
                self._compact_status(status["data"])
        while len(serialize(envelope).encode()) > limit:
            # Shrink the largest inline list, including lists in snapshot sections.
            # Keep every section's actual status/provenance and at least one row.
            candidates = []
            if isinstance(envelope["data"], list):
                candidates.append((envelope, "data", envelope["data"]))
            elif isinstance(envelope["data"], dict):
                for section in envelope["data"].values():
                    if isinstance(section, dict) and isinstance(section.get("data"), list):
                        candidates.append((section, "data", section["data"]))
            candidates = [c for c in candidates if len(c[2]) > 1]
            if not candidates:
                # Non-section objects keep an honest export marker, never fake empty sections.
                envelope["data"] = {
                    "status": "EXPORTED",
                    "download": envelope["meta"].get("download"),
                }
                break
            parent, key, rows = max(candidates, key=lambda c: len(serialize(c[2]).encode()))
            keep = max(1, len(rows) // 2)
            if operation == "get_snapshot":
                # A nearly full snapshot can still fit most chart bars. Trim only the
                # overflowing suffix, then recheck after adding the inline marker.
                excess = len(serialize(envelope).encode()) - limit
                keep = len(rows)
                while excess > 0 and keep > 1:
                    keep -= 1
                    excess -= len(serialize(rows[keep]).encode()) + 1
            parent[key] = rows[:keep]
            parent["meta"]["inline"] = {
                "truncated": True,
                "rows": len(parent[key]),
                "total_rows": parent["meta"].get("inline", {}).get("total_rows", len(rows)),
                "full_result_download": envelope["meta"].get("download"),
            }
            if parent is envelope and isinstance(full, list):
                envelope["meta"]["page"]["next"] = self.sign(
                    {
                        "expires": time.time() + 3600,
                        "request": request_hash,
                        "offset": offset + len(parent[key]),
                    }
                )
        return envelope

    def _compact_metadata(self, envelope, nested=False):
        meta = envelope.get("meta", {})
        if nested and isinstance(meta.get("instrument"), dict):
            meta["instrument"] = {
                k: meta["instrument"][k]
                for k in ("instrument_id", "ticker", "instrument_type")
                if k in meta["instrument"]
            }
        for field in ("missing", "available"):
            ranges = meta.get("coverage", {}).get(field, [])
            if len(ranges) > 20:
                meta["coverage"][field] = ranges[:20]
                meta["coverage"][field + "_range_count"] = len(ranges)
                meta["coverage"]["ranges_in_download"] = True
        sources = meta.get("provenance", [])
        if len(sources) > 20:
            grouped: dict[tuple, list[dict]] = {}
            for source in sources:
                key = tuple(
                    source.get(k)
                    for k in (
                        "provider",
                        "dataset",
                        "feed",
                        "quality_grade",
                        "served_from",
                        "is_fallback",
                    )
                )
                grouped.setdefault(key, []).append(source)
            summary = []
            for group in grouped.values():
                first = dict(group[0])
                times = sorted(p["fetched_at"] for p in group if p.get("fetched_at"))
                if times:
                    first["fetched_at"], first["last_fetched_at"] = times[0], times[-1]
                first["range_or_count"] = {"ranges_in_download": len(group)}
                summary.append(first)
            meta["provenance"] = summary
        data = envelope.get("data")
        if isinstance(data, dict):
            for value in data.values():
                if isinstance(value, dict) and "meta" in value and "data" in value:
                    self._compact_metadata(value, nested=True)

    @staticmethod
    def _compact_status(data):
        for name, ranges in data.get("datasets", {}).items():
            if not isinstance(ranges, list) or len(ranges) <= 10:
                continue
            groups: dict[tuple, int] = {}
            for row in ranges:
                key = (row.get("feed"), row.get("status"), row.get("quality_grade"))
                groups[key] = groups.get(key, 0) + 1
            data["datasets"][name] = {
                "range_count": len(ranges),
                "range_summary": [
                    dict(feed=k[0], status=k[1], quality_grade=k[2], ranges=n)
                    for k, n in groups.items()
                ],
                "sample_ranges": ranges[:3],
                "full_ranges_in_download": True,
            }
        jobs = data.get("hydration_jobs", [])
        counts: dict[str, int] = {}
        for job in jobs:
            counts[job["state"]] = counts.get(job["state"], 0) + 1
        data["hydration_job_summary"] = {"total": len(jobs), "by_state": counts}
        important = [j for j in jobs if j["state"] != "DONE"]
        data["hydration_jobs"] = important[:20]
        data["hydration_jobs_in_download"] = len(jobs) > len(data["hydration_jobs"])

    def download(self, token):
        payload = self.verify(token)
        name = payload["file"]
        if Path(name).name != name:
            raise ValueError("INVALID_HANDLE")
        return self.root / name
