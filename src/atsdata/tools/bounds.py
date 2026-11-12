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
        oversized = len(serialize(envelope).encode()) > limit
        large_list = isinstance(full, list) and len(full) > maximum
        if oversized or large_list:
            export_id = uuid4().hex
            if operation == "get_bars" and isinstance(full, list) and full:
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
        meta = envelope["meta"]
        for field in ("missing", "available"):
            ranges = meta.get("coverage", {}).get(field, [])
            if len(ranges) > 50:
                meta["coverage"][field] = ranges[:20]
                meta["coverage"][field + "_range_count"] = len(ranges)
                meta["coverage"]["ranges_in_download"] = True
        if len(meta.get("provenance", [])) > 100:
            grouped: dict[tuple, list[dict]] = {}
            for source in meta["provenance"]:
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
            for sources in grouped.values():
                first = dict(sources[0])
                times = sorted(p["fetched_at"] for p in sources if p.get("fetched_at"))
                if times:
                    first["fetched_at"] = times[0]
                    first["last_fetched_at"] = times[-1]
                first["range_or_count"] = {"ranges_in_download": len(sources)}
                summary.append(first)
            meta["provenance"] = summary
        while len(serialize(envelope).encode()) > limit:
            if isinstance(envelope["data"], list) and envelope["data"]:
                envelope["data"] = envelope["data"][: max(0, len(envelope["data"]) // 2)]
            else:
                envelope["data"] = (
                    {
                        name: {
                            "data": [],
                            "meta": {
                                "coverage": {"status": "LIMITED"},
                                "download": meta.get("download"),
                            },
                        }
                        for name in full
                    }
                    if isinstance(full, dict)
                    else {"status": "EXPORTED"}
                )
                break
        return envelope

    def download(self, token):
        payload = self.verify(token)
        name = payload["file"]
        if Path(name).name != name:
            raise ValueError("INVALID_HANDLE")
        return self.root / name
