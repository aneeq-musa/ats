from contextvars import ContextVar

request_context: ContextVar[dict] = ContextVar("ats_request", default={})
