"""Provider-specific identifiers for acquisition, with legacy compatibility."""

from datetime import UTC, datetime


def provider_identifier(service, instrument, provider, identifier_type="SYMBOL"):
    mappings = getattr(service, "provider_mappings", None)
    if mappings:
        row = mappings.get(instrument["instrument_id"], provider, identifier_type,
                           datetime.now(UTC).date())
        if row:
            return row["identifier_value"]
    # Existing installations have not yet verified provider mappings. Preserve
    # their old behavior; a ticker fallback is not a verified mapping.
    return instrument.get("cik") if identifier_type == "CIK" else instrument.get("ticker")
