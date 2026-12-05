"""Checksummed bundle for the immutable Parquet manifest and coverage ledger."""

import hashlib
import json
import shutil
from pathlib import Path

from psycopg.types.json import Jsonb

from atsdata.stores.postgres.db import connect


def export_manifest(destination):
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=True)
    with connect() as c:
        c.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        files = c.execute("SELECT * FROM bar_files WHERE superseded_by IS NULL").fetchall()
        coverage = c.execute(
            "SELECT *,lower(covered) AS start,upper(covered) AS end FROM data_coverage WHERE dataset='bars'"
        ).fetchall()
        for row in files:
            source = Path(row["path"])
            if hashlib.sha256(source.read_bytes()).hexdigest() != row["checksum"]:
                raise ValueError("CHECKSUM_MISMATCH")
            name = row["file_id"] + ".parquet"
            shutil.copy2(source, destination / name)
            row["backup_name"] = name
        for row in coverage:
            row.pop("covered")
        (destination / "manifest.json").write_text(
            json.dumps({"files": files, "coverage": coverage}, default=str)
        )
    return {"files": len(files), "coverage_ranges": len(coverage)}


def restore_manifest(bundle, root):
    bundle = Path(bundle)
    root = Path(root).resolve()
    manifest = json.loads((bundle / "manifest.json").read_text())
    restored = []
    for row in manifest["files"]:
        source = bundle / row["backup_name"]
        if hashlib.sha256(source.read_bytes()).hexdigest() != row["checksum"]:
            raise ValueError("CHECKSUM_MISMATCH")
        path = root / "restored" / source.name
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, path)
        restored.append((row, path))
    with connect() as c:
        if c.execute("SELECT count(*) AS n FROM bar_files").fetchone()["n"]:
            raise ValueError("RESTORE_REQUIRES_EMPTY_MANIFEST")
        for row, path in restored:
            c.execute(
                """INSERT INTO bar_files(file_id,instrument_id,timeframe,feed,kind,year,path,row_count,min_ts,max_ts,checksum,created_at)
              VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                tuple(
                    row[k]
                    for k in ("file_id", "instrument_id", "timeframe", "feed", "kind", "year")
                )
                + (str(path),)
                + tuple(
                    row[k] for k in ("row_count", "min_ts", "max_ts", "checksum", "created_at")
                ),
            )
        for row in manifest["coverage"]:
            columns = [
                "instrument_id",
                "dataset",
                "timeframe",
                "adjustment",
                "feed",
                "status",
                "provider_id",
                "row_count",
                "fetched_at",
                "volatile_until",
                "revision",
                "note",
                "empty_reason",
                "quality_grade",
                "verified_by",
                "verified_at",
                "max_deviation",
            ]
            values = [
                Jsonb(row[k]) if k == "max_deviation" and row[k] is not None else row[k]
                for k in columns
            ]
            c.execute(
                f"INSERT INTO data_coverage({','.join(columns)},covered) VALUES({','.join(['%s'] * len(values))},tstzrange(%s,%s,'[)'))",
                (*values, row["start"], row["end"]),
            )
            c.execute(
                "INSERT INTO bar_revisions(instrument_id,timeframe,feed,revision) VALUES(%s,%s,%s,%s) ON CONFLICT(instrument_id,timeframe,feed) DO UPDATE SET revision=GREATEST(bar_revisions.revision,excluded.revision)",
                (row["instrument_id"], row["timeframe"], row["feed"], row["revision"]),
            )
    return {"files": len(restored), "coverage_ranges": len(manifest["coverage"])}
