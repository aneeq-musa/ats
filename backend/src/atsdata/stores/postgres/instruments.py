from datetime import date

from psycopg.types.json import Jsonb

from atsdata.domain.models import Identifier, Instrument
from atsdata.stores.postgres.db import connect


class Instruments:
    def save(self, instrument: Instrument, identifiers: list[Identifier]):
        with connect() as conn:
            conn.execute(
                """INSERT INTO instruments(instrument_id,ticker,name,record) VALUES(%s,%s,%s,%s)
              ON CONFLICT(instrument_id) DO UPDATE SET ticker=excluded.ticker,name=excluded.name,
              record=excluded.record,updated_at=now()""",
                (
                    instrument.instrument_id,
                    instrument.ticker,
                    instrument.name,
                    Jsonb(instrument.model_dump(mode="json")),
                ),
            )
            for i in identifiers:
                conn.execute(
                    """INSERT INTO instrument_identifier VALUES(%s,%s,%s,%s,%s,%s)
                  ON CONFLICT DO NOTHING""",
                    (i.instrument_id, i.id_type, i.id_value, i.valid_from, i.valid_to, i.source),
                )

    def search(self, query: str, as_of: date | None = None) -> list[Instrument]:
        as_of = as_of or date.today()
        with connect() as conn:
            exact = conn.execute(
                """WITH matches AS (
                SELECT DISTINCT i.instrument_id FROM instruments i LEFT JOIN instrument_identifier x
                USING(instrument_id) WHERE i.instrument_id=%s OR upper(i.ticker)=upper(%s) OR
                (upper(x.id_value)=upper(%s) AND (%s::date IS NULL OR
                  (x.valid_from IS NULL OR x.valid_from<=%s::date) AND (x.valid_to IS NULL OR x.valid_to>%s::date)))
              ) SELECT DISTINCT canonical.record FROM matches m
              LEFT JOIN instrument_identity_alias a ON a.alias_id=m.instrument_id
              JOIN instruments canonical ON canonical.instrument_id=COALESCE(a.canonical_id,m.instrument_id)""",
                (query, query, query, as_of, as_of, as_of),
            ).fetchall()
            if not exact:
                exact = conn.execute(
                    """SELECT DISTINCT canonical.record FROM instruments i
                    LEFT JOIN instrument_identity_alias a ON a.alias_id=i.instrument_id
                    JOIN instruments canonical ON canonical.instrument_id=COALESCE(a.canonical_id,i.instrument_id)
                    WHERE i.name ILIKE %s LIMIT 20""",
                    ("%" + query + "%",),
                ).fetchall()
        return [Instrument.model_validate(r["record"]) for r in exact]

    def news_peers(self) -> list[Instrument]:
        # Bounded by the enriched local registry; no new vendor calls per article.
        with connect() as conn:
            rows = conn.execute(
                "SELECT record FROM instruments WHERE record->>'sector' IS NOT NULL OR record->>'industry' IS NOT NULL"
            ).fetchall()
        return [Instrument.model_validate(row["record"]) for row in rows]
