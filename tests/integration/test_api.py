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
