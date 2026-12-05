"""PIT-safe derived facts from already-filtered reported periods; no inferred missing quarters."""

from datetime import date, timedelta


def ttm(facts, concept, unit):
    unique: dict[tuple, dict] = {}
    for f in facts:
        if f.get("concept") != concept or f.get("unit") != unit or not f.get("period_start"):
            continue
        key = (f["period_start"], f["period_end"])
        if key not in unique or f["available_at"] > unique[key]["available_at"]:
            unique[key] = f
    quarters = {}
    groups: dict[str, list[dict]] = {}
    for (a, b), f in unique.items():
        days = (date.fromisoformat(b) - date.fromisoformat(a)).days + 1
        groups.setdefault(a, []).append(f)
        if 60 <= days <= 110:
            quarters[(a, b)] = {"start": a, "end": b, "value": float(f["value"]), "inputs": [f]}
    for a, periods in groups.items():
        ordered = sorted(periods, key=lambda f: f["period_end"])
        for previous, current in zip(ordered, ordered[1:]):
            start = date.fromisoformat(previous["period_end"]) + timedelta(days=1)
            end = date.fromisoformat(current["period_end"])
            if 60 <= (end - start).days + 1 <= 110:
                quarters.setdefault(
                    (start.isoformat(), end.isoformat()),
                    {
                        "start": start.isoformat(),
                        "end": end.isoformat(),
                        "value": float(current["value"]) - float(previous["value"]),
                        "inputs": [previous, current],
                    },
                )
    ordered = sorted(quarters.values(), key=lambda q: q["end"], reverse=True)
    if len(ordered) < 4:
        return None
    chosen = ordered[:4]
    for newer, older in zip(chosen, chosen[1:]):
        if date.fromisoformat(older["end"]) + timedelta(days=1) != date.fromisoformat(
            newer["start"]
        ):
            return None
    inputs = [f for q in chosen for f in q["inputs"]]
    return {
        "concept": concept + "_ttm",
        "value": sum(q["value"] for q in chosen),
        "unit": unit,
        "period_start": chosen[-1]["start"],
        "period_end": chosen[0]["end"],
        "fiscal_period": "TTM",
        "event_time": chosen[0]["end"] + "T00:00:00+00:00",
        "available_at": max(f["available_at"] for f in inputs),
        "provider": "ats_derived",
        "source_inputs": sorted({f["provider"] for f in inputs}),
        "accessions": sorted({f["accession"] for f in inputs}),
        "derivation": "Four contiguous reported quarters; cumulative periods differenced only at explicit reported boundaries",
    }


def derived(facts):
    output = {}
    for concept, unit in [
        ("revenue", "USD"),
        ("net_income", "USD"),
        ("operating_cash_flow", "USD"),
        ("eps_diluted", "USD/shares"),
    ]:
        result = ttm(facts, concept, unit)
        if result:
            output[result["concept"]] = result
    revenue = output.get("revenue_ttm")
    income = output.get("net_income_ttm")
    if revenue and income and revenue["period_end"] == income["period_end"] and revenue["value"]:
        output["net_margin_ttm"] = dict(
            income,
            concept="net_margin_ttm",
            value=income["value"] / revenue["value"],
            unit="ratio",
            source_inputs=sorted(set(revenue["source_inputs"] + income["source_inputs"])),
            accessions=sorted(set(revenue["accessions"] + income["accessions"])),
            available_at=max(revenue["available_at"], income["available_at"]),
            derivation="PIT net_income_ttm / revenue_ttm",
        )
    return output
