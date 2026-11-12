from math import isclose


def reconcile_prices(primary, secondary, tolerance_bps):
    if len({bar.feed for bar in [*primary, *secondary]}) > 1:
        raise ValueError("FEED_CLASS_MISMATCH")
    comparison = {b.session_date: b for b in secondary}
    max_close = 0.0
    max_volume = 0.0
    count = 0
    for b in primary:
        other = comparison.get(b.session_date)
        if not other:
            continue
        count += 1
        max_close = max(max_close, abs(b.close / other.close - 1) * 10000)
        if other.volume:
            max_volume = max(max_volume, abs(b.volume / other.volume - 1) * 100)
    return {
        "quality_grade": "DISPUTED"
        if max_close > tolerance_bps
        else "CROSS_VERIFIED"
        if count
        else "SINGLE_SOURCE",
        "max_deviation": {"close_bps": max_close, "volume_pct": max_volume},
        "compared": count,
    }


def compare_actions(primary, secondary):
    other = {(a["action_type"], a["ex_date"]): a for a in secondary}
    errors = []
    for a in primary:
        b = other.get((a["action_type"], a["ex_date"]))
        if b is None:
            errors.append("MISSING_ACTION")
        elif a["action_type"] in ("SPLIT", "REVERSE_SPLIT") and not isclose(
            float(a["ratio_from"]) / float(a["ratio_to"]),
            float(b["ratio_from"]) / float(b["ratio_to"]),
        ):
            errors.append("SPLIT_MISMATCH")
        elif a["action_type"] == "CASH_DIVIDEND" and a["amount"] != b.get("amount"):
            errors.append("DIVIDEND_MISMATCH")
    return errors
