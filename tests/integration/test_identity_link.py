from datetime import UTC, datetime

import pytest

from atsdata.domain.models import Identifier, Instrument
from atsdata.stores.postgres.db import connect
from atsdata.stores.postgres.identity_link import link_empty_sec_alias


def duplicate(service):
    original = service.resolver.repository.search("AAPL")[0]
    original.cik = None
    original.source = "alpaca"
    service.resolver.repository.save(original, [])
    sec = Instrument(instrument_id="reviewed-sec-aapl", issuer_id="CIK:320193", ticker="AAPL",
                     name="Apple Inc.", cik="320193", primary_exchange=original.primary_exchange,
                     source="sec_edgar", fetched_at=datetime.now(UTC))
    service.resolver.repository.save(sec, [Identifier(instrument_id=sec.instrument_id,
        id_type="CIK", id_value="320193", source="sec_edgar")])
    return original, sec


def test_reviewed_empty_alias_resolves_to_existing_instrument_without_rewriting_bars(service):
    original, sec = duplicate(service)
    assert service.resolver.resolve("AAPL")["status"] == "ambiguous"
    link_empty_sec_alias(original.instrument_id, sec.instrument_id, "reviewed fixture")
    for query in ("AAPL", "320193", sec.instrument_id, original.instrument_id):
        result = service.resolver.resolve(query)
        assert result["status"] == "resolved"
        assert result["instrument"]["instrument_id"] == original.instrument_id
        assert result["instrument"]["cik"] == "320193"
    with connect() as c:
        assert c.execute("SELECT count(*) AS n FROM instruments WHERE instrument_id=ANY(%s)",
                         ([original.instrument_id, sec.instrument_id],)).fetchone()["n"] == 2


def test_link_refuses_an_alias_with_stored_data(service):
    original, sec = duplicate(service)
    service.records.save(sec.instrument_id, "news", "marketaux", [{
        "natural_key": "news", "event_time": "2026-01-01T00:00:00Z",
        "available_at": "2026-01-01T00:00:00Z"}])
    with pytest.raises(ValueError, match="ALIAS_HAS_DATA_REQUIRES_MIGRATION"):
        link_empty_sec_alias(original.instrument_id, sec.instrument_id, "reviewed fixture")
    assert service.resolver.resolve("AAPL")["status"] == "ambiguous"
