"""Refresh provider-reported asset reference fields without inferring missing values."""
from datetime import UTC, datetime
from urllib.parse import quote

from psycopg.types.json import Jsonb

from atsdata.service.provider_identity import provider_identifier
from atsdata.stores.postgres.db import connect


def refresh_asset_reference(service, instrument):
    item, result = service.instrument(instrument)
    if not item:
        raise ValueError('INSTRUMENT_NOT_FOUND')
    symbol = provider_identifier(service, item, 'alpaca')
    asset = service.transport('alpaca', 'GET',
                              'https://paper-api.alpaca.markets/v2/assets/' + quote(symbol, safe=''))
    if str(asset.get('symbol', '')).upper() != str(symbol).upper():
        raise ValueError('PROVIDER_SYMBOL_MISMATCH')
    increment = asset.get('price_increment')
    with connect() as c:
        row = c.execute('SELECT record FROM instruments WHERE instrument_id=%s FOR UPDATE',
                        (item['instrument_id'],)).fetchone()
        if not row:
            raise ValueError('INSTRUMENT_NOT_FOUND')
        record = row['record']
        if increment is not None:
            value = float(increment)
            if value > 0:
                record['tick_size'] = value
                record['tick_size_source'] = 'alpaca price_increment'
        if not record.get('currency') and asset.get('currency'):
            record['currency'] = asset['currency']
        record['reference_provenance'] = [p for p in record.get('reference_provenance', [])
                                          if p.get('provider') != 'alpaca']
        record['reference_provenance'].append({'provider': 'alpaca',
            'fetched_at': datetime.now(UTC).isoformat(),
            'fields': ['price_increment', 'currency']})
        c.execute('UPDATE instruments SET record=%s,updated_at=now() WHERE instrument_id=%s',
                  (Jsonb(record), item['instrument_id']))
