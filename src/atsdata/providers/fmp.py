class FMPReference:
    id = "fmp"

    def __init__(self, transport, metadata):
        self.transport = transport
        self.metadata = metadata

    def profile(self, symbol):
        rows = self.transport(
            self.id,
            "GET",
            "https://financialmodelingprep.com/stable/profile",
            params={"symbol": symbol},
        )
        return rows[0] if rows else None

    def limits(self):
        return self.metadata
