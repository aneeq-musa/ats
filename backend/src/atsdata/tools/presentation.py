import json


def source_header(envelope, labels=None):
    labels = labels or {}
    entries = []
    for p in envelope["meta"].get("provenance", []):
        label = labels.get(p["provider"], p["provider"])
        age = (
            f"served from our store, originally fetched {p['fetched_at']}"
            if p["served_from"] == "STORE"
            else f"fetched now {p['fetched_at']}"
        )
        if p.get("last_fetched_at") and p["last_fetched_at"] != p["fetched_at"]:
            age += f" through {p['last_fetched_at']} (exact ranges in download)"
        fallback = "; is_fallback=true" if p.get("is_fallback") else ""
        entries.append(
            f"{label} ({p.get('feed', 'UNKNOWN')} feed), {age}; Quality: {p.get('quality_grade', 'UNVERIFIED')}{fallback}"
        )
    entries = list(dict.fromkeys(entries))
    warnings = ", ".join(w["code"] for w in envelope["meta"].get("warnings", [])) or "none"
    header = (
        "Sources: "
        + (" · ".join(entries) if entries else "No provider data available; Quality: UNVERIFIED")
        + " · Warnings: "
        + warnings
    )
    data = envelope["data"]
    if isinstance(data, list):
        news = [r for r in data if isinstance(r, dict) and "publisher" in r]
        for row in news:
            header += f"\n{row.get('publisher') or '(publisher unspecified)'} via {labels.get(row['provider'], row['provider'])}: {row.get('headline', '')}"
    return header


def serialize(value):
    return json.dumps(value, default=str, ensure_ascii=False, separators=(",", ":"))
