from atsdata.domain.fundamentals import ttm


def test_ttm_differences_cumulative_periods_and_keeps_availability():
    rows = []
    for end, value in [
        ("2023-03-31", 10),
        ("2023-06-30", 25),
        ("2023-09-30", 45),
        ("2023-12-31", 70),
    ]:
        rows.append(
            {
                "concept": "revenue",
                "unit": "USD",
                "period_start": "2023-01-01",
                "period_end": end,
                "value": value,
                "available_at": end + "T21:00:00Z",
                "provider": "sec_edgar",
                "accession": "filing-" + end,
            }
        )
    result = ttm(rows, "revenue", "USD")
    assert result["value"] == 70 and result["period_end"] == "2023-12-31"
    assert result["available_at"] == "2023-12-31T21:00:00Z"
    assert ttm(rows[:-1], "revenue", "USD") is None


def test_ttm_does_not_bridge_a_missing_quarter():
    rows = [
        {
            "concept": "revenue",
            "unit": "USD",
            "period_start": a,
            "period_end": b,
            "value": 10,
            "available_at": b + "T21:00:00Z",
            "provider": "sec_edgar",
            "accession": b,
        }
        for a, b in [
            ("2022-10-01", "2022-12-31"),
            ("2023-01-01", "2023-03-31"),
            ("2023-07-01", "2023-09-30"),
            ("2023-10-01", "2023-12-31"),
        ]
    ]
    assert ttm(rows, "revenue", "USD") is None
