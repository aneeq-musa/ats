"""The chart indicator catalog.

Indicators are rows in `chart_indicators`. The built-in ones are shipped as a pair of files in
`catalog/` (`<id>.json` for settings, `<id>.pine` for the formula) and synchronised on startup
without overwriting anything that was changed in the database.
"""

import json
from pathlib import Path

from psycopg.types.json import Json

from atsdata.stores.postgres.db import connect

DIRECTORY = Path(__file__).parent
# These three describe one calculation, so they are only ever replaced together.
CALCULATION = ("formula", "parameters", "inputs")
COLUMNS = (
    "name", "short_name", "category", "color", "length", "multiplier",
    "default_visible", "sort_order", "bounds", *CALCULATION,
)


def list_indicators():
    with connect() as conn:
        return conn.execute(
            """
            SELECT id, name, short_name AS short, category AS "group", color, formula,
                   length, multiplier, default_visible AS "defaultVisible", parameters, inputs,
                   NULLIF(bounds, '{}'::double precision[]) AS bounds
            FROM chart_indicators WHERE enabled ORDER BY sort_order, id
            """
        ).fetchall()


def load_definitions(directory=DIRECTORY / "catalog"):
    definitions = {}
    for path in directory.glob("*.json"):
        meta = json.loads(path.read_text(encoding="utf-8"))
        definitions[path.stem] = {
            "name": meta["name"],
            "short_name": meta["short"],
            "category": meta["group"],
            "color": meta["color"],
            "length": meta.get("length"),
            "multiplier": meta.get("multiplier"),
            "default_visible": meta.get("defaultVisible", False),
            "sort_order": meta["order"],
            "bounds": [float(value) for value in meta.get("bounds", [])],
            "formula": path.with_suffix(".pine").read_text(encoding="utf-8").strip(),
            "parameters": meta.get("parameters", {}),
            "inputs": meta.get("inputs", {}),
        }
    return dict(sorted(definitions.items(), key=lambda item: item[1]["sort_order"]))


def _same(row, definition, columns):
    # Input order is the order of the settings dialog, so it counts as a difference.
    return all(row[key] == definition[key] for key in columns) and (
        "inputs" not in columns or list(row["inputs"]) == list(definition["inputs"])
    )


def _adapt(column, value):
    return Json(value) if column in ("parameters", "inputs") else value


def _insert(conn, key, definition):
    conn.execute(
        f"INSERT INTO chart_indicators (id, {', '.join(COLUMNS)}) "
        f"VALUES (%s, {', '.join(['%s'] * len(COLUMNS))})",
        (key, *(_adapt(column, definition[column]) for column in COLUMNS)),
    )


def _update(conn, key, definition, columns):
    conn.execute(
        f"UPDATE chart_indicators SET {', '.join(f'{c} = %s' for c in columns)} WHERE id = %s",
        (*(_adapt(column, definition[column]) for column in columns), key),
    )


def sync_catalog(conn, catalog_existed, definitions=None):
    """Bring built-in rows up to date.

    `chart_indicator_seeds` remembers what was last shipped for each id. A column is updated only
    while the row still holds that value, so edits made in the database win. Rows deleted from the
    database stay deleted, and definitions that are new to this release are inserted.
    """
    definitions = load_definitions() if definitions is None else definitions
    shipped = {
        row["id"]: row["definition"]
        for row in conn.execute("SELECT id, definition FROM chart_indicator_seeds").fetchall()
    }
    # A catalog created before shipped definitions were recorded.
    untracked = catalog_existed and not shipped
    rows = {row["id"]: row for row in conn.execute("SELECT * FROM chart_indicators").fetchall()}
    legacy = _legacy_definitions() if untracked else []
    for key, definition in definitions.items():
        row = rows.get(key)
        before = shipped.get(key)
        if before is None:
            if row is None:
                if not untracked:
                    _insert(conn, key, definition)
            elif untracked and any(
                old["id"] == key
                and all(row[c] == old.get(c, "" if c == "formula" else {}) for c in CALCULATION)
                for old in legacy
            ):
                _update(conn, key, definition, CALCULATION)
        elif row is not None:
            changed: list[str] = []
            if _same(row, before, CALCULATION) and not _same(row, definition, CALCULATION):
                changed.extend(CALCULATION)
            changed.extend(
                column for column in COLUMNS
                if column not in CALCULATION
                and row[column] == before[column] and row[column] != definition[column]
            )
            if changed:
                _update(conn, key, definition, changed)
        conn.execute(
            "INSERT INTO chart_indicator_seeds (id, definition) VALUES (%s, %s) "
            "ON CONFLICT (id) DO UPDATE SET definition = EXCLUDED.definition",
            (key, Json(definition)),
        )


def _legacy_definitions():
    return json.loads((DIRECTORY / "catalog-legacy.json").read_text(encoding="utf-8"))


def upgrade_schema(conn):
    """Convert a catalog from before every indicator was a formula."""
    columns = {
        row["column_name"]: row["data_type"]
        for row in conn.execute(
            "SELECT column_name, data_type FROM information_schema.columns "
            "WHERE table_name = 'chart_indicators' AND table_schema = current_schema()"
        ).fetchall()
    }
    if columns.get("parameters") == "jsonb":
        # `json` keeps the authored key order, which the settings dialog follows.
        for column, limit in (("parameters", 16384), ("inputs", 32768)):
            conn.execute(f"""
                ALTER TABLE chart_indicators
                    DROP CONSTRAINT IF EXISTS chart_indicators_{column}_check,
                    ALTER COLUMN {column} DROP DEFAULT,
                    ALTER COLUMN {column} TYPE json USING {column}::json,
                    ALTER COLUMN {column} SET DEFAULT '{{}}',
                    ADD CONSTRAINT chart_indicators_{column}_check CHECK (
                        json_typeof({column}) = 'object' AND octet_length({column}::text) <= {limit}
                    )
            """)
    if "study" in columns:
        _convert_built_in_layers(conn)


def _convert_built_in_layers(conn):
    """Replace the former hard-coded `study` kinds with their formulas, keeping row settings."""
    definitions = load_definitions()
    originals = {row["id"]: row for row in _legacy_definitions() if row.get("study")}
    conn.execute("ALTER TABLE chart_indicators DROP CONSTRAINT IF EXISTS chart_indicators_check")
    for row in conn.execute("SELECT * FROM chart_indicators WHERE study IS NOT NULL").fetchall():
        definition = definitions[row["study"]]
        original = originals.get(row["study"], {}).get("inputs", {})
        inputs = dict(definition["inputs"])
        for key, value in row["inputs"].items():
            if value != original.get(key):
                inputs[key] = {**inputs.get(key, {}), **value}
        values = {
            "formula": definition["formula"],
            "parameters": {**definition["parameters"], **row["parameters"]},
            "inputs": inputs,
            "length": row["length"] if row["length"] is not None else definition["length"],
            "multiplier": row["multiplier"]
            if row["multiplier"] is not None else definition["multiplier"],
        }
        _update(conn, row["id"], values, list(values))
    conn.execute("ALTER TABLE chart_indicators DROP COLUMN study CASCADE")
    conn.execute("ALTER TABLE chart_indicators ALTER COLUMN formula SET NOT NULL")
