"""Verified provider identifiers; selection never guesses based on a ticker."""

from datetime import date, datetime

from atsdata.stores.postgres.db import connect


class ProviderMappings:
    def __init__(self, config):
        self.providers = config["providers"]

    def catalog(self):
        """Advertise configured capabilities without claiming credentials or health."""
        return [
            {"provider_id": name, "label": details.get("label", name),
             "enabled": details.get("enabled", False),
             "capabilities": list(details.get("capabilities", []))}
            for name, details in sorted(self.providers.items())
        ]

    def add(self, instrument_id: str, provider_id: str, identifier_type: str,
            identifier_value: str, verification_source: str, verified_at: datetime,
            valid_from: date | None = None, valid_to: date | None = None):
        if provider_id not in self.providers:
            raise ValueError("UNKNOWN_PROVIDER")
        if not all((instrument_id, identifier_type, identifier_value, verification_source)):
            raise ValueError("MAPPING_REQUIRES_EVIDENCE")
        if verified_at.tzinfo is None:
            raise ValueError("VERIFICATION_TIME_REQUIRES_TIMEZONE")
        with connect() as c:
            return c.execute(
                """INSERT INTO instrument_provider_mapping
                (instrument_id,provider_id,identifier_type,identifier_value,verification_source,
                 verified_at,valid_from,valid_to) VALUES(%s,%s,%s,%s,%s,%s,%s,%s)
                RETURNING mapping_id""",
                (instrument_id, provider_id, identifier_type, identifier_value,
                 verification_source, verified_at, valid_from, valid_to),
            ).fetchone()["mapping_id"]

    def get(self, instrument_id: str, provider_id: str, identifier_type: str, as_of: date):
        if provider_id not in self.providers:
            raise ValueError("UNKNOWN_PROVIDER")
        with connect() as c:
            rows = c.execute(
                """SELECT * FROM instrument_provider_mapping
                WHERE instrument_id=%s AND provider_id=%s AND identifier_type=%s
                  AND (valid_from IS NULL OR valid_from<=%s)
                  AND (valid_to IS NULL OR valid_to>%s)
                ORDER BY mapping_id""",
                (instrument_id, provider_id, identifier_type, as_of, as_of),
            ).fetchall()
        if len(rows) > 1:
            raise ValueError("AMBIGUOUS_PROVIDER_MAPPING")
        return rows[0] if rows else None

    def for_instrument(self, instrument_id: str):
        with connect() as c:
            return c.execute(
                """SELECT provider_id,identifier_type,identifier_value,valid_from,valid_to,
                          verification_source,verified_at
                FROM instrument_provider_mapping WHERE instrument_id=%s
                ORDER BY provider_id,identifier_type,valid_from NULLS FIRST""",
                (instrument_id,),
            ).fetchall()
