"""Local pinned-image PITR drill in a disposable restore container; no credentials printed."""

import argparse
import shutil
import subprocess
import tempfile
import time
from pathlib import Path


def run(*args):
    return subprocess.check_output(["docker", *args], stderr=subprocess.STDOUT, text=True).strip()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default="ats-postgres-test")
    ap.add_argument("--user", default="postgres")
    ap.add_argument("--database", default="ats")
    args = ap.parse_args()
    restore = "ats-pitr-drill-" + str(int(time.time()))
    root = Path(tempfile.mkdtemp(prefix="ats-pitr-"))
    backup = "/tmp/ats-pitr-" + str(int(time.time()))

    def sql(statement, container=None):
        return run(
            "exec",
            container or args.source,
            "psql",
            "-U",
            args.user,
            "-d",
            args.database,
            "-At",
            "-c",
            statement,
        )

    def ready(container):
        for _ in range(80):
            try:
                run("exec", container, "pg_isready", "-U", args.user)
                return
            except subprocess.CalledProcessError:
                time.sleep(0.25)
        raise RuntimeError("POSTGRES_READY_TIMEOUT")

    try:
        sql("ALTER SYSTEM SET archive_mode='on'")
        command = "mkdir -p /var/lib/postgresql/data/wal_archive && test ! -f /var/lib/postgresql/data/wal_archive/%f && cp %p /var/lib/postgresql/data/wal_archive/%f"
        sql("ALTER SYSTEM SET archive_command='" + command + "'")
        run("restart", args.source)
        ready(args.source)
        sql(
            "DROP TABLE IF EXISTS pitr_drill_probe; CREATE TABLE pitr_drill_probe(value int); INSERT INTO pitr_drill_probe VALUES(1)"
        )
        run(
            "exec",
            args.source,
            "pg_basebackup",
            "-U",
            args.user,
            "-D",
            backup,
            "-Fp",
            "-Xs",
            "-c",
            "fast",
        )
        target = sql("SELECT clock_timestamp()")
        time.sleep(0.1)
        sql("INSERT INTO pitr_drill_probe VALUES(2)")
        segment = sql("SELECT pg_walfile_name(pg_current_wal_lsn())")
        sql("SELECT pg_switch_wal()")
        for _ in range(80):
            try:
                run(
                    "exec",
                    args.source,
                    "test",
                    "-f",
                    "/var/lib/postgresql/data/wal_archive/" + segment,
                )
                break
            except subprocess.CalledProcessError:
                time.sleep(0.25)
        else:
            raise RuntimeError("WAL_ARCHIVE_TIMEOUT")
        run("cp", args.source + ":" + backup, str(root / "base"))
        run("cp", args.source + ":/var/lib/postgresql/data/wal_archive", str(root / "archive"))
        (root / "archive").chmod(0o755)
        for file in (root / "archive").iterdir():
            file.chmod(0o644)
        auto = root / "base" / "postgresql.auto.conf"
        with auto.open("a") as file:
            file.write(
                "\narchive_mode='off'\nrestore_command='cp /archives/%f %p'\nrecovery_target_time='"
                + target
                + "'\nrecovery_target_action='promote'\n"
            )
        (root / "base" / "recovery.signal").touch()
        run(
            "create",
            "--name",
            restore,
            "--mount",
            f"type=bind,source={root / 'archive'},target=/archives,readonly",
            "postgres:17.7-bookworm",
        )
        run("cp", str(root / "base") + "/.", restore + ":/var/lib/postgresql/data")
        run("start", restore)
        ready(restore)
        count = sql("SELECT count(*) FROM pitr_drill_probe", restore)
        assert count == "1", "PITR did not stop before the second transaction"
        assert sql("SELECT pg_is_in_recovery()", restore) == "f"
        report = {
            "status": "PASS",
            "image": "postgres:17.7-bookworm",
            "target_utc": target,
            "restored_rows": 1,
            "source_rows": 2,
            "method": "base backup + archived WAL + recovery_target_time",
        }
        import json

        Path("docs/pitr-drill.json").write_text(json.dumps(report, indent=2))
        print("PITR drill PASS: restored one row; excluded later transaction.")
    finally:
        try:
            run("rm", "-f", "-v", restore)
        except subprocess.CalledProcessError:
            pass
        shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    main()
