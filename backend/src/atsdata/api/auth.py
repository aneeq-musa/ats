import hmac
import os
from uuid import uuid4

from atsdata.stores.postgres.db import connect


class AccessDenied(Exception):
    pass


class ConsumerLimit(Exception):
    pass


class Auth:
    def __init__(self, config):
        self.config = config

    def authenticate(self, key):
        for name, config in self.config["consumers"].items():
            expected = os.environ.get(config["key_env"], "")
            if expected and hmac.compare_digest(key, expected):
                return name, config
        raise AccessDenied("INVALID_API_KEY")

    def check(self, consumer, config, operation):
        scope = (
            "hydrate" if operation == "hydrate" else "live" if operation == "subscribe" else "read"
        )
        if scope not in config["scopes"]:
            raise AccessDenied("SCOPE_REQUIRED")
        with connect() as c:
            row = c.execute(
                """INSERT INTO consumer_usage(consumer,minute,calls) VALUES(%s,date_trunc('minute',now()),1)
              ON CONFLICT(consumer,minute) DO UPDATE SET calls=consumer_usage.calls+1 RETURNING calls""",
                (consumer,),
            ).fetchone()
            if row["calls"] > config["requests_per_minute"]:
                raise ConsumerLimit("CONSUMER_RATE_LIMIT")
            request_id = uuid4().hex
            c.execute(
                "INSERT INTO audit(consumer,request_id,operation) VALUES(%s,%s,%s)",
                (consumer, request_id, operation),
            )
        return request_id
