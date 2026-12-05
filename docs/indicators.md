# How indicators work

## Data flow

```
catalog/*.json + *.pine  ->  data service startup  ->  chart_indicators table  ->  GET /v1/indicators  ->  chart
```

1. The built-in indicators are shipped as a pair of files each in [`backend/src/atsdata/stores/postgres/catalog/`](../backend/src/atsdata/stores/postgres/catalog): `<id>.json` (name, defaults, settings) and `<id>.pine` (formula).
2. On startup the data service loads them into the `chart_indicators` table.
3. The frontend reads enabled rows from the service and runs each formula on the candles loaded in the browser. No indicator values are stored.
4. A user's choices (which indicators are on, changed settings, styles) are saved in their browser, not in the database.

## Add or change an indicator

**To share it with others**, add or edit its two files and commit them. Any existing pair works as a template. A new shipped indicator also needs a reference test in `frontend/tests/indicators.test.mjs`; the tests fail while one is missing.

**For one installation only**, insert a row (open `docker compose exec postgres psql -U ats -d ats` from the repository root) and refresh the chart:

```sql
INSERT INTO chart_indicators
    (id, name, short_name, category, color, length, parameters, inputs, formula)
VALUES (
    'smoothed-range', 'Smoothed Candle Range', 'Range', 'Volatility', '#087d70', 14,
    '{"scale": 1.0}',
    '{"length":{"label":"Lookback","min":1,"max":1000,"summary":true},
      "scale":{"label":"Range multiplier","min":0.01,"step":0.01}}',
    $pine$
indicator("Smoothed Candle Range")
plot(ta.sma(high - low, length) * scale, "Range")
$pine$
);
```

Set `enabled = false` to remove an indicator from the menu while keeping its definition.

A new calculation or a new kind of drawing needs code; see [formulas and rendering](../frontend/docs/formulas-and-rendering.md).

## Settings

`length` and `multiplier` are columns. Every other default goes in `parameters`. Each value is available to the formula as a variable of the same name, and `indicator_color` holds the row's color. `inputs` describes the settings dialog, in order:

| Property | Meaning |
| --- | --- |
| `type` | `int`, `float`, `bool`, `text`, `select`, `source`, `color`, `timeframe` or `anchor`. Inferred from the default when omitted. |
| `label`, `help`, `group` | Text shown in the dialog. |
| `min`, `max`, `step` | Numeric limits. |
| `options` | `[{"value": "...", "label": "..."}]` for `select`. |
| `when` | `{"other_setting": [allowed values]}` enables the field. |
| `toggle` | Name of a boolean setting drawn as the field's checkbox. |
| `summary` | Show the value beside the indicator's name. |
| `wait` | On a `timeframe` field: name of the "wait for timeframe close" boolean. |

## Upgrades

On startup the service inserts newly shipped indicators and updates built-in rows. `chart_indicator_seeds` records what was last shipped, so values edited in the database are kept and deleted rows stay deleted. `formula`, `parameters` and `inputs` are replaced only together.

Catalogs from the earlier layout, with built-in chart layers, are converted to formulas and keep their changed settings. [`catalog-legacy.json`](../backend/src/atsdata/stores/postgres/catalog-legacy.json) holds the old definitions used to recognise them. Rebuild the data service together with the frontend: the new frontend cannot draw an old catalog.

## What each indicator calculates

| Indicator (`id`) | Calculation |
| --- | --- |
| SMA (`sma`, `sma-200`) | Mean of the source over the length. Optional second smoothing of the result, with optional Bollinger Bands. |
| SMA High / Low (`sma-high`, `sma-low`) | Mean of highs or lows, colored by whether it rose or fell. |
| EMA (`ema`) | Exponential average with weight 2 / (length + 1), seeded with the first value. Optional smoothing as for SMA. |
| VWMA (`vwma`) | SMA(source x volume) / SMA(volume). |
| WMA (`wma`) | Linearly weighted mean; the newest candle weighs most. |
| VWAP (`vwap`) | Volume-weighted mean of the source since the anchor started. Bands are multiples of the volume-weighted standard deviation, or percentages. |
| RSI (`rsi`) | 100 - 100 / (1 + average gain / average loss), using Wilder smoothing; 100 when the average loss is zero. Optional smoothing and regular divergence between pivots. |
| MACD (`macd`) | Fast average minus slow average; signal is an average of that line; histogram is their difference. |
| Bollinger Bands (`bb`) | Basis average plus and minus a multiple of the population standard deviation. |
| Stochastic (`stoch`) | %K is the smoothed position of the close in the high-low range of the length; %D averages %K. |
| ADX (`adx`) | +DI and -DI from Wilder-smoothed directional movement over true range; ADX is the smoothed gap between them. |
| ATR (`atr`) | Average of true range (RMA, SMA, EMA or WMA). |
| Volume (`volume`) | Volume columns colored by candle or previous close, with an optional average. |
| Volume Profile (`profile`) | Each candle's volume spread evenly over its high-low range into price rows. The point of control is the largest row; the value area grows from it, taking the larger neighbor, until it holds the chosen percentage. |
| Fibonacci Retracement (`fib`) | Ratios between the highest high and lowest low of the lookback, oriented by which came last. |
| Fibonacci Reference Levels (`fibonacci-levels`) | Price levels from the high down to the low of the lookback or all loaded candles, reversible. |
| Support / Resistance (`support-resistance`) | Lowest and highest wick or close of the lookback. |
| OBV (`obv`) | Running total of volume, added on a higher close and subtracted on a lower one. |
| CCI (`cci`) | (source - SMA) / (constant x mean absolute deviation). |
| MFI (`mfi`) | Share of rising money flow (typical price x volume) in rising plus falling flow; 50 when both are zero. |
| ROC (`roc`) | Percentage change from the value `length` candles ago. |
| Donchian (`donchian`) | Highest high, lowest low and their midpoint. |
| Supertrend (`supertrend`) | Median price plus or minus a multiple of ATR, trailing until the close crosses it. |

The exact formulas are the `.pine` files.

## Behavior to know about

- **Loaded history matters.** Indicators only see candles loaded in the chart. Scroll back if a long length shows no value, and expect running totals such as OBV to depend on where history starts.
- **Calculation timeframe** builds larger candles from the loaded ones and never uses later candles. With "wait for timeframe close" a value appears only where the larger candle closes.
- **VWAP event anchors** use the service's corporate actions (ex-dates of cash dividends and splits) and earnings rows that have an observed report time. They are only as complete as that data.
- **Volume Profile** is an estimate from chart candles, not from trades.
- **TradingView:** values have not been compared with a live TradingView chart. See the [verification ledger](../frontend/docs/indicator-audit.md).
