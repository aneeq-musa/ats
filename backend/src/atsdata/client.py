"""Bounded Python SDK, sharing request validation with REST and MCP."""

import os

from atsdata.tools.schemas import OPERATIONS


class DataClient:
    def __init__(self):
        from atsdata.api.app import composition

        self.dispatcher, self.auth = composition()
        self.consumer, self.config = self.auth.authenticate(os.environ.get("ATS_API_KEY", ""))

    def call(self, operation, **arguments):
        return self.dispatcher.call(operation, arguments, self.consumer, self.config)

    def __getattr__(self, name):
        if name not in OPERATIONS:
            raise AttributeError(name)
        return lambda **arguments: self.call(name, **arguments)
