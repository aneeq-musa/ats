import logging
import sys

from atsdata.observability.ops import redact
from atsdata.ports.context import request_context


class RedactedFormatter(logging.Formatter):
    def format(self, record):
        context = request_context.get()
        return redact(
            {
                "level": record.levelname,
                "logger": record.name,
                "event": record.getMessage(),
                "request_id": getattr(record, "request_id", context.get("request_id")),
                "job_id": getattr(record, "job_id", context.get("job_id")),
            }
        )


def configure():
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(RedactedFormatter())
    logging.basicConfig(level=logging.INFO, handlers=[handler], force=True)
