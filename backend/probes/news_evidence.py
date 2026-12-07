"""Inspect existing measured recordings; do not print credentials or article bodies."""

import json
from pathlib import Path

for name in ("news_aapl", "finnhub_news", "marketaux_news"):
    body = json.loads(Path(f"tests/fixtures/{name}.json").read_text())["body"]
    rows = body if isinstance(body, list) else body.get("news", body.get("data", []))
    result = {"fixture": name, "rows": len(rows)}
    if name == "news_aapl":
        result["symbol_lists"] = sum(isinstance(r.get("symbols"), list) for r in rows)
    elif name == "finnhub_news":
        result["related_strings"] = sum(isinstance(r.get("related"), str) for r in rows)
    else:
        entities = [e for r in rows for e in r.get("entities", [])]
        result["entity_fields"] = sorted(set().union(*(e.keys() for e in entities)))
        result["match_scores_above_one"] = sum(e.get("match_score", 0) > 1 for e in entities)
        result["title_highlights"] = sum(
            h.get("highlighted_in") == "title" for e in entities for h in e.get("highlights", [])
        )
    print(json.dumps(result))
