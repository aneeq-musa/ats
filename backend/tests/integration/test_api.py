import pytest
from fastapi.testclient import TestClient

from atsdata.api.app import create_app
from atsdata.api.auth import Auth
from atsdata.tools.bounds import Bounds
from atsdata.tools.dispatcher import Dispatcher
from atsdata.tools.schemas import OPERATIONS


def test_rest_auth_scopes_quotas_and_shared_schema(service, tmp_path, monkeypatch):
    monkeypatch.setenv("ATS_API_KEY", "synthetic-test-key")
    auth = Auth(
        {
            "consumers": {
                "test": {"key_env": "ATS_API_KEY", "scopes": ["read"], "requests_per_minute": 20}
            }
        }
    )
    dispatcher = Dispatcher(
        service, Bounds(tmp_path, "synthetic-test-key", service.dataset_config), auth
    )
    with TestClient(create_app(dispatcher, auth)) as client:
        assert client.get("/health").status_code == 200
        assert client.post("/v1/get_reference", json={"instrument": "AAPL"}).status_code == 401
        headers = {"Authorization": "Bearer synthetic-test-key"}
        response = client.post("/v1/get_reference", json={"instrument": "AAPL"}, headers=headers)
        assert response.status_code == 200 and response.json()["data"]["status"] == "resolved"
        assert (
            client.post("/v1/hydrate", json={"instrument": "AAPL"}, headers=headers).status_code
            == 403
        )
        assert (
            client.post(
                "/v1/get_bars", json={"instrument": "AAPL", "timeframe": "bad"}, headers=headers
            ).status_code
            == 422
        )
        schemas = client.get("/v1/schemas", headers=headers).json()
        assert {r["function"]["name"] for r in schemas} == set(OPERATIONS)
        assert (
            next(r for r in schemas if r["function"]["name"] == "get_bars")["function"][
                "parameters"
            ]
            == OPERATIONS["get_bars"].model_json_schema()
        )


def test_signed_pagination_download_and_response_cap(service, tmp_path):
    bounds = Bounds(
        tmp_path, "synthetic-test-key", dict(service.dataset_config, max_inline_rows=10)
    )
    dispatcher = Dispatcher(service, bounds)
    args = {
        "instrument": "AAPL",
        "timeframe": "1d",
        "start": "2023-01-01",
        "end": "2025-01-01",
        "max_wait_ms": 30000,
    }
    first = dispatcher.call("get_bars", args)
    assert len(first["data"]) == 10
    token = first["meta"]["page"]["next"]
    second = dispatcher.call("get_bars", dict(args, cursor=token))
    assert second["data"][0]["ts"] > first["data"][-1]["ts"]
    path = bounds.download(first["meta"]["download"]["url"].split("/")[-1])
    assert path.exists() and path.suffix == ".parquet"
    with pytest.raises(ValueError):
        bounds.verify(token + "tamper")


def test_indicator_catalog_reads_enabled_database_rows(service, tmp_path, monkeypatch):
    from atsdata.stores.postgres.db import connect, migrate

    monkeypatch.setenv("ATS_API_KEY", "indicator-read-key")
    monkeypatch.setenv("ATS_LIVE_KEY", "indicator-live-key")
    auth = Auth(
        {
            "consumers": {
                "reader": {"key_env": "ATS_API_KEY", "scopes": ["read"], "requests_per_minute": 20},
                "live": {"key_env": "ATS_LIVE_KEY", "scopes": ["live"], "requests_per_minute": 20},
            }
        }
    )
    dispatcher = Dispatcher(
        service, Bounds(tmp_path, "indicator-read-key", service.dataset_config), auth
    )
    headers = {"Authorization": "Bearer indicator-read-key"}
    endpoint = "/v1/indicators"
    new_id = "integration-smoothed-range"
    formula = 'indicator("Range")\nplot(ta.sma(high - low, length))'

    try:
        with TestClient(create_app(dispatcher, auth)) as client:
            assert client.get(endpoint).status_code == 401
            assert client.get(
                endpoint, headers={"Authorization": "Bearer indicator-live-key"}
            ).status_code == 403
            catalog = {row["id"]: row for row in client.get(endpoint, headers=headers).json()}
            assert catalog["macd"]["parameters"]["fast"] == 12
            with connect() as conn:
                conn.execute(
                    """
                    INSERT INTO chart_indicators
                        (id, name, short_name, category, color, formula, length)
                    VALUES (%s, 'Smoothed Range', 'Range', 'Volatility', '#087d70', %s, 14)
                    """,
                    (new_id, formula),
                )
            result = {row["id"]: row for row in client.get(endpoint, headers=headers).json()}
            assert result[new_id]["formula"] == formula
            with connect() as conn:
                conn.execute(
                    "UPDATE chart_indicators SET enabled = false, length = 20 WHERE id = %s",
                    (new_id,),
                )
            migrate()
            assert all(
                row["id"] != new_id for row in client.get(endpoint, headers=headers).json()
            )
            with connect() as conn:
                conn.execute("UPDATE chart_indicators SET enabled = true WHERE id = %s", (new_id,))
            result = {row["id"]: row for row in client.get(endpoint, headers=headers).json()}
            assert result[new_id]["length"] == 20
    finally:
        with connect() as conn:
            conn.execute("DELETE FROM chart_indicators WHERE id = %s", (new_id,))
