import time

from atsdata.ports.context import request_context
from atsdata.tools.schemas import OPERATIONS


class Dispatcher:
    def __init__(self, service, bounds, auth=None):
        self.service = service
        self.bounds = bounds
        self.auth = auth

    def call(self, operation, arguments, consumer="local", consumer_config=None):
        started = time.monotonic()
        if operation not in OPERATIONS:
            raise ValueError("UNKNOWN_TOOL")
        request = OPERATIONS[operation].model_validate(arguments)
        validated = request.model_dump(exclude_none=True)
        request_id = None
        if self.auth and consumer_config:
            request_id = self.auth.check(consumer, consumer_config, operation)
        parameters = {k: v for k, v in validated.items() if k != "cursor"}
        if operation == "subscribe":
            parameters["consumer"] = consumer
        context = request_context.get().copy()
        context.update(consumer=consumer, request_id=request_id, operation=operation)
        token = request_context.set(context)
        try:
            result = getattr(self.service, operation)(**parameters)
        finally:
            request_context.reset(token)
        result["meta"]["request_id"] = request_id
        result = self.bounds.apply(result, operation, validated)
        observer = getattr(self.service, "observer", None)
        if observer:
            observer(operation, time.monotonic() - started, result)
        return result
