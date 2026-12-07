"""Legacy background discovery cannot add instruments without Data Center approval."""
import pytest

from atsdata.runtime import create_service
from atsdata.stores.postgres.db import connect


def test_runtime_rejects_unreviewed_discovery(service, monkeypatch, tmp_path):
    monkeypatch.setenv('PARQUET_ROOT',str(tmp_path))
    with connect() as c: before=c.execute('SELECT count(*) AS n FROM instruments').fetchone()['n']
    runtime=create_service(1)
    with pytest.raises(ValueError,match='INSTRUMENT_DISCOVERY_REQUIRES_DATA_CENTER_APPROVAL'):
        runtime.enrich('W')
    with connect() as c: after=c.execute('SELECT count(*) AS n FROM instruments').fetchone()['n']
    assert after==before
