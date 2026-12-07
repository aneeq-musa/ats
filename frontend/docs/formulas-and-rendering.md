# Formulas and chart rendering

How the frontend runs and draws the catalog described in [how indicators work](../../docs/indicators.md).

## Code map

| File | Role |
| --- | --- |
| `lib/research/pine.ts` (with `pine-parser.ts`) | Interprets a formula. |
| `lib/research/pine-functions.ts` | Registry of calculation functions. |
| `lib/research/pine-outputs.ts` | Registry of drawing statements. |
| `lib/research/studies.ts` | Series math and shared types. |
| `lib/research/chart-indicator.ts` | Turns a catalog row and saved preferences into a drawable layer. |
| `lib/research/timeframe.ts` | Calculation timeframe. |
| `lib/research/volume-profile.ts` | Volume profile rows, point of control and value area. |
| `components/charts/chart-series.ts`, `chart-decorations.ts` | Draw plots, fills, levels and the profile. |
| `components/charts/indicator-settings.tsx` | Settings dialog, built from the row's `inputs`. |
| `components/charts/study-picker.tsx` | Indicator menu, chips, saved preferences and warnings. |

## Functions

- **Inputs:** `input`, `input.int`, `input.float`, `input.bool`, `input.source`, `input.string`, `input.color`
- **Averages and statistics:** `ta.sma`, `ta.ema`, `ta.rma`, `ta.wma`, `ta.vwma`, `ta.stdev`, `ta.dev`, `math.sum`, `ta.cum`
- **Oscillators and studies:** `ta.rsi`, `ta.macd`, `ta.bb`, `ta.stoch`, `ta.dmi`, `ta.atr`, `ta.tr`, `ta.vwap`, `ta.supertrend`, `ta.change`, `ta.roc`
- **Search and events:** `ta.highest`, `ta.lowest`, `ta.highestbars`, `ta.lowestbars`, `ta.pivothigh`, `ta.pivotlow`, `ta.barssince`, `ta.valuewhen`, `ta.cross`, `ta.crossover`, `ta.crossunder`
- **Helpers:** `na`, `nz`, `fixnan`, `math.abs`, `math.round`, `math.sign`, `math.max`, `math.min`, `math.avg`, `str.tostring`, `color.new`
- **Drawing:** `plot`, `hline`, `fill`

Catalog formulas can also use these extensions, which user scripts cannot:

| Extension | Purpose |
| --- | --- |
| `ats.source(name)` | The price series chosen in a `source` setting. |
| `ats.ma(source, length, type)` | An average of the chosen type. |
| `ats.true_range()` | True range. |
| `ats.vwap(source, anchor)`, `ats.vwap_stats(source, anchor)` | Anchored VWAP, with deviation in the second form. |
| `ats.extremes(high, low, length)` | Top, bottom, their positions and the candles inside the window. A length of 0 means all. |
| `ats.intraday()` | Whether the chart interval is intraday. |
| `ats.level(price, ...)` | A horizontal price level. |
| `ats.volume_profile(...)` | A volume profile. |
| `ats_replaces`, `ats_key`, `ats_price_label` | Replace a default chart element, give a plot a stable style key, label it on the price scale. |

## Extending

- **A new calculation:** add one entry to the registry in `pine-functions.ts`. Every formula can then use it.
- **A new kind of drawing:** add the statement in `pine-outputs.ts`, then draw it in `components/charts/`.
- **A new setting type:** extend `InputType`, its validation in `chart-indicator.ts` and its control in `indicator-settings.tsx`.

A failing formula reports its error beside that indicator without stopping the others.

## Tests

Run from `frontend/`:

```bash
npm test
```

```bash
npm run typecheck
```

`tests/indicators.test.mjs` compares every shipped indicator with a separately written reference calculation.
