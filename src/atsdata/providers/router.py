from atsdata.domain.models import HistoryNotAvailable, ProviderUnavailable


class BarsRouter:
    """Config-selected adapters; feed compatibility is checked before any call."""

    def __init__(self, providers, config, feed=None):
        self.providers = providers
        self.config = config
        self.primary = config["routing"]["bars"]["primary"]
        self.id = self.primary
        self.feed = feed or providers[self.primary].feed
        self.is_fallback = False

    def for_feed(self, feed):
        return BarsRouter(self.providers, self.config, feed)

    def supports_feed(self, feed):
        route = self.config["routing"]["bars"]
        for name in [route["primary"], *route.get("fallback", [])]:
            p = self.providers[name]
            if not self.config["providers"][name]["enabled"]:
                continue
            if hasattr(p, "for_feed"):
                try:
                    p.for_feed(feed)
                    return True
                except ValueError:
                    pass
            elif p.feed == feed:
                return True
        return False

    def limits(self):
        return self.providers[self.primary].limits()

    def fetch_bars(self, *args, **kwargs):
        route = self.config["routing"]["bars"]
        for name in [route["primary"], *route.get("fallback", [])]:
            if not self.config["providers"][name]["enabled"]:
                continue
            p = self.providers[name]
            if hasattr(p, "for_feed"):
                try:
                    p = p.for_feed(self.feed)
                except ValueError:
                    continue
            elif p.feed != self.feed:
                continue
            try:
                rows = p.fetch_bars(*args, **kwargs)
            except (ProviderUnavailable, HistoryNotAvailable):
                continue
            if any(r.feed != self.feed for r in rows):
                raise ValueError("FEED_PURITY_VIOLATION")
            self.id = name
            self.is_fallback = name != self.primary
            if self.is_fallback:
                for r in rows:
                    r.flags.append("FALLBACK")
            return rows
        raise ProviderUnavailable("No compatible provider available for requested feed")
