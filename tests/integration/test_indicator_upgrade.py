from psycopg.types.json import Json

from atsdata.stores.postgres.db import connect, migrate
from atsdata.stores.postgres.indicators import (
    _legacy_definitions,
    list_indicators,
    load_definitions,
    sync_catalog,
    upgrade_schema,
)

ORIGINAL_TABLE = """
CREATE TABLE chart_indicators (
 id text PRIMARY KEY, name text NOT NULL, short_name text NOT NULL, category text NOT NULL,
 color text NOT NULL, study text CHECK (study IN ('sma-high','sma-low','fib','fibonacci-levels',
 'support-resistance','profile','supertrend')),
 formula text, length integer, multiplier double precision,
 parameters jsonb NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(parameters) = 'object'),
 inputs jsonb NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(inputs) = 'object'),
 bounds double precision[] NOT NULL DEFAULT '{}', default_visible boolean NOT NULL DEFAULT false,
 enabled boolean NOT NULL DEFAULT true, sort_order integer NOT NULL DEFAULT 100,
 CHECK ((study IS NULL) <> (formula IS NULL))
);
CREATE TABLE chart_indicator_seeds (id text PRIMARY KEY, definition json NOT NULL);
"""


def rows(conn):
    return {row["id"]: row for row in conn.execute("SELECT * FROM chart_indicators").fetchall()}


def isolated(conn):
    conn.execute("DROP SCHEMA IF EXISTS indicator_upgrade CASCADE")
    conn.execute("CREATE SCHEMA indicator_upgrade")
    conn.execute("SET LOCAL search_path TO indicator_upgrade")


def test_original_catalog_upgrades_without_losing_database_edits():
    migrate()
    definitions = load_definitions()
    originals = {}
    for old in _legacy_definitions():
        originals.setdefault(old["id"], old)
    with connect() as conn:
        isolated(conn)
        conn.execute(ORIGINAL_TABLE)
        for order, (key, definition) in enumerate(definitions.items(), 1):
            if key == "wma":  # deleted from the database before the upgrade
                continue
            old = originals[key]
            conn.execute(
                "INSERT INTO chart_indicators (id,name,short_name,category,color,study,formula,"
                "length,multiplier,parameters,inputs,sort_order) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (key, definition["name"], definition["short_name"], definition["category"],
                 definition["color"], old.get("study"), old.get("formula"), old.get("length"),
                 old.get("multiplier"), Json(old.get("parameters", {})),
                 Json(old.get("inputs", {})), order),
            )
        conn.execute("UPDATE chart_indicators SET formula = 'custom formula' WHERE id = 'cci'")
        conn.execute("UPDATE chart_indicators SET length = 42, enabled = false WHERE id = 'rsi'")
        conn.execute("UPDATE chart_indicators SET length = 7, multiplier = 5 WHERE id = 'supertrend'")
        conn.execute(
            "INSERT INTO chart_indicators (id,name,short_name,category,color,study,length) "
            "VALUES ('my-levels','Mine','Mine','Chart layers','#000000','support-resistance',33)"
        )
        for _ in range(2):
            upgrade_schema(conn)
            sync_catalog(conn, True)
        actual = rows(conn)
        assert "wma" not in actual
        assert actual["cci"]["formula"] == "custom formula"
        assert actual["rsi"]["length"] == 42 and actual["rsi"]["enabled"] is False
        assert actual["rsi"]["formula"] == definitions["rsi"]["formula"]
        assert (actual["supertrend"]["length"], actual["supertrend"]["multiplier"]) == (7, 5)
        assert actual["my-levels"]["formula"] == definitions["support-resistance"]["formula"]
        assert actual["my-levels"]["length"] == 33
        assert "study" not in actual["my-levels"]
        for key in definitions:
            if key not in ("wma", "cci"):
                assert actual[key]["formula"] == definitions[key]["formula"], key
                assert list(actual[key]["inputs"]) == list(definitions[key]["inputs"]), key
        conn.execute("DROP SCHEMA indicator_upgrade CASCADE")


def test_later_releases_update_untouched_rows_and_add_new_indicators():
    definitions = load_definitions()
    with connect() as conn:
        isolated(conn)
        conn.execute(
            "CREATE TABLE chart_indicators (LIKE public.chart_indicators INCLUDING ALL);"
            "CREATE TABLE chart_indicator_seeds (LIKE public.chart_indicator_seeds INCLUDING ALL)"
        )
        sync_catalog(conn, False)
        assert set(rows(conn)) == set(definitions)
        conn.execute("DELETE FROM chart_indicators WHERE id = 'wma'")
        conn.execute("UPDATE chart_indicators SET length = 99 WHERE id = 'ema'")
        conn.execute("UPDATE chart_indicators SET formula = 'custom formula' WHERE id = 'obv'")
        release = {key: dict(value) for key, value in definitions.items()}
        for key in ("ema", "obv", "wma"):
            release[key].update(formula='indicator("Next")\nplot(close)', length=21, name="Next")
        release["added"] = {**release["ema"], "sort_order": 99}
        sync_catalog(conn, True, release)
        actual = rows(conn)
        assert "wma" not in actual and "added" in actual
        assert actual["ema"]["formula"] == release["ema"]["formula"]
        assert actual["ema"]["length"] == 99 and actual["ema"]["name"] == "Next"
        assert actual["obv"]["formula"] == "custom formula" and actual["obv"]["name"] == "Next"
        conn.execute("DROP SCHEMA indicator_upgrade CASCADE")


def test_catalog_lists_formulas_with_ordered_inputs():
    migrate()
    listed = {row["id"]: row for row in list_indicators()}
    for key, definition in load_definitions().items():
        assert listed[key]["formula"]
        assert list(listed[key]["inputs"]) == list(definition["inputs"])
