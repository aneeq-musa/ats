import os
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn
import yaml
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, StreamingResponse
from pydantic import ValidationError

from atsdata.api.auth import AccessDenied, Auth, ConsumerLimit
from atsdata.domain.models import ProviderError
from atsdata.observability.ops import metrics, status
from atsdata.ports.context import request_context
from atsdata.runtime import create_service
from atsdata.stores.postgres.indicators import list_indicators
from atsdata.tools.bounds import Bounds
from atsdata.tools.dispatcher import Dispatcher
from atsdata.tools.mcp_server import create_mcp
from atsdata.tools.schemas import OPERATIONS, SubscribeRequest, function_schemas


def composition():
    service = create_service()
    key = os.environ.get("ATS_API_KEY", "")
    if not key:
        raise RuntimeError("Run python scripts/bootstrap.py to create the local consumer key")
    auth = Auth(yaml.safe_load(Path("config/consumers.yaml").read_text()))
    return Dispatcher(
        service,
        Bounds(os.environ.get("PARQUET_ROOT", "data/parquet"), key, service.dataset_config),
        auth,
    ), auth


def create_app(dispatcher=None, auth=None):
    if dispatcher is None:
        dispatcher, auth = composition()
    server = create_mcp(dispatcher)
    mcp_app = server.streamable_http_app(
        streamable_http_path="/mcp", json_response=True, stateless_http=True, host="127.0.0.1"
    )

    @asynccontextmanager
    async def lifespan(app):
        async with mcp_app.router.lifespan_context(mcp_app):
            yield

    app = FastAPI(title="ATS data foundation", version="1", lifespan=lifespan)

    @app.middleware("http")
    async def authenticate(request, call_next):
        if request.url.path == "/health":
            return await call_next(request)
        key = request.headers.get("authorization", "").removeprefix("Bearer ")
        try:
            consumer, config = auth.authenticate(key)
        except AccessDenied:
            return JSONResponse({"error": "INVALID_API_KEY"}, status_code=401)
        token = request_context.set({"consumer": consumer, "consumer_config": config})
        try:
            return await call_next(request)
        finally:
            request_context.reset(token)

    @app.exception_handler(ProviderError)
    async def provider_error(request, exc):
        return JSONResponse({"error": exc.code}, status_code=503)

    @app.exception_handler(ValueError)
    async def invalid(request, exc):
        return JSONResponse({"error": "INVALID_REQUEST"}, status_code=400)

    @app.exception_handler(AccessDenied)
    async def denied(request, exc):
        return JSONResponse({"error": "SCOPE_REQUIRED"}, status_code=403)

    @app.exception_handler(ConsumerLimit)
    async def limited(request, exc):
        return JSONResponse({"error": "CONSUMER_RATE_LIMIT"}, status_code=429)

    @app.get("/health")
    def health():
        return {"status": "ok", "schema_version": 1}

    @app.get("/v1/indicators")
    def indicators():
        context = request_context.get()
        auth.check(context["consumer"], context["consumer_config"], "indicators")
        return [
            {key: value for key, value in row.items() if value is not None}
            for row in list_indicators()
        ]

    @app.get("/v1/schemas")
    def schemas():
        return function_schemas()

    def endpoint_for(operation, model):
        def endpoint(payload):
            ctx = request_context.get()
            try:
                return dispatcher.call(
                    operation,
                    payload.model_dump(exclude_none=True),
                    ctx["consumer"],
                    ctx["consumer_config"],
                )
            except ValidationError:
                raise HTTPException(422, "INVALID_REQUEST") from None

        endpoint.__annotations__ = {"payload": model}
        endpoint.__name__ = operation
        return endpoint

    for name, model in OPERATIONS.items():
        app.post("/v1/" + name)(endpoint_for(name, model))

    @app.post("/v1/stream")
    def live_stream(payload: SubscribeRequest):
        context = request_context.get()
        subscription = dispatcher.call(
            "subscribe",
            payload.model_dump(exclude_none=True),
            context["consumer"],
            context["consumer_config"],
        )
        if subscription["data"]["status"] != "SUBSCRIBED":
            return JSONResponse(subscription, status_code=409)

        async def events():
            from atsdata.tools.presentation import serialize

            async for event in subscription:
                yield "data: " + serialize(event) + "\n\n"

        return StreamingResponse(events(), media_type="text/event-stream")

    @app.get("/v1/download/{token}")
    def download(token):
        file = dispatcher.bounds.download(token)
        if not file.exists():
            raise HTTPException(404, "EXPORT_NOT_FOUND")
        return FileResponse(file, filename=file.name)

    @app.get("/v1/ops/status")
    def operations_status():
        if "admin" not in request_context.get()["consumer_config"]["scopes"]:
            raise AccessDenied()
        return status()

    @app.get("/metrics")
    def prometheus():
        if "admin" not in request_context.get()["consumer_config"]["scopes"]:
            raise AccessDenied()
        return PlainTextResponse(metrics())

    app.mount("/", mcp_app)
    return app


def main():
    uvicorn.run(create_app(), host="0.0.0.0", port=8000, access_log=False)


if __name__ == "__main__":
    main()
