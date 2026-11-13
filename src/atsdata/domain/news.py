"""Conservative metadata-only news routing. Scores rank evidence, not sentiment."""

import html
import re

VERSION = "metadata-rules-v1"
AMBIGUOUS_SYMBOLS = {
    "ALL",
    "ARE",
    "COST",
    "FOR",
    "NOW",
    "OPEN",
    "TEAM",
    "LIFE",
    "GOOD",
    "TRUE",
    "PLAY",
    "FAST",
    "BEST",
    "HOPE",
    "LOVE",
    "NEXT",
    "CASH",
    "WORK",
}
GENERIC_NAME_PREFIXES = {
    "the",
    "bank",
    "first",
    "national",
    "global",
    "american",
    "united",
    "china",
    "international",
    "general",
    "public",
    "federal",
    "southern",
    "new",
    "world",
    "group",
}


def company_name(name):
    name = html.unescape(name or "")
    name = re.sub(r"\s*/NEW\s*$", "", name, flags=re.I)
    name = re.sub(r"\b(?:class\s+[a-z]|common\s+stock)\b.*$", "", name, flags=re.I)
    name = re.sub(
        r"\b(?:incorporated|corporation|company|limited|holdings|inc|corp|ltd|plc|co)\b\.?",
        "",
        name,
        flags=re.I,
    )
    name = re.sub(r"\s+COM\s*$", "", name, flags=re.I)
    return re.sub(r"\s+", " ", name).strip(" ,.-")


def mention(text, instrument, entities=(), related_symbols=()):
    text = html.unescape(re.sub(r"<[^>]+>", " ", text or ""))
    symbol = instrument.get("ticker") or ""
    names = [instrument.get("name", "")] + [
        e.get("name", "") for e in entities if e.get("symbol") == symbol
    ]
    prefix_match = False
    for name in names:
        alias = company_name(name)
        # Do not infer common-word brands from truncated multiword legal names.
        tokens = re.findall(r"\w+", alias)
        pattern = r"[\W_]+".join(re.escape(token) for token in tokens)
        if len(alias) >= 3 and pattern and re.search(r"(?<!\w)" + pattern + r"(?!\w)", text, re.I):
            return "company_name"
        # A shortened branded name needs affirmative vendor ticker association.
        if (
            symbol in related_symbols
            and len(tokens) > 1
            and len(tokens[0]) >= 4
            and tokens[0].casefold() not in GENERIC_NAME_PREFIXES
            and re.search(r"(?<!\w)" + re.escape(tokens[0]) + r"(?!\w)", text, re.I)
        ):
            prefix_match = True
    # Short / common-word symbols require an explicit ticker marker.
    if symbol and re.search(
        r"(?<!\w)(?:\$" + re.escape(symbol) + r"\b|\(" + re.escape(symbol) + r"\))", text
    ):
        return "ticker_marker"
    if (
        len(symbol) >= 3
        and symbol not in AMBIGUOUS_SYMBOLS
        and re.search(r"(?<![\w$])" + re.escape(symbol) + r"(?!\w)", text)
    ):
        if re.search(r"\b(?:shares?|stock|earnings|dividend|NASDAQ|NYSE)\b", text, re.I):
            return "ticker_with_market_context"
    return "vendor_confirmed_name_prefix" if prefix_match else None


def classify_article(row, instrument, peers=()):
    entities = row.get("entities", [])
    title = row.get("headline", "")
    summary = row.get("summary", "")
    symbols = row.get("related_symbols", [])
    title_match = mention(title, instrument, entities, symbols)
    category, score, reason, relation = "unrelated", 0.0, "NO_VERIFIED_RELATION", None
    evidence = {"selected_ticker": instrument.get("ticker")}
    if title_match:
        evidence.update(matched_in="headline", match=title_match)
        category, score, reason = (
            "company",
            0.95
            if title_match == "company_name"
            else 0.85
            if title_match == "vendor_confirmed_name_prefix"
            else 0.9,
            "HEADLINE_COMPANY_MENTION",
        )
    elif mention(summary, instrument, entities, symbols):
        evidence.update(matched_in="summary", match="selected_company")
        category, score, reason, relation = (
            "context",
            0.6,
            "SUMMARY_COMPANY_MENTION",
            "company_mention",
        )
    else:
        sector = (instrument.get("sector") or "").casefold()
        industry = (instrument.get("industry") or "").casefold()
        # Peer relationships come only from stored, PIT-filtered reference data.
        for peer in peers:
            if peer.get("instrument_id") == instrument.get("instrument_id"):
                continue
            same_industry = bool(industry and industry == (peer.get("industry") or "").casefold())
            same_sector = bool(sector and sector == (peer.get("sector") or "").casefold())
            if (same_sector or same_industry) and mention(title, peer, entities, symbols):
                category, score, reason = "context", 0.4, "VERIFIED_SECTOR_PEER_HEADLINE"
                relation = "industry_peer" if same_industry else "sector_peer"
                evidence.update(
                    matched_in="headline",
                    related_ticker=peer.get("ticker"),
                    sector=peer.get("sector"),
                    industry=peer.get("industry"),
                    reference_instrument=peer.get("instrument_id"),
                )
                break
        # Vendor entity industry is retained as evidence, without inventing competitors.
        if category == "unrelated":
            for entity in entities:
                group = (entity.get("industry") or "").casefold()
                if (
                    group
                    and group in {v for v in (sector, industry) if v}
                    and entity.get("symbol") != instrument.get("ticker")
                ):
                    other = {"ticker": entity.get("symbol"), "name": entity.get("name", "")}
                    if mention(title, other):
                        category, score, reason, relation = (
                            "context",
                            0.4,
                            "VENDOR_SECTOR_ENTITY_HEADLINE",
                            "sector_peer",
                        )
                        evidence.update(
                            matched_in="headline",
                            related_ticker=entity.get("symbol"),
                            vendor_industry=entity.get("industry"),
                        )
                        break
        if category == "unrelated":
            for label in (instrument.get("sector"), instrument.get("industry")):
                if (
                    label
                    and len(label) >= 4
                    and re.search(r"(?<!\w)" + re.escape(label) + r"(?!\w)", title, re.I)
                ):
                    category, score, reason, relation = (
                        "context",
                        0.4,
                        "SECTOR_HEADLINE_MENTION",
                        "sector",
                    )
                    evidence.update(matched_in="headline", sector_or_industry=label)
                    break
    return dict(
        row,
        category=category,
        relevance=score,
        relevance_method=VERSION,
        relevance_reason=reason,
        relevance_evidence=evidence,
        context_type=relation,
        selected_instrument=instrument.get("instrument_id"),
    )
