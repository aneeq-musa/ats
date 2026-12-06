from atsdata.domain.models import HistoryNotAvailable, ProviderUnavailable


class BarsRouter:
    """Config-selected adapters; feed compatibility is checked before any call."""

    def __init__(self, providers, config, feed=None, provider=None, explicit=False):
        self.providers = providers
        self.config = config
        self.primary = config["routing"]["bars"]["primary"]
        self.id = self.primary
        self.feed = feed or providers[self.primary].feed
        self.is_fallback = False
        self.selected_provider = provider
        self.explicit = explicit

    def for_feed(self, feed, provider=None, explicit=False):
        return BarsRouter(self.providers, self.config, feed, provider, explicit)

    def choose_provider(self, feed):
        route = self.config["routing"]["bars"]
        for name in [route["primary"], *route.get("fallback", [])]:
            if self.supports_provider(feed, name):
                return name
        return None

    def supports_provider(self, feed, name):
        if name not in self.providers or not self.config["providers"].get(name, {}).get("enabled"):
            return False
        provider = self.providers[name]
        if hasattr(provider, "for_feed"):
            try:
                provider.for_feed(feed)
                return True
            except ValueError:
                return False
        return provider.feed == feed

    def supports_feed(self, feed):
        route = self.config["routing"]["bars"]
        names = [self.selected_provider] if self.selected_provider else [route["primary"], *route.get("fallback", [])]
        for name in names:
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
        return self.providers[self.selected_provider or self.primary].limits()

    def fetch_bars(self, *args, **kwargs):
        symbols = kwargs.pop("provider_symbols", {})
        calendar = kwargs.pop("calendar", None)
        route = self.config["routing"]["bars"]
        names = [self.selected_provider] if self.selected_provider else [route["primary"], *route.get("fallback", [])]
        for name in names:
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
            if calendar is not None:
                from copy import copy

                p = copy(p)
                p.calendar = calendar
            try:
                provider_args = (symbols.get(name, args[0]), *args[1:]) if args else args
                rows = p.fetch_bars(*provider_args, **kwargs)
            except (ProviderUnavailable, HistoryNotAvailable):
                continue
            if any(r.feed != self.feed for r in rows):
                raise ValueError("FEED_PURITY_VIOLATION")
            self.id = name
            self.is_fallback = name != self.primary and not self.explicit
            if self.is_fallback:
                for r in rows:
                    r.flags.append("FALLBACK")
            return rows
        raise ProviderUnavailable("No compatible provider available for requested feed")
