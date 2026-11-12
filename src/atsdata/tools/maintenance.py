import argparse
import json
import os

from atsdata.runtime import load_environment
from atsdata.stores.bars_parquet import ParquetStore
from atsdata.stores.postgres.db import migrate
from atsdata.stores.restore import export_manifest, restore_manifest


def main():
    parser = argparse.ArgumentParser(description="Trusted local operator maintenance")
    parser.add_argument(
        "operation", choices=["verify-files", "backup-manifest", "restore-manifest"]
    )
    parser.add_argument("path", nargs="?")
    args = parser.parse_args()
    load_environment()
    migrate()
    root = os.environ.get("PARQUET_ROOT", "data/parquet")
    if args.operation == "verify-files":
        result = ParquetStore(root).verify()
    elif args.operation == "backup-manifest":
        result = export_manifest(args.path)
    else:
        result = restore_manifest(args.path, root)
    print(json.dumps(result, default=str, indent=2))


if __name__ == "__main__":
    main()
